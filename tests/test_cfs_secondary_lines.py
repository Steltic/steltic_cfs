"""Portal frames take the reactions of continuous purlin and girt lines, not load x spacing."""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "steel_engine"))
import cfs_frame as CF                                                        # noqa: E402
import cfs_pipeline as CP                                                     # noqa: E402
import secondary_lines as SL                                                  # noqa: E402

LINE = dict(section="800Z250-54", lap_ft=1.5)


def _cfg(**k):
    c = dict(CF._demo_cfg(), n_frames=6, purlin_line=dict(LINE), girt_line=dict(LINE))
    c.update(k)
    return {a: b for a, b in c.items() if b is not None}


def _vertical(cfg, case, **k):
    """Sum of the vertical base reactions of one elementary case, without self-weight."""
    cfg = dict(cfg, self_weight=False)
    secs = dict(col=CF.frame_section(cfg["col_section"]), raf=CF.frame_section(cfg["raf_section"]))
    fr, mm, meta = CF.build_portal(cfg, secs)
    CF._apply(fr, CF._case_loads(fr, mm, meta, cfg, case), 1.0)
    return sum(r[1] for r in fr.solve()["reactions"].values())


# ---------------- continuous line ----------------

def test_textbook_reactions():
    r = SL.solve_line([10.0, 10.0], [1.0, 1.0], [1.0, 1.0])
    assert r["reactions"] == pytest.approx([3.75, 12.5, 3.75]) and r["support_moments"][1] == pytest.approx(-12.5)
    r = SL.solve_line([10.0] * 3, [1.0] * 3, [1.0] * 3)
    assert r["reactions"] == pytest.approx([4.0, 11.0, 11.0, 4.0]) and r["span_moments"][0] == pytest.approx(8.0)
    r = SL.solve_line([10.0] * 4, [1.0] * 4, [1.0] * 4)
    assert r["reactions"][1] == pytest.approx(10.0 * 8.0 / 7.0) and r["reactions"][2] == pytest.approx(10.0 * 13.0 / 14.0)


def test_lap_stiffness_against_a_stiffness_solution():
    """Two bays with a doubled lap over the middle support: the end slope of the half beam is zero there, so the
    problem is a propped cantilever with two stiffnesses, integrated here on its own."""
    L, a, n = 10.0, 1.5, 20000
    x = [(i + 0.5) * L / n for i in range(n)]
    I = [2.0 if v < a else 1.0 for v in x]                                     # x from the middle support
    f11 = sum((L - v) ** 2 / i for v, i in zip(x, I))
    f10 = sum((L - v) * (L - v) ** 2 / 2.0 / i for v, i in zip(x, I))
    prop = f10 / f11                                                           # reaction at the outer support
    r = SL.solve_line([L, L], [1.0, 1.0], [1.0, 1.0], [0.0, a, 0.0])["reactions"]
    assert r[0] == pytest.approx(prop, rel=1e-5) and r[1] == pytest.approx(2.0 * (L - prop), rel=1e-5)
    assert r[1] > 12.5                                                         # the lap attracts load to the frame


def test_equilibrium_with_unequal_bays_and_cantilevers():
    bays, q, ov, oq = [20.0, 25.0, 30.0], [1.0, 0.5, 2.0], (2.0, 3.0), (1.0, 2.0)
    r = SL.solve_line(bays, q, [1.0, 2.0, 1.5], [0.0, 1.0, 2.0, 0.0], ov, oq)["reactions"]
    assert sum(r) == pytest.approx(20.0 + 12.5 + 60.0 + 2.0 + 6.0)
    x = [0.0, 20.0, 45.0, 75.0]
    m = 20.0 * 10.0 + 12.5 * 32.5 + 60.0 * 60.0 - 2.0 * 1.0 + 6.0 * 76.5
    assert sum(a * b for a, b in zip(r, x)) == pytest.approx(m)


# ---------------- factors ----------------

def test_first_interior_frame_on_its_own():
    f = {p: SL.frame_factors(_cfg(frame_position=p))["factors"]["roof"] for p in ("first_interior", "interior", "end")}
    assert 1.12 < f["first_interior"] < 1.18 and 0.95 < f["interior"] < 1.0 and 0.38 < f["end"] < 0.42
    g = SL.frame_factors(_cfg())
    assert g["factors"]["roof"] == pytest.approx(f["first_interior"])          # the default is the governing frame
    assert [r["position"] for r in g["by_frame"]] == ["end", "first_interior", "interior", "interior", "first_interior",
                                                      "end"]
    assert SL.frame_factors(_cfg(frame_position=2))["factors"]["roof"] == pytest.approx(f["first_interior"])
    p = g["purlins"]["lines"][0]
    assert f["first_interior"] == pytest.approx(max(p["constant_stiffness"][1], p["both_sections_in_laps"][1]), abs=1e-4)


