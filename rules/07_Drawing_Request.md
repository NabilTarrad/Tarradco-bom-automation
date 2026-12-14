# 07 – Drawing request for the "Draw in AutoCAD" tab (ارسم في أوتوكاد)

Use this when an engineer sends a file with dimensions and asks for an AutoCAD drawing.
Return **drawing.json** following `schemas/drawing.schema.json`. The web page turns it into a DXF
(opens directly in AutoCAD), an AutoLISP file (draws into an open drawing) and a preview.

## Rules
1. Required before drawing: part type, all main dimensions + thickness, material grade, standard (or "none"), quantity.
   Anything missing or unreadable → leave it out and ask the engineer in Arabic. **Never guess.**
2. Never invent a standard dimension (pipe OD, schedule wall, flange, cap height, minimum shell thickness).
   Give `od_mm` only from the pipe table in rules/01; otherwise leave it empty (drawn as 30 mm schematic, "OD TBC").
3. Angles: 0° = right (+X), 90° = back, 180° = left, 270° = front (towards the viewer of the elevation).
4. Elevations are measured from the outside face of the bottom plate (origin 0,0).
5. Write `source` (file + page) so the checker can trace every number.
6. Default `issue` = PRELIMINARY. Only the engineer changes it to FOR FABRICATION.
7. Every drawing is signed automatically: "DRAWN BY: NABIL TARRAD   DATE: …". Do not remove it.

## Part types available (v1)
| part_type | Use for | Origin |
|---|---|---|
| PLATE | Flat plates and CNC-cut parts (rectangle, corner radius, round holes) | Bottom-left corner |
| VTANK | Vertical cylindrical tanks with flat bottom and flat top plate, side nozzles, legs | Centre of bottom plate, outside face |

Anything else (dished heads, pipe spools, rolled parts, API 650 tanks with courses) is not yet supported:
say so and give the dimensions as a table instead.

## Checks the page does
- STOP & ASK list for missing / impossible values (hole outside plate, nozzle above the shell, < 3 legs …).
- CNC bed 2500 × 12000 mm warning; shell developed length vs. 12 m plate.
- Pressure > 0 with flat ends → warning to check the design code.
- Weights by rules/01 (kg = L m × B m × t mm × 7.85) and tank net volume, shown step by step.
