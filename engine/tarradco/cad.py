"""TARRADCO drawing generator: drawing request -> AutoCAD DXF, AutoLISP and SVG preview.

One geometry list feeds all three outputs, so the DXF, the LSP and the preview always match.

Rules followed (TARRADCO Drafting Standard / Drawing Request Template):
- mm, model space 1:1. Layers T-GEOM / T-HIDDEN / T-CENTER / T-DIM / T-TEXT / T-CUT. Nothing on layer 0.
- STOP & ASK: a missing required value is never guessed -> ``StopAndAsk`` with the list of what is missing.
- No standard dimension is invented: nozzle stubs are drawn with the OD the engineer gives,
  otherwise as a 30 mm schematic stub marked "OD TBC".
- Every drawing is signed "DRAWN BY: NABIL TARRAD   DATE: YYYY-MM-DD".
- CNC outlines are one closed polyline on T-CUT; parts are checked against the 2500 x 12000 bed.
- Weights use the company formula (rules/01): plate kg = L(m) x B(m) x t(mm) x 7.85.
"""
from __future__ import annotations

import math
import re
from datetime import date

SIGNATURE = "NABIL TARRAD"
CNC_BED = (2500.0, 12000.0)
PART_TYPES = {"PLATE": "Plate / CNC part", "VTANK": "Vertical cylindrical tank"}
ISSUES = ["PRELIMINARY", "FOR APPROVAL", "FOR FABRICATION"]
SCALES = [1, 2, 5, 10, 20, 25, 50, 100]
SCHEMATIC_OD = 30.0
STEEL = 7.85                                   # rules/01: kg = m x m x mm x 7.85

LAYERS = {  # name: (ACI colour, linetype, lineweight in 1/100 mm)
    "T-GEOM": (7, "Continuous", 50), "T-HIDDEN": (2, "HIDDEN", 25), "T-CENTER": (1, "CENTER", 18),
    "T-DIM": (4, "Continuous", 18), "T-TEXT": (3, "Continuous", 25), "T-CUT": (5, "Continuous", 35),
}


class StopAndAsk(Exception):
    """Raised with a list of problems; the drawing is not made until they are answered."""

    def __init__(self, problems: list[str]):
        super().__init__("\n- ".join(["STOP & ASK"] + problems))
        self.problems = problems


# ============================================================ validation
def _num(d: dict, key: str, problems: list, label: str, *, minimum: float = 0.0, required=True, allow_zero=False):
    v = d.get(key)
    if v in (None, ""):
        if required:
            problems.append(f"{label} is missing")
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        problems.append(f"{label} is not a number: {v!r}")
        return None
    if v < minimum or (v == minimum and not allow_zero and minimum == 0.0):
        problems.append(f"{label} must be > {minimum:g} (got {v:g})")
        return None
    return v


def validate(req: dict) -> dict:
    """Return a clean request (numbers as float). Raise StopAndAsk listing every problem."""
    p: list[str] = []
    r = dict(req)
    pt = str(r.get("part_type", "")).upper()
    if pt not in PART_TYPES:
        p.append("Part type must be PLATE or VTANK")
    r["part_type"] = pt
    for k, label in (("mark", "Part mark"), ("material", "Material grade"), ("standard", "Standard (write 'none' if none)")):
        if not str(r.get(k, "")).strip():
            p.append(f"{label} is missing")
    r["qty"] = _num(r, "qty", p, "Quantity", minimum=1, allow_zero=True) or 1
    r["issue"] = r.get("issue") if r.get("issue") in ISSUES else "PRELIMINARY"
    r["date"] = r.get("date") or f"{date.today():%Y-%m-%d}"
    if pt == "PLATE":
        _val_plate(r, p)
    elif pt == "VTANK":
        _val_tank(r, p)
    if p:
        raise StopAndAsk(p)
    return r


def _val_plate(r: dict, p: list) -> None:
    pl = dict(r.get("plate") or {})
    L = _num(pl, "length_mm", p, "Plate length L")
    W = _num(pl, "width_mm", p, "Plate width W")
    _num(pl, "t_mm", p, "Plate thickness t")
    rc = _num(pl, "corner_r_mm", p, "Corner radius", required=False, allow_zero=True) or 0.0
    if L and W and rc > min(L, W) / 2:
        p.append(f"Corner radius {rc:g} is larger than half the short side ({min(L, W) / 2:g})")
    holes = []
    for i, h in enumerate(pl.get("holes") or [], 1):
        if not any(h.get(k) not in (None, "") for k in ("d_mm", "x_mm", "y_mm")):
            continue                                           # empty row in the form
        d = _num(h, "d_mm", p, f"Hole {i} diameter")
        x = _num(h, "x_mm", p, f"Hole {i} X", allow_zero=True)
        y = _num(h, "y_mm", p, f"Hole {i} Y", allow_zero=True)
        if None in (d, x, y):
            continue
        if L and W and (x - d / 2 <= 0 or y - d / 2 <= 0 or x + d / 2 >= L or y + d / 2 >= W):
            p.append(f"Hole {i} (D{d:g} at {x:g},{y:g}) is outside the plate or cuts its edge")
        holes.append({"d_mm": d, "x_mm": x, "y_mm": y})
    pl.update({"length_mm": L, "width_mm": W, "corner_r_mm": rc, "holes": holes})
    pl["t_mm"] = float(pl["t_mm"]) if pl.get("t_mm") not in (None, "") else None
    r["plate"] = pl
    r.setdefault("origin", "Bottom-left corner of the plate")