def test_partial_loading_of_reduced_roof_live_load_and_of_snow():
    full = SL.frame_factors(_cfg(Lr=20.0))["factors"]
    part = SL.frame_factors(_cfg(Lr=12.0))["factors"]
    assert full["Lr"] == pytest.approx(full["roof"]) and part["Lr"] > 1.04 * full["Lr"]
    assert part["roof"] == pytest.approx(full["roof"]) and part["roof"] < part["snow"] < part["Lr"]
    # snow: full on two adjacent bays, half elsewhere = half of (all bays + those two)
    two = SL.solve_line([1.0] * 5, [1.0, 1.0, 0.0, 0.0, 0.0], [1.0] * 5)["reactions"][1]
    every = SL.solve_line([1.0] * 5, [1.0] * 5, [1.0] * 5)["reactions"][1]
    c = SL.frame_factors(_cfg(purlin_line=dict(LINE, lap_ft=0.0)))["factors"]["snow"]
    assert c == pytest.approx((two + every) / 2.0)


def test_missing_input_takes_the_bound_and_says_so():
    r = SL.frame_factors(_cfg(purlin_line=None, girt_line=None, n_frames=None))
    assert r["purlins"]["status"] == r["girts"]["status"] == "assumed"
    assert r["factors"]["roof"] == pytest.approx(1.306, abs=0.001)
    assert "purlin_line" in r["purlins"]["notice"] and "n_frames" in r["purlins"]["notice"]
    k = SL.frame_factors(_cfg(purlin_line=None))
    assert k["factors"]["roof"] == pytest.approx(1.165, abs=0.001) and k["girts"]["status"] == "declared"
    # a declared line without the number of bays cannot be analysed: bound, not 1.0
    assert SL.frame_factors(_cfg(n_frames=None))["purlins"]["status"] == "assumed"


def test_bound_covers_declared_lines():
    for n in (3, 4, 5, 6, 9):
        for lap in (0.0, 1.0, 2.5, 3.75):
            for end in ("800Z250-54", "800Z250-68", "800Z250-97"):
                c = _cfg(n_frames=n, Lr=12.0, purlin_line=dict(section=dict(end=end, interior="800Z250-54"), lap_ft=lap))
                a, u = SL.frame_factors(c), SL.frame_factors(dict(c, purlin_line=None))
                for k in ("roof", "Lr", "snow"):
                    assert a["factors"][k] <= u["factors"][k] + 1e-9, (n, lap, end, k)
                assert a["min_dead"] >= u["min_dead"] - 1e-9
    # unequal bays: the bound follows the real bays, not equal ones
    u = SL.frame_factors(dict(spacing_ft=25.0, bays_ft=[25.0, 30.0]))["factors"]["roof"]
    assert u > 1.306 * 27.5 / 25.0


def test_simple_only_when_declared():
    r = SL.frame_factors(_cfg(purlin_line="simple", girt_line="simple"))
    assert set(r["factors"].values()) == {1.0} and r["min_dead"] == 1.0
    assert r["purlins"]["status"] == "simple" and r["purlins"]["notice"] is None


@pytest.mark.parametrize("bad, word", [
    (dict(purlin_line=dict(section="800Z250-54")), "lap_ft"), (dict(purlin_line=dict(lap_ft=1.0)), "section"),
    (dict(purlin_line="continuous"), "purlin_line"), (dict(purlin_line=dict(LINE, lap_ft=9.0)), "longer than the bay"),
    (dict(purlin_line=dict(section="NOT-A-SECTION", lap_ft=1.0)), "purlin_line"), (dict(frame_position=9), "frame_position"),
    (dict(bays_ft=[15.0, 15.0]), "n_frames"), (dict(n_frames=3, frame_position="interior"), "frame_position")])
def test_wrong_input_stops_with_a_clear_message(bad, word):
    with pytest.raises(CF.PortalInputError) as e:
        CF.run(_cfg(**bad))
    assert word in str(e.value)


