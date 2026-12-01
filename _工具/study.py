"""学习情况分析：读取索引中的掌握度、复习日期和作业状态，供 /study skill 和学习看板使用。

用法：
    python _工具/study.py                 # 总览：各课程/章节/小节的进度
    python _工具/study.py review          # 今天该复习的条目（按超期天数排序）
    python _工具/study.py weak            # 前置知识薄弱：已在学的条目所依赖的、掌握度 ≤1 或未填的条目
    python _工具/study.py prereq <名称或id> # 某条目的前置知识树及各自掌握度
    python _工具/study.py homework        # 未完成和做错的作业
    以上命令加 --json 输出 JSON。

规则（学习看板 _模板/脚本/看板/view.js 使用同一套）：
    mastery：0 未学 / 1 看过 / 2 理解 / 3 掌握，空表示未填（视为未学）。
    复习间隔：mastery 1 → 2 天，2 → 7 天，3 → 21 天；last_review 为空时视为今天就该复习。
    mastery 为 0 或未填的条目不进入复习列表（还没学，谈不上复习）。
"""
import datetime as dt
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INTERVAL = {1: 2, 2: 7, 3: 21}
LEVEL = {None: "未填", 0: "未学", 1: "看过", 2: "理解", 3: "掌握"}


def load():
    subprocess.run([sys.executable, str(ROOT / "_工具" / "index.py"), "--quiet"], capture_output=True)
    entries = json.loads((ROOT / "_工具" / "索引.json").read_text(encoding="utf-8"))["entries"]
    for e in entries:
        m = e.get("mastery")
        e["mastery"] = int(m) if isinstance(m, (int, float)) or (isinstance(m, str) and m.isdigit()) else None
    return [e for e in entries if e["type"] != "笔记"]


def parse_date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def due_info(e, today):
    m = e["mastery"]
    if not m:
        return None
    last = parse_date(e.get("last_review"))
    if last is None:
        return {"overdue": 0, "last": None, "next": today.isoformat()}
    nxt = last + dt.timedelta(days=INTERVAL[min(m, 3)])
    return {"overdue": (today - nxt).days, "last": last.isoformat(), "next": nxt.isoformat()} if nxt <= today else None


def section_key(e):
    parts = e["path"].split("/")[:-1]
    if parts and parts[-1] == "作业":   # 作业子文件夹计入所在小节
        parts = parts[:-1]
    return tuple(parts)  # 领域, 课程, 章节, 小节


def overview(entries):
    tree = defaultdict(list)
    for e in entries:
        tree[section_key(e)].append(e)
    rows = []
    for key in sorted(tree):
        es = tree[key]
        learn = [e for e in es if e["type"] != "作业"]
        hw = [e for e in es if e["type"] == "作业"]
        rows.append({
            "section": "/".join(key),
            "entries": len(learn),
            "filled": sum(e["mastery"] is not None for e in learn),
            "mastered": sum((e["mastery"] or 0) >= 3 for e in learn),
            "avg": round(sum(e["mastery"] or 0 for e in learn) / (3 * len(learn)), 3) if learn else None,
            "hw_total": len(hw),
            "hw_done": sum(e.get("hw_status") == "完成" for e in hw),
            "hw_wrong": sum(e.get("hw_status") == "做错" for e in hw),
        })
    return rows


def find(entries, key):
    key = key.strip()
    for e in entries:
        if key in (e["file"], e.get("name"), e.get("id")) or key in (e.get("aliases") or []):
            return e
    for e in entries:
        if key in e["file"] or (e.get("id") and key in str(e["id"])):
            return e
    return None


def link_target(d):
    return str(d).strip("[]").split("|")[0].split("#")[0]


def prereq_tree(entries, root, depth=0, seen=None):
    by_file = {e["file"]: e for e in entries}
    seen = seen or set()
    out = []
    for d in root.get("depends_on") or []:
        t = link_target(d)
        if t in seen:
            continue
        seen.add(t)
        e = by_file.get(t)
        out.append({"depth": depth, "file": t, "mastery": e["mastery"] if e else None, "exists": e is not None})
        if e:
            out += prereq_tree(entries, e, depth + 1, seen)
    return out


