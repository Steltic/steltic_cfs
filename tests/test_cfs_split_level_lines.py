"""Wall lines with stepped foundations: wind follows presence, base storey and diaphragm extent, and the walls of one
line on foundations at different levels share the shear by equal displacement (bounded by the length share)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "steel_engine"))
import cfs_engine as CE                                                       # noqa: E402
import cfs_gates as G                                                         # noqa: E402
import cfs_pipeline as CP                                                     # noqa: E402
import cfs_systems as CS                                                      # noqa: E402
import wall_line as WL                                                        # noqa: E402

WP = dict(sheathing="osb", s_in=4.0, t_stud_in=0.054, t_sheathing_in=0.4375, faces=1, Gt_lb_in=83500.0,
          chord_area_in2=1.2, rod_area_in2=0.6)
H = 10.0


def _segs(L, stories, first=1):
    return {k: ([(L, H)] if k >= first else []) for k in range(1, stories + 1)}


def _cfg(lines_x, stories=3, **kw):
    """Box 40 ft x 60 ft; X lines at y = 0 .. 60, regular Y lines."""
    y = [WL.WallLine("Y1", 0.0, _segs(24.0, stories)), WL.WallLine("Y2", 40.0, _segs(24.0, stories))]
    c = dict(stories=stories, heights_ft=[H] * stories, plan_ft=(40.0, 60.0), D_floor=30.0, D_roof=20.0, clad=10.0, snow=0.0,
             seis=CS.seis_cfs(0.8, 0.45, 0.3, "wsp_shearwall"), system="wsp_shearwall", risk_cat="II",
             structure_kind="wall", analysis_fidelity=0, diaphragm="flexible", wall_props=dict(WP),
             wind=dict(V=130.0, exposure="C"), lines_x=lines_x, lines_y=y)
    c.update(kw)
    return c


def _split(**kw):
    """Line at y = 0: wall A from the ground, wall B on a stem wall one storey high."""
    a = WL.WallLine("A", 0.0, _segs(16.0, 3))
    b = WL.WallLine("B", 0.0, _segs(16.0, 3, first=2), base_story=2)
    return _cfg([a, b, WL.WallLine("C", 60.0, _segs(24.0, 3))], **kw)


def _shear(cfg, w, line, k):
    ln = next(l for l in cfg["lines_x"] if l.name == line)
    return w["X"]["lines"][line]["v_plf"].get(k, 0.0) * ln.length(k) / 1000.0


# ---------------- wind screen: presence, base storey, extent ----------------

def test_wind_reaches_only_lines_that_exist_at_the_story():
    """Middle line stops above storey 1: its wind shear passes to the outer lines, nothing is lost."""
    ln = [WL.WallLine("A", 0.0, _segs(20.0, 3)), WL.WallLine("M", 30.0, _segs(20.0, 3, first=2)),
          WL.WallLine("C", 60.0, _segs(20.0, 3))]
    cfg = _cfg(ln, wind=dict(V=130.0, exposure="C", Cp_ww=0.8))
    F, _b = CP.wind_story_forces(cfg, "X")
    w = CP.wind_line_screen(cfg)
    assert 1 not in w["X"]["lines"]["M"]["v_plf"]
    # storey 1, line A, Case 2: levels 3 and 2 bring 1.2 x 15/60 of their own and half of M (0.75 x 30/60);
    # level 1, where M does not exist, 1.2 x 30/60
    assert _shear(cfg, w, "A", 1) == pytest.approx((0.30 + 0.1875) * (F[3] + F[2]) + 0.60 * F[1], rel=0.005)
    # storey 3, middle line, Case 1: half of the roof force
    assert _shear(cfg, w, "M", 3) == pytest.approx(0.5 * F[3], rel=0.01)
    assert "load_path_note" in w["X"]["basis"]


def test_wind_shear_of_a_stepped_line_goes_to_its_own_foundation():
    ln = [WL.WallLine("A", 0.0, _segs(20.0, 3)), WL.WallLine("M", 30.0, _segs(20.0, 3, first=2), base_story=2),
          WL.WallLine("C", 60.0, _segs(20.0, 3))]
    cfg = _cfg(ln)
    F, _b = CP.wind_story_forces(cfg, "X")
    w = CP.wind_line_screen(cfg)
    # line A, Case 2: 15 of 60 ft at 1.2 at levels 3 and 2; 30 ft at 1.2 at level 1, where M does not exist
    assert _shear(cfg, w, "A", 1) == pytest.approx(1.2 * (0.25 * (F[3] + F[2]) + 0.5 * F[1]), rel=0.005)
    # hold-down of M: overturning from its own base, not from the ground
    T = 0.5 * (F[3] * 2 * H + F[2] * H) / 20.0
    assert w["X"]["lines"]["M"]["T_base_kip"] == pytest.approx(T, abs=0.06)


def test_wind_respects_the_extent_of_a_level():
    ln = [WL.WallLine(n, y, _segs(20.0, 3)) for n, y in (("A", 0.0), ("M", 30.0), ("C", 60.0))]
    cfg = _cfg(ln, diaphragm_extent_ft={("X", 3): (0.0, 30.0)})
    F, _b = CP.wind_story_forces(cfg, "X")
    w = CP.wind_line_screen(cfg)
    assert 3 not in w["X"]["lines"]["C"]["v_plf"] or w["X"]["lines"]["C"]["v_plf"][3] == 0.0
    assert _shear(cfg, w, "A", 3) == pytest.approx(0.6 * F[3], rel=0.01)


# ---------------- one line, two foundation levels ----------------

def _top(cfg, line, V):
    """Displacement at the top of storey 2 above the foundation of the wall."""
    ln = next(l for l in cfg["lines_x"] if l.name == line)
    return sum(r["drift_in"] for k, r in CE.line_response(cfg, ln, V).items() if k <= 2)


def test_equal_displacement_share_against_a_bisection():
    """Two storeys, forces at both levels: the share of B is found on its own as the shear for which both walls reach
    the same displacement at level 2."""
    a = WL.WallLine("A", 0.0, _segs(16.0, 2))
    b = WL.WallLine("B", 0.0, _segs(16.0, 2, first=2), base_story=2)
    cfg = _cfg([a, b, WL.WallLine("C", 60.0, _segs(24.0, 2))], stories=2)
    F = {1: 1.0, 2: 9.0}
    lo, hi = 0.0, F[2]
    for _ in range(60):
        x = (lo + hi) / 2.0
        gap = _top(cfg, "A", {1: F[1] + F[2] - x, 2: F[2] - x}) - _top(cfg, "B", {1: 0.0, 2: x})
        lo, hi = (x, hi) if gap > 0 else (lo, x)
    V, info = CE.equal_displacement_shears(cfg, [a, b], F, {"A": {1: 5.5, 2: 4.5}, "B": {1: 0.0, 2: 4.5}})
    assert V["B"][2] == pytest.approx(x, rel=1e-3) and V["A"][2] == pytest.approx(F[2] - x, abs=0.01)
    assert V["A"][1] == pytest.approx(F[1] + F[2] - x, rel=1e-3)
    assert info["displacement_gap"] < 0.002
    assert V["B"][2] > 0.6 * F[2]                              # far more than its length share of one half


def test_design_takes_the_larger_share_and_names_both():
    cfg = _split()
    r = CE.run(cfg)
    d = r["directions"]["X"]
    m, = d["mixed_base_lines"]
    assert m["lines"] == ["A", "B"] and m["founded_at_story"] == {"A": 1, "B": 2}
    assert "analysis choice" in m["basis"] and "equal-displacement" in m["basis"] and "length share" in m["basis"]
    for k, row in m["by_story"].items():
        for n, s in row.items():
            assert s["design_kip"] == pytest.approx(max(abs(s["length_share_kip"]), abs(s["equal_displacement_share_kip"])),
                                                    abs=0.002)
            assert d["lines"][n][k]["V"] == pytest.approx(s["design_kip"], abs=0.002)
    s2 = m["by_story"][2]
    assert s2["A"]["length_share_kip"] == pytest.approx(s2["B"]["length_share_kip"])
    assert s2["B"]["equal_displacement_share_kip"] > 1.1 * s2["B"]["length_share_kip"]
    # equilibrium of the equal-displacement shears at storey 2
    tot = s2["A"]["length_share_kip"] + s2["B"]["length_share_kip"]
    assert s2["A"]["equal_displacement_share_kip"] + s2["B"]["equal_displacement_share_kip"] == pytest.approx(tot, rel=1e-3)
    assert d["dist"][1]["B"]["founded_shifted_kip"] == pytest.approx(s2["B"]["design_kip"], abs=0.002)


def test_shear_of_the_lower_wall_can_reverse():
    a = WL.WallLine("A", 0.0, _segs(10.0, 2))
    b = WL.WallLine("B", 0.0, _segs(40.0, 2, first=2), base_story=2)
    cfg = _cfg([a, b, WL.WallLine("C", 60.0, _segs(24.0, 2))], stories=2)
    V, info = CE.equal_displacement_shears(cfg, [a, b], {1: 6.0, 2: 1.0}, {"A": {1: 6.2, 2: 0.2}, "B": {1: 0.0, 2: 0.8}})
    assert V["A"][2] < 0.0 and V["B"][2] > 1.0                 # B holds level 2 back against the push at level 1
    assert V["A"][2] + V["B"][2] == pytest.approx(1.0, abs=0.01) and info["displacement_gap"] < 0.01


def test_lines_with_equal_bases_keep_the_length_split():
    ln = [WL.WallLine("A", 0.0, _segs(16.0, 3)), WL.WallLine("B", 0.0, _segs(8.0, 3)), WL.WallLine("C", 60.0, _segs(24.0, 3))]
    d = CE.run(_cfg(ln))["directions"]["X"]
    assert not d["mixed_base_lines"]
    assert d["lines"]["A"][1]["V"] == pytest.approx(2.0 * d["lines"]["B"][1]["V"])


def test_interrupted_wall_is_named_not_guessed():
    a, b = WL.WallLine("A", 0.0, _segs(16.0, 3)), WL.WallLine("B", 0.0, _segs(16.0, 3, first=2), base_story=2)
    a.segments[2] = []
    groups, notes = WL.mixed_base_groups([a, b], [1, 2, 3])
    assert not groups and "A" in notes[0] and "length only" in notes[0]


def test_wind_uses_the_same_rule():
    cfg = _split()
    w = CP.wind_line_screen(cfg)["X"]
    for case, recs in w["mixed_base_lines"].items():
        s = recs[0]["by_story"][2]
        assert s["B"]["design_kip"] == pytest.approx(s["B"]["equal_displacement_share_kip"], abs=0.002)
        assert s["B"]["design_kip"] > s["B"]["length_share_kip"]
    top = max(r[0]["by_story"][2]["B"]["design_kip"] for r in w["mixed_base_lines"].values())
    assert w["lines"]["B"]["v_plf"][2] == pytest.approx(top * 1000.0 / 16.0, abs=1.0)


# ---------------- gate, package, report ----------------

def test_independent_gate_checks_equilibrium_of_the_shares():
    cfg = _split()
    r = CE.run(cfg)
    assert G.independent_tributary(cfg, r)["flags"] == []
    row = r["directions"]["X"]["mixed_base_lines"][0]["by_story"][2]
    row["B"]["equal_displacement_share_kip"] *= 1.5
    assert any("equal-displacement shears add up" in f for f in G.independent_tributary(cfg, r)["flags"])


def test_package_and_report_print_both_shares():
    import report as R
    cfg = _split()
    pkg = CP.build_package("t", cfg, CE.run(cfg))
    json.dumps(pkg, allow_nan=False, default=str)
    m, = pkg["mixed_base_lines"]
    assert m["direction"] == "X" and set(m["wind_by_case"]) == {"1", "2+", "2-"}
    slot = next(s for s in pkg["wall_lines"] if s["id"] == "wall-X-B-s2")
    assert "larger of the equal-displacement share and the length share" in slot["demand_basis"]
    h = "".join(R._cfs_mixed_base_table(pkg["mixed_base_lines"]))
    assert "Equal-displacement share" in h and "Length share" in h and "nalysis choice" in h and "wind, Case 2+" in h


def test_assumed_stiffness_is_reported():
    cfg = _split(wall_props=dict(Gp_kip_in=20.0, en_in=0.02, chord_area_in2=1.2, rod_area_in2=0.6))
    r = CE.run(cfg)
    assert any("share their shear by stiffness" in w for w in r["preflight_warnings"])


# ---------------- semi-rigid ----------------

def test_semirigid_ties_the_walls_and_founds_the_stepped_one():
    cfg = _split(diaphragm="semi-rigid", diaphragm_G_kip_in=50.0)
    d = CE.run(cfg)["directions"]["X"]
    m, = d["mixed_base_lines"]
    flex, = CE.run(_split())["directions"]["X"]["mixed_base_lines"]
    s, f = m["by_story"][2], flex["by_story"][2]
    assert s["B"]["equal_displacement_share_kip"] / s["A"]["equal_displacement_share_kip"] == pytest.approx(
        f["B"]["equal_displacement_share_kip"] / f["A"]["equal_displacement_share_kip"], rel=0.15)
    assert d["lines"]["B"][2]["V"] >= s["B"]["length_share_kip"] - 0.002


def test_semirigid_shear_of_a_stepped_line_leaves_the_building_at_its_foundation():
    ln = [WL.WallLine("A", 0.0, _segs(20.0, 3)), WL.WallLine("M", 30.0, _segs(20.0, 3, first=2), base_story=2),
          WL.WallLine("C", 60.0, _segs(20.0, 3))]
    r = CE.run(_cfg(ln, diaphragm="semi-rigid", diaphragm_G_kip_in=50.0))
    d = r["directions"]["X"]["lines"]
    dist = r["directions"]["X"]["dist"]
    F = sum(x["F_level_shifted"] for k in dist for x in dist[k].values())
    base = d["A"][1]["V"] + d["C"][1]["V"] + d["M"][2]["V"]
    assert base == pytest.approx(F, rel=0.01)
