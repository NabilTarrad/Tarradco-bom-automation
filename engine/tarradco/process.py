"""Fabrication process quantities and (optional) costs.

Quantities come from parts.json + rules/03_Process_Reference.md.
Prices come only from rules/05_Process_Rates.md; an empty rate gives an
empty price flagged "rate missing" – never an invented number.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from functools import lru_cache

from . import reference as ref

PROC_REF = ref.RULES / "03_Process_Reference.md"
RATES = ref.RULES / "05_Process_Rates.md"


@lru_cache
def _ref_text() -> str:
    return PROC_REF.read_text(encoding="utf-8")


@lru_cache
def _two_col(heading: str) -> list[tuple[float, float]]:
    rows = ref._tables(_ref_text(), heading)
    return [(float(a), float(b)) for a, b, *_ in rows[1:]]


def _next_larger(table: list[tuple[float, float]], x: float, what: str) -> float:
    for size, kg in table:
        if size >= x - 1e-9:
            return kg
    raise ref.ReferenceError_(f"{what} {x} mm outside the Unitor table in rule 03 -> ASK")


def fillet_deposit_kg_m(a_mm: float) -> float:
    return _next_larger(_two_col(r"1a\. Fillet weld"), a_mm, "Fillet throat a")


def butt_v60_deposit_kg_m(t_mm: float) -> float:
    return _next_larger(_two_col(r"1b\. Single V butt"), t_mm, "V-butt thickness")


@lru_cache
def section_paint_m2_m() -> dict[str, float]:
    rows = ref._tables(_ref_text(), r"3\. Surface treatment")
    out = {}
    for r in rows[1:]:
        try:
            out[ref.norm_section(r[0])] = float(r[1])
        except ValueError:
            pass   # FILL
    return out


@lru_cache
def rates() -> dict[str, tuple[str, float | None]]:
    rows = ref._tables(RATES.read_text(encoding="utf-8"), r"05 – Process Rates")
    out = {}
    for r in rows[1:]:
        try:
            val = float(r[2]) if r[2] else None
        except ValueError:
            val = None
        out[r[0]] = (r[1], val)
    return out


def process_rows(parts: dict) -> tuple[list[dict], list[str]]:
    """Aggregate process quantities by process code. Returns (rows, missing-data notes)."""
    qty = defaultdict(float)
    notes = defaultdict(list)
    missing = []

    for it in parts["items"]:
        p = it["profile"]
        n = float(it.get("qty", 1))
        if p == "PLATE":
            L, W = float(it["length_mm"]), float(it["width_mm"])
            method = it.get("cut_method", "").upper()
            code = f"CUT_{method}" if method else "CUT_METHOD_NOT_SET"
            if not method:
                missing.append(f"item {it['id']}: cut_method not set")
            qty[code] += n * (2 * (L + W) + float(it.get("extra_cut_mm", 0))) / 1000
            if it.get("paint", parts.get("settings", {}).get("paint", False)):
                qty["PAINT_AREA"] += n * 2 * L * W / 1e6
        elif p == "PIPE":
            if it.get("paint", parts.get("settings", {}).get("paint", False)):
                if str(it.get("standard", "")).upper().startswith("EN"):
                    od, _ = ref.en10255_table()[(ref.norm_nps(it["nps"]), it["series"].upper())]
                else:
                    od = ref.pipe(it["nps"], it["schedule"]).od
                qty["PAINT_AREA"] += n * math.pi * od * float(it["length_mm"]) / 1e6
            qty["CUT_SAW"] += n
        elif p in ("SECTION", "ROUND_BAR", "FLAT_BAR"):
            qty["CUT_SAW"] += n
            if p == "SECTION" and it.get("paint", parts.get("settings", {}).get("paint", False)):
                area = section_paint_m2_m().get(ref.norm_section(it["section"]))
                if area is None:
                    missing.append(f"item {it['id']}: paint m²/m for {it['section']} not in rule 03 (FILL)")
                else:
                    qty["PAINT_AREA"] += n * area * float(it["length_mm"]) / 1000
        elif p == "WELD":
            L = float(it["length_mm"]) / 1000 * n
            joint = it["joint"].upper()
            if joint == "FILLET":
                a = float(it["a_mm"]) if "a_mm" in it else 0.7 * float(it["leg_mm"])
                qty["WELD_DEPOSIT"] += L * fillet_deposit_kg_m(a)
                notes["WELD_DEPOSIT"].append(f"fillet a{a:g} {L:.1f} m")
            elif joint == "BUTT_V60":
                qty["WELD_DEPOSIT"] += L * butt_v60_deposit_kg_m(float(it["t_mm"]))
                notes["WELD_DEPOSIT"].append(f"V60 t{it['t_mm']} {L:.1f} m")
            else:
                missing.append(f"item {it['id']}: joint {joint} not in rule 03 tables")

    if qty.get("PAINT_AREA"):
        qty["BLAST_SA25"] = qty["PAINT_AREA"]
        qty["PAINT_SYSTEM"] = qty.pop("PAINT_AREA")

    r = rates()
    rows = []
    for code, q in sorted(qty.items()):
        unit, rate = r.get(code, ("", None))
        rows.append({
            "process": code, "qty": round(q, 2), "unit": unit or _default_unit(code),
            "rate_egp": rate, "total_egp": round(q * rate, 2) if rate is not None else None,
            "notes": "; ".join(notes.get(code, [])) + ("" if rate is not None else " | rate missing (rule 05)"),
        })
    return rows, missing


def _default_unit(code: str) -> str:
    return {"WELD_DEPOSIT": "kg", "CUT_SAW": "cut", "BLAST_SA25": "m2", "PAINT_SYSTEM": "m2"}.get(code, "m")
