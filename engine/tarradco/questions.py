"""Write the Arabic questions file (one per tender) from parts.json open_questions.

  python -m tarradco questions tenders/<id>   -> 03_questions/Questions_<drawing>.xlsx
Engineers fill the yellow 'Answer' column; answers are then copied back into
parts.json (the /answers command does this).
"""
from __future__ import annotations

import json
from pathlib import Path


def write_questions(tender_dir: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    tender_dir = Path(tender_dir)
    parts = json.loads((tender_dir / "02_extraction" / "parts.json").read_text(encoding="utf-8"))
    h = parts.get("tender", {})
    wb = Workbook()
    ws = wb.active
    ws.title = "الأسئلة"
    ws.sheet_view.rightToLeft = True
    ws["A1"] = f"أسئلة المراجعة – {h.get('client', '')} – رسم {h.get('drawing_no', '')} Rev {h.get('revision', '')}"
    ws["A1"].font = Font(bold=True, size=13)
    heads = ["رقم", "الفئة", "المرجع في الرسم", "السؤال", "الافتراضي لو لم يتم الرد", "تأثير على التكلفة", "الإجابة"]
    for c, name in enumerate(heads, 1):
        cell = ws.cell(3, c, name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for r, q in enumerate(parts.get("open_questions", []), 4):
        vals = [q.get("id"), q.get("category", ""), q.get("source", ""), q.get("question_ar", ""),
                q.get("default", ""), q.get("cost_impact", ""), q.get("answer", "")]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 7).fill = yellow
    for col, w in zip("ABCDEFG", [7, 14, 24, 60, 30, 14, 40]):
        ws.column_dimensions[col].width = w
    out = tender_dir / "03_questions" / f"Questions_{h.get('drawing_no', 'tender')}.xlsx"
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out
