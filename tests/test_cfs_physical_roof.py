"""Single-slope trusses, rake end walls, roof-to-wall panels and the parts beside them, on the small building of the located tests."""
import math
from collections import Counter

import pytest

import located_wall_case as case
from steel_engine.physical_details import PhysicalDesignError
from steel_engine.physical_located import section
from test_cfs_physical_located import full, members, place, plain, record, screws          # noqa: F401 (fixtures)


def under_deck(y):
    return case.Z0 + case.SLOPE * y


def test_top_chords_follow_the_slope_and_touch_the_deck(plain):
    model, _ = plain
    top = [q for q in members(model, kind="joist").values() if q["role"] == "roof truss top chord"]
    assert len(top) == len(case.TRUSSES)
    down = section("362S162-54")["depth"] / 2.0 / math.cos(math.atan(case.SLOPE))
    for q in top:
        (_, y0, z0), (_, y1, z1) = q["axis"]
        assert (z1 - z0) / (y1 - y0) == pytest.approx(case.SLOPE) and z0 + down == pytest.approx(under_deck(y0)) and z1 + down == pytest.approx(under_deck(y1))


def test_heel_and_truss_joint_have_the_recorded_screws(plain):
    model, _ = plain
    n = Counter(p["parameters"]["role"] for p in screws(model, "C:F:L2:T1:T004:heelA"))
    assert n == {"clip angles through chord and end vertical": 4, "clip angle and chord to the wall top track": 4, "clip angle to the wall top track": 4}
    assert len(screws(model, "C:F:L2:T1:T004:topB")) == 8


def test_truss_webs_are_delegated_to_the_supplier(plain):
    model, _ = plain
    rows = [c for c in model.r.decl["connections"] if c["id"].endswith(":webs")]
    assert len(rows) == len(case.TRUSSES) and all(c["scope"] == "delegated" and c["interface_id"] == "IF:truss-webs" and c["responsible_party"] == "truss supplier" for c in rows)


def test_joint_screws_that_do_not_fill_the_rows_stop():
    pkg, so = case.case()
    so["roof"]["trusses"][0]["spans"][0]["n_joint"] = 7
    with pytest.raises(PhysicalDesignError, match="7 screws do not fill 2 rows"):
        record(pkg, so)


def test_rake_studs_stand_between_the_wall_top_and_the_sloped_track(plain):
    model, _ = plain
    studs = [q for q in members(model, kind="stud").values() if q["role"] == "rake wall stud"]
    zw = case.LEVEL[2] + case.T118
    assert len(studs) == 12
    lowest = {round(lo + (t if side == "lo" else section(sec)["flange"] - t), 3): lo for lo, side, sec in case.roof()["rake_walls"][0]["studs"] for t in [section(sec)["t"] / 2.0]}
    for q in studs:                                      # the square cut touches the sloped track at the lower edge of the flange
        (_, y, z0), (_, _, z1) = q["axis"]
        track = case.T68 / math.cos(math.atan(case.SLOPE))
        assert z0 == pytest.approx(zw + case.T54) and z1 == pytest.approx(under_deck(lowest[round(y, 3)]) - track, abs=1e-4)


def test_rake_wall_base_leaves_the_rod_plates_free(plain):
    model, _ = plain
    low = sorted((q["axis"][0][1], q["axis"][1][1]) for q in members(model, kind="bottom_track", wall_line="Y:W").values() if q["role"] == "rake wall bottom track")
    plates = [(p[1] - 7.25, p[1] + 7.25) for p in (place(model, "C:R:Y:W:G1%s:S2:plate" % e, next(x for x in model.connections["C:R:Y:W:G1%s:S2:plate" % e].parts if x["kind"] == "nut")) for e in "AB")]
    assert all(b <= p or a >= q for a, b in low for p, q in plates)


def test_roof_panels_reach_from_the_wall_top_to_the_deck(plain):
    model, _ = plain
    p = {x["id"]: x["vertices"] for x in model.r.decl["panels"]}
    rake = p["P:RW:W:1+"]
    assert [round(v[2], 3) for v in rake] == [round(z, 3) for z in (240 + case.T118, 240 + case.T118, under_deck(rake[2][1]), under_deck(rake[3][1]))]
    assert max(v[2] for v in p["P:RP:S"]) == pytest.approx(under_deck(-1.3117 - 1.8125) - .02) and min(v[2] for v in p["P:RP:S"]) == 240.0


def test_edge_screws_follow_the_recorded_spacing(plain):
    model, _ = plain
    s = sorted(place(model, "C:RW:W:1+", q)[1] for q in screws(model, "C:RW:W:1+", "sheathing to sloped top track"))
    assert max(b - a for a, b in zip(s, s[1:])) <= 4.0 + 2 * .45 + 1e-6


@pytest.fixture(scope="module")
def inner():
    return record(*case.add_inner_wall(*case.case()))


