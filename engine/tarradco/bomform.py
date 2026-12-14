"""Fill the TARRADCO Standard BOM Form (templates/TARRADCO_BOM_Form.xlsx) from engine rows.

Rules
- The form's own formulas stay in place (weight, length, area, pricing basis, unit price,
  totals, cost build-up). We only type into the yellow input cells.
- Weights come from the engine (rule 01). Where the form's own lookup would give a
  different weight (or none), the Weight cell gets a transparent formula with the
  engine's unit weight (= unit kg x Qty) and the Notes say why. The report lists every case.
- Prices are never invented: Unit Price is left to the form's defaults / price list or blank.
- More than 20 rows: rows are added inside BOM Form 1 exactly like the form's own
  instruction (copy the last row above TOTAL); TOTAL and the cost build-up move down.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from copy import copy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "templates" / "TARRADCO_BOM_Form.xlsx"
if not TEMPLATE.exists():                      # public repo: generic copy of the company form
    TEMPLATE = ROOT / "templates" / "BOM_Form_Template.xlsx"
SHEET = "BOM Form 1"
REF = "Section Weight Reference"
FIRST, LAST, TOTAL, END = 12, 31, 32, 56
INPUT_FORMULA_COLS = "GIJKLMN"
TOL = 0.005  # 0.5 % weight tolerance form vs engine

NPS_TXT = {0.375: "3/8", 0.5: "1/2", 0.75: "3/4"}


def _nps_label(nps) -> str:
    x = float(str(nps).replace('"', ""))
    return NPS_TXT.get(x, f"{x:g}")


def _ref_tables(wb):
    ws = wb[REF]
    kgm, seamless_price, profiles = {}, {}, {}
    for r in range(4, 186):
        name = ws.cell(r, 1).value
        if not isinstance(name, str):
            continue
        profiles[name.upper()] = name
        val = ws.cell(r, 2).value
        if 4 <= r <= 78 and isinstance(val, (int, float)):
            kgm[name.upper()] = float(val)
        if 80 <= r <= 133 and isinstance(val, (int, float)):
            seamless_price[name.upper()] = float(val)
    dens = {k: ws.cell(r, 2).value for k, r in (("steel", 231), ("alu", 232), ("ss", 233))}
    return kgm, seamless_price, profiles, dens


def _form_profile(row, profiles) -> tuple[str | None, str | None]:
    """(Profile cell value, Pricing basis override or None)."""
    p, d = row["profile"], row.get("dims", {})
    if p == "PLATE":
        return "PLATE", None
    if p == "SECTION":
        return profiles.get(d["section"].upper(), d["section"]), None
    if p == "ROUND_BAR":
        name = f"ROUND BAR d={d['d_mm']:g}mm"
        return profiles.get(name.upper(), name), None
    if p == "FLAT_BAR":
        return f"FLAT BAR {d['b_mm']:g}x{d['t_mm']:g}", None
    if p == "PIPE":
        label = f'{_nps_label(d["nps"])}" Sch{d.get("schedule", "")}'
        mat = (row.get("material") or "").upper()
        seamless = d.get("seamless")
        if seamless is None and not str(d.get("standard", "")).upper().startswith("EN"):
            seamless = True if "106" in mat or "SMLS" in mat or "SEAMLESS" in mat else None
        if str(d.get("standard", "")).upper().startswith("EN"):
            seamless = False
        if seamless:
            name = f"SEAMLESS PIPE {label}"
            if name.upper() in profiles:
                return profiles[name.upper()], "Per metre"
        elif seamless is False:
            name = f"WELDED PIPE {label}"
            if name.upper() in profiles:
                return profiles[name.upper()], "Per kg"
        return f"PIPE {label}", "Per kg"
    if p == "BOUGHT":
        return "BOUGHT", "Per unit"
    return None, None  # PROCESS


def _form_weight(profile, row, kgm, dens) -> float | None:
    """What the form's own Weight formula would give (None = it cannot)."""
    d, qty = row.get("dims", {}), float(row["qty"])
    mat = (row.get("material") or "").upper()
    rho = dens["ss"] if ("304" in mat or "316" in mat) else dens["alu"] if "ALUMINIUM" in mat else dens["steel"]
    if profile == "PLATE":
        return d["t_mm"] * d["width_mm"] * d["length_mm"] * rho / 1e9 * qty
    if profile and profile.upper() in kgm and "length_mm" in d:
        return kgm[profile.upper()] * d["length_mm"] / 1000 * qty * rho / dens["steel"]
    return None


