"""在索引里做模糊检索，给 /find 提供候选条目。不需要 AI，也可以直接在命令行用。

用法：
    python _工具/search.py "单调有界 收敛"            # 返回最相关的 10 条
    python _工具/search.py "1.7.2" --top 5
    python _工具/search.py "Heine Borel" --json       # 输出 JSON，供 AI 读取

打分方式：把查询拆成中文双字词和英文单词，在名称、别名、编号、简述、直观理解、标签和正文中查找，
命中的字段越重要得分越高（名称/别名/编号 > 简述 > 直观理解/标签 > 正文）。
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "_工具" / "索引.json"
WEIGHTS = {"title": 3.0, "summary": 2.0, "extra": 1.2, "body": 0.6}


def tokens(text):
    text = text.lower()
    out = set(re.findall(r"[a-z][a-z0-9'’\-]+|\d+(?:\.\d+)*", text))
    for run in re.findall(r"[一-鿿]+", text):
        if len(run) == 1:
            out.add(run)
        out.update(run[i:i + 2] for i in range(len(run) - 1))
    return out


def load_index():
    if not INDEX.exists():
        subprocess.run([sys.executable, str(ROOT / "_工具" / "index.py"), "--quiet"], capture_output=True)
    return json.loads(INDEX.read_text(encoding="utf-8"))["entries"]


def body_of(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    text = re.sub(r"^---.*?\n---", "", text, count=1, flags=re.S)
    return re.sub(r"\$[^$]*\$", " ", text)  # 公式不参与匹配


def main():
    # 选项之外的参数才是查询词；--top 后面的数字是选项的值，不能算进查询
    args, top, rest = [], 10, iter(sys.argv[1:])
    for a in rest:
        if a == "--top":
            top = int(next(rest, top))
        elif not a.startswith("--"):
            args.append(a)
    if not args:
        sys.exit(__doc__)
    query = " ".join(args)
    q = tokens(query)
    if not q:
        sys.exit("查询为空")

    results = []
    for e in load_index():
        fields = {
            "title": " ".join([e["file"], e.get("name") or "", " ".join(map(str, e.get("aliases") or [])), str(e.get("id") or "")]),
            "summary": e.get("summary") or "",
            "extra": " ".join([e.get("intuition") or "", e.get("source") or ""]),
            "body": body_of(e["path"]),
        }
        hit, score = set(), 0.0
        for f, text in fields.items():
            m = q & tokens(text)
            score += WEIGHTS[f] * len(m)
            hit |= m
        if not hit:
            continue
        score = score / len(q) + (2.0 if query.strip().lower() in fields["title"].lower() else 0)
        results.append((round(score, 2), len(hit) / len(q), e))

    results.sort(key=lambda r: (-r[0], -r[1]))
    results = results[:top]
    if "--json" in sys.argv:
        print(json.dumps([{"score": s, "coverage": round(c, 2), "path": e["path"], "type": e["type"], "id": e["id"],
                           "name": e["name"], "summary": e["summary"], "status": e["status"]} for s, c, e in results],
                         ensure_ascii=False, indent=1))
        return
    if not results:
        print("没有找到匹配的条目。")
    for s, c, e in results:
        flag = "（待审）" if e.get("status") == "待审" else ""
        print(f"{s:5.2f}  {e['type']} {e.get('name') or e['file']}{flag}  —  {e.get('summary') or ''}\n       {e['path']}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
