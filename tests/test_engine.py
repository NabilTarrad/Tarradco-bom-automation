"""Run: python -m pytest -q   (from the project root)"""
import math
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from tarradco import bom, caps, linear, plates  # noqa: E402
from tarradco import reference as ref  # noqa: E402


# ---- weights --------------------------------------------------------------
def test_plate_weight_formula():
    assert ref.plate_kg(2000, 1000, 15) == pytest.approx(235.5)


def test_pipe_weight_matches_table_everywhere():
    for p in ref.pipe_table().values():
        assert p.kg_m == pytest.approx(p.table_kg_m, abs=0.01), (p.nps, p.schedule)


def test_section_lookup_and_unknown_section_stops():
    assert ref.section_kg_m("IPE200") == 22.4
    assert ref.section_kg_m("upn 100") == 10.6
    with pytest.raises(ref.ReferenceError_):
        ref.section_kg_m("IPE 750")


# ---- caps: must reproduce the caps/ files exactly --------------------------
SHEETS = [(1000, 2000), (1220, 2440), (1250, 2500), (1500, 3000), (1500, 6000), (2000, 6000)]


def test_cap_3in_sch160_nesting_matches_file():
    assert [caps.pcs_per_sheet(s, 170) for s in SHEETS] == [63, 91, 91, 144, 293, 399]


def test_cap_6in_sch160_nesting_matches_file():
    assert [caps.pcs_per_sheet(s, 280) for s in SHEETS[3:]] == [50, 104, 140]


def test_cap_index_best_sheet_reproduced_for_every_cap():
    text = ref.CAP_INDEX.read_text(encoding="utf-8")
    best = {}
    for line in text.splitlines():
        if line.startswith("| CAP_"):
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            m = re.match(r"(\d+)x(\d+) \((\d+)\)", c[6])
            best[c[0]] = (int(m.group(1)), int(m.group(2))), int(m.group(3))
    mism = []
    for spec in caps.cap_index():
        def yld(s):
            return caps.pcs_per_sheet(s, spec.blank_d) / (s[0] * s[1])
        sheet = max(ref.sheets_for_thickness(spec.plate_t), key=yld)
        got = (sheet, caps.pcs_per_sheet(sheet, spec.blank_d))
        if got != best[spec.file]:
            mism.append((spec.file, got, best[spec.file]))
    assert not mism, mism