def _copy_row(ws, src: int, dst: int) -> None:
    from openpyxl.formula.translate import Translator
    for c in range(1, 16):
        s, t = ws.cell(src, c), ws.cell(dst, c)
        v = s.value
        if isinstance(v, str) and v.startswith("="):
            v = Translator(v, origin=s.coordinate).translate_formula(t.coordinate)
        t.value = v
        if s.has_style:
            t._style = copy(s._style)
    ws.row_dimensions[dst].height = ws.row_dimensions[src].height


def _grow(ws, extra: int) -> int:
    """Add `extra` input rows above TOTAL. Returns the new last input row."""
    if extra <= 0:
        return LAST
    from openpyxl.formatting.formatting import ConditionalFormattingList
    from openpyxl.worksheet.cell_range import MultiCellRange
    merges = [m for m in list(ws.merged_cells.ranges) if m.min_row >= TOTAL]
    for m in merges:
        ws.unmerge_cells(str(m))
    heights = {r: ws.row_dimensions[r].height for r in range(TOTAL, END + 1)}
    ws.move_range(f"A{TOTAL}:O{END}", rows=extra, translate=True)
    for m in merges:
        ws.merge_cells(start_row=m.min_row + extra, start_column=m.min_col,
                       end_row=m.max_row + extra, end_column=m.max_col)
    for r, h in heights.items():
        ws.row_dimensions[r + extra].height = h
    last = LAST + extra
    for r in range(LAST + 1, last + 1):
        _copy_row(ws, LAST, r)
        ws.cell(r, 1).value = r - FIRST + 1
    tot = TOTAL + extra
    for col in "IJKN":
        ws[f"{col}{tot}"] = f"=SUM({col}{FIRST}:{col}{last})"
    for dv in ws.data_validations.dataValidation:
        dv.sqref = MultiCellRange(str(dv.sqref).replace(f"{LAST}", f"{last}"))
    new = ConditionalFormattingList()
    for cf in ws.conditional_formatting:
        rng = str(cf.sqref).replace(f"{LAST}", f"{last}")
        for rule in cf.rules:
            new.add(rng, rule)
    ws.conditional_formatting = new
    return last


FAB_FILL = "FFF2CC"   # light yellow: bought at fabrication, no weight / no price (owner 05/12/2026)
FAB_NOTE = "HIGHLIGHTED – bought at fabrication: no weight, no price (owner decision 05/12/2026)"


def mark_fab_row(ws, R: int, note: str | None = None) -> None:
    """Bolts, nuts, washers, gaskets, electrodes: listed so they are not forgotten,
    highlighted, and kept out of the weight and the price (owner 05/12/2026)."""
    from openpyxl.styles import PatternFill
    fill = PatternFill("solid", fgColor=FAB_FILL)
    for c in "ABCDEFGHIJKLMNO":
        ws[f"{c}{R}"].fill = fill
    for c in "IJKMN":
        ws[f"{c}{R}"] = None
    ws[f"L{R}"] = "At fabrication"
    old = str(ws[f"O{R}"].value or "")
    if FAB_NOTE not in old:
        ws[f"O{R}"] = " | ".join(x for x in (FAB_NOTE, note, old) if x)


