"""全库体检：在 index.py（结构）和 check_math.js（公式）之外，检查内容层面的一致性。/lint skill 调用。

用法：
    python _工具/lint.py            # 运行全部检查并分级汇报
    python _工具/lint.py --fix      # 自动修复可以安全修复的问题（目前：占位链接已有对应条目时换成真实链接）
    python _工具/lint.py --json     # 输出 JSON

检查项（级别：错误 > 警告 > 提示）：
    错误  属性取值非法：status 不是 待审/已审；mastery 不在 0–3；hw_status 不是 未做/做错/完成；last_review 不是 YYYY-MM-DD
    错误  id 格式不对（应为 课程简称-类型编号，如 数分-定理1.5.1、数分-作业1.5-3）或缺少主提示框
    警告  占位链接 [[?X]] 其实已有对应条目（可 --fix）
    警告  表述或证明里链接了某条目，但 depends_on 没写；depends_on 里写了，正文却没提到
    提示  缺 summary 或 aliases；没有任何条目引用、也不依赖任何条目的孤立条目；作业以外的证明提示框默认折叠
"""
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_工具"))
from index import parse_frontmatter  # noqa: E402
from homework_style import violations as homework_violations
from homework_duplicates import find_duplicates as homework_duplicates

CALLOUT = {"定义": "definition", "定理": "theorem", "命题": "proposition", "引理": "lemma",
           "推论": "corollary", "例题": "example", "作业": "exercise"}
# 附录保留 A.1.1 等原书编号；性质与算法分别归入命题、笔记，保留来源类别。
# Wxx-xx / Txx-xx preserve weekly-homework and tutorial source numbers.
ID_RE = re.compile(r"^[^-\s]+-(定义|定理|命题|引理|推论|例|注|性质|算法)(?:\d+(?:\.\d+)*|[A-Z](?:\.\d+)+)$|^[^-\s]+-作业\d+[A-Z]?(\.\d+)*-\d+$|^[^-\s]+-作业(?:[WHTE]\d{2}-\d{2}|T\d{2}-M\d{2})$|^[^-\s]+-作业S[12]-W(?:\d{2}|\d{4})-\d{3}$")
LINK_RE = re.compile(r"\[\[([^\]\|#]+)(?:#[^\]\|]*)?(?:\|[^\]]*)?\]\]")
LEVELS = ["错误", "警告", "提示"]


def target(link):
    return re.sub(r"^\[\[|\]\]$", "", str(link)).split("|")[0].split("#")[0].strip()


def callout_blocks(body):
    """把正文拆成 (提示框类型, 标题行, 内容) 列表。"""
    blocks, cur = [], None
    for line in body.splitlines():
        m = re.match(r"^>\s*\[!(\w+)\]([+-]?)\s*(.*)$", line)
        if m:
            cur = [m.group(1), m.group(2), m.group(3), []]
            blocks.append(cur)
        elif line.startswith(">") and cur:
            cur[3].append(line)
        else:
            cur = None
    return [(k, fold, title, "\n".join(c)) for k, fold, title, c in blocks]


