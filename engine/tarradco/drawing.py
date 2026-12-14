"""Drawing readers (added 30/11/2026, owner approved).

pdf_tables(pdf, out_xlsx)  – every table on every page as exact text (PyMuPDF). Pages with
    almost no text layer (scanned) fall back to img2table + Tesseract OCR. Writes one Excel
    sheet per table (p<page>_t<n>) and returns a list of dicts.
pdf_to_dxf(pdf, out_dir, scale=1.0) – vector lines/curves/rects + text of each page into a DXF
    (units = PDF points × scale; use mm_per_pt * drawing scale, e.g. 25.4/72*20 for 1:20) so
    undimensioned parts can be measured like a DWG and the engineer can nest in Deepnest.
calibrate(p1, p2, real_mm) – scale factor from two DXF points and a known dimension.
Use: run pdf_tables FIRST on every PDF drawing; compare its tables with what is read from the
image; any difference is a question (00 Rule 4 / 03 §3)."""
import math, os

def _ocr_tables(pdf, page_index):
    from img2table.document import PDF
    from img2table.ocr import TesseractOCR
    doc = PDF(pdf, pages=[page_index], detect_rotation=True, pdf_text_extraction=False)
    res = doc.extract_tables(ocr=TesseractOCR(n_threads=2, lang="eng"), implicit_rows=True,
                             borderless_tables=False, min_confidence=40)
    out = []
    for t in res.get(page_index, []):
        df = t.df
        out.append([[("" if v is None or str(v) == "nan" else str(v)) for v in row] for row in df.values.tolist()])
    return out

def pdf_tables(pdf, out_xlsx=None, min_words_text_layer=30):
    import pymupdf
    doc = pymupdf.open(pdf)
    found = []
    for i, pg in enumerate(doc):
        words = pg.get_text("words")
        if len(words) >= min_words_text_layer:
            for k, t in enumerate(pg.find_tables().tables):
                rows = [[(c or "").replace("\n", " ").strip() for c in r] for r in t.extract()]
                found.append({"page": i + 1, "n": k + 1, "source": "text-layer", "bbox": tuple(round(v) for v in t.bbox), "rows": rows})
        else:
            for k, rows in enumerate(_ocr_tables(pdf, i)):
                found.append({"page": i + 1, "n": k + 1, "source": "OCR (scanned) – verify", "bbox": None, "rows": rows})
    if out_xlsx:
        import openpyxl
        wb = openpyxl.Workbook(); wb.remove(wb.active)
        for t in found:
            ws = wb.create_sheet(f"p{t['page']}_t{t['n']}")
            ws.append([f"Source: {os.path.basename(pdf)} page {t['page']} – {t['source']}"])
            for r in t["rows"]:
                ws.append(r)
        if not found:
            wb.create_sheet("none").append(["No tables found"])
        wb.save(out_xlsx)
    return found

def _bez(p0, p1, p2, p3, n=12):
    pts = []
    for k in range(n + 1):
        t = k / n; a = (1 - t) ** 3; b = 3 * t * (1 - t) ** 2; c = 3 * t * t * (1 - t); d = t ** 3
        pts.append((a * p0.x + b * p1.x + c * p2.x + d * p3.x, a * p0.y + b * p1.y + c * p2.y + d * p3.y))
    return pts

def pdf_to_dxf(pdf, out_dir, scale=1.0, pages=None):
    import pymupdf, ezdxf
    os.makedirs(out_dir, exist_ok=True)
    doc = pymupdf.open(pdf); outs = []
    for i, pg in enumerate(doc):
        if pages and (i + 1) not in pages:
            continue
        H = pg.rect.height
        f = lambda x, y: (x * scale, (H - y) * scale)          # PDF y-down → DXF y-up
        dxf = ezdxf.new("R2010"); msp = dxf.modelspace()
        for d in pg.get_drawings():
            for it in d["items"]:
                op = it[0]
                if op == "l":
                    msp.add_line(f(it[1].x, it[1].y), f(it[2].x, it[2].y))
                elif op == "re":
                    r = it[1]
                    msp.add_lwpolyline([f(r.x0, r.y0), f(r.x1, r.y0), f(r.x1, r.y1), f(r.x0, r.y1)], close=True)
                elif op == "qu":
                    q = it[1]
                    msp.add_lwpolyline([f(p.x, p.y) for p in (q.ul, q.ur, q.lr, q.ll)], close=True)
                elif op == "c":
                    msp.add_lwpolyline([f(x, y) for x, y in _bez(*it[1:5])])
        for x0, y0, x1, y1, w, *_ in pg.get_text("words"):
            msp.add_text(w, dxfattribs={"height": max((y1 - y0) * scale * 0.8, 0.1)}).set_placement(f(x0, y1))
        out = os.path.join(out_dir, f"{os.path.splitext(os.path.basename(pdf))[0]}_p{i + 1}.dxf")
        dxf.saveas(out); outs.append(out)
    return outs

def calibrate(p1, p2, real_mm):
    """Scale factor: real length / measured length between two points of the DXF (same units)."""
    return real_mm / math.dist(p1, p2)
