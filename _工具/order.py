"""为条目推算并写入 order 属性（在所在文件夹内的先后顺序：10、20、30……）。

文件浏览器（Custom File Explorer sorting 插件）、小节首页的同类排序、导出讲义都按 order 排列。
导入或新建条目时应直接按书上顺序写 order；本脚本用于给缺 order 的条目补上，或整体重排。

用法：
    python _工具/order.py                 # 只处理有条目缺 order 的文件夹：缺的按推算顺序接在已有条目之后
    python _工具/order.py <路径>          # 只处理该路径下的文件夹
    python _工具/order.py --force [路径]  # 忽略已有 order，整个文件夹按推算顺序重排
    python _工具/order.py --dry-run ...   # 只显示结果，不写文件

推算规则（书上原本的顺序无法从笔记里完全还原，这里给出合乎逻辑的近似）：
    1. 按来源页码（source 里第一个 p.N）；
    2. 同一页内：定义 → 定理/命题/引理 → 推论 → 例题 → 笔记 → 作业；同类按书上编号，无编号的按名称（中文数字按数值比较，“第一”在“第二”前）；
    3. 一条结论依赖同一文件夹内的另一条时，被依赖的排在前面；
    4. 推论紧跟在它所依据的定理/命题/引理之后。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "_工具"))
from index import parse_frontmatter  # noqa: E402

TYPES = ["定义", "定理", "命题", "引理", "推论", "例题", "笔记", "作业"]
RANK = {"定义": 0, "定理": 1, "命题": 1, "引理": 1, "推论": 2, "例题": 3, "笔记": 4, "作业": 5}
CN = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
SKIP = {".git", ".obsidian", ".claude", ".trash", ".tools", ".import"}


def cn_digits(s):
    # “第一”“第十二”等转成数字，便于自然排序
    def conv(m):
        t = m.group(1)
        if t == "十":
            return "10"
        if t.startswith("十"):
            return str(10 + CN[t[1]])
        if t.endswith("十"):
            return str(CN[t[0]] * 10)
        if "十" in t:
            a, b = t.split("十")
            return str(CN[a] * 10 + CN[b])
        return "".join(str(CN[c]) for c in t)
    return re.sub(r"(?<=第)([零一二两三四五六七八九十]+)", conv, s)


def natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", cn_digits(s))]


def page_of(source):
    m = re.search(r"p\.?\s*(\d+)", str(source or ""))
    return int(m.group(1)) if m else 10 ** 6


def id_tuple(i):
    nums = re.findall(r"\d+", re.sub(r"^[^-]*-", "", str(i or "")))
    return tuple(int(n) for n in nums) if nums else (10 ** 6,)


def target(link):
    return re.sub(r"^\[\[|\]\]$", "", str(link)).split("|")[0].split("#")[0].strip()


def load(folder):
    out = []
    for f in sorted(folder.glob("*.md")):
        if f.stem == folder.name:
            continue
        text = f.read_text(encoding="utf-8")
        fm, _ = parse_frontmatter(text)
        if fm.get("type") in TYPES:
            out.append({"path": f, "name": f.stem, "fm": fm, "text": text})
    return out


def key(e):
    fm = e["fm"]
    return (page_of(fm.get("source")), RANK[fm["type"]], id_tuple(fm.get("id")), natural(e["name"]))


def compute(entries):
    names = {e["name"]: e for e in entries}
    deps = {e["name"]: [t for t in (target(d) for d in (e["fm"].get("depends_on") or [])) if t in names and t != e["name"]]
            for e in entries}
    # 带依赖约束的拓扑排序：每次在“依赖都已排好”的条目里取推算顺序最靠前的
    placed, order = set(), []
    pending = sorted(entries, key=key)
    while pending:
        ready = [e for e in pending if all(d in placed for d in deps[e["name"]])] or pending[:1]  # 有环时按原顺序打破
        e = ready[0]
        order.append(e)
        placed.add(e["name"])
        pending.remove(e)
    # 推论紧跟在所依据的定理/命题/引理之后（多条推论保持相对顺序）
    for c in [e for e in order if e["fm"]["type"] == "推论"]:
        parents = [p for p in deps[c["name"]] if names[p]["fm"]["type"] in ("定理", "命题", "引理")]
        if not parents:
            continue
        order.remove(c)
        i = max(order.index(names[p]) for p in parents)
        while i + 1 < len(order) and order[i + 1]["fm"]["type"] == "推论" and set(deps[order[i + 1]["name"]]) & set(parents):
            i += 1
        order.insert(i + 1, c)
    return order


def write_order(e, n, dry):
    text = e["text"]
    m = re.match(r"(---\r?\n)(.*?)(\r?\n---)", text, re.S)
    if not m:
        return
    fm = m.group(2)
    if re.search(r"^order:.*$", fm, re.M):
        fm2 = re.sub(r"^order:.*$", f"order: {n}", fm, count=1, flags=re.M)
    elif re.search(r"^id:.*$", fm, re.M):
        fm2 = re.sub(r"^(id:.*)$", rf"\1\norder: {n}", fm, count=1, flags=re.M)
    else:
        fm2 = re.sub(r"^(type:.*)$", rf"\1\norder: {n}", fm, count=1, flags=re.M)
    if fm2 != fm and not dry:
        e["path"].write_text(text[:m.start(2)] + fm2 + text[m.end(2):], encoding="utf-8")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    force, dry = "--force" in sys.argv, "--dry-run" in sys.argv
    base = (ROOT / args[0]) if args else ROOT
    folders = [base] + [p for p in base.rglob("*") if p.is_dir()]
    changed = 0
    for folder in folders:
        rel = folder.relative_to(ROOT)
        if any(part in SKIP or part.startswith("_") for part in rel.parts):
            continue
        entries = load(folder)
        if not entries:
            continue
        has = [e for e in entries if isinstance(e["fm"].get("order"), int)]
        missing = [e for e in entries if not isinstance(e["fm"].get("order"), int)]
        if not force and not missing:
            continue
        if force or not has:
            seq = [(e, 10 * (i + 1)) for i, e in enumerate(compute(entries))]
        else:
            start = max(e["fm"]["order"] for e in has)
            seq = [(e, start + 10 * (i + 1)) for i, e in enumerate(compute(missing))]
        print(f"\n{rel.as_posix()}")
        for e, n in seq:
            print(f"  {n:4d}  {e['name']}")
            write_order(e, n, dry)
            changed += 1
    print(f"\n{'（预览）' if dry else ''}共{'将' if dry else '已'}写入 {changed} 个条目的 order。")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
