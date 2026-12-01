"""检查作业正文里的“出戏”说法：整理过程、来源、手稿位置、防御性说明。

这些内容属于导入过程，不属于笔记：例如“原稿写……”“【手写第2页中下部】”“（保留错误解答）”
“未提供个人解答”“### H01-06”这类按来源编号分段的小标题。规则见 .claude/skills/import-homework/SKILL.md。

用法：
    python _工具/homework_noise.py                 # 检查全库 type: 作业 的条目
    python _工具/homework_noise.py <文件或文件夹>…  # 只检查这些（文件夹里只看 type: 作业）
    python _工具/homework_noise.py --json
退出码：0 = 没有问题，1 = 有问题。只读，不改文件。

例外：图片下一行的斜体图注（以 *图 开头）可以带 PDF 页码链接，只查其中的“原稿”“手写”等字样。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", ".trash", ".import", ".obsidian", ".claude", ".agents", ".tools", ".claudian", "_模板", "_工具", "_附件", "_记录", "_导出", "_问题本"}

# (规则名, 正则, 说明)。正则作用在去掉行首 "> " 之后的正文行上。
RULES = [
    ("来源说法", re.compile(r"原稿|原册|整理册|整理本|原解|学生(?:原稿|解答|手稿)|手写|手稿|转录|OCR|识别疑点|识读"),
     "不要提整理过程：我的解答直接写数学内容，批改里直接说哪一步"),
    ("位置标注", re.compile(r"【[^】]*】|第\s*\d+\s*页(?!\s*第?\s*[\d（(]*\s*[\d、，,]*\s*题)[左右]?[上中下]?部?|页[左右]?[上中下]部|[左右]栏|页边|旁注|划去|删去后|涂改"),
     "不标手稿上的位置、删改痕迹，只写最后的内容"),
    ("防御性说明", re.compile(r"保留[^。\n]{0,8}(?:错误|笔误|原样|原文|写法)|(?:错误|笔误)[^。\n]{0,4}保留|照录|原样|沿用|来自\s*PDF|PDF\s*第|本次(?:导入|整理|补写|推导|计算)|补写|未提供(?:个人|对应)|未找到对应|无个人解答|答案核对与说明"),
     "不写导入、保留、补写之类的说明；来源写进属性 source"),
    ("来源编号小标题", re.compile(r"^#{2,4}\s*[A-Z]{1,3}\d{2}-[A-Z]?\d+\s*$"),
     "一题只有一份批改和参考答案，不按来源编号分段"),
    ("多余栏目", re.compile(r"^\[!remark\][+-]?\s*用到的知识|^\[!remark\][+-]?\s*.*(?:识别|识读|原稿)|归类与关联"),
     "前置条目只放文末折叠的“前置条目”"),
    ("单题逐小问", re.compile(r"^-\s*整题[:：]"),
     "只有一问时不写“逐小问记录”"),
]


def strip_frontmatter(text):
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            nl = text.find("\n", end + 4)
            offset = text.count("\n", 0, nl + 1) if nl != -1 else text.count("\n")
            return text[nl + 1:] if nl != -1 else "", offset
    return text, 0


def frontmatter_type(text):
    m = re.match(r"^---\n(.*?)\n---", text.replace("\r\n", "\n"), re.S)
    if not m:
        return None
    t = re.search(r"^type:\s*[\"']?([^\"'\n]+)", m.group(1), re.M)
    return t.group(1).strip() if t else None


def check_file(path):
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    body, offset = strip_frontmatter(text)
    findings = []
    for i, raw in enumerate(body.split("\n")):
        line = re.sub(r"^(?:>\s?)+", "", raw).strip()
        if not line:
            continue
        caption = line.startswith("*图")
        if "![[" in line:
            continue
        for name, rx, hint in RULES:
            if caption and name != "来源说法":
                continue
            m = rx.search(re.sub(r"\[\[[^\]|]*\.pdf[^\]|]*", "", line))
            if m:
                findings.append({"file": str(path.relative_to(ROOT)).replace("\\", "/"), "line": offset + i + 1,
                                 "rule": name, "match": m.group(0), "text": line[:120], "hint": hint})
    return findings


def iter_files(args):
    if not args:
        args = [str(ROOT)]
    for a in args:
        p = Path(a)
        if not p.is_absolute():
            p = ROOT / p
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*.md")):
                rel = f.relative_to(ROOT).parts
                if any(part in SKIP_DIRS for part in rel[:-1]):
                    continue
                try:
                    head = f.read_text(encoding="utf-8")[:2000]
                except (OSError, UnicodeDecodeError):
                    continue
                if frontmatter_type(head) == "作业":
                    yield f


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if a != "--json"]
    files = list(iter_files(args))
    findings = [f for p in files for f in check_file(p)]
    if "--json" in sys.argv:
        print(json.dumps({"files_checked": len(files), "findings": findings}, ensure_ascii=False, indent=1))
    else:
        for f in findings:
            print(f"{f['file']}:{f['line']}  [{f['rule']}] {f['match']}  |  {f['text']}")
        bad = len({f["file"] for f in findings})
        print(f"检查 {len(files)} 份作业，{bad} 份有问题，共 {len(findings)} 处。")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
