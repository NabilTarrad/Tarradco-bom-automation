"""Questions Excel with the market specialist's suggestions.

  python -m tarradco.market_sheet tenders/<id>
Reads 02_extraction/parts.json (questions) + 03_questions/market_suggestions.json
and writes 03_questions/Questions_<drawing>_MARKET.xlsx. The yellow 'Answer'
column stays empty: the CEO answers, the specialist only suggests.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def write(tender_dir: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    tender_dir = Path(tender_dir)
    parts = json.loads((tender_dir / "02_extraction" / "parts.json").read_text(encoding="utf-8"))
    sug_path = tender_dir / "03_questions" / "market_suggestions.json"
    sug = {s["id"]: s for s in json.loads(sug_path.read_text(encoding="utf-8"))} if sug_path.exists() else {}
    h = parts.get("tender", {})
    who_ar = {"market": "أخصائي السوق", "client": "العميل / المصمم", "CEO": "المدير"}
    conf_fill = {"high": "C6EFCE", "medium": "FFEB9C", "low": "F8CBAD"}

    wb = Workbook()
    ws = wb.active
    ws.title = "الأسئلة"
    ws.sheet_view.rightToLeft = True
    ws["A1"] = f"أسئلة المراجعة + اقتراحات أخصائي السوق – {h.get('client', '')} – رسم {h.get('drawing_no', '')} Rev {h.get('revision', '')}"
    ws["A1"].font = Font(bold=True, size=13)
    ws["A2"] = "الاقتراحات للمساعدة فقط – الإجابة النهائية في العمود الأصفر من المدير/المهندس"
    heads = ["رقم", "الفئة", "المرجع", "السؤال", "الافتراضي", "التأثير على التكلفة", "مين يجاوب",
             "اقتراح أخصائي السوق", "درجة الثقة", "الأساس / المصدر", "الإجابة"]
    for c, name in enumerate(heads, 1):
        cell = ws.cell(4, c, name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(wrap_text=True)
    yellow = PatternFill("solid", fgColor="FFF2CC")
    for r, q in enumerate(parts.get("open_questions", []), 5):
        s = sug.get(q["id"], {})
        vals = [q["id"], q.get("category", ""), q.get("source", ""), q.get("question_ar", ""), q.get("default", ""),
                q.get("cost_impact", ""), who_ar.get(s.get("answer_by", ""), s.get("answer_by", "")),
                s.get("suggestion_ar", ""), s.get("confidence", ""), s.get("basis", ""), q.get("answer", "")]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(r, c, v)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        if s.get("confidence") in conf_fill:
            ws.cell(r, 9).fill = PatternFill("solid", fgColor=conf_fill[s["confidence"]])
        ws.cell(r, 11).fill = yellow
    for col, w in zip("ABCDEFGHIJK", [6, 10, 22, 55, 35, 10, 14, 55, 10, 30, 35]):
        ws.column_dimensions[col].width = w
    out = tender_dir / "03_questions" / f"Questions_{h.get('drawing_no', 'tender')}_MARKET.xlsx"
    wb.save(out)
    return out


if __name__ == "__main__":
    print(f"OK  {write(Path(sys.argv[1]))}")
