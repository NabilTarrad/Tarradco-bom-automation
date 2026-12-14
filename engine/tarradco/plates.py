"""Rectangular plate parts -> whole stock sheets per thickness.

Conservative shelf nesting (first-fit decreasing height, rotation allowed),
gap = kerf between parts, edge trim on all sides. It never under-buys versus
a real nesting program; the QA reviewer may propose a tighter manual nest.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import reference as ref


@dataclass
class Shelf:
    y: float
    height: float
    x_used: float = 0.0


@dataclass
class Sheet:
    W: float
    L: float
    shelves: list[Shelf] = field(default_factory=list)
    parts: list[tuple[float, float]] = field(default_factory=list)


class PartTooBig(ValueError):
    pass


def _try_place(sheet: Sheet, w: float, h: float, gap: float, edge: float) -> bool:
    usable_w = sheet.L - 2 * edge          # shelves run along the long side
    usable_h = sheet.W - 2 * edge
    for orient in ((w, h), (h, w)):
        pw, ph = orient
        for shelf in sheet.shelves:
            if ph <= shelf.height and shelf.x_used + (gap if shelf.x_used else 0) + pw <= usable_w:
                shelf.x_used += (gap if shelf.x_used else 0) + pw
                sheet.parts.append((pw, ph))
                return True
    for orient in ((w, h), (h, w)):
        pw, ph = orient
        top = sum(s.height for s in sheet.shelves) + gap * len(sheet.shelves)
        if pw <= usable_w and top + ph <= usable_h:
            sheet.shelves.append(Shelf(top, ph, pw))
            sheet.parts.append((pw, ph))
            return True
    return False


def nest(parts: list[tuple[float, float]], sheet_size: tuple[int, int], gap=10, edge=10) -> list[Sheet]:
    W, L = sheet_size
    sheets: list[Sheet] = []
    # tallest-first; orient each part with its long side along the sheet length
    norm = sorted(((max(a, b), min(a, b)) for a, b in parts), key=lambda p: (p[1], p[0]), reverse=True)
    for long_side, short_side in norm:
        if not ((long_side <= L - 2 * edge and short_side <= W - 2 * edge)):
            raise PartTooBig(f"Part {long_side:g}x{short_side:g} does not fit sheet {W}x{L}")
        for s in sheets:
            if _try_place(s, long_side, short_side, gap, edge):
                break
        else:
            s = Sheet(W, L)
            _try_place(s, long_side, short_side, gap, edge)
            sheets.append(s)
    return sheets


@dataclass
class PlateBuy:
    t_mm: float
    sheet: tuple[int, int]
    sheets: int
    sheet_kg: float
    net_kg: float

    @property
    def total_kg(self) -> float:
        return self.sheets * self.sheet_kg


def buy_plates(t_mm: float, parts: list[tuple[float, float]], gap=10, edge=10,
               allowed: list[tuple[int, int]] | None = None) -> PlateBuy:
    """Cheapest single sheet size (lowest purchased kg) for all parts of one thickness."""
    candidates = allowed or ref.sheets_for_thickness(t_mm)
    net = sum(ref.plate_kg(a, b, t_mm) for a, b in parts)
    best = None
    errors = []
    for size in candidates:
        try:
            n = len(nest(parts, size, gap, edge))
        except PartTooBig as e:
            errors.append(str(e))
            continue
        kg = ref.plate_kg(size[1], size[0], t_mm)
        cand = PlateBuy(t_mm, size, n, kg, net)
        if best is None or cand.total_kg < best.total_kg - 1e-9:
            best = cand
    if best is None:
        raise PartTooBig(f"No trader sheet fits all {t_mm:g} mm parts ({errors[-1]}) -> mill CTL / imported? ASK")
    return best