def fill_form(parts: dict, rows: list[dict], out_path: Path, template: Path = TEMPLATE) -> dict:
    from openpyxl import load_workbook
    wb = load_workbook(template)
    ws = wb[SHEET]
    kgm, seamless_price, profiles, dens = _ref_tables(wb)
    report = {"file": str(out_path), "rows": len(rows), "weight_overrides": [], "warnings": []}

    # example rows 12-14 have text but no formulas: make them normal input rows
    for r in range(FIRST, FIRST + 3):
        _copy_row(ws, FIRST + 3, r)
        for c in "BCDEFHO":
            ws[f"{c}{r}"] = None
        ws[f"A{r}"] = r - FIRST + 1
    last = _grow(ws, len(rows) - (LAST - FIRST + 1))
    shift = last - LAST

    h = parts.get("tender", {})
    for cell, key in (("C4", "client"), ("G4", "location"), ("C5", "rfq_no"), ("G5", "item_no"),
                      ("C6", "description"), ("G6", "qty"), ("C7", "drawing_no"), ("G7", "revision"),
                      ("C8", "date"), ("G8", "code")):
        if h.get(key) not in (None, ""):
            ws[cell] = h[key]
    a2 = str(ws["A2"].value or "")
    if "price review" not in a2.lower():
        ws["A2"] = (a2 + " – For management price review").strip(" –")

    for i, row in enumerate(rows):
        R = FIRST + i
        profile, basis = _form_profile(row, profiles)
        d = row.get("dims", {})
        ws[f"A{R}"] = i + 1
        ws[f"B{R}"] = row["description"]
        ws[f"C{R}"] = profile
        if row["profile"] == "PLATE":
            ws[f"D{R}"], ws[f"E{R}"], ws[f"F{R}"] = d["t_mm"], d["width_mm"], d["length_mm"]
        elif "length_mm" in d:
            ws[f"F{R}"] = d["length_mm"]
        if row.get("material"):
            ws[f"G{R}"] = row["material"]
        ws[f"H{R}"] = row["qty"]
        if basis:
            ws[f"L{R}"] = basis
        notes = [n for n in (row.get("notes"), row.get("source") and f"Source: {row['source']}") if n]
        if row["profile"] == "PROCESS":
            notes.insert(0, "Process line - price it in the cost build-up below")
        elif row["profile"] == "CONSUMABLE":
            ws[f"C{R}"] = None
            ws[f"O{R}"] = " | ".join(notes)
            mark_fab_row(ws, R)
            continue
        else:
            engine_kg = float(row["total_kg"])
            form_kg = _form_weight(profile, row, kgm, dens)
            if form_kg is None or abs(form_kg - engine_kg) > max(0.01, TOL * engine_kg):
                ws[f"I{R}"] = f'={row["unit_kg"]}*IF($H{R}="",1,$H{R})'
                why = ("form has no weight for this profile" if form_kg is None
                       else f"form table gives {form_kg:.2f} kg, rule 01 gives {engine_kg:.2f} kg")
                notes.insert(0, f"Weight from TARRADCO engine (rule 01): {why}")
                report["weight_overrides"].append({"row": i + 1, "profile": profile, "why": why})
        if profile == "PIPE" or (isinstance(profile, str) and profile.startswith("PIPE ")):
            report["warnings"].append(f"Row {i + 1}: pipe '{profile}' - seamless/welded not stated, "
                                      "not in the form's price list (priced per kg)")
        if basis == "Per metre" and profile and profile.upper() not in seamless_price:
            report["warnings"].append(f"Row {i + 1}: no per-metre price in the form for {profile}")
        if row["profile"] == "BOUGHT":
            report["warnings"].append(f"Row {i + 1}: bought item - enter the quoted unit price (M{R})")
        ws[f"O{R}"] = " | ".join(notes)

    s = parts.get("settings", {})
    scrap_cell = f"N{36 + shift}"
    if s.get("scrap_pct") is not None:
        v = float(s["scrap_pct"])
        ws[scrap_cell] = v / 100 if v > 1 else v
        report["scrap"] = f"{ws[scrap_cell].value:.0%} (from tender settings)"
    else:
        report["scrap"] = f"{ws[scrap_cell].value:.0%} (form default - decision P2 still pending)"
        report["warnings"].append("Scrap/contingency % is the form default; owner decision P2 is pending")
    report["total_row"] = TOTAL + shift
    report["grand_total_row"] = 50 + shift
    add_parts_sheet(wb, parts, rows)
    wb.active = wb.worksheets.index(ws)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return report


def _bom_line_for(item_id: str, rows: list[dict]) -> str:
    """Which BOM line(s) the part is cut from / bought in (rows say '... - items 1, 1b, 4b')."""
    import re
    hits = []
    for n, r in enumerate(rows, 1):
        m = re.search(r"items? ([\w ,.\-/×x]+)", r.get("description", ""))
        ids = [x.strip() for x in m.group(1).replace("×", ",").split(",")] if m else []
        if item_id in ids:
            hits.append(str(n))
    return ", ".join(hits)


