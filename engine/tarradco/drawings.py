"""Render drawing PDFs to high-DPI page images and overlapping tiles.

Dense sheets lose detail when a whole page is downscaled; tiles keep the
callouts, title block and parts list readable for the drawing reader.

  python -m tarradco render tenders/<id>      -> 01_drawings/_pages/*.png and _tiles/*.png
"""
from __future__ import annotations

from pathlib import Path


def render(tender_dir: Path, dpi: int = 200, grid: tuple[int, int] = (3, 2), overlap: float = 0.08) -> list[Path]:
    import pymupdf as fitz

    dwg = Path(tender_dir) / "01_drawings"
    pages_dir, tiles_dir = dwg / "_pages", dwg / "_tiles"
    pages_dir.mkdir(exist_ok=True)
    tiles_dir.mkdir(exist_ok=True)
    out = []
    for pdf in sorted(dwg.glob("*.pdf")):
        doc = fitz.open(pdf)
        for i, page in enumerate(doc, 1):
            pix = page.get_pixmap(dpi=dpi)
            p = pages_dir / f"{pdf.stem}_p{i:02d}.png"
            pix.save(p)
            out.append(p)
            r = page.rect
            cols, rows = grid
            tw, th = r.width / cols, r.height / rows
            for cy in range(rows):
                for cx in range(cols):
                    clip = fitz.Rect(max(0, cx * tw - overlap * tw), max(0, cy * th - overlap * th),
                                     min(r.width, (cx + 1) * tw + overlap * tw), min(r.height, (cy + 1) * th + overlap * th))
                    t = tiles_dir / f"{pdf.stem}_p{i:02d}_r{cy+1}c{cx+1}.png"
                    page.get_pixmap(dpi=dpi * 2, clip=clip).save(t)
                    out.append(t)
            (pages_dir / f"{pdf.stem}_p{i:02d}.txt").write_text(page.get_text(), encoding="utf-8")
    return out
