#!/usr/bin/env python3
"""MathDatabase 跨机迁移：打包、解包、校验。只用标准库，Windows 和 macOS 通用。

python mdb_migrate.py pack <知识库> <输出目录> [--no-import]
python mdb_migrate.py extract <输出目录> <目标知识库目录>
python mdb_migrate.py verify <manifest.json> <知识库>
"""
import argparse, fnmatch, hashlib, json, os, sys, tarfile, unicodedata
from pathlib import Path

# 不迁移的内容：可重新生成的缓存、设备相关的界面状态，以及含凭据或本机路径的配置。
EXCLUDE = [
    ".tools/node_modules/*", "*/__pycache__/*", "__pycache__/*", ".obsidian/workspace*.json",
    ".obsidian/cache", ".obsidian/plugins/omnisearch/cache*",
    ".obsidian/plugins/remotely-save/data.json", "_工具/索引.json",
    ".claudian/claudian-settings.json*", ".claudian/antigravity/*",
    ".import/*/browser-profile/*", ".DS_Store", "*/.DS_Store",
]


def excluded(rel):
    return any(fnmatch.fnmatchcase(rel, pat) for pat in EXCLUDE)


def walk(root):
    root = Path(root)
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            full = Path(base) / name
            rel = unicodedata.normalize("NFC", full.relative_to(root).as_posix())
            if not excluded(rel):
                yield rel, full


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pack(vault, out, no_import):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    manifest, skipped = {}, 0
    core = tarfile.open(out / "mathdb-core.tar", "w", format=tarfile.PAX_FORMAT, encoding="utf-8")
    imp = None if no_import else tarfile.open(out / "mathdb-import.tar", "w", format=tarfile.PAX_FORMAT, encoding="utf-8")

    def normalize(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mode = 0o755 if info.isdir() else 0o644
        return info

    for rel, full in walk(vault):
        is_import = rel.startswith(".import/")
        if is_import and no_import:
            skipped += 1
            continue
        st = full.stat()
        manifest[rel] = {"size": st.st_size, "mtime": st.st_mtime, "sha256": sha256(full)}
        (imp if is_import else core).add(full, arcname=rel, recursive=False, filter=normalize)
    core.close()
    if imp:
        imp.close()
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    size = sum(v["size"] for v in manifest.values())
    print(f"已打包 {len(manifest)} 个文件，共 {size / 1e9:.2f} GB；跳过 .import {skipped} 个。")


def extract(src, dest):
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        sys.exit(f"目标目录非空，已停止：{dest}")
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("mathdb-core.tar", "mathdb-import.tar"):
        p = Path(src) / name
        if p.exists():
            with tarfile.open(p, "r", encoding="utf-8") as t:
                t.extractall(dest, filter="data")
            print("已解包", name)


def verify(manifest_file, vault):
    want = json.loads(Path(manifest_file).read_text(encoding="utf-8"))
    have = dict(walk(vault))
    missing = sorted(set(want) - set(have))
    extra = sorted(set(have) - set(want))
    wrong, mtime_off = [], 0
    for rel in sorted(set(want) & set(have)):
        st = have[rel].stat()
        if st.st_size != want[rel]["size"] or sha256(have[rel]) != want[rel]["sha256"]:
            wrong.append(rel)
        elif abs(st.st_mtime - want[rel]["mtime"]) > 2:
            mtime_off += 1
    print(f"清单 {len(want)}，缺失 {len(missing)}，多出 {len(extra)}，内容不符 {len(wrong)}，修改时间偏差 {mtime_off}")
    for label, items in (("缺失", missing), ("多出", extra), ("内容不符", wrong)):
        for rel in items[:20]:
            print(f"  {label}: {rel}")
    if missing or wrong or mtime_off:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack"); p.add_argument("vault"); p.add_argument("out"); p.add_argument("--no-import", action="store_true")
    p = sub.add_parser("extract"); p.add_argument("src"); p.add_argument("dest")
    p = sub.add_parser("verify"); p.add_argument("manifest"); p.add_argument("vault")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.cmd == "pack":
        pack(a.vault, a.out, a.no_import)
    elif a.cmd == "extract":
        extract(a.src, a.dest)
    else:
        verify(a.manifest, a.vault)


if __name__ == "__main__":
    main()