def _val_tank(r: dict, p: list) -> None:
    tk = dict(r.get("tank") or {})
    ID = _num(tk, "id_mm", p, "Shell inside diameter")
    H = _num(tk, "height_mm", p, "Shell height")
    ts = _num(tk, "t_shell_mm", p, "Shell thickness")
    tb = _num(tk, "t_bottom_mm", p, "Bottom plate thickness")
    tt = _num(tk, "t_top_mm", p, "Top plate thickness")
    ov = _num(tk, "top_overhang_mm", p, "Top plate overhang", required=False, allow_zero=True) or 0.0
    hd = _num(tk, "hatch_d_mm", p, "Hatch opening diameter", required=False) or 0.0
    pr = _num(tk, "pressure_bar", p, "Design pressure", required=False, allow_zero=True) or 0.0
    if ID and hd and hd >= ID:
        p.append(f"Hatch opening D{hd:g} must be smaller than the shell ID {ID:g}")
    nozzles = []
    for i, n in enumerate(tk.get("nozzles") or [], 1):
        if not any(n.get(k) not in (None, "") for k in ("mark", "angle_deg", "elev_mm")):
            continue
        mark = str(n.get("mark") or f"N{i}").strip()
        a = _num(n, "angle_deg", p, f"Nozzle {mark} angle", allow_zero=True)
        e = _num(n, "elev_mm", p, f"Nozzle {mark} elevation", allow_zero=True)
        od = _num(n, "od_mm", p, f"Nozzle {mark} OD", required=False)
        pj = _num(n, "proj_mm", p, f"Nozzle {mark} projection", required=False) or 60.0
        if not str(n.get("size", "")).strip():
            p.append(f"Nozzle {mark} size is missing (e.g. DN25 or 1\")")
        if e is not None and H and not (0 < e < H):
            p.append(f"Nozzle {mark} elevation {e:g} is outside the shell (0..{H:g})")
        nozzles.append({"mark": mark, "service": str(n.get("service", "")).strip(), "size": str(n.get("size", "")).strip(),
                        "angle_deg": (a or 0.0) % 360, "elev_mm": e, "od_mm": od, "proj_mm": pj})
    legs = None
    lg = tk.get("legs") or {}
    if any(lg.get(k) not in (None, "") for k in ("count", "size_mm", "height_mm")):
        c = _num(lg, "count", p, "Number of legs", minimum=3, allow_zero=True)
        s = _num(lg, "size_mm", p, "Leg tube size")
        h = _num(lg, "height_mm", p, "Leg height below the bottom")
        u = _num(lg, "attach_mm", p, "Leg length welded on the shell", required=False) or 150.0
        st = _num(lg, "start_deg", p, "First leg angle", required=False, allow_zero=True)
        bp = _num(lg, "base_plate_mm", p, "Base plate size", required=False) or 0.0
        bt = _num(lg, "base_plate_t_mm", p, "Base plate thickness", required=False) or 0.0
        if bp and not bt:
            p.append("Base plate thickness is missing")
        if bp and s and bp < s:
            p.append("Base plate is smaller than the leg tube")
        legs = {"count": int(c or 0), "size_mm": s, "height_mm": h, "attach_mm": u,
                "start_deg": 90.0 if st is None else st, "base_plate_mm": bp, "base_plate_t_mm": bt}
    tk.update({"id_mm": ID, "height_mm": H, "t_shell_mm": ts, "t_bottom_mm": tb, "t_top_mm": tt,
               "top_overhang_mm": ov, "hatch_d_mm": hd, "pressure_bar": pr, "nozzles": nozzles, "legs": legs})
    r["tank"] = tk
    r.setdefault("origin", "Centre of bottom plate, outside face")


# ============================================================ geometry
class Geo:
    """Collects drawing primitives. Points are (x, y) tuples in mm."""

    def __init__(self, scale: int):
        self.scale = scale
        self.items: list[dict] = []

    def pl(self, layer, pts, closed=False, bulges=None):
        self.items.append({"t": "pl", "layer": layer, "pts": [tuple(map(float, q)) for q in pts],
                           "closed": closed, "bulges": bulges or [0.0] * len(pts)})

    def ln(self, layer, a, b):
        self.items.append({"t": "ln", "layer": layer, "a": tuple(map(float, a)), "b": tuple(map(float, b))})

    def ci(self, layer, c, r):
        self.items.append({"t": "ci", "layer": layer, "c": tuple(map(float, c)), "r": float(r)})

    def tx(self, p, h_paper, s, layer="T-TEXT"):
        self.items.append({"t": "tx", "layer": layer, "p": tuple(map(float, p)), "h": h_paper * self.scale, "s": s})

    def dim(self, a, b, base, orient):
        """Linear dimension a-b, dimension line through `base`, orient 'H' or 'V'."""
        a, b, base = (tuple(map(float, q)) for q in (a, b, base))
        val = abs(b[0] - a[0]) if orient == "H" else abs(b[1] - a[1])
        self.items.append({"t": "dim", "layer": "T-DIM", "a": a, "b": b, "base": base, "o": orient, "val": val})

    def bbox(self):
        xs, ys = [], []
        for it in self.items:
            for k in ("pts",):
                for q in it.get(k, []):
                    xs.append(q[0]); ys.append(q[1])
            for k in ("a", "b", "p", "base"):
                if k in it:
                    xs.append(it[k][0]); ys.append(it[k][1])
            if it["t"] == "ci":
                xs += [it["c"][0] - it["r"], it["c"][0] + it["r"]]
                ys += [it["c"][1] - it["r"], it["c"][1] + it["r"]]
            if it["t"] == "tx":
                xs.append(it["p"][0] + 0.62 * it["h"] * len(it["s"]))
                ys.append(it["p"][1] + it["h"])
        return min(xs), min(ys), max(xs), max(ys)


