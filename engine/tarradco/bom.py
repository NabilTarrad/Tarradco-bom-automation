"""parts.json (from the drawing reader) -> BOM rows -> bom.json + BOM_draft.xlsx.

STOP & ASK is enforced in code: the build refuses to run while any question
is unanswered or any item is marked unclear.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

from . import advanced, caps, linear, optimize, plates
from . import reference as ref

DEFAULT_SETTINGS = {
    "kerf_mm": 10,
    "edge_mm": 10,
    "stock_length_mm": {"PIPE": 6000, "SECTION": 12000, "ROUND_BAR": 6000, "FLAT_BAR": 6000},
}


class StopAndAsk(RuntimeError):
    """Open questions exist. Do not build. Ask the engineer (in Arabic)."""


def load(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def gate(parts: dict) -> None:
    problems = []
    for q in parts.get("open_questions", []):
        if not str(q.get("answer", "")).strip():
            problems.append(f"Question {q.get('id')} unanswered: {q.get('question_ar', '')}")
    for it in parts.get("items", []):
        if it.get("status", "clear") != "clear":
            problems.append(f"Item {it.get('id')} status={it.get('status')} ({it.get('source', '')})")
    header = parts.get("tender", {})
    for f in ("client", "drawing_no", "revision", "date"):
        if not str(header.get(f, "")).strip():
            problems.append(f"Header field '{f}' is empty (rule L6)")
    if problems:
        raise StopAndAsk("STOP & ASK – BOM not built:\n- " + "\n- ".join(problems))


def _settings(parts: dict) -> dict:
    s = json.loads(json.dumps(DEFAULT_SETTINGS))
    user = parts.get("settings", {})
    for k, v in user.items():
        if isinstance(v, dict):
            s[k].update(v)
        else:
            s[k] = v
    return s


def build_rows(parts: dict) -> list[dict]:
    s = _settings(parts)
    kerf, edge = s["kerf_mm"], s["edge_mm"]
    items = parts["items"]
    rows: list[dict] = []

    def add(profile, description, material, qty, unit, unit_kg, notes, sources, dims=None):
        rows.append({
            "profile": profile, "description": description, "material": material,
            "qty": qty, "unit": unit, "unit_kg": round(unit_kg, 2),
            "total_kg": round(qty * unit_kg, 2), "notes": notes, "source": "; ".join(sources),
            "dims": dims or {},
        })

    # ---- plates: group by thickness + material --------------------------
    # group key: thickness, material, forced sheet size (optional), edge override (optional)
    plate_groups = defaultdict(list)
    for it in items:
        if it["profile"] == "PLATE":
            sheet = tuple(it["sheet"]) if it.get("sheet") else None
            plate_groups[(float(it["t_mm"]), it.get("material", ""), sheet, it.get("edge_mm", edge))].append(it)
    for (t, mat, sheet, g_edge), group in sorted(plate_groups.items(), key=lambda kv: (kv[0][0], kv[0][1], str(kv[0][2]))):
        pieces = [(float(i["length_mm"]), float(i["width_mm"])) for i in group for _ in range(int(i["qty"]))]
        ids = ", ".join(str(i["id"]) for i in group)
        methods = {str(i.get("cut_method", "")).upper() for i in group}
        gap = 5 if methods == {"LASER"} else (15 if "OXY" in methods else kerf)
        bb = None
        if not sheet:
            try:
                bb = optimize.best_buy(t, pieces, gap=gap, edge=g_edge, allow_imported=bool(s.get("allow_imported")))
            except Exception:
                bb = None
        if bb:
            net = sum(ref.plate_kg(a, b, t) for a, b in pieces)
            for W, L, q in bb["lines"]:
                cut = " - Trader cut piece" if (W, L) not in optimize.ALL_SIZES and (W, L) not in optimize.IMPORTED else ""
                add("PLATE", f"Plate {t:g} mm {W}x{L}{cut} - items {ids}", mat, q, "sheet", ref.plate_kg(L, W, t),
                    f"Net {net:.1f} kg / bought {bb['kg']:.1f} kg for this thickness; gap/edge {gap}/{g_edge}; MaxRects nest (rule 13)",
                    [i.get("source", "") for i in group], {"t_mm": t, "width_mm": W, "length_mm": L})
            continue
        buy = plates.buy_plates(t, pieces, kerf, g_edge, allowed=[sheet] if sheet else None)
        W, L = buy.sheet
        add("PLATE", f"Plate {t:g} mm {W}x{L} - items {ids}", mat, buy.sheets, "sheet", buy.sheet_kg,
            f"Net {buy.net_kg:.1f} kg / bought {buy.total_kg:.1f} kg; kerf/edge {kerf}/{g_edge}; shelf nest",
            [i.get("source", "") for i in group], {"t_mm": t, "width_mm": W, "length_mm": L})

    # ---- caps: always PLATE sheets; same thickness nested together --------
    cap_items = [it for it in items if it["profile"] == "CAP"]
    by_t = defaultdict(list)
    for it in cap_items:
        spec = caps.find_cap(it["nps"], it["schedule"])
        by_t[(spec.plate_t, it.get("material", ""))].append((it, spec))
    for (t, mat), group in sorted(by_t.items()):
        if len(group) == 1:
            it, spec = group[0]
            spec, buy = caps.buy_for_caps(it["nps"], it["schedule"], int(it["qty"]))
            add("PLATE", caps.cap_description(spec, buy, int(it["qty"])), mat, buy.sheets, "sheet",
                buy.sheet_kg, f"Cap file {spec.file}; pressing/forming by subcontractor",
                [it.get("source", "")], {"t_mm": buy.t_mm, "width_mm": buy.sheet[0], "length_mm": buy.sheet[1]})
        else:
            reqs = [(it["nps"], it["schedule"], int(it["qty"])) for it, _ in group]
            t_, buy, specs = caps.buy_mixed_caps(reqs)
            W, L = buy.sheet
            parts_txt = " + ".join(f'{int(it["qty"])} x CAP {sp.nps}" Sch{sp.schedule} (Ø{sp.blank_d:g})'
                                   for it, sp in group)
            add("PLATE", f"Plate {t:g} mm {W}x{L} - for {parts_txt}", mat, buy.sheets, "sheet",
                buy.sheet_kg, "Mixed cap nest (estimate: sum of N/pcs) - VERIFY NESTING",
                [it.get("source", "") for it, _ in group], {"t_mm": t, "width_mm": W, "length_mm": L})

    # ---- linear stock --------------------------------------------------
    lin_groups = defaultdict(list)
    lin_dims = {}
    for it in items:
        p = it["profile"]
        if p == "PIPE":
            std = it.get("standard", "B36.10M")
            if std.upper().startswith("EN"):
                od, wall = ref.en10255_table()[(ref.norm_nps(it["nps"]), it["series"].upper())]
                key = (p, f'Pipe {it["nps"]}" EN 10255 {it["series"]} OD{od:g}x{wall:g}', ref.pipe_kg_per_m(od, wall))
            else:
                ps = ref.pipe(it["nps"], it["schedule"])
                key = (p, f'Pipe {ps.nps}" Sch{ps.schedule} OD{ps.od:g}x{ps.wall:g}', ps.kg_m)
        elif p == "SECTION":
            key = (p, ref.norm_section(it["section"]), ref.section_kg_m(it["section"]))
        elif p == "ROUND_BAR":
            d = float(it["d_mm"])
            key = (p, f"Round bar Ø{d:g}", ref.round_bar_kg_m(d))
        elif p == "FLAT_BAR":
            b, t = float(it["b_mm"]), float(it["t_mm"])
            key = (p, f"Flat bar {b:g}x{t:g}", ref.flat_bar_kg_m(b, t))
        else:
            continue
        stock = "METRE" if it.get("buy_by_metre") else float(it.get("stock_length_mm", s["stock_length_mm"][p]))
        lin_groups[key + (stock, it.get("material", ""))].append(it)
        lin_dims[key + (stock, it.get("material", ""))] = {k: it[k] for k in ("nps", "schedule", "standard", "series", "section", "d_mm", "b_mm", "t_mm") if k in it}
    for (p, name, kg_m, stock, mat), group in sorted(lin_groups.items(), key=lambda kv: kv[0][1] + str(kv[0][3])):
        pieces = [float(i["length_mm"]) for i in group for _ in range(int(i["qty"]))]
        net_m = sum(pieces) / 1000
        ids = ", ".join(str(i["id"]) for i in group)
        if stock == "METRE":   # trader cuts to length; whole metres incl. kerf (practice P3)
            n = math.ceil((sum(pieces) + kerf * len(pieces)) / 1000 - 1e-9)
            add(p, f"{name} - bought by the metre - items {ids}", mat, n, "m", kg_m,
                f"{kg_m:.2f} kg/m; net {net_m:.2f} m; {len(pieces)} cuts; per-metre purchase (P3)",
                [i.get("source", "") for i in group], {**lin_dims[(p, name, kg_m, stock, mat)], "length_mm": 1000})
            continue
        fixed = any("stock_length_mm" in i for i in group) or p == "ROUND_BAR"
        stocks = (int(stock),) if fixed else (6000, 12000)
        out, _plan = advanced.exact_bars([int(round(x)) for x in pieces], stocks=stocks, kerf=kerf, limit=15)
        for L_, n in sorted(out.items()):
            if not n:
                continue
            add(p, f"{name} - {L_/1000:g} m lengths - items {ids}", mat, n, "length",
                kg_m * L_ / 1000,
                f"{kg_m:.2f} kg/m; net {net_m:.2f} m; {len(pieces)} cuts; kerf {kerf}; exact cutting plan (rule 13e/i)",
                [i.get("source", "") for i in group], {**lin_dims[(p, name, kg_m, stock, mat)], "length_mm": L_})

    # ---- bought items ---------------------------------------------------
    for it in items:
        if it["profile"] == "BOUGHT":
            if "unit_kg" not in it:
                raise StopAndAsk(f"Bought item {it['id']} has no unit weight (rule 6)")
            add("BOUGHT", it["description"], it.get("material", ""), float(it["qty"]), it.get("unit", "pcs"),
                float(it["unit_kg"]), it.get("notes", ""), [it.get("source", "")])

    # ---- bought at fabrication (bolts, gaskets, electrodes): listed, highlighted, no kg/price
    for it in items:
        if it["profile"] == "CONSUMABLE":
            rows.append({"profile": "CONSUMABLE", "description": it["description"], "material": it.get("material", ""),
                         "qty": float(it.get("qty", 1)), "unit": it.get("unit", "pcs"), "unit_kg": 0, "total_kg": 0,
                         "notes": it.get("notes", ""), "source": it.get("source", "")})

    known = {"PLATE", "CAP", "PIPE", "SECTION", "ROUND_BAR", "FLAT_BAR", "BOUGHT", "PROCESS", "WELD", "CONSUMABLE"}
    for it in items:
        if it["profile"] not in known:
            raise StopAndAsk(f"Item {it['id']}: unknown profile {it['profile']}")
        if it["profile"] == "PROCESS":
            rows.append({"profile": "PROCESS", "description": it["description"], "material": "",
                         "qty": float(it.get("qty", 1)), "unit": it.get("unit", "lot"), "unit_kg": 0,
                         "total_kg": 0, "notes": it.get("notes", ""), "source": it.get("source", "")})
    return rows


def write_outputs(parts: dict, rows: list[dict], out_dir: Path) -> tuple[Path, Path]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    out_dir.mkdir(parents=True, exist_ok=True)
    jpath = out_dir / "bom.json"
    jpath.write_text(json.dumps({"tender": parts.get("tender", {}), "rows": rows}, indent=2, ensure_ascii=False),
                     encoding="utf-8")

    wb = Workbook()
    ws = wb.active
    ws.title = "BOM"
    h = parts.get("tender", {})
    ws["A1"] = "TARRADCO – BILL OF MATERIALS (DRAFT – For management price review)"
    ws["A1"].font = Font(bold=True, size=13)
    meta = [("Client", h.get("client")), ("Project / RFQ", h.get("rfq_no")), ("Drawing no.", h.get("drawing_no")),
            ("Revision", h.get("revision")), ("Date", h.get("date")), ("Description", h.get("description"))]
    for i, (k, v) in enumerate(meta, start=2):
        ws.cell(i, 1, k).font = Font(bold=True)
        ws.cell(i, 2, v or "")
    hdr_row = 9
    headers = ["Item", "Profile", "Description", "Material", "Qty", "Unit", "Unit kg", "Total kg",
               "Unit price (EGP)", "Total price (EGP)", "Notes", "Source (sheet/view)"]
    fill = PatternFill("solid", fgColor="1F4E78")
    for c, name in enumerate(headers, 1):
        cell = ws.cell(hdr_row, c, name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    r = hdr_row
    for n, row in enumerate(rows, 1):
        r = hdr_row + n
        ws.cell(r, 1, n)
        ws.cell(r, 2, row["profile"])
        ws.cell(r, 3, row["description"])
        ws.cell(r, 4, row["material"])
        ws.cell(r, 5, row["qty"])
        ws.cell(r, 6, row["unit"])
        ws.cell(r, 7, row["unit_kg"])
        ws.cell(r, 8, f"=E{r}*G{r}")
        ws.cell(r, 9, None)
        ws.cell(r, 10, f"=IF(I{r}=\"\",\"\",E{r}*I{r})")
        ws.cell(r, 11, row["notes"])
        ws.cell(r, 12, row["source"])
    tot = r + 2
    ws.cell(tot, 7, "TOTAL").font = Font(bold=True)
    ws.cell(tot, 8, f"=SUM(H{hdr_row+1}:H{r})").font = Font(bold=True)
    ws.cell(tot, 10, f"=SUM(J{hdr_row+1}:J{r})").font = Font(bold=True)
    for col, width in zip("ABCDEFGHIJKL", [6, 10, 60, 14, 7, 8, 10, 11, 13, 14, 50, 30]):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = ws.cell(hdr_row + 1, 1)
    # ---- Processes sheet (fabrication-process-engineer) -----------------
    from .process import process_rows
    prows, missing = process_rows(parts)
    ps = wb.create_sheet("Processes")
    ps["A1"] = "Process quantities (engine) – rates from rules/05_Process_Rates.md"
    ps["A1"].font = Font(bold=True, size=12)
    ph = ["Process", "Qty", "Unit", "Rate (EGP)", "Total (EGP)", "Notes"]
    for c, name in enumerate(ph, 1):
        cell = ps.cell(3, c, name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
    pr = 3
    for i, row in enumerate(prows, 4):
        pr = i
        ps.cell(i, 1, row["process"]); ps.cell(i, 2, row["qty"]); ps.cell(i, 3, row["unit"])
        ps.cell(i, 4, row["rate_egp"]); ps.cell(i, 5, f'=IF(D{i}="","",B{i}*D{i})'); ps.cell(i, 6, row["notes"])
    ps.cell(pr + 2, 4, "TOTAL").font = Font(bold=True)
    ps.cell(pr + 2, 5, f"=SUM(E4:E{max(pr, 4)})").font = Font(bold=True)
    for j, m in enumerate(missing, pr + 4):
        ps.cell(j, 1, f"MISSING: {m}").font = Font(color="C00000")
    for col, width in zip("ABCDEF", [22, 10, 8, 12, 14, 60]):
        ps.column_dimensions[col].width = width
    jdata = json.loads(jpath.read_text(encoding="utf-8"))
    jdata["processes"], jdata["process_missing"] = prows, missing
    jpath.write_text(json.dumps(jdata, indent=2, ensure_ascii=False), encoding="utf-8")

    xpath = out_dir / "BOM_draft.xlsx"
    wb.save(xpath)
    return jpath, xpath


def build(tender_dir: Path) -> tuple[Path, Path]:
    tender_dir = Path(tender_dir)
    parts = load(tender_dir / "02_extraction" / "parts.json")
    gate(parts)
    rows = build_rows(parts)
    return write_outputs(parts, rows, tender_dir / "04_bom")