def test_slotted_clip_at_every_named_truss(inner):
    model, result = inner
    assert result["open"] == 0
    ids = [cid for cid in model.connections if cid.startswith("C:SL:M:")]
    assert len(ids) == sum(g > 0 for _x, g in case.TRUSSES)
    assert all(Counter(p["parameters"]["role"] for p in screws(model, cid)) == {"clip angle to wall track": 2, "clip angle to truss chord in the slot": 2} for cid in ids)


def test_slotted_clip_without_a_wall_below_stops():
    pkg, so = case.add_inner_wall(*case.case())
    so["walls"]["X:M"]["2"].update(top_pieces=[[4.2, 150.0]], bottom_pieces=[[4.2, 150.0]], studs=[s for s in so["walls"]["X:M"]["2"]["studs"] if s[0] < 145.0])
    with pytest.raises(PhysicalDesignError, match="no wall top track below truss 7"):
        record(pkg, so)


def test_horizontal_joint_of_the_rake_sheathing_has_blocks(inner):
    model, _ = inner
    blocks = [m for m in model.members if m.startswith("RW:W:Z1:K")]
    seam = [place(model, "C:RW:W:1+", s)[2] for s in screws(model, "C:RW:W:1+", "sheathing to block")]
    z = case.LEVEL[2] + case.T118 + 18.0
    assert blocks and min(seam) == pytest.approx(z - .45, abs=.5) and max(seam) == pytest.approx(z + .45, abs=.5) and len(seam) >= 4 * len(blocks)


def test_extra_heel_screws_only_where_they_are_named(full):
    model, _ = full
    n = [len(screws(model, "C:F:L2:T1:T%03d:heel%s" % (i, e), "chord flange to the wall top track")) for i in (1, 3, 4) for e in "AB"]
    assert n == [4, 0, 4, 0, 0, 0]


def test_panel_strip_is_below_the_chords_and_screwed_to_chords_blocking_and_ledger(full):
    model, _ = full
    panel = next(p for p in model.r.decl["panels"] if p["kind"] == "horizontal_panel_strip")
    assert "wall_line" not in panel and panel["level"] == 2 and max(v[2] for v in panel["vertices"]) < case.LEVEL[2]
    n = Counter(p["parameters"]["role"] for p in screws(model, "C:ES:W:1"))
    assert set(n) == {"strip sheathing to the truss chord", "strip sheathing to the strap blocking", "strip sheathing to the ledger angle"}
    assert len(members(model, kind="strip_blocking")) == 3 and len(members(model, kind="ledger")) == 4


def test_ledger_needs_a_track_behind_it():
    pkg, so = case.add_edge_parts(*case.case())
    so["roof"]["panel_strips"][0]["ledger"]["pieces"] = [[28.0, 39.0]]                             # over a rod plate, between two track pieces
    with pytest.raises(PhysicalDesignError, match="no rake wall bottom track behind the ledger"):
        record(pkg, so)


def test_brace_set_straps_end_on_their_blocks(full):
    model, _ = full
    straps = [q for q in members(model, kind="brace_strap").values() if q["role"] == "inclined strap of a brace set"]
    assert len(straps) == 2 and all(q["axis"][1][2] > q["axis"][0][2] + 10 for q in straps)
    assert all(len(screws(model, "C:%s:%s" % (q["id"], e), "inclined strap to block")) == 2 for q in straps for e in "SE")


def test_bent_clip_names_an_existing_stud():
    pkg, so = case.add_edge_parts(*case.case())
    so["roof"]["brace_clips"][0]["stud"] = "RW:W:ST99"
    with pytest.raises(PhysicalDesignError, match="unknown stud: RW:W:ST99"):
        record(pkg, so)


def test_chord_strap_laps_and_end_screws(full):
    model, _ = full
    first = "C:CS:S:1"
    assert len(screws(model, first, "lap of two chord strap pieces")) == 8 and len(screws(model, first, "chord strap to the sloped top track")) == 4
    pkg, so = case.add_edge_parts(*case.case())
    so["roof"]["chord_straps"][0]["pieces"][1][0] = 124.0
    with pytest.raises(PhysicalDesignError, match="the pieces overlap by 6.00 in., the record has a lap of 12 in."):
        record(pkg, so)


def test_tie_strap_across_the_floor_replaces_the_track_screws(full, plain):
    c = full[0].connections["C:FT:X:S:O1L"]
    n = Counter(p["parameters"]["role"] for p in c.parts if p["kind"] == "screw")
    assert n == {"tie strap to the stud above": 8, "tie strap to the wall below": 8} and "W:X:S:S1:O1L:K2" in c.also
    at = lambda m: [s for s in screws(m[0], "C:W:X:S:S2:BT1:studs") if 170.5 < place(m[0], "C:W:X:S:S2:BT1:studs", s)[0] < 174.2]
    assert at(plain) and not at(full)


def test_two_screws_in_each_flange_of_a_jamb_stud(full, plain):
    right = lambda m: [s for s in screws(m[0], "C:W:X:S:S2:BT1:studs") if 210.0 < place(m[0], "C:W:X:S:S2:BT1:studs", s)[0] < 213.3]
    assert len(right(plain)) == 4 and len(right(full)) == 8
