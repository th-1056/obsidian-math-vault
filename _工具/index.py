"""扫描知识库，生成 _工具/索引.json，并报告格式问题。

用法：
    python _工具/index.py            # 生成索引并打印问题
    python _工具/index.py --quiet    # 只在有问题时输出

索引供 AI 快速了解全库（查重、按编号找条目、学习情况），不必逐个打开文件。
只用标准库；frontmatter 解析只支持本库用到的简单 YAML（标量、行内列表、块列表）。
"""
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "_工具" / "索引.json"
SKIP_DIRS = {".obsidian", ".git", ".claude", ".trash", "_模板", "_工具"}
SKIP_FILES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md", "README.md", "STATUS.md", "THIRD_PARTY_NOTICES.md"}
ENTRY_TYPES = ["定义", "定理", "命题", "引理", "推论", "例题", "作业", "笔记"]
PREFIX = {"例题": "例子"}
LINK_RE = re.compile(r"(!?)\[\[([^\]\|#]+)(#[^\]\|]*)?(\|[^\]]*)?\]\]")
CODE_RE = re.compile(r"```.*?```", re.S)


def parse_scalar(v):
    v = v.strip()
    if v == "" or v in ("null", "~"):
        return None
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return decode_double_quoted(v[1:-1])
    if v.lower() in ('true', 'false'):
        return v.lower() == 'true'
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    return v


def decode_double_quoted(value):
    """Decode YAML double-quoted scalar escapes without corrupting Chinese text."""
    escapes = {'0':'\0', 'a':'\a', 'b':'\b', 't':'\t', '\t':'\t', 'n':'\n',
               'v':'\v', 'f':'\f', 'r':'\r', 'e':'\x1b', ' ':' ', '"':'"',
               '/':'/', '\\':'\\', 'N':'\x85', '_':'\xa0', 'L':'\u2028', 'P':'\u2029'}
    out, i = [], 0
    while i < len(value):
        if value[i] != '\\':
            out.append(value[i]); i += 1; continue
        i += 1
        if i == len(value):
            raise ValueError('YAML双引号字符串以未完成的转义结尾')
        char = value[i]
        if char in escapes:
            out.append(escapes[char]); i += 1
        elif char in 'xuU':
            size = {'x':2, 'u':4, 'U':8}[char]
            digits = value[i+1:i+1+size]
            if len(digits) != size or not re.fullmatch(r'[0-9a-fA-F]+', digits):
                raise ValueError('YAML十六进制转义不完整')
            out.append(chr(int(digits, 16))); i += size + 1
        else:
            raise ValueError(f'YAML不支持转义 \\{char}；LaTeX可用单引号或双写反斜杠')
    return ''.join(out)


def strip_yaml_comment(value):
    quote, i = None, 0
    while i < len(value):
        char = value[i]
        if quote:
            if quote == '"' and char == '\\':
                i += 2; continue
            if char == quote:
                if quote == "'" and i+1 < len(value) and value[i+1] == "'":
                    i += 2; continue
                quote = None
        elif char in "\"'" and (i == 0 or value[i-1] in ' [{,:-\t'):
            quote = char
        elif char == '#' and (i == 0 or value[i-1].isspace()):
            return value[:i].rstrip()
        i += 1
    return value


def split_inline_list(s):
    items, buf, quote, i = [], "", None, 0
    while i < len(s):
        ch = s[i]
        if quote:
            buf += ch
            if quote == '"' and ch == '\\' and i+1 < len(s):
                buf += s[i+1]; i += 2; continue
            if ch == quote:
                if quote == "'" and i+1 < len(s) and s[i+1] == "'":
                    buf += s[i+1]; i += 2; continue
                quote = None
        elif ch in "\"'" and not buf.strip():
            quote = ch
            buf += ch
        elif ch == ",":
            items.append(buf)
            buf = ""
        else:
            buf += ch
        i += 1
    if quote:
        raise ValueError('YAML行内列表中的引号未闭合')
    if buf.strip():
        items.append(buf)
    return [parse_scalar(x) for x in items if x.strip()]


def parse_frontmatter(text):
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n?", text, re.S)
    if not m:
        return {}, text
    data, key = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = re.match(r"\s+-\s*(.*)$", line) or re.match(r"-\s+(.*)$", line)
        if item and key is not None:
            if not isinstance(data.get(key), list):
                data[key] = []
            data[key].append(parse_scalar(item.group(1)))
            continue
        kv = re.match(r"([^:\s][^:]*):\s*(.*)$", line)
        if kv:
            key, val = kv.group(1).strip(), kv.group(2)
            val = strip_yaml_comment(val)
            if val.strip().startswith("[") and val.strip().endswith("]"):
                data[key] = split_inline_list(val.strip()[1:-1])
            else:
                data[key] = parse_scalar(val)
    return data, text[m.end():]


def link_targets(text):
    text = CODE_RE.sub('', text)
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'(`+).*?\1', '', text, flags=re.S)
    # Markdown tables require \| inside wikilinks; that slash is not a filename.
    return [m.group(2).strip().removesuffix('\\') for m in LINK_RE.finditer(text)]


def dollar_balanced(body):
    body = CODE_RE.sub("", body)
    body = re.sub(r"`[^`]*`", "", body)
    body = body.replace("\\$", "")
    if body.count("$$") % 2:
        return False
    return body.replace("$$", "").count("$") % 2 == 0


def walk():
    for directory, dirs, files in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith('.'))
        for name in dirs + sorted(files):
            p = Path(directory) / name
            rel = p.relative_to(ROOT)
            if not name.startswith('.') and rel.as_posix() not in SKIP_FILES:
                yield p, rel


SEARCH_OUT = ROOT / "_工具" / "检索.tsv"
SEARCH_COLUMNS = ["file", "id", "type", "path", "aliases", "summary", "depends_on", "status"]