# ---------------- frame ----------------

def test_frame_loads_follow_the_reactions():
    one, c = _cfg(purlin_line="simple", girt_line="simple"), _cfg(Lr=12.0, snow_pg=30.0)
    f = SL.frame_factors(c)["factors"]
    for case, k in (("D", "roof"), ("S_min", "roof"), ("S_bal", "snow"), ("S_unb_L", "roof")):
        assert _vertical(c, case) == pytest.approx(f[k] * _vertical(dict(one, snow_pg=30.0), case)), case
    assert _vertical(c, "Lr") == pytest.approx(f["Lr"] * _vertical(dict(one, Lr=12.0), "Lr"))
    w = CF.wind_cases(c)["cases"][0]["name"]
    assert _vertical(c, w) == pytest.approx(f["roof"] * _vertical(one, w))


def test_girts_load_the_columns_on_their_own():
    a, b = _cfg(purlin_line="simple", girt_line="simple"), _cfg(purlin_line="simple")
    w = CF.wind_cases(a)["cases"][0]["name"]

    def col(cfg):
        secs = dict(col=CF.frame_section(cfg["col_section"]), raf=CF.frame_section(cfg["raf_section"]))
        fr, mm, meta = CF.build_portal(cfg, secs)
        return {i: v[1] for k, i, v in CF._case_loads(fr, mm, meta, cfg, w) if k == "m"}, set(mm["col_L"] + mm["col_R"])
    (la, cols), (lb, _c) = col(a), col(b)
    f = SL.frame_factors(b)["factors"]["walls"]
    assert f > 1.1
    for i in la:
        assert lb[i] == pytest.approx(la[i] * (f if i in cols else 1.0))


def test_dead_load_that_resists_uplift_is_not_raised():
    """0.9D counts the smallest purlin reaction of the frames covered; a stated frame uses its own."""
    simple = CF.run(_cfg(purlin_line="simple", girt_line="simple"))["combos"]["(0.9-0.2SDS)D+1.00E"]
    for c in (_cfg(), _cfg(purlin_line=None, n_frames=None)):
        r = CF.run(c)
        s = r["secondary_lines"]
        assert s["min_dead"] < 1.0 < s["factors"]["roof"]
        up = r["combos"]["(0.9-0.2SDS)D+1.00E"]
        assert sum(v[1] for v in up["reactions_kip"].values()) < sum(v[1] for v in simple["reactions_kip"].values())
    own = SL.frame_factors(_cfg(frame_position="first_interior"))
    assert own["min_dead"] > 1.1


def test_seismic_weight_and_self_weight_stay_as_they_were():
    a, b = CF.run(_cfg(purlin_line="simple", girt_line="simple")), CF.run(_cfg())
    assert a["seismic_weight"]["W_kip"] == b["seismic_weight"]["W_kip"]
    assert a["frame_self_weight_kip"] == b["frame_self_weight_kip"]


def test_result_package_and_report_carry_the_factors_and_the_notice():
    import report as R
    c = _cfg(purlin_line=None, girt_line=None, n_frames=None)
    r = CF.run(c)
    assert not any("line" in w for w in r.get("preflight_warnings", [])) and sum("line not fully stated" in n for n in r["notes"]) == 2
    p = CP.build_portal_package("t", c, r)
    assert p["secondary_lines"]["factors"]["roof"] > 1.3 and any("line not fully stated" in n for n in p["notes"])
    h = R._cfs_portal_loads(c, r, p)
    h = h if isinstance(h, str) else "".join(h)
    assert "Assumption to confirm" in h and "&times; 1.31" in h
    c = _cfg()
    r = CF.run(c)
    h = R._cfs_portal_loads(c, r, CP.build_portal_package("t", c, r))
    h = h if isinstance(h, str) else "".join(h)
    assert "Assumption to confirm" not in h and "first interior frame: roof" in h
    c = _cfg(purlin_line="simple", girt_line="simple")
    r = CF.run(c)
    h = R._cfs_portal_loads(c, r, CP.build_portal_package("t", c, r))
    assert "end at every frame" in (h if isinstance(h, str) else "".join(h))


def test_open_building_gets_no_girt_notice():
    c = _cfg(girt_line=None, wind=dict(V=115.0, exposure="C", enclosure="open"))
    r = CF.run(c)
    assert r["secondary_lines"]["girts"]["status"] == "not used" and not any("Girt line" in n for n in r["notes"])
