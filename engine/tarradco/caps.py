"""Pipe caps -> PLATE SHEETS (never a cap count).

Reproduces the method of the caps/ files:
- blank diameter and plate thickness from rules/caps/00_CAP_INDEX.md
- nesting with 10 mm gap and 10 mm edge, square or staggered, best of both
- "what to buy for N caps": for each available sheet, sheets = ceil(N / pcs);
  choose the lowest sheets x sheet kg.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache

from . import reference as ref

GAP_MM = 10
EDGE_MM = 10


@dataclass(frozen=True)
class CapSpec:
    file: str
    nps: str
    schedule: str      # as in the file name, e.g. "40-STD"
    wall: float
    plate_t: float
    blank_d: float


@lru_cache
def cap_index() -> list[CapSpec]:
    text = ref.CAP_INDEX.read_text(encoding="utf-8")
    out = []
    for line in text.splitlines():
        if not line.startswith("| CAP_"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        out.append(CapSpec(c[0], ref.norm_nps(c[1]), c[2].upper(), float(c[3]), float(c[4]), float(c[5])))
    return out


def find_cap(nps, schedule) -> CapSpec:
    """Match '40', 'STD', '40-STD', 'SCH 80' etc. against combined file names."""
    n = ref.norm_nps(nps)
    s = ref.norm_sch(schedule)
    for spec in cap_index():
        if spec.nps == n and (spec.schedule == s or s in spec.schedule.split("-")):
            return spec
    raise ref.ReferenceError_(f"No cap file for NPS {nps} Sch {schedule} -> compute per 'Basis' line and ASK")


def pcs_square(W: float, L: float, D: float, gap=GAP_MM, edge=EDGE_MM) -> int:
    p = D + gap
    return math.floor((W - 2 * edge + gap) / p) * math.floor((L - 2 * edge + gap) / p)


def pcs_staggered(W: float, L: float, D: float, gap=GAP_MM, edge=EDGE_MM) -> int:
    best = 0
    p = D + gap
    dy = p * math.sqrt(3) / 2
    for a, b in ((W, L), (L, W)):
        ua, ub = a - 2 * edge, b - 2 * edge
        if ub < D or ua < D:
            continue
        rows = math.floor((ub - D) / dy) + 1
        full = math.floor((ua + gap) / p)
        off = math.floor((ua - p / 2 + gap) / p) if ua - p / 2 >= D else 0
        best = max(best, sum(full if i % 2 == 0 else off for i in range(rows)))
    return best


def pcs_per_sheet(sheet: tuple[int, int], D: float) -> int:
    W, L = sheet
    return max(pcs_square(W, L, D), pcs_staggered(W, L, D))


@dataclass
class SheetBuy:
    sheet: tuple[int, int]
    t_mm: float
    sheets: int
    sheet_kg: float
    pcs_per_sheet: int

    @property
    def total_kg(self) -> float:
        return self.sheets * self.sheet_kg


def buy_for_caps(nps, schedule, n: int) -> tuple[CapSpec, SheetBuy]:
    spec = find_cap(nps, schedule)
    best = None
    for sheet in ref.sheets_for_thickness(spec.plate_t):
        pcs = pcs_per_sheet(sheet, spec.blank_d)
        if pcs == 0:
            continue
        sheets = math.ceil(n / pcs)
        kg = ref.plate_kg(sheet[1], sheet[0], spec.plate_t)
        cand = SheetBuy(sheet, spec.plate_t, sheets, kg, pcs)
        if best is None or cand.total_kg < best.total_kg - 1e-9:
            best = cand
    return spec, best


def buy_mixed_caps(requests: list[tuple[str, str, int]]) -> tuple[float, SheetBuy, list[CapSpec]]:
    """Several cap sizes with the SAME plate thickness on common sheets.

    Estimate: sheets = ceil(sum(N_i / pcs_i)). Flagged for nesting verification.
    """
    specs = [(find_cap(nps, sch), n) for nps, sch, n in requests]
    ts = {s.plate_t for s, _ in specs}
    if len(ts) != 1:
        raise ValueError(f"Mixed caps must share one plate thickness, got {sorted(ts)}")
    t = ts.pop()
    best = None
    for sheet in ref.sheets_for_thickness(t):
        usage = 0.0
        ok = True
        for spec, n in specs:
            pcs = pcs_per_sheet(sheet, spec.blank_d)
            if pcs == 0:
                ok = False
                break
            usage += n / pcs
        if not ok:
            continue
        sheets = math.ceil(usage - 1e-9)
        kg = ref.plate_kg(sheet[1], sheet[0], t)
        cand = SheetBuy(sheet, t, sheets, kg, 0)
        if best is None or cand.total_kg < best.total_kg - 1e-9:
            best = cand
    return t, best, [s for s, _ in specs]


def cap_description(spec: CapSpec, buy: SheetBuy, n: int) -> str:
    W, L = buy.sheet
    sch = spec.schedule
    return (f'Plate {buy.t_mm:g} mm {W}x{L} - for {n} x CAP {spec.nps}" Sch{sch} '
            f'(blank Ø{spec.blank_d:g}, {buy.pcs_per_sheet} pcs/sheet)')
