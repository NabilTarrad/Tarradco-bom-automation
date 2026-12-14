"""Tests for the 'Draw in AutoCAD' generator (engine/tarradco/cad.py). Run: python -m pytest -q"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from tarradco import cad  # noqa: E402

PLATE = {"part_type": "PLATE", "mark": "P-01", "title": "BASE PLATE", "qty": 4, "material": "S275JR", "standard": "none",
         "plate": {"length_mm": 400, "width_mm": 300, "t_mm": 12, "corner_r_mm": 20,
                   "holes": [{"d_mm": 22, "x_mm": x, "y_mm": y} for x in (50, 350) for y in (50, 250)]}}
TANK = {"part_type": "VTANK", "mark": "BV-025", "qty": 1, "material": "ST3", "standard": "none",
        "tank": {"id_mm": 600, "height_mm": 900, "t_shell_mm": 4, "t_bottom_mm": 4, "t_top_mm": 4, "top_overhang_mm": 36,
                 "hatch_d_mm": 450,
                 "nozzles": [{"mark": "N1", "size": "DN25", "angle_deg": 0, "elev_mm": 850},
                             {"mark": "N3", "size": "DN20", "angle_deg": 180, "elev_mm": 100, "od_mm": 26.9}],
                 "legs": {"count": 3, "size_mm": 60, "height_mm": 250, "base_plate_mm": 100, "base_plate_t_mm": 6}}}


def test_plate_weight_company_formula():
    res = cad.build(PLATE)
    gross = 0.4 * 0.3 * 12 * 7.85                     # rules/01: L(m) x B(m) x t(mm) x 7.85
    assert f"{gross:.2f} kg" in res["calcs"][0]


def test_plate_outline_is_one_closed_polyline_on_cut_layer():
    res = cad.build(PLATE)
    outlines = [i for i in res["geo"].items if i["t"] == "pl" and i["layer"] == "T-CUT"]
    assert len(outlines) == 1 and outlines[0]["closed"]
    holes = [i for i in res["geo"].items if i["t"] == "ci" and i["layer"] == "T-CUT"]
    assert len(holes) == 4 and all(abs(h["r"] - 11) < 1e-9 for h in holes)


def test_nothing_on_layer_0_and_signature_present():
    for req in (PLATE, TANK):
        items = cad.build(req)["geo"].items
        assert all(i["layer"] != "0" for i in items)
        assert any(i["t"] == "tx" and i["s"].startswith("DRAWN BY: NABIL TARRAD") for i in items)


def test_tank_volume_and_shell_weight():
    res = cad.build(TANK)
    v = math.pi / 4 * 0.6 ** 2 * 0.896
    assert f"{v:.4f} m3" in res["calcs"][0]
    shell = math.pi * 604 / 1000 * 0.9 * 4 * 7.85
    assert f"{shell:.1f} kg" in res["calcs"][2]


def test_missing_values_stop_and_ask():
    bad = {"part_type": "PLATE", "mark": "X", "qty": 1, "material": "", "standard": "none", "plate": {"length_mm": 100}}
    with pytest.raises(cad.StopAndAsk) as e:
        cad.build(bad)
    msg = " | ".join(e.value.problems)
    assert "Material" in msg and "width" in msg and "thickness" in msg


def test_hole_outside_plate_is_refused():
    bad = {**PLATE, "plate": {**PLATE["plate"], "holes": [{"d_mm": 30, "x_mm": 10, "y_mm": 150}]}}
    with pytest.raises(cad.StopAndAsk):
        cad.build(bad)


def test_cnc_bed_warning():
    big = {**PLATE, "plate": {"length_mm": 13000, "width_mm": 1000, "t_mm": 10, "holes": []}}
    assert any("CNC bed" in w for w in cad.build(big)["warnings"])


def test_no_invented_nozzle_od():
    res = cad.build(TANK)
    assert any("OD TBC" in w for w in res["warnings"])        # N1 has no OD -> schematic, flagged


def test_pressure_with_flat_ends_is_flagged():
    t = {**TANK, "tank": {**TANK["tank"], "pressure_bar": 3}}
    assert any("FLAT" in w for w in cad.build(t)["warnings"])


def test_writers(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    for req in (PLATE, TANK):
        out = cad.make_all(req, tmp_path)
        doc = ezdxf.readfile(tmp_path / out["dxf"])
        audit = doc.audit()
        assert not audit.errors and not audit.fixes
        assert doc.header["$INSUNITS"] == 4
        lsp = (tmp_path / out["lsp"]).read_text(encoding="utf-8")
        assert lsp.count("(") == lsp.count(")")
        assert f"c:{out['command']}" in lsp and "_.UNDO" in lsp and "*error*" in lsp
        assert out["svg"].startswith("<svg")