def pick_scale(extent_mm: float, sheet_mm: float = 260.0) -> int:
    for s in SCALES:
        if extent_mm / s <= sheet_mm:
            return s
    return SCALES[-1]


def build(req: dict) -> dict:
    """Validate and build geometry. Returns {req, geo, calcs, warnings, scale}."""
    r = validate(req)
    if r["part_type"] == "PLATE":
        return _build_plate(r)
    return _build_tank(r)


# ------------------------------------------------------------ plate
def _round_rect(L, W, rc):
    if rc <= 0:
        return [(0, 0), (L, 0), (L, W), (0, W)], [0.0] * 4
    b = math.tan(math.radians(22.5))            # bulge of a 90 deg arc, counter-clockwise
    pts = [(rc, 0), (L - rc, 0), (L, rc), (L, W - rc), (L - rc, W), (rc, W), (0, W - rc), (0, rc)]
    bul = [0.0, b, 0.0, b, 0.0, b, 0.0, b]
    return pts, bul


def _build_plate(r):
    pl = r["plate"]
    L, W, t, rc = pl["length_mm"], pl["width_mm"], pl["t_mm"], pl["corner_r_mm"]
    s = pick_scale(max(L, W) * 1.35)
    g = Geo(s)
    pts, bul = _round_rect(L, W, rc)
    g.pl("T-CUT", pts, True, bul)
    for h in pl["holes"]:
        g.ci("T-CUT", (h["x_mm"], h["y_mm"]), h["d_mm"] / 2)
        e = h["d_mm"] / 2 + 3 * s
        g.ln("T-CENTER", (h["x_mm"] - e, h["y_mm"]), (h["x_mm"] + e, h["y_mm"]))
        g.ln("T-CENTER", (h["x_mm"], h["y_mm"] - e), (h["x_mm"], h["y_mm"] + e))
    off = 10 * s
    step = 0.8 * off
    # baseline dimensions from the datum 0,0 (CNC rule: no tolerance stack-up), one per distinct X / Y
    xs = sorted({h["x_mm"] for h in pl["holes"]})[:8]
    ys = sorted({h["y_mm"] for h in pl["holes"]})[:8]
    for i, x in enumerate(xs):
        g.dim((0, 0), (x, min(h["y_mm"] for h in pl["holes"] if h["x_mm"] == x)), (x / 2, -off - i * step), "H")
    for i, y in enumerate(ys):
        g.dim((0, 0), (min(h["x_mm"] for h in pl["holes"] if h["y_mm"] == y), y), (-off - i * step, y / 2), "V")
    g.dim((0, 0), (L, 0), (L / 2, -off - len(xs) * step - (0 if not xs else 0.4 * off)), "H")
    g.dim((L, 0), (L, W), (L + off, W / 2), "V")
    # hole callouts grouped by diameter
    groups: dict[float, int] = {}
    for h in pl["holes"]:
        groups[h["d_mm"]] = groups.get(h["d_mm"], 0) + 1
    gross = L / 1000 * W / 1000 * t * STEEL
    holes_area = sum(math.pi * h["d_mm"] ** 2 / 4 for h in pl["holes"])
    corner_area = (4 - math.pi) * rc ** 2
    net = (L * W - holes_area - corner_area) / 1e6 * t * STEEL
    calcs = [
        f"Gross weight = L x W x t x 7.85 = {L / 1000:g} m x {W / 1000:g} m x {t:g} mm x 7.85 = {gross:.2f} kg",
        f"Net weight (minus holes and corners) = ({L:g} x {W:g} - {holes_area:.0f} - {corner_area:.0f}) mm2 x {t:g} x 7.85e-6 = {net:.2f} kg",
        f"Total for {r['qty']:g} pcs: gross {gross * r['qty']:.2f} kg, net {net * r['qty']:.2f} kg",
    ]
    warnings = []
    fits = (L <= CNC_BED[1] and W <= CNC_BED[0]) or (L <= CNC_BED[0] and W <= CNC_BED[1])
    if not fits:
        warnings.append(f"Part {L:g} x {W:g} does NOT fit the CNC bed {CNC_BED[0]:g} x {CNC_BED[1]:g}")
    for d, n in groups.items():
        if d < t:
            warnings.append(f"Hole D{d:g} is smaller than the plate thickness {t:g} - check the cutting process")
    # text
    ty = W + 4 * off
    g.tx((0, ty + 14 * s), 5, f"{r['mark']} - {r.get('title') or 'PLATE'}")
    if groups:
        g.tx((0, ty + 7 * s), 3.5, "  ".join(f"{n} x HOLE D{d:g} THRU" for d, n in sorted(groups.items())))
    g.tx((0, ty), 3.5, f"PL {t:g} THK - {r['material']} - QTY {r['qty']:g}")
    notes = [
        f"ISSUE: {r['issue']}",
        f"ORIGIN 0,0 = {r['origin'].upper()}. DIMENSIONS IN MM.",
        f"MATERIAL {r['material']} - STANDARD {r['standard']}.".upper(),
        f"WEIGHT: GROSS {gross:.2f} KG / NET {net:.2f} KG EACH.",
        "CUT PATH ON LAYER T-CUT (ONE CLOSED POLYLINE).",
    ] + [str(n).upper() for n in (r.get("notes") or []) if str(n).strip()]
    _notes_block(g, notes, r, (L + 5 * off, W))
    return {"req": r, "geo": g, "calcs": calcs, "warnings": warnings, "scale": s}