def write_search_tsv(entries):
    """写精简检索文件 _工具/检索.tsv，供远程检索工具逐行匹配。

    原因：索引.json 约 6 MB，云端 AI 直接读会撑爆上下文，Cloudflare Worker 解析它也容易超出 CPU 时间。
    格式：第一行是列名，之后每个条目一行，列用制表符分隔；列表字段（别名、依赖）用全角分号“；”连接，
    依赖只保留文件名（去掉 [[ ]] 和 |显示文字）。改列的顺序或含义时，要同步改 Worker 里的解析代码。
    """
    def cell(v):
        if isinstance(v, list):
            v = "；".join(map(str, v))
        return ("" if v is None else str(v)).replace("\t", " ").replace("\r", " ").replace("\n", " ")

    lines = ["\t".join(SEARCH_COLUMNS)]
    for e in entries:
        deps = [str(d).strip().strip('"').strip("[]").split("|")[0] for d in e.get("depends_on") or []]
        lines.append("\t".join(cell(x) for x in (
            e["file"], e.get("id"), e["type"], e["path"], e.get("aliases"), e.get("summary"), deps, e.get("status"))))
    SEARCH_OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    quiet = "--quiet" in sys.argv
    files, folders = [], []
    for p, rel in walk():
        (folders if p.is_dir() else files).append(rel)

    md = [f for f in files if f.suffix == ".md"]
    # 文件夹首页（与所在文件夹同名）链接时用路径，不参与重名检查
    names = Counter(f.stem for f in md if f.stem != f.parent.name)
    all_names = {f.stem for f in md} | {f.name for f in files} | {f.as_posix().removesuffix(".md") for f in md}

    problems = []
    entries = []
    homework_records = []
    for rel in md:
        text = (ROOT / rel).read_text(encoding="utf-8")
        try:
            fm, body = parse_frontmatter(text)
        except ValueError as exc:
            problems.append(('YAML', rel.as_posix(), str(exc)))
            fm, body = {}, text
        typ = fm.get("type")
        where = rel.as_posix()
        if typ == '作业':
            homework_records.append({'path': where, 'fm': fm, 'body': body})

        for target in link_targets(body if fm else text):
            if target.startswith("?"):
                problems.append(("占位链接", where, f"[[{target}]] 尚未连上"))
            elif target not in all_names and target.removesuffix(".md") not in all_names:
                problems.append(("坏链接", where, f"[[{target}]]"))

        if typ == "目录":
            continue
        if typ not in ENTRY_TYPES:
            if not rel.parts[0].startswith("_") and rel.stem != "主页":
                problems.append(("缺type", where, f"type = {typ!r}"))
            continue

        prefix = PREFIX.get(typ, typ)
        if not rel.stem.startswith(prefix + " "):
            problems.append(("命名", where, f"文件名应以“{prefix} ”开头"))
        for field in ("name", "source", "status"):
            if not fm.get(field):
                problems.append(("缺字段", where, field))
        if not dollar_balanced(body):
            problems.append(("LaTeX", where, "$ 数量不配对"))
        deps = fm.get("depends_on") or []
        for d in deps:
            t = re.sub(r"^\[\[|\]\]$", "", str(d)).split("|")[0].split("#")[0]
            if t and not t.startswith("?") and t not in all_names:
                problems.append(("坏依赖", where, str(d)))

        entries.append({
            "path": where,
            "file": rel.stem,
            "type": typ,
            "id": fm.get("id"),
            "source_id": fm.get("source_id"),
            "source_ids": fm.get("source_ids") or [],
            "textbook_refs": fm.get("textbook_refs") or [],
            "order": fm.get("order"),
            "name": fm.get("name"),
            "aliases": fm.get("aliases") or [],
            "summary": fm.get("summary"),
            "intuition": fm.get("intuition"),
            "depends_on": deps,
            "source": fm.get("source"),
            "status": fm.get("status"),
            "mastery": fm.get("mastery"),
            "last_review": fm.get("last_review"),
            "hw_status": fm.get("hw_status"),
        })

    for n, c in names.items():
        if c > 1:
            problems.append(("重名", n, f"{c} 个文件同名，链接会歧义"))

    for d in folders:
        if d.parts[0].startswith("_"):
            continue
        if not (ROOT / d / f"{d.name}.md").exists():
            problems.append(("缺首页", d.as_posix(), f"缺少 {d.name}.md"))

    ids = Counter(e["id"] for e in entries if e["id"])
    for i, c in ids.items():
        if c > 1:
            problems.append(("重复id", i, f"{c} 个条目"))

    from homework_style import violations
    from homework_duplicates import find_duplicates
    for item in homework_records:
        for issue in violations(item['body']):
            problems.append(('作业说明', item['path'], str(issue)))
    for group in find_duplicates(homework_records)['confirmed']:
        problems.append(('重复作业', group['paths'][0], '相同题面：' + '；'.join(group['paths'][1:])))

    OUT.write_text(json.dumps({"count": len(entries), "entries": entries}, ensure_ascii=False, indent=1), encoding="utf-8")
    write_search_tsv(entries)

    if problems or not quiet:
        by_type = Counter(e["type"] for e in entries)
        print(f"条目 {len(entries)} 个：" + "，".join(f"{t} {by_type[t]}" for t in ENTRY_TYPES if by_type[t]))
        print(f"待审 {sum(e['status'] == '待审' for e in entries)} 个；索引已写入 {OUT.relative_to(ROOT).as_posix()}")
        if problems:
            print(f"\n发现 {len(problems)} 个问题：")
            for kind, where, msg in problems:
                print(f"  [{kind}] {where}: {msg}")
        else:
            print("没有发现问题。")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
