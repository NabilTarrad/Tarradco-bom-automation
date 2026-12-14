# Steel BOM Automation – AI-assisted Bill of Materials for steel fabrication

An internal web app and calculation engine that turns tender drawings into a **purchase-ready Bill of Materials** for a steel fabrication company (built for TARRADCO, Egypt).
Engineers upload the drawings, an LLM helps read them and asks clarifying questions, and the engine does every calculation – nesting, cutting, weights – and fills the company's standard Excel BOM form.

> Public portfolio version: client drawings, tender data, company pricing/market rules and the original company form are **not** included. A generic copy of the form (`templates/BOM_Form_Template.xlsx`) and an example parts file are provided.

## The problem
For every RFQ the estimating engineers read PDF scans, DWG files and RAR packages and built the material list by hand. Missed items, non-stock sheet sizes and poor nesting cost real money, and every estimator worked differently.

## What it does
| Area | Details |
|---|---|
| **Web app** | Flask + vanilla JS (Arabic RTL UI), 6-step workflow: data → files → parts → questions → BOM → AutoCAD. Live weight preview while typing, autosave, per-tender status. |
| **Users** | Login, roles (admin / engineer), hashed passwords (scrypt), session timeout, login rate-limit, per-tender audit log (who created, imported, built, deleted). |
| **Files** | Upload PDF / DWG / Excel / images; ZIP, RAR, 7z (nested) auto-extracted. |
| **Drawing reading** | Table extraction from PDF text layers, OCR fallback for scans (img2table + Tesseract), PDF→DXF for measuring undimensioned parts. |
| **LLM step (hybrid)** | The tender is packaged for an LLM, which returns `parts.json` (JSON schema in `schemas/`) with every part, its source on the drawing, and open questions with defaults. The app validates it – a BOM is **blocked** while any question is unanswered or any part is unclear ("STOP & ASK"). |
| **Plate nesting** | MaxRects with real stock sizes and kerf/edge allowances; true-shape nesting (spyrrow) for discs, rings and segments; trader cut pieces for thick plate; forced sheet sizes per part. |
| **Bars / pipes / sections** | Exact cutting-stock optimisation with OR-Tools CP-SAT on 6 m / 12 m lengths (minimum bought length, then fewest bars). |
| **Engineering rules** | Pipe caps converted to pressed-plate blanks (blank Ø and plate thickness per NPS/schedule), API 650 checks, weights from Euronorm section tables, process quantities (cutting, welding, painting). |
| **Output** | Company Excel BOM form with live formulas + a **cut list** sheet (every part's size, length, net weight and the stock line it is cut from). Consumables (bolts, gaskets, electrodes) listed but highlighted and kept out of weight/price. |
| **AutoCAD** | Simple parametric drawings (plates with holes, nozzles…) to DXF + AutoLISP. |
| **Deployment** | Docker (gunicorn) on a Synology NAS in the office LAN; code mounted from the host so updates are file copies. Windows one-click launcher for a single PC. |

## Architecture
```
webapp/            Flask backend (app.py) + static RTL front-end (index.html, app.js, login.html)
engine/tarradco/   calculation engine
   bom.py          gate (stop & ask) → build_rows (groups, nesting, cutting) 
   optimize.py     MaxRects plate nesting, stock-size choice
   advanced.py     OR-Tools exact bar cutting, spyrrow true-shape nesting
   caps.py         pipe cap → plate blank
   bomform.py      fills the Excel form + cut list sheet
   drawing.py      PDF tables / OCR / PDF→DXF
   cad.py          DXF + AutoLISP generator
rules/             reference data parsed by the engine (material sizes, cap blanks, codes, process factors)
schemas/           JSON schemas for parts.json and drawing requests
tests/             pytest (29 tests)
data/tenders/      runtime storage: one folder per tender (tender.json, files/, out/, history.jsonl)
```
Storage is plain JSON files per tender (simple backups, easy to inspect); users in `data/users.json` (hashes only).

## Run
**Docker (recommended)**
```bash
docker compose up -d --build
# open http://<server-ip>:8000  → first visit creates the admin account
```
**Windows, single PC:** install Python 3.11+, double-click `run_windows.bat`.

**Engine only**
```bash
pip install -r requirements.txt
python -m pytest -q tests
```

## Example
`templates/tender/02_extraction/parts.example.json` – a small skid frame: import it in the «البنود» step and build the BOM (≈1.16 t bought, plates nested, IPE/UPN cut on 6/12 m, caps as plate).

## Tech
Python · Flask · gunicorn · Docker · OR-Tools · Shapely / spyrrow · openpyxl · PyMuPDF · img2table / Tesseract · ezdxf · vanilla JS · LLM structured outputs with human-in-the-loop validation.

## Author
Nabil Ehab Tarrad – Computer Engineering, AASTMT (2025).
