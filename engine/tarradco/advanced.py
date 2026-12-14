"""Optional optimisers (added 30/11/2026, owner approved):
- exact_bars: OR-Tools CP-SAT 1D cutting on mixed 6 m / 12 m stock (minimum bought length,
  then fewest 12 m bars). Falls back to optimize.bars if OR-Tools is missing.
- true_shape_length: spyrrow (sparrow, KU Leuven) true-shape strip nesting for round /
  irregular parts (discs, rings without centre use, arms, triangles). Returns the strip
  length needed on a sheet of given width; compare with optimize.fits (rectangles).
Use: rectangles stay on optimize.best_buy; when a thickness has round/irregular parts,
check whether true-shape nesting saves a sheet or a cut-piece step and use it if so."""
import math
from .optimize import bars as ffd_bars

def exact_bars(pieces, stocks=(6000, 12000), kerf=5, limit=20):
    try:
        from ortools.sat.python import cp_model
    except ImportError:
        return ffd_bars(pieces, kerf)
    n = len(pieces); B = n
    m = cp_model.CpModel()
    x = {(i, b): m.NewBoolVar('') for i in range(n) for b in range(B)}
    y = {(b, s): m.NewBoolVar('') for b in range(B) for s in stocks}
    for i in range(n):
        m.AddExactlyOne(x[i, b] for b in range(B))
    for b in range(B):
        m.AddAtMostOne(y[b, s] for s in stocks)
        m.Add(sum((pieces[i] + kerf) * x[i, b] for i in range(n)) <= sum(s * y[b, s] for s in stocks))
        if b:
            m.Add(sum(y[b, s] for s in stocks) <= sum(y[b - 1, s] for s in stocks))
    big = max(stocks)
    m.Minimize(sum(s * y[b, s] for b in range(B) for s in stocks) * 100 + sum(y[b, big] for b in range(B)))
    sv = cp_model.CpSolver(); sv.parameters.max_time_in_seconds = limit; sv.parameters.num_workers = 8
    st = sv.Solve(m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return ffd_bars(pieces, kerf)
    out = {s: 0 for s in stocks}; plan = []
    for b in range(B):
        for s in stocks:
            if sv.Value(y[b, s]):
                out[s] += 1; plan.append([pieces[i] for i in range(n) if sv.Value(x[i, b])])
    ffd_out, ffd_plan = ffd_bars(pieces, kerf)
    if sum(k * v for k, v in ffd_out.items()) < sum(k * v for k, v in out.items()):
        return ffd_out, ffd_plan
    return out, plan

def circle(d, n=48):
    return [(d / 2 * math.cos(2 * math.pi * k / n) + d / 2, d / 2 * math.sin(2 * math.pi * k / n) + d / 2) for k in range(n)]

def true_shape_length(items, width, edge=10, gap=10, seconds=30, seed=1):
    """items: list of (polygon [(x,y)...], qty). Returns (strip length incl. both edges, solution)."""
    import spyrrow
    its = [spyrrow.Item(f'i{k}', shape, demand=q, allowed_orientations=[0, 90, 180, 270])
           for k, (shape, q) in enumerate(items)]
    inst = spyrrow.StripPackingInstance('tarradco', width - 2 * edge, its)
    cfg = spyrrow.StripPackingConfig(total_computation_time=seconds, min_items_separation=gap,
                                     early_termination=True, seed=seed)
    sol = inst.solve(cfg)
    return sol.width + 2 * edge, sol