def test_cap_one_piece_buy_matches_index():
    text = ref.CAP_INDEX.read_text(encoding="utf-8")
    for line in text.splitlines():
        if not line.startswith("| CAP_"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        m = re.match(r"1× (\d+)x(\d+) \(([\d.]+) kg\)", c[7])
        spec = next(s for s in caps.cap_index() if s.file == c[0])
        _, buy = caps.buy_for_caps(spec.nps, spec.schedule, 1)
        assert buy.sheet == (int(m.group(1)), int(m.group(2))), c[0]
        assert buy.total_kg == pytest.approx(float(m.group(3)), abs=0.06), c[0]


def test_cap_schedule_aliases():
    assert caps.find_cap('3"', "STD").file == "CAP_3in_SCH40-STD_5.49mm"
    assert caps.find_cap("3", "SCH 40").file == "CAP_3in_SCH40-STD_5.49mm"


def test_cap_example_from_rules():
    spec, buy = caps.buy_for_caps(3, 160, 8)
    assert spec.plate_t == 15 and spec.blank_d == 170
    assert buy.sheet == (1000, 2000) and buy.sheets == 1


# ---- linear and plates ----------------------------------------------------
def test_cutting_plan_kerf():
    assert linear.bars_needed([3000, 3000], 6000, 10) == 2  # 3000 + 10 kerf + 3000 > 6000
    assert linear.bars_needed([2990, 3000], 6000, 10) == 1
    with pytest.raises(linear.PieceTooLong):
        linear.bars_needed([6500], 6000)


def test_plate_nesting_never_too_small():
    buy = plates.buy_plates(12, [(1500, 1000)] * 2)
    W, L = buy.sheet
    assert buy.total_kg >= buy.net_kg
    assert not (W == 1000 and L == 1500), "lesson T1: 1500x1000 sheet is too small with edge trim"


# ---- STOP & ASK gate --------------------------------------------------------
def test_gate_blocks_open_questions():
    parts = {"tender": {"client": "X", "drawing_no": "1", "revision": "A", "date": "2026-11-25"},
             "open_questions": [{"id": "Q1", "question_ar": "؟", "answer": ""}], "items": []}
    with pytest.raises(bom.StopAndAsk):
        bom.gate(parts)


def test_example_tender_builds(tmp_path):
    import json, shutil
    src = ROOT / "templates" / "tender" / "02_extraction" / "parts.example.json"
    d = tmp_path / "T"
    (d / "02_extraction").mkdir(parents=True)
    shutil.copy(src, d / "02_extraction" / "parts.json")
    j, x = bom.build(d)
    rows = json.loads(j.read_text(encoding="utf-8"))["rows"]
    assert all(r["profile"] != "CAP" for r in rows)
    assert x.exists()


# ---- API 650 checks (values from the project's API 650 copy) ---------------
from tarradco import api650, process  # noqa: E402


def test_api650_min_shell():
    assert api650.min_shell_t(10) == 5
    assert api650.min_lowest_course_t(10) == 6      # note 4
    assert api650.min_shell_t(20) == 6
    assert api650.min_shell_t(70) == 10


def test_api650_manhole_table_5_3a():
    assert api650.manhole_cover(5.0, 600) == (10, 6)
    assert api650.manhole_cover(9.5, 600) == (13, 10)   # next row up: 9.9 m
    assert api650.manhole_cover(22.9, 900) == (25, 24)
    with pytest.raises(ref.ReferenceError_):
        api650.manhole_cover(25, 600)


def test_api650_top_angle_and_neck():
    assert api650.top_angle(8) == "L 50x50x5"
    assert api650.top_angle(15) == "L 50x50x6"
    assert api650.top_angle(30) == "L 75x75x10"
    assert api650.manhole_neck_min(10, 900) == 10


def test_api650_check_flags_type_errors():
    res = api650.check_tank({"D_m": 8, "H_m": 9.5, "shell_courses_mm": [5],
                             "manholes": [{"size_mm": 600, "cover_t_mm": 12, "flange_t_mm": 10, "handles": 0}]})
    bad = {r["check"] for r in res if r["result"] != "PASS"}
    assert "Shell course 1 minimum" in bad          # 5 mm < 6 mm (note 4)
    assert "Manhole 1 cover plate" in bad           # 12 < 13 (Table 5-3a)
    assert "Manhole 1 handles" in bad               # 5.8.3.5


# ---- process quantities ----------------------------------------------------
def test_weld_deposit_tables_next_larger_row():
    assert process.fillet_deposit_kg_m(6) == 0.33
    assert process.fillet_deposit_kg_m(5.5) == 0.33   # next larger
    assert process.butt_v60_deposit_kg_m(12) == 0.77
    with pytest.raises(ref.ReferenceError_):
        process.fillet_deposit_kg_m(20)


def test_process_rows_example():
    import json
    parts = json.loads((ROOT / "templates/tender/02_extraction/parts.example.json").read_text(encoding="utf-8"))
    rows, missing = process.process_rows(parts)
    by = {r["process"]: r for r in rows}
    # 16 x 0.4 m x 0.33 + 2 x 0.8 m x 0.77
    assert by["WELD_DEPOSIT"]["qty"] == pytest.approx(16 * 0.4 * 0.33 + 2 * 0.8 * 0.77, abs=0.01)
    # laser: 4 x (2*(800+400) + 400) mm
    assert by["CUT_LASER"]["qty"] == pytest.approx(4 * 2.8, abs=0.01)
    assert all(r["rate_egp"] is None for r in rows)   # rates empty -> never invented
    assert not missing
