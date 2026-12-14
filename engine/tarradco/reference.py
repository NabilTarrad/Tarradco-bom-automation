"""Reference data loaded directly from the rules markdown files.

The rules files in /rules are the single source of truth. This module parses
their tables at runtime, so editing a rule file updates the engine.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "rules"
MATERIAL_REF = RULES / "01_Material_Size_Reference.md"
CAP_INDEX = RULES / "caps" / "00_CAP_INDEX.md"

STEEL_FACTOR = 7.85          # plate kg = L(m) x B(m) x t(mm) x 7.85
PIPE_FACTOR = 0.0246615      # pipe kg/m = (OD - t) x t x 0.0246615


class ReferenceError_(KeyError):
    """Raised when a size is not in the reference tables -> must be asked, never guessed."""


def _tables(md_text: str, heading_regex: str) -> list[list[str]]:
    """Return the rows (as cell lists) of the first markdown table after a heading."""
    lines = md_text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.startswith("#") and re.search(heading_regex, line):
            start = i
            break
    if start is None:
        raise ValueError(f"Heading not found: {heading_regex}")
    rows: list[list[str]] = []
    in_table = False
    for line in lines[start + 1:]:
        if line.strip().startswith("|"):
            in_table = True
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r"-+", c) for c in cells):
                continue
            rows.append(cells)
        elif in_table:
            break
        elif line.startswith("#"):
            break
    return rows


def norm_nps(nps) -> str:
    """'3', '3"', 3, '1-1/2', '1.5' -> '3', '1.5' (decimal string, no trailing zeros)."""
    s = str(nps).replace('"', "").replace("in", "").strip()
    fractions = {"1/2": 0.5, "3/4": 0.75, "1-1/4": 1.25, "1-1/2": 1.5, "2-1/2": 2.5, "3-1/2": 3.5}
    val = fractions.get(s)
    if val is None:
        val = float(s)
    return f"{val:g}"


def norm_sch(sch) -> str:
    s = str(sch).upper().replace("SCH", "").replace(" ", "").strip()
    return s


@dataclass(frozen=True)
class PipeSize:
    nps: str
    od: float
    schedule: str
    wall: float
    table_kg_m: float

    @property
    def kg_m(self) -> float:
        return pipe_kg_per_m(self.od, self.wall)


@lru_cache
def _material_text() -> str:
    return MATERIAL_REF.read_text(encoding="utf-8")


@lru_cache
def pipe_table() -> dict[tuple[str, str], PipeSize]:
    rows = _tables(_material_text(), r"Pipes – ASME B36\.10M")
    header = rows[0]
    out: dict[tuple[str, str], PipeSize] = {}
    for r in rows[1:]:
        nps = norm_nps(r[0])
        od = float(r[1])
        for col, cell in zip(header[2:], r[2:]):
            m = re.match(r"([\d.]+)\s*\(([\d.]+)\)", cell)
            if m:
                out[(nps, norm_sch(col))] = PipeSize(nps, od, norm_sch(col), float(m.group(1)), float(m.group(2)))
    return out


@lru_cache
def en10255_table() -> dict[tuple[str, str], tuple[float, float]]:
    rows = _tables(_material_text(), r"EN 10255")
    out = {}
    for r in rows[1:]:
        nps = norm_nps(r[0])
        od = float(r[1])
        out[(nps, "MEDIUM")] = (od, float(r[2]))
        out[(nps, "HEAVY")] = (od, float(r[3]))
    return out


@lru_cache
def section_table() -> dict[str, float]:
    rows = _tables(_material_text(), r"Sections")
    return {norm_section(r[0]): float(r[1]) for r in rows[1:]}


def norm_section(name: str) -> str:
    s = name.upper().replace("×", "X").replace("*", "X")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(IPE|HEA|HEB|UPN)\s*(\d+)$", r"\1 \2", s)
    s = re.sub(r"^L\s*(\d+)", r"L \1", s)
    return s


@lru_cache
def plate_thicknesses() -> list[float]:
    m = re.search(r"Standard plate thicknesses.*?\n([\d,\s]+)\n", _material_text())
    return [float(x) for x in m.group(1).split(",")]


@lru_cache
def trader_sheets() -> list[tuple[int, int]]:
    rows = _tables(_material_text(), r"Trader stock sizes")
    out = []
    for r in rows[1:]:
        a, b = re.findall(r"\d+", r[0])[:2]
        out.append((int(a), int(b)))
    return out


def sheets_for_thickness(t_mm: float) -> list[tuple[int, int]]:
    """Trader sheets assumed available for a thickness.

    Matches the caps/ files: up to 20 mm all trader sizes; from 25 mm only
    1500x3000, 1500x6000, 2000x6000. Confirm per job (intake question 5).
    """
    sheets = trader_sheets()
    if t_mm <= 20:
        return sheets
    return [s for s in sheets if s in {(1500, 3000), (1500, 6000), (2000, 6000)}]


def pipe(nps, schedule) -> PipeSize:
    key = (norm_nps(nps), norm_sch(schedule))
    try:
        return pipe_table()[key]
    except KeyError:
        raise ReferenceError_(f"Pipe NPS {nps} Sch {schedule} not in 01_Material_Size_Reference -> ASK") from None


def section_kg_m(name: str) -> float:
    key = norm_section(name)
    try:
        return section_table()[key]
    except KeyError:
        raise ReferenceError_(f"Section '{name}' not in the Euronorm table of 01_Material_Size_Reference -> ASK") from None


# ---- weight formulas (rules/01 section 1) ---------------------------------

def plate_kg(length_mm: float, width_mm: float, t_mm: float) -> float:
    return (length_mm / 1000) * (width_mm / 1000) * t_mm * STEEL_FACTOR


def pipe_kg_per_m(od_mm: float, wall_mm: float) -> float:
    return (od_mm - wall_mm) * wall_mm * PIPE_FACTOR


def round_bar_kg_m(d_mm: float) -> float:
    key = f"ROUND BAR D={d_mm:g}MM"
    table = section_table()
    if key in table:
        return table[key]
    return d_mm ** 2 * 0.006165


def flat_bar_kg_m(b_mm: float, t_mm: float) -> float:
    return b_mm * t_mm * 0.00785
