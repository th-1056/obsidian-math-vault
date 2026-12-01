"""把 Claude Code 版 skill（.claude/skills/）同步成 agy（Antigravity CLI）版（.agent/skills/）。

为什么要单独一份：agy 会读 .agents/skills/，但那里放的是 Codex 版（ask、tutor、import-pdf、import-homework），
用户要求 agy 用 Claude 版。实测 agy 里 .agent/skills/ 的同名 skill 优先于 .agents/skills/，
所以 agy 版放在 .agent/skills/，Codex 版保持不动。

改写内容：
- `python _工具/…` 改成 `python -X utf8 _工具/…`，防止 Windows PowerShell 下中文输出乱码。
- 在 frontmatter 之后加一行说明：本文件是生成的，环境差异见根目录 GEMINI.md。
其余文件（如 tutor/references/）原样复制。

用法：
    python -X utf8 _工具/sync_agy_skills.py            同步全部
    python -X utf8 _工具/sync_agy_skills.py --check    只检查是否需要同步（需要时退出码 1）
修改 .claude/skills/ 后运行一次。.agent/skills/ 里由本脚本生成、但源头已删除的 skill 会移到 .trash/。
"""
import argparse
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / ".claude" / "skills"
DST = ROOT / ".agent" / "skills"
MARK = "<!-- agy 版：由 _工具/sync_agy_skills.py 从 .claude/skills/ 生成，不要直接修改；环境差异见根目录 GEMINI.md。 -->"
INTERP = re.compile(r"\bpython (?=_工具/)")


def convert_skill_md(text):
    text = INTERP.sub("python -X utf8 ", text)
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            cut = text.find("\n", end + 4)
            cut = len(text) if cut == -1 else cut + 1
            return text[:cut] + "\n" + MARK + "\n" + text[cut:]
    return MARK + "\n\n" + text


def build():
    """返回 {相对路径: 字节内容}。"""
    out = {}
    for skill in sorted(p for p in SRC.iterdir() if p.is_dir()):
        for f in sorted(skill.rglob("*")):
            if not f.is_file():
                continue
            rel = f.relative_to(SRC).as_posix()
            data = f.read_bytes()
            if f.name == "SKILL.md":
                data = convert_skill_md(data.decode("utf-8")).encode("utf-8")
            out[rel] = data
    return out


def generated_skills():
    """.agent/skills/ 下由本脚本生成的 skill 目录名。"""
    if not DST.exists():
        return set()
    names = set()
    for d in DST.iterdir():
        md = d / "SKILL.md"
        if d.is_dir() and md.exists() and MARK in md.read_text(encoding="utf-8", errors="replace"):
            names.add(d.name)
    return names


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    wanted = build()
    changed = [rel for rel, data in wanted.items()
               if not (DST / rel).exists() or (DST / rel).read_bytes() != data]
    src_names = {rel.split("/", 1)[0] for rel in wanted}
    stale_skills = sorted(generated_skills() - src_names)
    stale_files = []
    for name in src_names:
        d = DST / name
        if d.exists():
            stale_files += [f.relative_to(DST).as_posix() for f in d.rglob("*")
                            if f.is_file() and f.relative_to(DST).as_posix() not in wanted]

    if not (changed or stale_skills or stale_files):
        print(f"agy 版 skill 已是最新（{len(src_names)} 个）。")
        return 0
    for rel in changed:
        print("  更新", rel)
    for rel in stale_files:
        print("  多余文件", rel)
    for name in stale_skills:
        print("  源头已删除", name)
    if args.check:
        return 1

    for rel in changed:
        target = DST / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(wanted[rel])
    trash = ROOT / ".trash" / f"agy-skills-{time.strftime('%Y%m%d-%H%M%S')}"
    for rel in stale_files:
        dest = trash / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(DST / rel), dest)
    for name in stale_skills:
        trash.mkdir(parents=True, exist_ok=True)
        shutil.move(str(DST / name), trash / name)
    print(f"已同步 {len(src_names)} 个 skill 到 .agent/skills/。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
