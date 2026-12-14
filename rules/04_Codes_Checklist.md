# 04 – Codes & Standards Checklist (used by the codes-standards-engineer)

Values below were extracted from the copy of API 650 (11th ed. 2007, Add. 3 2011) in the claude.ai Project.
Clause numbers are given so every check can be traced. The client's spec / edition wins if different – ask which edition applies.
The engine (`engine/tarradco/api650.py`) parses the tables in this file.

## A. API 650 – storage tanks

### A1. Minimum shell thickness (5.6.1.1)
Required shell thickness = greater of design thickness (incl. corrosion allowance) and hydrostatic test thickness, but not less than:
| D min (m) | D max (m) | t min (mm) |
|---|---|---|
| 0 | 15 | 5 |
| 15 | 36 | 6 |
| 36 | 60 | 8 |
| 60 | 999 | 10 |
- Note 4: 3.2 m < D < 15 m → lowest shell course ≥ 6 mm.
- 5.6.1.2: shell plates minimum nominal width 1800 mm unless agreed by the Purchaser (affects plate purchase).
- 4.2.1.4: shell plates max 45 mm.
- Appendix J (shop-assembled): D ≤ 3.2 m → 4.8 mm; D > 3.2 m → 6 mm (J.3.3).

### A2. Appendix A shell (only when all shell courses ≤ 13 mm – 5.6.2.3)
t (mm) = 4.9 · D · (H − 0.3) · G / (E · 145) + CA     (A.4.1; D m, H m, G ≥ 1.0, E = 0.85 or 0.70)
Thicker shells → 1-foot / variable-design-point method with Table 5-2a allowable stresses (material dependent) → engineer check, ASK.

### A3. Bottom and roof
- Bottom plates: minimum nominal 6 mm excluding corrosion allowance (5.4.1, as referenced in J.3.2.1). Annular plates when required: Table 5-1a.
- Roof plates: minimum nominal 5 mm (5.10.2.2); more may be required for supported cone roofs (5.10.4.4).
- Roof structural members: min 4.3 mm nominal; columns min 6 mm (5.10.2.4).

### A4. Top angle minimum (5.1.5.9 e)
| D min (m) | D max (m) | Angle |
|---|---|---|
| 0 | 11 | L 50x50x5 |
| 11 | 18 | L 50x50x6 |
| 18 | 999 | L 75x75x10 |
Approximate equivalent sizes may be used for local availability (footnote a).

### A5. Shell manhole cover plate and bolting flange – Table 5-3a (SI)
Pick the first row whose H ≥ the max design liquid level. Values in mm. tc = cover plate, tf = bolting flange after finishing.
| H (m) | tc 500 | tc 600 | tc 750 | tc 900 | tf 500 | tf 600 | tf 750 | tf 900 |
|---|---|---|---|---|---|---|---|---|
| 5.2 | 8 | 10 | 11 | 13 | 6 | 6 | 8 | 10 |
| 6.7 | 10 | 11 | 13 | 14 | 6 | 8 | 10 | 11 |
| 8.0 | 10 | 11 | 14 | 16 | 6 | 8 | 11 | 13 |
| 9.9 | 11 | 13 | 16 | 18 | 8 | 10 | 13 | 14 |
| 11.1 | 13 | 14 | 16 | 19 | 10 | 11 | 13 | 16 |
| 13.4 | 13 | 14 | 18 | 21 | 10 | 11 | 14 | 18 |
| 16.1 | 14 | 16 | 19 | 22 | 11 | 13 | 16 | 19 |
| 18.6 | 16 | 18 | 21 | 24 | 13 | 14 | 18 | 21 |
| 22.9 | 18 | 19 | 24 | 25 | 13 | 14 | 18 | 24 |
- Add corrosion allowance (5.7.5.2). Cover with mixer nozzle: cover and flange ≥ 1.4 × table (5.8.3.2).
- **Every shell manhole cover: 2 handles; cover > 34 kg → hinge or davit** (5.8.3.5). Davit arm not welded to shell without a reinforcing plate.

### A6. Shell manhole neck minimum thickness – Table 5-4a (SI), mm
| Shell t (mm) | 500 | 600 | 750 | 900 |
|---|---|---|---|---|
| 5 | 5 | 5 | 5 | 5 |
| 6 | 6 | 6 | 6 | 6 |
| 8 | 6 | 6 | 8 | 8 |
| 10 | 6 | 6 | 8 | 10 |
| 11 | 6 | 6 | 8 | 10 |
| 12.5 | 6 | 6 | 8 | 10 |
| 14 | 6 | 6 | 8 | 10 |
| 16 | 6 | 6 | 8 | 10 |
| 18 | 6 | 6 | 8 | 10 |
| 19 | 6 | 6 | 8 | 10 |
| 21 | 8 | 6 | 8 | 10 |
| 22 | 10 | 8 | 8 | 10 |
| 24 | 11 | 11 | 11 | 11 |
| 25 | 11 | 11 | 11 | 11 |
| 27 | 11 | 11 | 11 | 11 |
| 28 | 13 | 13 | 13 | 13 |
| 30 | 14 | 14 | 14 | 14 |
| 32 | 16 | 14 | 14 | 14 |
| 33 | 16 | 16 | 16 | 16 |
| 35 | 17 | 16 | 16 | 16 |
| 36 | 17 | 17 | 17 | 17 |
| 38 | 20 | 20 | 20 | 20 |
| 40 | 21 | 21 | 21 | 21 |
| 41 | 21 | 21 | 21 | 21 |
| 43 | 22 | 22 | 22 | 22 |
| 45 | 22 | 22 | 22 | 22 |
Neck = the thinner of shell plate and finished bolting flange, but never below this table (note b).

### A7. Tank items the BOM must contain (completeness)
Shell courses, bottom (+ annular if required), roof plates, roof structure / rafters / columns, top angle or compression ring, wind girders (5.9),
shell manholes (cover, flange, neck, reinforcing pad, bolts, gasket, 2 handles, davit/hinge if > 34 kg), roof manholes, nozzles (neck pipe,
flange, reinforcing pad, bolts, gaskets – one by one from the schedule), clean-out, stairway / platform / handrail, earthing lugs,
name plate, anchor chairs if anchored, erection cleats and clips (rule 9), hydrotest, NDT (Section 8), painting / lining.

### A8. NDT (Section 8) – quantities for the process engineer
Radiography of shell butt welds per 8.1.2 (spot RT: one in the first 3 m and one per 30 m of vertical welds, one in first 3 m and one per
60 m of horizontal welds; more for thicker shells – see 8.1.2.2 / 8.1.2.3). Bottom welds vacuum box (8.6). Count films from weld lengths.

## B. Piping items
- Pipe: ASME B36.10M walls (rule 01 §3). Spec per item type: A106/A53 pipe, A234 WPB fittings, A105 flanges (rule 11).
- Flanges ASME B16.5 class from the nozzle schedule; gaskets B16.20/B16.21; stud bolts A193 B7 / A194 2H. Every flange → bolts + gasket.
- Caps B16.9 → plate (caps rule). Elbows LR 1.5D default.

## C. Structures and skids
- Grades: client grade kept in Notes; local equivalent per rule 1 / L2. Part-number suffix decides grade (L1).
- Imperial thickness on datum surface → next metric + CNC face milling (L3). Precision holes → CNC (L4).
- Welds: intermittent only where the symbol shows it (L5).

## D. Always flag
- Edition of the code not stated → ask.
- Drawing thickness below the code minimum → flag as QUESTION (never silently increase, never silently accept).
- Grade substitution on pressure parts → needs Purchaser written approval (API 650 4.1.5) → ask.
