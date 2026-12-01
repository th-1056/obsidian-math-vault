"""从 PDF 页面裁出插图，存为 PNG，供笔记用 ![[图片名.png]] 嵌入。

用法：
    python _工具/figure.py grid <PDF> <页码>
        渲染该页并叠加 10% 一格的坐标网格（横向 x、纵向 y，单位为页面宽高的百分比），
        输出到 .import/figures/<PDF名>-p<页码>-grid.png，供 AI 看图确定插图位置。
    python _工具/figure.py crop <PDF> <页码> <x0> <y0> <x1> <y1> <图片名> [--dpi 250] [--pad 1]
        按百分比坐标（左上 x0,y0 到右下 x1,y1）高清裁出插图，自动去掉四周空白，
        存到 _附件/图片/<图片名>.png（图片名可以带子目录，如 拓扑/四面体）。
    python _工具/figure.py find <PDF> [起始页] [结束页]
        自动找出含矢量插图（TikZ 等）的页面和插图的百分比范围。
    python _工具/figure.py images <PDF> <页码>
        列出该页内嵌的位图及其百分比坐标（电子版 PDF 里的插图常是独立位图，可直接按坐标裁）。

页码是 PDF 的页码（从 1 开始），与笔记里 [[xxx.pdf#page=N]] 的 N 一致。
"""
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "_附件" / "图片"
WORK = ROOT / ".import" / "figures"


def open_page(pdf, n):
    p = Path(pdf)
    if not p.exists():
        p = ROOT / "_附件" / "原始资料" / pdf
    if not p.exists():
        sys.exit(f"找不到 PDF：{pdf}")
    doc = pymupdf.open(p)
    if not 1 <= n <= doc.page_count:
        sys.exit(f"页码超出范围：1–{doc.page_count}")
    return p, doc[n - 1]


def grid(pdf, n):
    p, page = open_page(pdf, n)
    r = page.rect
    shape = page.new_shape()
    for i in range(1, 10):
        x, y = r.x0 + r.width * i / 10, r.y0 + r.height * i / 10
        shape.draw_line((x, r.y0), (x, r.y1))
        shape.draw_line((r.x0, y), (r.x1, y))
    shape.finish(color=(0.85, 0.2, 0.2), width=0.6, dashes="[3 3] 0", stroke_opacity=0.7)
    shape.commit()
    for i in range(0, 10):
        x, y = r.x0 + r.width * i / 10, r.y0 + r.height * i / 10
        page.insert_text((x + 2, r.y0 + 9), f"{i*10}", fontsize=8, color=(0.85, 0.1, 0.1))
        page.insert_text((r.x0 + 2, y + 9), f"{i*10}", fontsize=8, color=(0.1, 0.3, 0.85))
    WORK.mkdir(parents=True, exist_ok=True)
    out = WORK / f"{p.stem}-p{n}-grid.png"
    page.get_pixmap(dpi=110).save(out)
    print(out.relative_to(ROOT).as_posix())


def crop(pdf, n, x0, y0, x1, y1, name, dpi=250, pad=1.0):
    p, page = open_page(pdf, n)
    r = page.rect
    f = lambda v: max(0.0, min(100.0, float(v))) / 100
    clip = pymupdf.Rect(r.x0 + r.width * f(x0), r.y0 + r.height * f(y0),
                        r.x0 + r.width * f(x1), r.y0 + r.height * f(y1))
    pix = page.get_pixmap(dpi=dpi, clip=clip)
    # 自动去掉四周的空白（接近白色的行列）
    import numpy as np
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    ink = (a < 235).any(axis=2)
    rows, cols = np.where(ink.any(axis=1))[0], np.where(ink.any(axis=0))[0]
    if len(rows) and len(cols):
        m = int(dpi / 72 * 6 * pad)
        top, bottom = max(0, rows[0] - m), min(pix.height, rows[-1] + m)
        left, right = max(0, cols[0] - m), min(pix.width, cols[-1] + m)
        a = a[top:bottom, left:right]
    out = OUT_DIR / f"{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    pymupdf.Pixmap(pymupdf.csRGB, a.shape[1], a.shape[0], np.ascontiguousarray(a).tobytes(), False).save(out)
    print(f"{out.relative_to(ROOT).as_posix()}  {a.shape[1]}×{a.shape[0]}")


def find(pdf, first=1, last=None):
    """列出含矢量插图（TikZ 等）的页面及插图范围：把相互靠近的绘图路径聚成块，忽略分数线、方框等零碎线条。"""
    p = Path(pdf) if Path(pdf).exists() else ROOT / "_附件" / "原始资料" / pdf
    doc = pymupdf.open(p)
    last = last or doc.page_count
    for n in range(first, last + 1):
        page = doc[n - 1]
        r = page.rect
        rects = [pymupdf.Rect(d["rect"]) for d in page.get_drawings()]
        rects = [x for x in rects if x.width > 4 or x.height > 4]
        blocks = []
        for x in rects:
            x = pymupdf.Rect(x)
            merged = True
            while merged:
                merged = False
                for b in blocks:
                    if (b + (-12, -12, 12, 12)).intersects(x):
                        x |= b; blocks.remove(b); merged = True; break
            blocks.append(x)
        # 真正的插图：既不太扁（分数线、下划线）也不太小
        figs = [b for b in blocks if b.width > r.width * 0.12 and b.height > r.height * 0.05]
        for b in figs:
            print(f"p{n}: x {(b.x0-r.x0)/r.width*100:.0f}–{(b.x1-r.x0)/r.width*100:.0f}%，y {(b.y0-r.y0)/r.height*100:.0f}–{(b.y1-r.y0)/r.height*100:.0f}%")


def images(pdf, n):
    _, page = open_page(pdf, n)
    r = page.rect
    infos = page.get_image_info()
    if not infos:
        print("这一页没有内嵌位图（扫描页整页是一张图时也会列出一张整页图）。")
    for i, info in enumerate(infos, 1):
        b = pymupdf.Rect(info["bbox"])
        pct = [(b.x0 - r.x0) / r.width * 100, (b.y0 - r.y0) / r.height * 100,
               (b.x1 - r.x0) / r.width * 100, (b.y1 - r.y0) / r.height * 100]
        print(f"图 {i}: x {pct[0]:.1f}–{pct[2]:.1f}%，y {pct[1]:.1f}–{pct[3]:.1f}%，原始 {info['width']}×{info['height']} 像素")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if not a or a[0] not in ("grid", "crop", "images", "find"):
        sys.exit(__doc__)
    if a[0] == "grid":
        grid(a[1], int(a[2]))
    elif a[0] == "find":
        find(a[1], int(a[2]) if len(a) > 2 else 1, int(a[3]) if len(a) > 3 else None)
    elif a[0] == "images":
        images(a[1], int(a[2]))
    else:
        dpi = int(a[a.index("--dpi") + 1]) if "--dpi" in a else 250
        pad = float(a[a.index("--pad") + 1]) if "--pad" in a else 1.0
        crop(a[1], int(a[2]), a[3], a[4], a[5], a[6], a[7], dpi, pad)
