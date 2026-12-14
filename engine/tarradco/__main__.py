"""Command line:

  python -m tarradco build tenders/<id>         gate + BOM (bom.json + BOM_draft.xlsx)
  python -m tarradco gate  tenders/<id>         only check STOP & ASK
  python -m tarradco render tenders/<id>        PDF pages + zoomed tiles for reading
  python -m tarradco questions tenders/<id>     Arabic questions Excel (yellow answers)
  python -m tarradco codes tenders/<id>         API 650 checks from the 'tank' block -> 05_review/codes_check.md
  python -m tarradco manhole 9.5 600 [CA]        Table 5-3a cover / flange thickness
  python -m tarradco weld fillet 6 | weld v60 12 deposited weld metal kg/m
  python -m tarradco cap 3 160 8                 what to buy for 8 caps 3" Sch160
  python -m tarradco pipe 3 160                  pipe data + kg/m
  python -m tarradco section "IPE 200"           kg/m from the Euronorm table
  python -m tarradco cut 6000 2500 2500 1200     bars needed for pieces (kerf 10)
"""
from __future__ import annotations

import sys
from pathlib import Path

from . import bom, caps, linear
from . import reference as ref


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 1
    cmd, *a = argv
    try:
        if cmd == "build":
            j, x = bom.build(Path(a[0]))
            print(f"OK  {j}\nOK  {x}")
        elif cmd == "gate":
            bom.gate(bom.load(Path(a[0]) / "02_extraction" / "parts.json"))
            print("GATE PASSED – no open questions")
        elif cmd == "render":
            from .drawings import render
            files = render(Path(a[0]))
            print(f"OK  {len(files)} images in 01_drawings/_pages and _tiles")
        elif cmd == "questions":
            from .questions import write_questions
            print(f"OK  {write_questions(Path(a[0]))}")
        elif cmd == "codes":
            from .api650 import check_tank
            import json
            tdir = Path(a[0])
            parts = bom.load(tdir / "02_extraction" / "parts.json")
            if "tank" not in parts:
                print("No 'tank' block in parts.json – codes engineer checks by checklist only")
                return 0
            res = check_tank(parts["tank"])
            out = tdir / "05_review" / "codes_check.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            lines = ["| Check | Required | Drawing | Result | Clause |", "|---|---|---|---|---|"]
            lines += [f"| {r['check']} | {r['required']} | {r['drawing']} | {r['result']} | {r['clause']} |" for r in res]
            out.write_text("# API 650 engine checks\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
            print("\n".join(lines))
            print(f"OK  {out}")
        elif cmd == "manhole":
            from .api650 import manhole_cover
            tc, tf = manhole_cover(float(a[0]), int(a[1]), float(a[2]) if len(a) > 2 else 0)
            print(f"Table 5-3a: H={a[0]} m, MH {a[1]} -> cover {tc:g} mm, bolting flange {tf:g} mm; 2 handles; davit/hinge if cover > 34 kg")
        elif cmd == "weld":
            from .process import fillet_deposit_kg_m, butt_v60_deposit_kg_m
            kind, size = a[0].lower(), float(a[1])
            kgm = fillet_deposit_kg_m(size) if kind == "fillet" else butt_v60_deposit_kg_m(size)
            print(f"{kind} {size:g} mm -> {kgm} kg/m deposited (Unitor table, next larger row)")
        elif cmd == "cap":
            spec, buy = caps.buy_for_caps(a[0], a[1], int(a[2]))
            print(caps.cap_description(spec, buy, int(a[2])))
            print(f"Qty = {buy.sheets} sheet(s), {buy.total_kg:.1f} kg  [{spec.file}]")
        elif cmd == "pipe":
            p = ref.pipe(a[0], a[1])
            print(f'NPS {p.nps}" Sch{p.schedule}: OD {p.od} x {p.wall} -> {p.kg_m:.2f} kg/m (table {p.table_kg_m})')
        elif cmd == "section":
            print(f"{ref.norm_section(a[0])}: {ref.section_kg_m(a[0])} kg/m")
        elif cmd == "cut":
            stock, *pieces = map(float, a)
            plan = linear.cutting_plan(pieces, stock)
            for i, b in enumerate(plan, 1):
                print(f"Bar {i}: {b.cuts} free {b.free(10):.0f} mm")
        else:
            print(__doc__)
            return 1
    except bom.StopAndAsk as e:
        print(e)
        return 2
    except ref.ReferenceError_ as e:
        print(f"STOP & ASK – {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