def add_parts_sheet(wb, parts: dict, rows: list[dict]) -> None:
    """Cut list: every drawing part with its own size, length and net weight, and the BOM line it comes from.
    The BOM form lists what is BOUGHT (stock sheets / bars); this sheet lists what is CUT."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from . import reference as ref
    ws = wb.create_sheet("Parts List (cut list)", 1)
    ws.sheet_view.rightToLeft = False
    ws["A1"] = "PARTS LIST / CUT LIST – sizes and lengths of every part (the BOM form above lists the stock bought)"
    ws["A1"].font = Font(bold=True, size=12)
    h = parts.get("tender", {})
    ws["A2"] = f"{h.get('client', '')} – {h.get('description', '')} – dwg {h.get('drawing_no', '')} rev {h.get('revision', '')}"
    hdr = ["Item", "Type", "Description", "Material", "t (mm)", "Width / Ø (mm)", "Length (mm)",
           "Section / NPS-Sch", "Qty", "Net kg / pc", "Net kg total", "BOM line", "Source on drawing", "Notes"]
    blue = PatternFill("solid", fgColor="1F4E78")
    for c, name in enumerate(hdr, 1):
        cell = ws.cell(4, c, name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = blue
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    yellow = PatternFill("solid", fgColor="FFF2CC")
    r = 4
    for it in parts.get("items", []):
        prof = str(it.get("profile", "")).upper()
        if not prof:
            continue
        r += 1
        num = lambda k: (float(it[k]) if it.get(k) not in (None, "") else None)
        t, w, L, q = num("t_mm"), num("width_mm"), num("length_mm"), num("qty")
        sec = ""
        kg = None
        try:
            if prof == "PLATE":
                kg = None   # formula below
            elif prof == "PIPE":
                ps = ref.pipe(it["nps"], it["schedule"])
                sec = f'{it["nps"]}" Sch{it["schedule"]}'
                kg = ps.kg_m * (L or 0) / 1000
            elif prof == "SECTION":
                sec = it.get("section", "")
                kg = ref.section_kg_m(sec) * (L or 0) / 1000
            elif prof == "ROUND_BAR":
                w = num("d_mm"); sec = f"Ø{it.get('d_mm')}"
                kg = ref.round_bar_kg_m(w) * (L or 0) / 1000
            elif prof == "FLAT_BAR":
                w = num("b_mm"); sec = f"FB {it.get('b_mm')}×{it.get('t_mm')}"
                kg = ref.flat_bar_kg_m(w, t) * (L or 0) / 1000
            elif prof == "CAP":
                sec = f'CAP {it.get("nps")}" Sch{it.get("schedule")} – pressed from plate'
            elif prof in ("BOUGHT",):
                kg = num("unit_kg")
        except Exception:
            kg = None
        vals = [it.get("id", ""), prof, it.get("description", ""), it.get("material", ""), t, w, L, sec, q]
        for c, v in enumerate(vals, 1):
            ws.cell(r, c, v)
        if prof == "PLATE" and t and w and L:
            ws.cell(r, 10, f"=ROUND(E{r}*F{r}*G{r}*7.85/1000000,2)")
        elif kg is not None:
            ws.cell(r, 10, round(kg, 2))
        if prof not in ("CONSUMABLE", "PROCESS"):
            ws.cell(r, 11, f'=IF(J{r}="","",ROUND(J{r}*I{r},1))')
        line = _bom_line_for(str(it.get("id", "")), rows)
        if not line:   # bought / consumable / process items keep their own line
            d = str(it.get("description", ""))[:40]
            line = ", ".join(str(n) for n, rw in enumerate(rows, 1) if d and str(rw.get("description", "")).startswith(d))
        ws.cell(r, 12, line)
        ws.cell(r, 13, it.get("source", ""))
        ws.cell(r, 14, it.get("notes", ""))
        if prof == "CONSUMABLE":
            for c in range(1, 15):
                ws.cell(r, c).fill = yellow
        for c in (3, 13, 14):
            ws.cell(r, c).alignment = Alignment(wrap_text=True, vertical="top")
    ws.cell(r + 2, 10, "TOTAL net").font = Font(bold=True)
    ws.cell(r + 2, 11, f"=SUM(K5:K{r})").font = Font(bold=True)
    for col, wd in zip("ABCDEFGHIJKLMN", [6, 11, 55, 16, 7, 11, 11, 18, 6, 10, 11, 9, 32, 45]):
        ws.column_dimensions[col].width = wd
    ws.freeze_panes = "D5"
    ws.auto_filter.ref = f"A4:N{r}"


_PS = r"""
$ErrorActionPreference = 'Stop'
$x = New-Object -ComObject Excel.Application
$x.Visible = $false; $x.DisplayAlerts = $false
try {
  $wb = $x.Workbooks.Open($args[0], 0, $true)
  $x.CalculateFull()
  $ws = $wb.Worksheets.Item('BOM Form 1')
  $errs = @()
  foreach ($c in $ws.UsedRange.Cells) { if ($c.HasFormula -and ([string]$c.Text).StartsWith('#')) { $errs += $c.Address($false,$false) + ' ' + $c.Text } }
  $t = [int]$args[1]; $g = [int]$args[2]
  $o = @{ errors = $errs; total_kg = $ws.Range("I$t").Value2; material_cost = $ws.Range("N$t").Value2;
          grand_low = $ws.Range("N$g").Value2; grand_high = $ws.Range("O$g").Value2 }
  $o | ConvertTo-Json -Compress
  $wb.Close($false)
} finally { $x.Quit(); [void][Runtime.InteropServices.Marshal]::ReleaseComObject($x) }
"""


def excel_check(path: Path, total_row: int, grand_row: int) -> dict | None:
    """Recalculate in Microsoft Excel (if installed) and list formula errors. None = no Excel."""
    with tempfile.TemporaryDirectory() as td:
        ps = Path(td) / "check.ps1"
        ps.write_text(_PS, encoding="utf-8")
        try:
            p = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps),
                                str(Path(path).resolve()), str(total_row), str(grand_row)],
                               capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired):
            return None
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    errs = out.get("errors") or []
    out["errors"] = [errs] if isinstance(errs, str) else errs
    return out
