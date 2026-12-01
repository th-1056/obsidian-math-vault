"""为 /exam 抽取考查条目：考定义、定理类条目和作业的表述、理解与证明/解题思路。

用法：
    python _工具/exam.py pick [--scope <路径片段>] [--n 5] [--mode mixed|weak|due|random] [--json]
        --scope  只在路径包含该片段的条目中抽，例如 "1.7"、"实数与数列的极限"、"数学分析"；省略为全库
        --n      题数，默认 5
        --mode   mixed（默认）：按权重抽，掌握度低、到期复习、久未复习的条目更容易被抽到
                 weak：只抽掌握度 ≤1 或未填的；due：只抽今天到期复习的；random：均匀随机
    python _工具/exam.py log <记录文件路径>
        把考试记录追加到 _记录/考试记录.md 的索引表中（/exam 结束时调用）

抽题范围：定义、定理、命题、引理、推论、作业（例题不考）。
同一次抽取不重复；定义最多占三分之一。
"""
import datetime as dt
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_工具"))
from study import INTERVAL, due_info, load  # noqa: E402

THEOREMS = ("定理", "命题", "引理", "推论")
EXAM_TYPES = THEOREMS + ("定义", "作业")


def weight(e, today):
    m = e["mastery"]
    w = {None: 3.0, 0: 3.0, 1: 2.5, 2: 1.5, 3: 0.8}[m]
    d = due_info(e, today)
    if d:
        w += 2.0 + min(d["overdue"], 30) / 10
    if e["type"] in THEOREMS:
        w *= 1.3
    elif e["type"] == "作业":
        if e.get("hw_status") == "做错":
            w *= 1.4
    return w


def opt(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def pick():
    today = dt.date.today()
    scope, n, mode = opt("--scope", ""), int(opt("--n", 5)), opt("--mode", "mixed")
    pool = [e for e in load() if e["type"] in EXAM_TYPES and scope in e["path"]]
    if mode == "weak":
        pool = [e for e in pool if (e["mastery"] or 0) <= 1]
    elif mode == "due":
        pool = [e for e in pool if due_info(e, today)]
    chosen, max_def = [], max(1, n // 3)
    pool = pool[:]
    while pool and len(chosen) < n:
        ws = [1.0 if mode == "random" else weight(e, today) for e in pool]
        e = random.choices(pool, weights=ws)[0]
        pool.remove(e)
        if e["type"] == "定义" and sum(c["type"] == "定义" for c in chosen) >= max_def:
            continue
        chosen.append(e)
    out = [{"path": e["path"], "file": e["file"], "type": e["type"], "id": e.get("id"),
            "mastery": e["mastery"], "last_review": e.get("last_review"),
            "due": bool(due_info(e, today))} for e in chosen]
    if "--json" in sys.argv:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"抽到 {len(out)} 条（范围：{scope or '全库'}，方式：{mode}）：")
        for o in out:
            flag = "，到期复习" if o["due"] else ""
            print(f"  {o['file']}（掌握度 {o['mastery'] if o['mastery'] is not None else '未填'}{flag}）")
    if len(out) < n:
        print(f"注意：范围内只有 {len(out)} 条可考。", file=sys.stderr)


def log(path):
    rec = ROOT / path
    index = ROOT / "_记录" / "考试记录.md"
    index.parent.mkdir(exist_ok=True)
    if not index.exists():
        index.write_text("# 考试记录\n\n| 日期 | 范围 | 题数 | 结果 | 记录 |\n|---|---|---|---|---|\n", encoding="utf-8")
    text = rec.read_text(encoding="utf-8")
    meta = {k: v for k, v in (l.split(":", 1) for l in text.split("---")[1].strip().splitlines() if ":" in l)}
    row = (f"| {meta.get('date', '').strip()} | {meta.get('scope', '').strip()} | {meta.get('questions', '').strip()} "
           f"| {meta.get('result', '').strip()} | [[{rec.stem}]] |\n")
    with index.open("a", encoding="utf-8") as f:
        f.write(row)
    print(f"已记入 {index.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 2 and sys.argv[1] == "pick":
        pick()
    elif len(sys.argv) >= 3 and sys.argv[1] == "log":
        log(sys.argv[2])
    else:
        sys.exit(__doc__)