def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv
    cmd = args[0] if args else "overview"
    today = dt.date.today()
    entries = load()

    if cmd == "overview":
        rows = overview(entries)
        if as_json:
            return print(json.dumps(rows, ensure_ascii=False, indent=1))
        learn = [e for e in entries if e["type"] != "作业"]
        print(f"条目 {len(learn)} 个（不含作业），已填掌握度 {sum(e['mastery'] is not None for e in learn)} 个，"
              f"掌握 {sum((e['mastery'] or 0) >= 3 for e in learn)} 个；今天待复习 {sum(due_info(e, today) is not None for e in entries)} 个")
        for r in rows:
            avg = f"{r['avg']*100:.0f}%" if r["avg"] is not None else "—"
            print(f"  {r['section']}: 条目 {r['entries']}，已填 {r['filled']}，掌握 {r['mastered']}，平均 {avg}；"
                  f"作业 {r['hw_done']}/{r['hw_total']} 完成，做错 {r['hw_wrong']}")

    elif cmd == "review":
        due = sorted(((due_info(e, today), e) for e in entries), key=lambda x: -(x[0] or {"overdue": -999})["overdue"])
        due = [(d, e) for d, e in due if d]
        if as_json:
            return print(json.dumps([{**d, "file": e["file"], "path": e["path"], "mastery": e["mastery"]} for d, e in due],
                                    ensure_ascii=False, indent=1))
        print(f"今天（{today}）待复习 {len(due)} 个：" if due else "今天没有需要复习的条目。")
        for d, e in due:
            when = f"上次 {d['last']}，超期 {d['overdue']} 天" if d["last"] else "从未记录复习日期"
            print(f"  [{LEVEL[e['mastery']]}] {e['file']}  —  {when}")

    elif cmd == "weak":
        by_file = {e["file"]: e for e in entries}
        weak = defaultdict(list)
        for e in entries:
            if (e["mastery"] or 0) >= 1:
                for d in e.get("depends_on") or []:
                    t = by_file.get(link_target(d))
                    if t and (t["mastery"] or 0) <= 1:
                        weak[t["file"]].append(e["file"])
        if as_json:
            return print(json.dumps(weak, ensure_ascii=False, indent=1))
        print("前置知识薄弱的条目：" if weak else "没有发现薄弱的前置知识。")
        for f, users in weak.items():
            print(f"  {f}（{LEVEL[by_file[f]['mastery']]}）  ←  被 {'、'.join(users)} 用到")

    elif cmd == "prereq":
        if len(args) < 2:
            sys.exit("用法：python _工具/study.py prereq <名称或id>")
        e = find(entries, args[1])
        if not e:
            sys.exit(f"找不到条目：{args[1]}")
        tree = prereq_tree(entries, e)
        if as_json:
            return print(json.dumps({"root": e["file"], "prereqs": tree}, ensure_ascii=False, indent=1))
        print(f"{e['file']}（{LEVEL[e['mastery']]}）的前置知识：" + ("" if tree else "无"))
        for t in tree:
            state = LEVEL[t["mastery"]] if t["exists"] else "知识库中尚无"
            print("  " + "  " * t["depth"] + f"- {t['file'].lstrip('?')}（{state}）")

    elif cmd == "homework":
        hw = [e for e in entries if e["type"] == "作业" and e.get("hw_status") != "完成"]
        if as_json:
            return print(json.dumps([{"file": e["file"], "path": e["path"], "hw_status": e.get("hw_status")} for e in hw],
                                    ensure_ascii=False, indent=1))
        print(f"未完成的作业 {len(hw)} 道：")
        for e in sorted(hw, key=lambda e: (e.get("hw_status") != "做错", e["path"])):
            print(f"  [{e.get('hw_status') or '未做'}] {e['file']}")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
