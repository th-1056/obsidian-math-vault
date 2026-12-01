"""把 PDF 拆成页面图片（和文字层），供 AI 逐页读取。/import-pdf skill 调用。

用法：
    python _工具/pdf_pages.py <PDF路径>                    # 只生成概况，并渲染前 12 页（用来读目录）
    python _工具/pdf_pages.py <PDF路径> --pages 24-27,30   # 渲染指定页（PDF 页码，从 1 开始）
    python _工具/pdf_pages.py <PDF路径> --pages all --dpi 150
    python _工具/pdf_pages.py <PDF路径> --pages 24 --dpi 300     # 明确给了 --dpi 时，已有图片按新 DPI 重新渲染

输出到知识库下的 .import/<书名>/（点开头的文件夹，Obsidian 和 git 都忽略）：
    manifest.json        总页数、每页文字层字数、PDF 自带书签目录、已渲染页
    p-0024.png           页面图片（AI 用 Read 工具看图转录，这是准确性的依据）
    p-0024.txt           文字层（只在该页有文字层时生成，用来辅助核对文字，公式以图片为准）
同时把 PDF 复制到 _附件/原始资料/（已存在则跳过）。
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent


def parse_pages(spec, total):
    if spec in (None, ""):
        return list(range(1, min(total, 12) + 1))
    if spec == "all":
        return list(range(1, total + 1))
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            pages.update(range(int(a), int(b) + 1))
        elif part:
            pages.add(int(part))
    return sorted(p for p in pages if 1 <= p <= total)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--pages", help="如 1-12,20 或 all；省略时渲染前 12 页")
    ap.add_argument("--dpi", type=int, help="渲染分辨率，默认 150；手写稿用 220")
    ap.add_argument("--name", help="工作目录名，默认用 PDF 文件名")
    args = ap.parse_args()

    src = Path(args.pdf).resolve()
    if not src.exists():
        sys.exit(f"找不到文件：{src}")
    name = args.name or src.stem
    work = ROOT / ".import" / name
    work.mkdir(parents=True, exist_ok=True)

    archive = ROOT / "_附件" / "原始资料" / src.name
    if not archive.exists():
        archive.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, archive)

    doc = pymupdf.open(src)
    total = doc.page_count
    mpath = work / "manifest.json"
    manifest = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else {}
    if "text_chars" not in manifest:
        manifest.update({
            "source": str(src),
            "archive": archive.relative_to(ROOT).as_posix(),
            "pages": total,
            "outline": [[lvl, title, page] for lvl, title, page in doc.get_toc()],
            "text_chars": [len(doc[i].get_text("text").strip()) for i in range(total)],
            "rendered": [],
        })

    todo = parse_pages(args.pages, total)
    dpi = args.dpi or 150
    zoom = dpi / 72
    page_dpi = manifest.setdefault("page_dpi", {})
    for n in todo:
        page = doc[n - 1]
        img = work / f"p-{n:04d}.png"
        if not img.exists() or (args.dpi and page_dpi.get(str(n)) != args.dpi):
            page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).save(img)
            page_dpi[str(n)] = dpi
        text = page.get_text("text").strip()
        if text:
            (work / f"p-{n:04d}.txt").write_text(text, encoding="utf-8")
    manifest["rendered"] = sorted(set(manifest["rendered"]) | set(todo))
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")

    with_text = sum(1 for c in manifest["text_chars"] if c > 20)
    print(f"《{name}》共 {total} 页；有文字层的页 {with_text} 页"
          f"（{'可辅助核对文字' if with_text else '无文字层，全部看图转录'}）")
    print(f"PDF 书签目录 {len(manifest['outline'])} 条" + ("" if manifest["outline"] else "（无，需从目录页图片读取）"))
    print(f"本次渲染 {len(todo)} 页：{todo[0]}–{todo[-1]}" if todo else "本次没有渲染页面")
    print(f"工作目录：{work.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
