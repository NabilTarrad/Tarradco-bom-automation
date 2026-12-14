# 03 – Fabrication Process Reference (used by the fabrication-process-engineer)

The engine (`engine/tarradco/process.py`) parses the tables in this file. Values with a source are fixed; values marked FILL are
TARRADCO workshop data that must be confirmed by the workshop manager – the engine refuses to use an empty FILL value.

## 1. Weld metal deposit – Unitor Welding Handbook (Wilhelmsen), "Solutions" tables
Deposit weight per metre of weld. Rule: if the size is between rows, use the NEXT LARGER row (conservative); outside the table → ASK.

### 1a. Fillet weld (a = throat measure, mm)
| a (mm) | Deposit kg/m |
|---|---|
| 2 | 0.05 |
| 2.5 | 0.07 |
| 3 | 0.10 |
| 4 | 0.16 |
| 5 | 0.25 |
| 6 | 0.33 |
| 7 | 0.45 |
| 8 | 0.58 |
| 9 | 0.74 |
| 10 | 0.89 |
| 11 | 1.08 |
| 12 | 1.27 |
| 13 | 1.49 |
| 14 | 1.76 |
| 15 | 1.95 |
Drawing shows leg length z instead of throat? a = 0.7 × z (equal-leg fillet).

### 1b. Single V butt joint, 60°, flat (t = plate thickness, mm)
| t (mm) | Deposit kg/m |
|---|---|
| 4 | 0.10 |
| 5 | 0.15 |
| 6 | 0.20 |
| 7 | 0.30 |
| 8 | 0.37 |
| 9 | 0.44 |
| 10 | 0.57 |
| 11 | 0.66 |
| 12 | 0.77 |
| 14 | 1.02 |
| 15 | 1.15 |
| 16 | 1.23 |
| 18 | 1.60 |
| 20 | 1.94 |
| 25 | 2.94 |
Double-V / X joints, vertical positions and thicker plates: use the handbook's other tables or ask the welding engineer.

### 1c. Consumable factor (deposited kg → purchased consumable kg) – FILL
Handbook note: spatter, position and stub losses change consumption; for coated electrodes use "electrodes per kg weld metal" from each
electrode's data sheet. TARRADCO must fill its own factors:
| Process | Purchased kg per deposited kg |
|---|---|
| SMAW | FILL |
| GMAW | FILL |
| FCAW | FILL |
| SAW | FILL |

## 2. Cutting – method by part (lessons L3, L4)
| Part type | Method |
|---|---|
| Precision parts, mounting holes and slots (motor base, pump/side supports) | LASER cut, holes CNC |
| Datum / mounting surface with imperial thickness | next metric plate + CNC face milling |
| General plates, stiffeners, general holes | PLASMA |
| Thick plate beyond plasma capacity | OXY – FILL capacity limit |
| Pipes, sections, bars | SAW |
Cut length per plate part = perimeter 2 × (L + W) + `extra_cut_mm` (holes, slots, bevels) × qty.

## 3. Surface treatment areas
- Plate: 2 × L × W per piece (both faces; edges ignored).
- Pipe: external π × OD × L (internal only if lined – add `internal: true`).
- Sections: painting area m²/m from the table below – FILL from the supplier/Euronorm catalogue (the engine refuses to guess).
| Section | Paint m²/m |
|---|---|
| IPE 200 | FILL |

## 4. Other process lines (quantity rules)
- Rolling: per shell course / rolled plate (number of pieces, thickness, diameter).
- Machining / CNC: per operation from the drawing (face milling area, number of precision holes).
- NDT: RT films from weld length (API 650 §8 / client spec), MT/PT % of fillet welds per spec, UT per spec.
- Testing: hydrotest / leak test per item.
- Galvanizing: by weight (kg), if specified.
