"""API 650 checks, driven by the tables in rules/04_Codes_Checklist.md.

These are CHECKS against the drawing, not a tank design. A failed check becomes
a QUESTION to the engineer – the engine never silently changes a thickness.
"""
from __future__ import annotations

from functools import lru_cache

from . import reference as ref

CODES = ref.RULES / "04_Codes_Checklist.md"
MANHOLE_SIZES = (500, 600, 750, 900)
CHECK_PLATE_TOLERANCE = 0.3   # API 650 4.2.1.2.3 underrun allowance (mm)


@lru_cache
def _text() -> str:
    return CODES.read_text(encoding="utf-8")


@lru_cache
def _range_table(heading: str) -> list[tuple[float, float, str]]:
    rows = ref._tables(_text(), heading)
    return [(float(r[0]), float(r[1]), r[2]) for r in rows[1:]]


def min_shell_t(D_m: float) -> float:
    for lo, hi, t in _range_table(r"A1\. Minimum shell thickness"):
        if lo <= D_m < hi or (hi >= 999 and D_m >= lo):
            return float(t)
    raise ref.ReferenceError_(f"D={D_m} m outside table 5.6.1.1")


def min_lowest_course_t(D_m: float) -> float:
    """5.6.1.1 note 4."""
    base = min_shell_t(D_m)
    if 3.2 < D_m < 15:
        return max(base, 6.0)
    return base


def appendix_a_t(D_m: float, H_m: float, G: float = 1.0, E: float = 0.85, CA_mm: float = 0.0) -> float:
    """A.4.1, valid only when all shell courses <= 13 mm (5.6.2.3)."""
    if E not in (0.85, 0.70):
        raise ValueError("Appendix A joint efficiency must be 0.85 or 0.70")
    G = max(G, 1.0)
    return 4.9 * D_m * (H_m - 0.3) * G / (E * 145) + CA_mm


def top_angle(D_m: float) -> str:
    for lo, hi, angle in _range_table(r"A4\. Top angle"):
        if (lo < D_m <= hi) or (lo == 0 and D_m <= hi) or (hi >= 999 and D_m > lo):
            return angle
    raise ref.ReferenceError_(f"D={D_m} outside top-angle table")


@lru_cache
def _manhole_rows() -> list[list[float]]:
    rows = ref._tables(_text(), r"A5\. Shell manhole cover")
    return [[float(x) for x in r] for r in rows[1:]]


def manhole_cover(H_m: float, size_mm: int, CA_mm: float = 0.0) -> tuple[float, float]:
    """(cover plate tc, bolting flange tf) in mm, Table 5-3a, + corrosion allowance."""
    if size_mm not in MANHOLE_SIZES:
        raise ref.ReferenceError_(f"Manhole {size_mm} mm not in Table 5-3a (500/600/750/900) -> ASK")
    i = MANHOLE_SIZES.index(size_mm)
    for row in _manhole_rows():
        if row[0] >= H_m:
            return row[1 + i] + CA_mm, row[5 + i] + CA_mm
    raise ref.ReferenceError_(f"Design liquid level {H_m} m above Table 5-3a range -> ASK")


@lru_cache
def _neck_rows() -> list[list[float]]:
    rows = ref._tables(_text(), r"A6\. Shell manhole neck")
    return [[float(x) for x in r] for r in rows[1:]]


def manhole_neck_min(shell_t_mm: float, size_mm: int) -> float:
    """Table 5-4a: first row with shell t >= given (conservative)."""
    i = MANHOLE_SIZES.index(size_mm)
    for row in _neck_rows():
        if row[0] >= shell_t_mm:
            return row[1 + i]
    raise ref.ReferenceError_(f"Shell {shell_t_mm} mm above Table 5-4a -> ASK")


def cover_needs_davit(cover_kg: float) -> bool:
    """5.8.3.5: covers heavier than 34 kg need a hinge or davit (plus 2 handles always)."""
    return cover_kg > 34


def check_tank(tank: dict) -> list[dict]:
    """Return a list of findings {check, required, drawing, result, clause}.

    tank = {"D_m", "H_m", "G", "E", "CA_mm", "shell_courses_mm": [...bottom first],
            "bottom_t_mm", "roof_t_mm", "top_angle", "manholes": [{"size_mm", "cover_t_mm", "flange_t_mm", "neck_t_mm", "shell_t_mm", "handles"}]}
    """
    f: list[dict] = []

    def add(check, required, drawing, ok, clause):
        f.append({"check": check, "required": required, "drawing": drawing,
                  "result": "PASS" if ok else "QUESTION", "clause": clause})

    D, H = tank["D_m"], tank.get("H_m")
    CA = tank.get("CA_mm", 0.0)
    courses = tank.get("shell_courses_mm", [])
    if courses:
        tmin = min_shell_t(D)
        for n, t in enumerate(courses, 1):
            req = min_lowest_course_t(D) if n == 1 else tmin
            add(f"Shell course {n} minimum", req, t, t + CHECK_PLATE_TOLERANCE >= req, "5.6.1.1")
        if H and max(courses) <= 13:
            t_req = appendix_a_t(D, H, tank.get("G", 1.0), tank.get("E", 0.85), CA)
            add("Bottom course vs Appendix A formula", round(t_req, 2), courses[0],
                courses[0] + CHECK_PLATE_TOLERANCE >= t_req, "A.4.1 (indicative; Appendix A must be the chosen basis)")
        elif H:
            add("Shell design method", "1-foot / VDM with Table 5-2a", "n/a", False, "5.6.3 – engineer to confirm")
    if "bottom_t_mm" in tank:
        add("Bottom plate minimum (excl. CA)", 6 + CA, tank["bottom_t_mm"], tank["bottom_t_mm"] >= 6 + CA, "5.4.1")
    if "roof_t_mm" in tank:
        add("Roof plate minimum", 5 + CA, tank["roof_t_mm"], tank["roof_t_mm"] >= 5, "5.10.2.2")
    if "top_angle" in tank:
        req = top_angle(D)
        add("Top angle minimum", req, tank["top_angle"], _angle_ge(tank["top_angle"], req), "5.1.5.9 e")
    for i, mh in enumerate(tank.get("manholes", []), 1):
        tc, tf = manhole_cover(H, mh["size_mm"], CA)
        add(f"Manhole {i} cover plate", tc, mh.get("cover_t_mm"), (mh.get("cover_t_mm") or 0) >= tc, "Table 5-3a")
        add(f"Manhole {i} bolting flange", tf, mh.get("flange_t_mm"), (mh.get("flange_t_mm") or 0) >= tf, "Table 5-3a")
        if "neck_t_mm" in mh and "shell_t_mm" in mh:
            nmin = manhole_neck_min(mh["shell_t_mm"], mh["size_mm"])
            add(f"Manhole {i} neck", nmin, mh["neck_t_mm"], mh["neck_t_mm"] >= nmin, "Table 5-4a")
        add(f"Manhole {i} handles", 2, mh.get("handles", 0), mh.get("handles", 0) >= 2, "5.8.3.5 / rule 9")
    return f


def _angle_ge(given: str, required: str) -> bool:
    import re
    g = [float(x) for x in re.findall(r"[\d.]+", given)]
    r = [float(x) for x in re.findall(r"[\d.]+", required)]
    return len(g) == 3 and g[0] >= r[0] and g[2] >= r[2]