# ------------------------------------------------------------ tank
def _build_tank(r):
    tk = r["tank"]
    ID, H, ts, tb, tt = tk["id_mm"], tk["height_mm"], tk["t_shell_mm"], tk["t_bottom_mm"], tk["t_top_mm"]
    Ri, Ro = ID / 2, ID / 2 + ts
    Rtp = Ro + tk["top_overhang_mm"]
    lg = tk["legs"]
    lh = lg["height_mm"] + (lg["base_plate_t_mm"] if lg and lg["base_plate_mm"] else 0) if lg else 0.0
    s = pick_scale(max(2 * Rtp, H + lh) * 2.4, 380)
    g = Geo(s)
    off = 10 * s
    # ---------- front elevation (viewer at -Y; plan angle 0 = +X, 90 = back, 270 = front)
    g.pl("T-GEOM", [(-Ro, H), (-Ro, 0), (Ro, 0), (Ro, H)])
    g.pl("T-GEOM", [(-Rtp, H), (Rtp, H), (Rtp, H + tt), (-Rtp, H + tt)], True)
    g.ln("T-HIDDEN", (-Ri, tb), (-Ri, H))
    g.ln("T-HIDDEN", (Ri, tb), (Ri, H))
    g.ln("T-HIDDEN", (-Ri, tb), (Ri, tb))
    if tk["hatch_d_mm"]:
        hr = tk["hatch_d_mm"] / 2
        g.ln("T-HIDDEN", (-hr, H), (-hr, H + tt))
        g.ln("T-HIDDEN", (hr, H), (hr, H + tt))
    warnings, schematic = [], False
    for n in tk["nozzles"]:
        a = math.radians(n["angle_deg"])
        od = n["od_mm"] or SCHEMATIC_OD
        schematic |= not n["od_mm"]
        e, c, sn = n["elev_mm"], math.cos(a), math.sin(a)
        if abs(c) >= 0.3:                                       # seen from the side
            x1, x2 = Ro * c, (Ro + n["proj_mm"]) * c
            layer = "T-GEOM" if sn <= 0.05 or abs(c) > 0.7 else "T-HIDDEN"
            g.pl(layer, [(x1, e - od / 2), (x2, e - od / 2), (x2, e + od / 2), (x1, e + od / 2)])
            g.ln("T-CENTER", (x1 - 20 * math.copysign(1, c), e), (x2 + 20 * math.copysign(1, c), e))
            g.tx((x2 + (3 * s if c > 0 else -3 * s - 0.62 * 2.5 * s * len(n["mark"])), e + 2 * s), 2.5, n["mark"])
        else:                                                   # front (visible) or back (hidden), end-on
            x = Ro * c
            g.ci("T-GEOM" if sn < 0 else "T-HIDDEN", (x, e), od / 2)
            g.tx((x + od / 2 + 2 * s, e + 2 * s), 2.5, n["mark"])
    if lg:
        n_l, sz, h, u = lg["count"], lg["size_mm"], lg["height_mm"], lg["attach_mm"]
        bp, bt = lg["base_plate_mm"], lg["base_plate_t_mm"]
        for k in range(n_l):
            a = math.radians(lg["start_deg"] + 360.0 * k / n_l)
            xc = (Ro + sz / 2) * math.cos(a)
            front = math.sin(a) <= 1e-6
            top = u if front else 0.0
            if front:
                g.pl("T-GEOM", [(xc - sz / 2, -h), (xc - sz / 2, top), (xc + sz / 2, top), (xc + sz / 2, -h)])
            else:
                g.ln("T-GEOM", (xc - sz / 2, 0), (xc - sz / 2, -h))
                g.ln("T-GEOM", (xc + sz / 2, 0), (xc + sz / 2, -h))
            if bp:
                g.pl("T-GEOM", [(xc - bp / 2, -h - bt), (xc + bp / 2, -h - bt), (xc + bp / 2, -h), (xc - bp / 2, -h)], True)
    g.ln("T-CENTER", (0, -lh - 3 * s), (0, H + tt + 6 * s))
    # dims - elevation
    g.dim((-Ro, 0), (Ro, 0), (0, -lh - 2.5 * off), "H")
    g.dim((-Rtp, H + tt), (Rtp, H + tt), (0, H + tt + 2.5 * off), "H")
    left = [n for n in tk["nozzles"] if math.cos(math.radians(n["angle_deg"])) <= -0.3]
    right = [n for n in tk["nozzles"] if math.cos(math.radians(n["angle_deg"])) >= 0.3]
    for side, group in ((-1, left), (1, right)):
        reach = max([Rtp] + [Ro + n["proj_mm"] for n in group])
        for i, n in enumerate(sorted(group, key=lambda q: q["elev_mm"])):
            xn = (Ro + n["proj_mm"]) * math.cos(math.radians(n["angle_deg"]))
            g.dim((side * Ro, 0), (xn, n["elev_mm"]), (side * (reach + (1.2 + i) * off), n["elev_mm"] / 2), "V")
    xr = max([Rtp] + [Ro + n["proj_mm"] for n in right]) + (len(right) + 1.5) * off
    g.dim((Rtp, H + tt), (Ro, 0), (xr, (H + tt) / 2), "V")
    if lg:
        g.dim((Ro, 0), (Ro + lg["size_mm"], -lh), (xr, -lh / 2), "V")
    g.tx((-Rtp, -lh - 5 * off), 5, "FRONT ELEVATION")
    # ---------- plan (below, first-angle)
    PY = -lh - 7 * off - Rtp - 6 * s
    g.ci("T-GEOM", (0, PY), Rtp)
    g.ci("T-HIDDEN", (0, PY), Ro)
    if tk["hatch_d_mm"]:
        g.ci("T-GEOM", (0, PY), tk["hatch_d_mm"] / 2)
    for n in tk["nozzles"]:
        a = math.radians(n["angle_deg"])
        od = n["od_mm"] or SCHEMATIC_OD
        u_, v_ = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        q = lambda rr, ww: (rr * u_[0] + ww * v_[0], PY + rr * u_[1] + ww * v_[1])
        g.pl("T-HIDDEN", [q(Ro, -od / 2), q(Ro + n["proj_mm"], -od / 2), q(Ro + n["proj_mm"], od / 2), q(Ro, od / 2)])
    by_angle: dict[float, list[str]] = {}
    for n in tk["nozzles"]:
        by_angle.setdefault(n["angle_deg"], []).append(n["mark"])
    for ang, marks in by_angle.items():                    # one label per angle: "N2/N3/N4 180°"
        a = math.radians(ang)
        rr = Ro + max(n["proj_mm"] for n in tk["nozzles"] if n["angle_deg"] == ang) + 6 * s
        lab = "/".join(marks) + f" {ang:g}°"
        x = rr * math.cos(a) - (0.62 * 2.5 * s * len(lab) if math.cos(a) < -0.3 else (0.31 * 2.5 * s * len(lab) if abs(math.cos(a)) <= 0.3 else 0))
        g.tx((x, PY + rr * math.sin(a) - (3.5 * s if math.sin(a) < -0.7 else 0)), 2.5, lab)
    if lg:
        sz = lg["size_mm"]
        for k in range(lg["count"]):
            a = math.radians(lg["start_deg"] + 360.0 * k / lg["count"])
            u_, v_ = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
            rc = Ro + sz / 2
            pts = [(rc * u_[0] + su * sz / 2 * u_[0] + sv * sz / 2 * v_[0],
                    PY + rc * u_[1] + su * sz / 2 * u_[1] + sv * sz / 2 * v_[1]) for su, sv in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
            g.pl("T-HIDDEN", pts, True)
    ext = Rtp + 4 * s
    g.ln("T-CENTER", (-ext, PY), (ext, PY))
    g.ln("T-CENTER", (0, PY - ext), (0, PY + ext))
    for ang, lab in ((0, "0°"), (90, "90°"), (180, "180°"), (270, "270°")):
        if float(ang) in by_angle:
            continue
        a = math.radians(ang)
        g.tx(((ext + 2 * s) * math.cos(a) - (5 * s if ang == 180 else 0), PY + (ext + 2 * s) * math.sin(a) - 1.2 * s), 2.5, lab)
    g.dim((-Rtp, PY), (Rtp, PY), (0, PY - Rtp - 2 * off), "H")
    g.tx((-Rtp, PY - Rtp - 4 * off), 5, "PLAN")
    # ---------- calculations (step by step)
    v_net = math.pi / 4 * (ID / 1000) ** 2 * ((H - tb) / 1000)
    dev = math.pi * (ID + ts)
    w_shell = dev / 1000 * H / 1000 * ts * STEEL
    w_bot = math.pi / 4 * (ID / 1000) ** 2 * tb * STEEL
    w_top = (math.pi / 4 * ((2 * Rtp / 1000) ** 2 - (tk["hatch_d_mm"] / 1000) ** 2)) * tt * STEEL
    calcs = [
        f"Net volume = pi/4 x ID^2 x (H - t_bottom) = pi/4 x {ID / 1000:g}^2 x {(H - tb) / 1000:g} = {v_net:.4f} m3 = {v_net * 1000:.0f} L",
        f"Shell developed length (mean dia) = pi x (ID + t) = pi x ({ID:g} + {ts:g}) = {dev:.1f} mm",
        f"Shell = {dev / 1000:.4f} m x {H / 1000:g} m x {ts:g} mm x 7.85 = {w_shell:.1f} kg",
        f"Bottom = pi/4 x {ID / 1000:g}^2 x {tb:g} x 7.85 = {w_bot:.1f} kg",
        f"Top plate = pi/4 x ({2 * Rtp / 1000:g}^2 - {tk['hatch_d_mm'] / 1000:g}^2) x {tt:g} x 7.85 = {w_top:.1f} kg",
        f"Plates total (without nozzles, legs, hatch) = {w_shell + w_bot + w_top:.1f} kg each",
    ]
    if dev > CNC_BED[1]:
        warnings.append(f"Shell developed length {dev:.0f} mm is longer than 12000 mm - needs more than one plate")
    if H > CNC_BED[0] and dev > CNC_BED[0]:
        warnings.append(f"Shell plate {dev:.0f} x {H:g} is wider than the 2500 mm bed - check plate sizes / seams")
    if tk["pressure_bar"] > 0:
        warnings.append(f"Design pressure {tk['pressure_bar']:g} bar with FLAT top and bottom - flat ends are for atmospheric tanks. "
                        "Check the design code before fabrication.")
    if schematic:
        warnings.append("Some nozzles have no OD - drawn as 30 mm schematic stubs (OD TBC). Give the OD from the pipe table.")
    notes = [
        f"ISSUE: {r['issue']}",
        f"ORIGIN 0,0 = {r['origin'].upper()}. DIMENSIONS IN MM.",
        f"SHELL ID{ID:g} x {ts:g} THK x {H:g}; BOTTOM {tb:g} THK; TOP D{2 * Rtp:g} x {tt:g} THK.",
        f"NET VOLUME {v_net * 1000:.0f} L. PLATES WEIGHT {w_shell + w_bot + w_top:.1f} KG.",
        f"MATERIAL {r['material']} - STANDARD {r['standard']}.".upper(),
        f"DESIGN PRESSURE: {'ATMOSPHERIC' if not tk['pressure_bar'] else str(tk['pressure_bar']) + ' BAR - CHECK CODE'}.",
    ]
    for n in tk["nozzles"]:
        notes.append(f"{n['mark']}: {n['size']} {n['service']} @ {n['angle_deg']:g} DEG, EL.{n['elev_mm']:g}"
                     + ("" if n["od_mm"] else " (OD TBC)"))
    if lg:
        notes.append(f"LEGS: {lg['count']} x {lg['size_mm']:g} SQ. TUBE, {lg['height_mm']:g} BELOW BOTTOM"
                     + (f", BASE PL {lg['base_plate_mm']:g}x{lg['base_plate_mm']:g}x{lg['base_plate_t_mm']:g}" if lg["base_plate_mm"] else ""))
    notes += [str(n).upper() for n in (r.get("notes") or []) if str(n).strip()]
    g.tx((-Rtp, H + tt + 5 * off + 7 * s), 5, f"{r['mark']} - {r.get('title') or 'VERTICAL TANK'}")
    _notes_block(g, notes, r, (xr + 3 * off, H + tt))
    return {"req": r, "geo": g, "calcs": calcs, "warnings": warnings, "scale": s}


def _notes_block(g: Geo, notes: list[str], r: dict, at):
    s = g.scale
    x, y = at
    if r["issue"] != "FOR FABRICATION":
        g.tx((x, y), 5, f"{r['issue']} - NOT FOR FABRICATION")
        y -= 9 * s
    g.tx((x, y), 3.5, "NOTES:")
    for i, n in enumerate(notes, 1):
        y -= 5.5 * s
        g.tx((x, y), 2.5, f"{i}. {n}")
    y -= 9 * s
    g.tx((x, y), 3.5, f"DRAWN BY: {SIGNATURE}   DATE: {r['date']}")
    g.tx((x, y - 6 * s), 2.5, "TARRADCO - ALEXANDRIA, EGYPT")


# ============================================================ writers
def write_dxf(res: dict, path) -> None:
    import ezdxf
    g: Geo = res["geo"]
    doc = ezdxf.new("R2010", setup=True)            # setup=True loads HIDDEN / CENTER linetypes and styles
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    doc.header["$LTSCALE"] = g.scale
    if "HIDDEN" not in doc.linetypes:                 # ezdxf has no HIDDEN; same pattern as acadiso.lin
        doc.linetypes.add("HIDDEN", pattern=[9.525, 6.35, -3.175], description="Hidden __ __ __ __")
    for name, (col, lt, lw) in LAYERS.items():
        doc.layers.add(name, color=col, linetype=lt, lineweight=lw)
    ds = doc.dimstyles.new("TRD-ISO")
    ds.dxf.dimtxt, ds.dxf.dimasz, ds.dxf.dimexo, ds.dxf.dimexe = 2.5, 2.5, 1.0, 1.5
    ds.dxf.dimgap, ds.dxf.dimdec, ds.dxf.dimscale, ds.dxf.dimtad = 1.0, 0, g.scale, 1
    msp = doc.modelspace()
    for it in g.items:
        a = {"layer": it["layer"]}
        if it["t"] == "pl":
            msp.add_lwpolyline([(x, y, 0, 0, b) for (x, y), b in zip(it["pts"], it["bulges"])],
                               format="xyseb", close=it["closed"], dxfattribs=a)
        elif it["t"] == "ln":
            msp.add_line(it["a"], it["b"], dxfattribs=a)
        elif it["t"] == "ci":
            msp.add_circle(it["c"], it["r"], dxfattribs=a)
        elif it["t"] == "tx":
            msp.add_text(it["s"], height=it["h"], dxfattribs=a).set_placement(it["p"])
        elif it["t"] == "dim":
            dim = msp.add_linear_dim(base=it["base"], p1=it["a"], p2=it["b"], angle=0 if it["o"] == "H" else 90,
                                     dimstyle="TRD-ISO", dxfattribs=a)
            dim.render()
    doc.set_modelspace_vport(height=(g.bbox()[3] - g.bbox()[1]) * 1.1,
                             center=((g.bbox()[0] + g.bbox()[2]) / 2, (g.bbox()[1] + g.bbox()[3]) / 2))
    doc.saveas(path)


def _lsp_str(s: str) -> str:
    """AutoLISP string literal, pure ASCII: non-ASCII (e.g. the degree sign, Arabic) -> AutoCAD \\U+XXXX code."""
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = "".join(ch if ord(ch) < 128 else f"\\\\U+{ord(ch):04X}" for ch in s)
    return '"' + s + '"'


def _f(v: float) -> str:
    return f"{v:.4f}"


def write_lsp(res: dict, path) -> str:
    """AutoLISP that draws the same geometry into the OPEN drawing. Returns the command name."""
    g: Geo = res["geo"]
    r = res["req"]
    cmd = "TRD-" + re.sub(r"[^A-Za-z0-9]", "", str(r["mark"]))[:20].upper()
    P = lambda q: f"'({_f(q[0])} {_f(q[1])})"
    body = []
    for it in g.items:
        L = _lsp_str(it["layer"])
        if it["t"] == "pl":
            pairs = " ".join(f"(10 {_f(x)} {_f(y)}) (42 . {b:.8f})" for (x, y), b in zip(it["pts"], it["bulges"]))
            body.append(f"(trd:pl {L} '({pairs}) {'1' if it['closed'] else '0'} {len(it['pts'])})")
        elif it["t"] == "ln":
            body.append(f"(trd:ln {L} {P(it['a'])} {P(it['b'])})")
        elif it["t"] == "ci":
            body.append(f"(trd:ci {L} {P(it['c'])} {_f(it['r'])})")
        elif it["t"] == "tx":
            body.append(f"(trd:tx {L} {P(it['p'])} {_f(it['h'])} {_lsp_str(it['s'])})")
        elif it["t"] == "dim":
            body.append(f"(trd:dim {P(it['a'])} {P(it['b'])} {P(it['base'])} {_lsp_str('_' + it['o'])})")
    layers = " ".join(f"({_lsp_str(n)} {_lsp_str(str(c))} {_lsp_str(lt)} {_lsp_str(f'{lw / 100:.2f}')})"
                      for n, (c, lt, lw) in LAYERS.items())
    text = f""";;; {cmd}.lsp - generated by the TARRADCO BOM web page ({r['date']})
;;; {r['mark']} - {r.get('title') or PART_TYPES[r['part_type']]}  [{r['issue']}]
;;; Language: AutoLISP. Target: AutoCAD 2015 or newer (tested logic on 2021).
;;; HOW TO USE: open a NEW drawing (mm) -> APPLOAD -> load this file -> type {cmd}
;;; Everything is one UNDO group (type U once to remove it). Settings are restored on error / Esc.
;;; DRAWN BY: {SIGNATURE}

(defun c:{cmd} ( / *error* old ss)
  (defun *error* (msg)
    (if (and msg (not (wcmatch (strcase msg) "*CANCEL*,*QUIT*,*EXIT*"))) (prompt (strcat "\\n{cmd} error: " msg)))
    (trd:end old) (princ))
  (setq old (mapcar '(lambda (v) (cons v (getvar v))) '("OSMODE" "ORTHOMODE" "SNAPMODE" "DYNMODE" "CMDECHO" "CLAYER")))
  (setvar "CMDECHO" 0) (setvar "OSMODE" 0) (setvar "ORTHOMODE" 0) (setvar "SNAPMODE" 0) (setvar "DYNMODE" 0)
  (command "_.UNDO" "_BEGIN")
  (if (/= (getvar "INSUNITS") 4) (prompt "\\nWARNING: drawing units are not mm (INSUNITS<>4)."))
  (foreach lt '("HIDDEN" "CENTER") (if (not (tblsearch "LTYPE" lt)) (command "_.-LINETYPE" "_Load" lt "acadiso.lin" "")))
  (foreach L '({layers})
    (if (not (tblsearch "LAYER" (car L)))
      (command "_.-LAYER" "_Make" (car L) "_Color" (cadr L) (car L) "_Ltype" (caddr L) (car L) "_LWeight" (cadddr L) (car L) "")))
  (setvar "LTSCALE" {g.scale})
  (if (tblsearch "DIMSTYLE" "TRD-ISO-{g.scale}") (command "_.-DIMSTYLE" "_Restore" "TRD-ISO-{g.scale}")
    (progn (setvar "DIMSCALE" {g.scale}) (setvar "DIMTXT" 2.5) (setvar "DIMASZ" 2.5) (setvar "DIMEXO" 1.0)
           (setvar "DIMEXE" 1.5) (setvar "DIMDEC" 0) (setvar "DIMGAP" 1.0) (command "_.-DIMSTYLE" "_Save" "TRD-ISO-{g.scale}")))
  (setq ss (ssadd))
  (defun trd:add (ok) (if ok (ssadd (entlast) ss) (prompt "\\nTRD-ERR entmake failed")) ok)
  (defun trd:pl (lay data cl n) (trd:add (entmake (append (list '(0 . "LWPOLYLINE") '(100 . "AcDbEntity") (cons 8 lay)
                                   '(100 . "AcDbPolyline") (cons 90 n) (cons 70 cl)) data))))
  (defun trd:ln (lay a b) (trd:add (entmake (list '(0 . "LINE") (cons 8 lay) (cons 10 a) (cons 11 b)))))
  (defun trd:ci (lay c r) (trd:add (entmake (list '(0 . "CIRCLE") (cons 8 lay) (cons 10 c) (cons 40 r)))))
  (defun trd:tx (lay p h s) (trd:add (entmake (list '(0 . "TEXT") (cons 8 lay) (cons 10 p) (cons 40 h) (cons 1 s)))))
  (defun trd:dim (a b p o) (setvar "CLAYER" "T-DIM") (command "_.DIMLINEAR" a b o p) (ssadd (entlast) ss))
  {chr(10) + '  '.join(b + chr(10) for b in body)}
  (command "_.ZOOM" "_E")
  (prompt (strcat "\\n{cmd} DONE - objects: " (itoa (sslength ss)) " (expected {len(g.items)})"))
  (trd:end old)
  (princ))

(defun trd:end (old) (command-s "_.UNDO" "_END") (foreach p old (setvar (car p) (cdr p))) (princ))
(prompt "\\n{cmd} loaded. Type {cmd} to draw.")
(princ)
"""
    with open(path, "w", encoding="ascii") as fh:      # ASCII only: every AutoCAD version reads it
        fh.write(text)
    return cmd


def to_svg(res: dict, max_px: int = 900) -> str:
    """Preview of the same geometry (Y flipped). Colours follow the layers."""
    g: Geo = res["geo"]
    x0, y0, x1, y1 = g.bbox()
    pad = (x1 - x0) * 0.04 + 1
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    col = {"T-GEOM": "#111", "T-HIDDEN": "#b8860b", "T-CENTER": "#d22", "T-DIM": "#0a8ca0", "T-TEXT": "#127a3a", "T-CUT": "#1f4ed8"}
    lw = (x1 - x0) / max_px
    dash = {"T-HIDDEN": f"{6 * lw:.2f},{4 * lw:.2f}", "T-CENTER": f"{14 * lw:.2f},{4 * lw:.2f},{3 * lw:.2f},{4 * lw:.2f}"}
    Y = lambda y: y0 + y1 - y
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.1f} {y0:.1f} {x1 - x0:.1f} {y1 - y0:.1f}" '
           f'style="width:100%;max-height:75vh;background:#fff" font-family="Arial">']
    for it in g.items:
        c = col.get(it["layer"], "#000")
        st = f'stroke="{c}" stroke-width="{lw * (1.6 if it["layer"] in ("T-GEOM", "T-CUT") else 1):.2f}" fill="none"'
        if it["layer"] in dash:
            st += f' stroke-dasharray="{dash[it["layer"]]}"'
        if it["t"] == "pl":
            pts, bul, n = it["pts"], it["bulges"], len(it["pts"])
            d = f"M{pts[0][0]:.2f},{Y(pts[0][1]):.2f}"
            segs = n if it["closed"] else n - 1
            for i in range(segs):
                a, b, bu = pts[i], pts[(i + 1) % n], bul[i]
                if abs(bu) < 1e-9:
                    d += f" L{b[0]:.2f},{Y(b[1]):.2f}"
                else:
                    chord = math.dist(a, b)
                    rad = chord * (1 + bu * bu) / (4 * abs(bu))
                    d += f" A{rad:.2f},{rad:.2f} 0 {1 if abs(bu) > 1 else 0} {0 if bu > 0 else 1} {b[0]:.2f},{Y(b[1]):.2f}"
            out.append(f'<path d="{d}{" Z" if it["closed"] else ""}" {st}/>')
        elif it["t"] == "ln":
            out.append(f'<line x1="{it["a"][0]:.2f}" y1="{Y(it["a"][1]):.2f}" x2="{it["b"][0]:.2f}" y2="{Y(it["b"][1]):.2f}" {st}/>')
        elif it["t"] == "ci":
            out.append(f'<circle cx="{it["c"][0]:.2f}" cy="{Y(it["c"][1]):.2f}" r="{it["r"]:.2f}" {st}/>')
        elif it["t"] == "tx":
            s = it["s"].replace("&", "&amp;").replace("<", "&lt;")
            out.append(f'<text x="{it["p"][0]:.2f}" y="{Y(it["p"][1]):.2f}" font-size="{it["h"] * 1.25:.2f}" fill="{c}">{s}</text>')
        elif it["t"] == "dim":
            a, b, base, o = it["a"], it["b"], it["base"], it["o"]
            if o == "H":
                p1, p2 = (a[0], base[1]), (b[0], base[1])
            else:
                p1, p2 = (base[0], a[1]), (base[0], b[1])
            h = 2.5 * g.scale
            out.append(f'<line x1="{a[0]:.2f}" y1="{Y(a[1]):.2f}" x2="{p1[0]:.2f}" y2="{Y(p1[1]):.2f}" {st} opacity=".6"/>')
            out.append(f'<line x1="{b[0]:.2f}" y1="{Y(b[1]):.2f}" x2="{p2[0]:.2f}" y2="{Y(p2[1]):.2f}" {st} opacity=".6"/>')
            out.append(f'<line x1="{p1[0]:.2f}" y1="{Y(p1[1]):.2f}" x2="{p2[0]:.2f}" y2="{Y(p2[1]):.2f}" {st}/>')
            for q in (p1, p2):
                out.append(f'<circle cx="{q[0]:.2f}" cy="{Y(q[1]):.2f}" r="{h * 0.25:.2f}" fill="{c}"/>')
            mx, my = (p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2
            rot = "" if o == "H" else f' transform="rotate(-90 {mx:.2f} {Y(my):.2f})"'
            out.append(f'<text x="{mx:.2f}" y="{Y(my) - h * 0.4:.2f}" font-size="{h * 1.25:.2f}" fill="{c}" text-anchor="middle"{rot}>{it["val"]:.0f}</text>')
    out.append("</svg>")
    return "\n".join(out)


def make_all(req: dict, out_dir) -> dict:
    """Build + write DXF, LSP and SVG into out_dir. Returns a summary for the web page."""
    from pathlib import Path
    res = build(req)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    base = "DWG_" + re.sub(r"[^\w\-]+", "_", str(res["req"]["mark"]), flags=re.UNICODE).strip("_")
    write_dxf(res, out / f"{base}.dxf")
    cmd = write_lsp(res, out / f"{base}.lsp")
    svg = to_svg(res)
    (out / f"{base}.svg").write_text(svg, encoding="utf-8")
    return {"dxf": f"{base}.dxf", "lsp": f"{base}.lsp", "svg_file": f"{base}.svg", "svg": svg, "command": cmd,
            "calcs": res["calcs"], "warnings": res["warnings"], "scale": res["scale"],
            "objects": len(res["geo"].items), "signature": f"DRAWN BY: {SIGNATURE}   DATE: {res['req']['date']}"}
