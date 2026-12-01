"""从完整的数学知识库生成公开骨架（本仓库）。

用法（在本仓库根目录运行）：
    python -X utf8 .build/sync.py [源知识库路径]          # 默认源路径是同级目录 ../MathDatabase
    python -X utf8 .build/sync.py --check                 # 只扫描本仓库，不复制

做三件事：
1. 白名单复制：只复制 MANAGED 里列出的骨架文件。先清空这些路径再复制，源库删掉的文件这里也会删掉。
   本仓库自己维护的文件（README、LICENSE、示例条目等）不在白名单里，不会被覆盖。
2. 清理：按 PATCHES 替换规范文件里的个人信息；插件设置里名字含 key/token/secret/password 的字段清空。
   某条替换没有匹配上时报错退出，提醒源文件改过了、需要更新这里的规则。
3. 扫描：在整个仓库里查密钥、本机路径和个人标识，查到就报错退出（退出码 1）。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILD = REPO / ".build"

# ---------- 1. 白名单 ----------
# (源路径, 类型)；dir 表示整个文件夹（跳过 SKIP_PARTS 里的名字）
MANAGED: list[tuple[str, str]] = [
    ("CLAUDE.md", "file"),
    ("AGENTS.md", "file"),
    ("GEMINI.md", "file"),
    ("主页.md", "file"),
    ("学习看板.md", "file"),
    ("_模板", "dir"),
    ("_工具", "tools"),
    ("_问题本/_问题本.md", "file"),
    (".claude/skills", "dir"),
    (".claude/hooks", "dir"),
    (".claude/settings.json", "file"),
    (".agents/skills", "dir"),
    (".agent", "dir"),
    (".tools/package.json", "file"),
    (".tools/package-lock.json", "file"),
    (".obsidian/app.json", "file"),
    (".obsidian/appearance.json", "file"),
    (".obsidian/core-plugins.json", "file"),
    (".obsidian/community-plugins.json", "file"),
    (".obsidian/hotkeys.json", "file"),
    (".obsidian/types.json", "file"),
    (".obsidian/snippets", "dir"),
    (".obsidian/plugins", "plugins"),
]
SKIP_PARTS = {"__pycache__", ".DS_Store", "node_modules"}
# test_import_write_guards.py 检查的是源库 .import/ 里的历次导入脚本，骨架里没有这些文件
TOOLS_SKIP = {"索引.json", "检索.tsv", "test_import_write_guards.py"}

# 插件：只带这些文件。remotely-save 的发行包含 PolyForm Strict 许可的代码，不能再分发，所以不带。
PLUGIN_FILES = ["main.js", "manifest.json", "styles.css", "data.json"]
PLUGIN_EXCLUDE = {"remotely-save"}
SECRET_KEY = re.compile(r"(api_?key|token|secret|password|passwd|credential)", re.I)

# ---------- 2. 替换规则 ----------
# (文件, 正则, 替换文本)；替换文本以 @ 开头时读取 .build/patches/ 下的同名文件
PATCHES: list[tuple[str, str, str]] = [
    ("CLAUDE.md", r"，对应两张参考截图路径：[^\n]*", "。"),
    ("CLAUDE.md", r"source: 张友金《数学分析-I》讲义", "source: 《数学分析》讲义"),
    ("CLAUDE.md", r"范本：`作业 阶乘赋值与素数无穷性（数论H01-05）`", "范本：`作业 e的数列单调有界`"),
    ("CLAUDE.md", r"- Claudian 目前用 Windows 版 Antigravity CLI[^\n]*", "@claude-agy.md"),
    ("CLAUDE.md", r"## 10\. 同步\n.*?(?=\n## 11\.)", "@claude-sync.md"),
    ("GEMINI.md", r"- agy 跑在 Windows 原生环境里，知识库路径是 `[^`]*`，", "- agy 跑在 Windows 原生环境里，知识库路径就是当前工作目录，"),
    (".agent/hooks.json", r"python -X utf8 [^\"]*?\\\\\.agent\\\\hooks\\\\claudian_math\.py",
     r"python -X utf8 .agent/hooks/claudian_math.py"),
    # 骨架根目录多了几份说明文件，不是知识条目
    ("_工具/index.py", r'SKIP_FILES = \{"CLAUDE\.md", "AGENTS\.md", "GEMINI\.md", "README\.md"',
     'SKIP_FILES = {"CLAUDE.md", "AGENTS.md", "GEMINI.md", "README.md", "STATUS.md", "THIRD_PARTY_NOTICES.md"'),
    ("_工具/index.py", r"供 OneDrive MCP 的 mathdb_search 在服务器上逐行匹配", "供远程检索工具逐行匹配"),
    (".obsidian/community-plugins.json", r'\s*"remotely-save",?', ""),
] + [
    (f"{d}/tutor/SKILL.md", r"路径 `D:/ClaudeProjects/MathDatabase/_附件/", "路径 `<知识库根目录的绝对路径>/_附件/")
    for d in (".claude/skills", ".agents/skills", ".agent/skills")
]

# 骨架自带、源库里没有的空文件
GENERATED = {
    "_记录/考试记录.md": "# 考试记录\n\n| 日期 | 范围 | 题数 | 结果 | 记录 |\n|---|---|---|---|---|\n",
    "_附件/图片/.gitkeep": "",
}

# ---------- 3. 扫描规则 ----------
SCAN = [
    ("本机路径", re.compile(r"[A-Za-z]:[\\/]+(?:AIProjects|Users|杂项|ClaudeProjects|CodexProjects|MathDatabase)", re.I)),
    ("项目目录", re.compile(r"AIProjects")),
    ("密钥字段", re.compile(r'"[^"]*(?:api_?key|token|secret|password)[^"]*"\s*:\s*"[^"]+"', re.I)),
    ("密钥形态", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16})\b")),
    ("ICCID", re.compile(r"\b89860[0-9A-F]{14,15}\b")),
    ("个人标识", re.compile(r"tony1218|th-1056|Tony Huang|systemhelper|张友金|清华", re.I)),
    ("同步目录", re.compile(r"/Apps/remotely-save")),
    ("用户目录", re.compile(r"Users[\\/]+t8\b", re.I)),
]
# 第三方插件的打包代码里有通用占位（如 C:\Users\you\...）和 "password" 之类的界面字段，
# 对这些文件只检查与本人直接相关的规则
VENDOR_RULES = {"个人标识", "用户目录", "密钥形态", "ICCID"}
VENDOR_FILE = re.compile(r"^\.obsidian/plugins/[^/]+/(main\.js|styles\.css)$")
SCAN_SKIP_DIRS = {".git", "node_modules"}
SCAN_SKIP_FILES = {".build/sync.py"}  # 本文件里写着扫描规则本身
TEXT_EXT = {".md", ".py", ".js", ".cjs", ".json", ".css", ".txt", ".cmd", ".ps1", ".yml", ".yaml", ".tsv", ""}


def fail(msg: str) -> None:
    print(f"[错误] {msg}")
    sys.exit(1)


def remove(p: Path) -> None:
    if p.is_dir():
        shutil.rmtree(p)
    elif p.exists():
        p.unlink()


def copy_tree(src: Path, dst: Path, skip_names: set[str] = frozenset()) -> int:
    n = 0
    for f in src.rglob("*"):
        rel = f.relative_to(src)
        if any(part in SKIP_PARTS for part in rel.parts) or f.name in skip_names or f.is_dir():
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, out)
        n += 1
    return n


def scrub_json(obj):
    if isinstance(obj, dict):
        return {k: ("" if SECRET_KEY.search(k) and isinstance(v, str) else scrub_json(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_json(v) for v in obj]
    return obj


def copy_plugins(src: Path, dst: Path) -> int:
    n = 0
    for pdir in sorted(src.iterdir()):
        if not pdir.is_dir() or pdir.name in PLUGIN_EXCLUDE:
            continue
        for name in PLUGIN_FILES:
            f = pdir / name
            if not f.exists():
                continue
            out = dst / pdir.name / name
            out.parent.mkdir(parents=True, exist_ok=True)
            if name == "data.json":
                data = scrub_json(json.loads(f.read_text(encoding="utf-8")))
                out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
            else:
                shutil.copy2(f, out)
            n += 1
        lic = BUILD / "licenses" / f"{pdir.name}.txt"
        if lic.exists():
            shutil.copy2(lic, dst / pdir.name / "LICENSE")
            n += 1
        elif pdir.name != "mk-tools":
            fail(f"插件 {pdir.name} 没有许可证文件 .build/licenses/{pdir.name}.txt；新增插件时先补许可证和 THIRD_PARTY_NOTICES.md")
    return n


def apply_patches() -> None:
    for rel, pattern, repl in PATCHES:
        f = REPO / rel
        text = f.read_text(encoding="utf-8")
        if repl.startswith("@"):
            repl_text = (BUILD / "patches" / repl[1:]).read_text(encoding="utf-8").rstrip("\n")
            new, k = re.subn(pattern, lambda _m: repl_text, text, flags=re.S)
        else:
            new, k = re.subn(pattern, repl, text, flags=re.S)
        if k == 0:
            fail(f"替换规则没有匹配：{rel} ← {pattern[:50]}（源文件可能改过，更新 .build/sync.py 的 PATCHES）")
        f.write_text(new, encoding="utf-8", newline="\n")


def sync(src: Path) -> None:
    if not (src / "CLAUDE.md").exists() or not (src / "_工具").is_dir():
        fail(f"{src} 看起来不是数学知识库（缺 CLAUDE.md 或 _工具/）")
    total = 0
    for rel, kind in MANAGED:
        s, d = src / rel, REPO / rel
        if not s.exists():
            fail(f"源库里缺少 {rel}")
        remove(d)
        if kind == "file":
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
            total += 1
        elif kind == "dir":
            total += copy_tree(s, d)
        elif kind == "tools":
            total += copy_tree(s, d, TOOLS_SKIP)
        elif kind == "plugins":
            total += copy_plugins(s, d)
    for rel, content in GENERATED.items():
        p = REPO / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8", newline="\n")
    apply_patches()
    print(f"复制 {total} 个文件，应用 {len(PATCHES)} 条替换。")


def publishable_files() -> list[Path]:
    """git 会提交的文件：已跟踪的加上未被 .gitignore 忽略的新文件。这就是推送后会公开的内容。"""
    out = subprocess.run(
        ["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=REPO, capture_output=True, check=True,
    ).stdout.decode("utf-8")
    return [REPO / p for p in out.split("\0") if p and (REPO / p).is_file()]


def scan() -> int:
    hits = 0
    for f in publishable_files():
        rel = f.relative_to(REPO)
        if any(p in SCAN_SKIP_DIRS for p in rel.parts) or rel.as_posix() in SCAN_SKIP_FILES:
            continue
        if f.suffix.lower() not in TEXT_EXT:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        vendor = bool(VENDOR_FILE.match(rel.as_posix()))
        for label, rx in SCAN:
            if vendor and label not in VENDOR_RULES:
                continue
            for m in rx.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                print(f"[{label}] {rel.as_posix()}:{line}  {m.group(0)[:60]}")
                hits += 1
    return hits


def main() -> None:
    args = sys.argv[1:]
    if "--check" not in args:
        src = Path(args[0]) if args else REPO.parent / "MathDatabase"
        sync(src.resolve())
    hits = scan()
    if hits:
        fail(f"扫描发现 {hits} 处疑似个人信息或密钥，处理后再提交。")
    print("扫描通过：没有发现密钥、本机路径或个人标识。")


if __name__ == "__main__":
    main()
