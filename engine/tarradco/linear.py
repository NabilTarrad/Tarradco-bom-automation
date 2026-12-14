"""Pipes, sections and bars -> whole stock lengths (6 m or 12 m), no leftovers credited.

First-fit decreasing cutting plan with a saw/plasma kerf per cut.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Bar:
    length: float
    cuts: list[float] = field(default_factory=list)

    def used(self, kerf: float) -> float:
        return sum(self.cuts) + kerf * len(self.cuts)

    def free(self, kerf: float) -> float:
        return self.length - self.used(kerf)


class PieceTooLong(ValueError):
    pass


def cutting_plan(pieces_mm: list[float], stock_mm: float, kerf_mm: float = 10) -> list[Bar]:
    for p in pieces_mm:
        if p > stock_mm:
            raise PieceTooLong(f"Piece {p:g} mm is longer than stock {stock_mm:g} mm -> splice? ASK")
    bars: list[Bar] = []
    for p in sorted(pieces_mm, reverse=True):
        for bar in bars:
            # free() already reserves one kerf after every existing cut
            if bar.free(kerf_mm) >= p:
                bar.cuts.append(p)
                break
        else:
            bars.append(Bar(stock_mm, [p]))
    return bars


def bars_needed(pieces_mm: list[float], stock_mm: float, kerf_mm: float = 10) -> int:
    return len(cutting_plan(pieces_mm, stock_mm, kerf_mm))
