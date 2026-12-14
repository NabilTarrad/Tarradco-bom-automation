"""Cost optimiser: buy the least steel that still makes every part correctly.

- MaxRects nesting (best-short-side-fit) with 90 deg rotation, gap between parts,
  trim at the sheet edge.
- Tries every allowed stock size for a thickness, and mixes (N big sheets + one
  smaller sheet or trader cut piece for the remainder); returns the lightest buy.
- Bars: first-fit-decreasing on 12 m, then any bar whose cuts fit in 6 m is
  bought as 6 m.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from itertools import product

DENSITY = 7.85  # kg / (m2 * mm)

# trader stock sheets (mm); thin plates
# Sheet availability confirmed by the purchasing department (local market)
ALL_SIZES = [(1000, 2000), (1220, 2440), (1250, 2500), (1500, 3000), (1250, 4000), (1500, 6000)]
def stock_for(t):
    if t <= 5:
        return [(1250, 2500), (1500, 6000)]
    if t <= 14:
        return [(1500, 3000), (1500, 6000)]
    return list(ALL_SIZES)
STOCK = ALL_SIZES  # kept for imports; use stock_for(t)
IMPORTED = [(2000, 6000)]  # imported (purchasing 29/11/2026): only if allow_imported=True
CUT_PIECE_MIN_T = 15  # purchasing: trader cuts 'any piece'; confirmed for thick plate  # traders cut pieces from 1500x6000 for thick plate (L8, engineer T4)


def cut_pieces():
    """Trader cut pieces for thick plate: width 1000/1500, length in 500 mm steps."""
    out = []
    for w in (1000, 1500):
        for L in range(500, 6001, 500):
            if L >= w or w == 1000:
                out.append((w, L))
    return out


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass
class Bin:
    W: float
    L: float
    free: list = field(default_factory=list)
    placed: list = field(default_factory=list)  # (x, y, w, h, part_index)

    def __post_init__(self):
        if not self.free:
            self.free = [Rect(0, 0, self.W, self.L)]

    def insert(self, w, h, idx):
        best = None
        for r in self.free:
            for (pw, ph, rot) in ((w, h, False), (h, w, True)):
                if pw <= r.w + 1e-6 and ph <= r.h + 1e-6:
                    short = min(r.w - pw, r.h - ph)
                    longs = max(r.w - pw, r.h - ph)
                    key = (short, longs)
                    if best is None or key < best[0]:
                        best = (key, r.x, r.y, pw, ph)
        if best is None:
            return False
        _, x, y, pw, ph = best
        self.placed.append((x, y, pw, ph, idx))
        self._split(Rect(x, y, pw, ph))
        return True

    def _split(self, u):
        new = []
        for r in self.free:
            if u.x >= r.x + r.w or u.x + u.w <= r.x or u.y >= r.y + r.h or u.y + u.h <= r.y:
                new.append(r)
                continue
            if u.x > r.x:
                new.append(Rect(r.x, r.y, u.x - r.x, r.h))
            if u.x + u.w < r.x + r.w:
                new.append(Rect(u.x + u.w, r.y, r.x + r.w - u.x - u.w, r.h))
            if u.y > r.y:
                new.append(Rect(r.x, r.y, r.w, u.y - r.y))
            if u.y + u.h < r.y + r.h:
                new.append(Rect(r.x, u.y + u.h, r.w, r.y + r.h - u.y - u.h))
        # prune contained
        pr = []
        for i, a in enumerate(new):
            if a.w <= 0 or a.h <= 0:
                continue
            if any(j != i and a.x >= b.x and a.y >= b.y and a.x + a.w <= b.x + b.w and a.y + a.h <= b.y + b.h
                   and (j < i or (a.x, a.y, a.w, a.h) != (b.x, b.y, b.w, b.h)) for j, b in enumerate(new)):
                continue
            pr.append(a)
        self.free = pr


def _prep(parts, gap):
    # each part grows by gap (half each side -> gap between neighbours)
    return sorted([(max(a, b) + gap, min(a, b) + gap, i) for i, (a, b) in enumerate(parts)], reverse=True)


def fits(parts, sheet, gap=5, edge=10):
    """Return (ok, leftover_parts) for one sheet."""
    W, L = sheet[0] - 2 * edge + gap, sheet[1] - 2 * edge + gap
    b = Bin(W, L)
    left = []
    for w, h, i in _prep(parts, gap):
        if not b.insert(w, h, i):
            left.append(parts[i])
    return len(left) == 0, left, b


def nest_on(parts, sheet, gap=5, edge=10, limit=200):
    """Fill sheets of one size until all parts placed. Returns list of bins or None."""
    rest, bins = list(parts), []
    while rest and len(bins) < limit:
        ok, left, b = fits(rest, sheet, gap, edge)
        if len(left) == len(rest):
            return None  # a part never fits
        bins.append(b)
        rest = left
    return bins


def kg(sheet, t):
    return sheet[0] * sheet[1] * t * DENSITY / 1e6


def best_buy(t, parts, gap=5, edge=10, allow_imported=False, tol=0.02):
    """Practical lightest purchase for one thickness.
    Collect every single-size and mixed option, then among options within `tol`
    (2 %) of the lightest pick the one with the fewest sheets (less handling and
    fewer laser set-ups), then standard sheets over cut pieces.
    Returns dict(lines=[(W,L,qty)], kg, net_kg)."""
    net = sum(a * b for a, b in parts) * t * DENSITY / 1e6
    std = stock_for(t)
    cands = std + (IMPORTED if allow_imported else []) + (cut_pieces() if t >= CUT_PIECE_MIN_T else [])
    cands = sorted(set(cands), key=lambda s: s[0] * s[1])
    opts = []
    for s in cands:
        bins = nest_on(parts, s, gap, edge)
        if bins is None:
            continue
        opts.append([(s[0], s[1], len(bins))])
        if len(bins) >= 2:
            rest = list(parts)
            for _ in range(len(bins) - 1):
                ok, rest, _b = fits(rest, s, gap, edge)
            for small in cands:
                if small[0] * small[1] >= s[0] * s[1]:
                    continue
                if fits(rest, small, gap, edge)[0]:
                    opts.append([(s[0], s[1], len(bins) - 1), (small[0], small[1], 1)])
                    break
    W = lambda o: sum(q * kg((a, b), t) for a, b, q in o)
    lightest = min(W(o) for o in opts)
    ok = [o for o in opts if W(o) <= lightest * (1 + tol)]
    ok.sort(key=lambda o: (sum(q for _, _, q in o), sum(1 for a, b, _ in o if (a, b) not in std), W(o)))
    best = {"lines": ok[0], "kg": W(ok[0]), "net_kg": net, "lightest_kg": lightest}
    return best


def _ffd(pieces, L, kerf):
    plan = []
    for p in sorted(pieces, reverse=True):
        for b in plan:
            if sum(b) + kerf * (len(b) + 1) + p <= L:
                b.append(p)
                break
        else:
            plan.append([p])
    return plan


def bars(pieces, kerf=5):
    """FFD on 12 m; bars whose cuts fit 6 m are bought as 6 m. If an all-6 m plan buys
    no more total length than the 12 m plan, the 6 m plan wins (easier handling/transport,
    T7 lesson). Returns {6000:n,12000:n}, plan."""
    plan = _ffd(pieces, 12000, kerf)
    out = {6000: 0, 12000: 0}
    for b in plan:
        out[6000 if sum(b) + kerf * len(b) <= 6000 else 12000] += 1
    if max(pieces) + kerf <= 6000:
        p6 = _ffd(pieces, 6000, kerf)
        if len(p6) * 6000 <= out[6000] * 6000 + out[12000] * 12000:
            return {6000: len(p6), 12000: 0}, p6
    return out, plan