def main():
    fix, as_json = "--fix" in sys.argv, "--json" in sys.argv
    subprocess.run([sys.executable, str(ROOT / "_工具" / "index.py"), "--quiet"], capture_output=True)
    entries = json.loads((ROOT / "_工具" / "索引.json").read_text(encoding="utf-8"))["entries"]

    lookup = {}
    for e in entries:
        for k in [e["file"], e.get("name"), e.get("id"), *(e.get("aliases") or [])]:
            if k:
                lookup.setdefault(str(k).strip(), e["file"])
    incoming = defaultdict(set)
    issues = []

    def report(level, e, msg):
        issues.append({"level": level, "path": e["path"], "msg": msg})

    parsed = {}
    for e in entries:
        text = (ROOT / e["path"]).read_text(encoding="utf-8")
        fm, body = parse_frontmatter(text)
        parsed[e["path"]] = (text, fm, body)
        for m in LINK_RE.finditer(body):
            incoming[target(m.group(1))].add(e["file"])
        for d in e.get("depends_on") or []:
            incoming[target(d)].add(e["file"])

    fixed = 0
    for e in entries:
        text, fm, body = parsed[e["path"]]
        typ = e["type"]
        if typ == '作业':
            for finding in homework_violations(body):
                report('错误', e, '作业正文需清理：' + finding['rule'] + '，行 ' + str(finding['line']))

        # ---------- 属性取值 ----------
        if e.get("status") not in ("待审", "已审"):
            report("错误", e, f"status = {e.get('status')!r}，应为 待审 或 已审")
        m = e.get("mastery")
        if m not in (None, "") and str(m) not in ("0", "1", "2", "3"):
            report("错误", e, f"mastery = {m!r}，应为 0–3 或留空")
        if typ == "作业" and e.get("hw_status") not in (None, "未做", "做错", "完成"):
            report("错误", e, f"hw_status = {e.get('hw_status')!r}，应为 未做/做错/完成")
        lr = e.get("last_review")
        if lr and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(lr)):
            report("错误", e, f"last_review = {lr!r}，应为 YYYY-MM-DD")
        if e.get("id") and not ID_RE.match(str(e["id"])):
            report("错误", e, f"id = {e['id']!r} 格式不对，应如 数分-定理1.5.1、数分-作业1.5-3")

        if typ == "笔记":
            continue
        blocks = callout_blocks(body)
        kinds = [b[0] for b in blocks]
        if CALLOUT[typ] not in kinds:
            report("错误", e, f"缺少主提示框 [!{CALLOUT[typ]}]")

        # ---------- 占位链接 ----------
        for m in re.finditer(r"\[\[\?([^\]\|#]+)", text):
            name = m.group(1).strip()
            hit = lookup.get(name) or lookup.get(re.sub(r"^(定义|定理|命题|引理|推论|例子|例|作业|笔记)\s*", "", name))
            if hit:
                if fix:
                    text = text.replace(f"[[?{name}", f"[[{hit}")
                    fixed += 1
                else:
                    report("警告", e, f"占位 [[?{name}]] 可连到已有条目 [[{hit}]]（--fix 自动修复）")

        # ---------- 依赖一致性（只看表述和证明，不看备注） ----------
        core = "\n".join(c for k, _, _, c in blocks if k in (CALLOUT[typ], "proof", "solution"))
        # 只看指向条目的链接；图片、PDF 等附件链接（带扩展名）不算依赖
        core_links = {t for t in (target(m.group(1)) for m in LINK_RE.finditer(core)) if not re.search(r"\.[A-Za-z0-9]{2,4}$", t)} - {e["file"]}
        deps = {target(d) for d in e.get("depends_on") or []}
        for t in sorted(core_links - deps):
            if not t.startswith("?") and typ != "作业":
                report("警告", e, f"正文用到了 [[{t}]]，但 depends_on 里没有")
        body_links = {target(m.group(1)) for m in LINK_RE.finditer(body)}
        for t in sorted(deps - body_links):
            if typ not in ("作业",):
                report("提示", e, f"depends_on 里有 [[{t}]]，正文却没有提到")

        # ---------- 完整度 ----------
        if not isinstance(e.get("order"), int):
            report("提示", e, "缺 order（在所在文件夹内的先后顺序），可运行 python _工具/order.py 补上")
        if not e.get("summary"):
            report("提示", e, "缺 summary（写不出可以留空，但请确认）")
        if typ in ("定义", "定理", "命题", "引理", "推论") and not e.get("aliases"):
            report("提示", e, "缺 aliases，会影响搜索")
        if not incoming.get(e["file"]) and not deps:
            report("提示", e, "孤立条目：没有被引用，也不依赖其他条目")
        for k, fold, title, _ in blocks:
            if k in ("proof", "remark") and fold == "-":
                report("提示", e, f"[!{k}] 默认折叠，规范要求展开（+）")

        if fix and text != parsed[e["path"]][0]:
            (ROOT / e["path"]).write_text(text, encoding="utf-8")

    homework = [{'path':e['path'], 'fm':parsed[e['path']][1], 'body':parsed[e['path']][2]}
                for e in entries if e['type'] == '作业']
    for group in homework_duplicates(homework)['confirmed']:
        issues.append({'level':'错误', 'path':group['paths'][0],
                       'msg':'重复作业题面：' + '；'.join(group['paths'][1:])})
    issues.sort(key=lambda i: (LEVELS.index(i["level"]), i["path"]))
    if as_json:
        print(json.dumps({"fixed": fixed, "issues": issues}, ensure_ascii=False, indent=1))
        return 1 if any(i["level"] == "错误" for i in issues) else 0
    if fixed:
        print(f"已自动修复 {fixed} 处占位链接。")
    counts = {lv: sum(i["level"] == lv for i in issues) for lv in LEVELS}
    print(f"共检查 {len(entries)} 个条目：错误 {counts['错误']}，警告 {counts['警告']}，提示 {counts['提示']}")
    for lv in LEVELS:
        group = [i for i in issues if i["level"] == lv]
        if group:
            print(f"\n【{lv}】")
            for i in group:
                print(f"  {i['path']}: {i['msg']}")
    return 1 if counts["错误"] else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
