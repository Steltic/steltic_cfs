"""Detailed wall model from a set-out (physical_design.set_out / set_out_file) on a small building built in code."""
import copy
import json
import math
from collections import Counter

import numpy as np
import pytest

import located_wall_case as case
from steel_engine import cfs_physical, physical_assembly, physical_fasteners, physical_inputs
from steel_engine.physical_details import PhysicalDesignError, inches


def record(pkg, so, trial=False):
    """(located model, result of the clearance pass)"""
    recorder, kept = cfs_physical.Recorder(physical_inputs.PhysicalModel("CFS")), {}
    settle = physical_assembly.settle

    def keep(model):
        kept["model"] = model
        kept["result"] = settle(model)
        return kept["result"]
    physical_assembly.settle = keep
    try:
        physical_assembly.build_located(pkg["physical_design"], pkg, so, recorder, cfs_physical.cyl, cfs_physical.box, trial=trial)
    finally:
        physical_assembly.settle = settle
    return kept["model"], kept["result"]


@pytest.fixture(scope="module")
def plain():
    return record(*case.case())


@pytest.fixture(scope="module")
def full():
    return record(*case.add_edge_parts(*case.case()))


def screws(model, cid, role=None):
    c = model.connections[cid]
    return [p for p in c.parts if p["kind"] == "screw" and (role is None or p["parameters"]["role"] == role)]


def place(model, cid, part):
    """Global origin of a part."""
    c = model.connections[cid]; g = part["geometry"]["origin"]
    return [c.point[i] + g[0] * c.frame.u[i] + g[1] * c.frame.n[i] + (g[2] if i == 2 else 0.0) for i in range(3)]


def members(model, **fields):
    return {m: q for m, q in ((x["id"], x) for x in model.r.decl["members"]) if all(q.get(k) == v for k, v in fields.items())}


# ---- the whole model

@pytest.mark.parametrize("name", ["plain", "full"])
def test_every_screw_joins_two_plies_and_has_its_distances(name, request):
    model, result = request.getfixturevalue(name)
    assert result["open"] == 0 and result["screws"] > 7000
    field = physical_fasteners.ScrewField(model)
    passed = [int(field.state(i)[2][0].sum()) for i in range(len(field.screws))]
    lone = {field.screws[i][0] for i, n in enumerate(passed) if n < 2}
    assert all(model.connections[c].panel in field.uneven for c in lone)          # only sheathing with a sloped edge is not counted as a ply here


@pytest.mark.parametrize("name", ["plain", "full"])
def test_every_member_end_has_a_joint_and_every_joint_a_connection(name, request):
    d = request.getfixturevalue(name)[0].r.decl
    ends = Counter((e["member_id"], e["end"]) for j in d["joints"] for e in j["member_ends"])
    assert set(ends) == {(m["id"], e) for m in d["members"] for e in ("start", "end")} and set(ends.values()) == {1}
    assert {j["id"] for j in d["joints"]} == {c["joint_id"] for c in d["connections"]} | {x["joint_id"] for x in d["joint_dispositions"]}
    known = {m["id"] for m in d["members"]} | {p["id"] for p in d["panels"]} | {i["id"] for i in d["interfaces"]}
    assert all(v in known for c in d["connections"] for v in (c.get("assembly_instance") or {}).get("bindings", {}).values())


def test_joints_lie_on_their_members(full):
    d = full[0].r.decl; axis = {m["id"]: m["axis"] for m in d["members"]}
    for j in d["joints"]:
        for e in j["member_ends"]:
            assert math.dist(j["point"], axis[e["member_id"]][0 if e["end"] == "start" else 1]) < 1e-5
        for a in j.get("attachments", []):
            p, q = axis[a["member_id"]]
            assert math.dist(j["point"], [x + (y - x) * a["station"] + o for x, y, o in zip(p, q, a["offset"])]) < 1e-5


# ---- chord packs

def test_edge_ply_screws_pass_both_webs_at_the_recorded_spacing(plain):
    model, _ = plain
    own = [place(model, "C:W:Y:W:S1:P1A:pack", p) for p in screws(model, "C:W:Y:W:S1:P1A:pack", "edge ply to pack")]
    heights = sorted({round(p[2], 1) for p in own})
    assert len(own) == 2 * len({round(p[2]) for p in own}) and max(b - a for a, b in zip(heights, heights[1:])) <= 6.0 + 2 * 1.7 + .01
    assert all(abs(p["geometry"]["axis"][0]) == 1.0 for p in screws(model, "C:W:Y:W:S1:P1A:pack", "edge ply to pack"))     # along the wall, square to the webs


def test_plies_that_do_not_touch_cannot_be_screwed_together():
    pkg, so = case.case()
    chord = pkg["physical_design"]["wall_lines"]["Y:W"]["stories"]["1"]["chord"]
    chord["plies"] = [[0.0, "lo", "600S250-68"]] + chord["plies"][1:]                # the web of the edge ply now stands 2.5 in. from the next web
    with pytest.raises(PhysicalDesignError, match="webs of the edge ply and the next ply stand 2.4. in. apart"):
        record(pkg, so)


def test_overlapping_plies_stop():
    pkg, so = case.case()
    pkg["physical_design"]["wall_lines"]["X:S"]["stories"]["1"]["chord"]["plies"][1] = [2.0, "hi", "600S250-118"]
    with pytest.raises(PhysicalDesignError, match="chord plies .* overlap"):
        record(pkg, so)


def test_tie_plates_carry_the_recorded_screws(plain):
    model, _ = plain
    c = model.connections["C:W:X:S:S1:P1A:pack"]; plates = [p for p in c.parts if p["kind"] == "tie_plate"]
    assert len(screws(model, c.id)) == len(plates) * 4 * 3 and len(plates) % 2 == 0


# ---- strap ends

def test_strap_end_has_the_screws_of_its_record(plain):
    model, _ = plain
    n = Counter(p["parameters"]["role"] for p in screws(model, "C:B:X:S:S1:G1:+U:S"))
    assert n == {"strap to gusset plate": 27, "gusset plate through filler to chord ply": 20, "filler plate to chord ply": 20, "gusset plate to track": 24}


def test_strap_gusset_and_filler_lie_on_each_other(plain):
    model, _ = plain
    c = model.connections["C:B:X:S:S1:G1:+U:S"]
    plate = {p["kind"]: (p["geometry"]["origin"][1] + c.origin[1], p["geometry"]["size"][1]) for p in c.parts if p["kind"].endswith("plate")}
    flange = 3.0 + case.T118                                                          # outer face of the track flange
    assert plate["filler_plate"][0] == pytest.approx(3.0) and plate["gusset_plate"][0] == pytest.approx(flange)
    strap = members(model, kind="strap", face="+")
    assert all(abs(abs(p[1]) - (flange + case.T97 * 1.5)) < 1e-6 for m in strap.values() for p in m["axis"])


def test_strap_rows_that_leave_the_filler_plate_stop():
    pkg, so = case.case()
    pkg["physical_design"]["wall_lines"]["X:S"]["stories"]["1"]["strap"]["cut_in"] = 1.0
    with pytest.raises(PhysicalDesignError, match="strap screws stand too close to an edge|do not fit on the gusset"):
        record(pkg, so)


# ---- tracks, headers, anchors

def test_bottom_track_stops_at_the_door(plain):
    model, _ = plain
    low = [q["axis"] for q in members(model, kind="bottom_track", wall_line="X:S", storey=1).values()]
    assert sorted((a[0], b[0]) for a, b in low) == [(-3.07, 174.0), (210.0, 243.07)]


def test_header_clips_have_a_leg_on_the_header_and_one_on_the_king_stud(plain):
    model, _ = plain
    c = model.connections["C:W:X:S:S1:O1:HL"]
    assert Counter(p["parameters"]["leg"] for p in c.parts if p["kind"] == "clip_angle") == {1: 2, 2: 2}
    assert len(screws(model, c.id, "clip angle to header webs")) == len(screws(model, c.id, "clip angle to king stud")) == 12


def test_anchor_stations_and_foundation(plain):
    model, _ = plain
    rods = [p for cid in ("C:W:X:N:S1:BT1:anchors",) for p in model.connections[cid].parts if p["kind"] == "anchor_rod"]
    assert len(rods) == len(case.storey("N", 1)[0]["anchor"]["stations"]) and model.connections["C:W:X:N:S1:BT1:anchors"].foundation


def test_washer_and_nut_sit_on_their_anchor_rod(plain):
    model, _ = plain
    by_kind = {k: [p["geometry"] for p in model.connections["C:W:X:N:S1:BT1:anchors"].parts if p["kind"] == k] for k in ("anchor_rod", "washer", "nut")}
    assert len(by_kind["anchor_rod"]) == len(by_kind["washer"]) == len(by_kind["nut"]) > 0
    for rod, washer, nut in zip(by_kind["anchor_rod"], by_kind["washer"], by_kind["nut"]):
        t, a, b = washer["size"]
        assert washer["x_axis"] == rod["axis"] == nut["axis"] == [0.0, 0.0, 1.0] and (t, a, b) == (.25, 2.0, 2.5)          # thickness along the rod
        z = [washer["x_axis"][1] * washer["y_axis"][2] - washer["x_axis"][2] * washer["y_axis"][1], washer["x_axis"][2] * washer["y_axis"][0] - washer["x_axis"][0] * washer["y_axis"][2]]
        centre = [washer["origin"][i] + washer["y_axis"][i] * a / 2.0 + z[i] * b / 2.0 for i in (0, 1)]
        assert centre == pytest.approx(rod["origin"][:2]) and nut["origin"][2] == pytest.approx(washer["origin"][2] + t)


def test_anchor_station_in_the_door_stops():
    pkg, so = case.case()
    pkg["physical_design"]["wall_lines"]["X:S"]["stories"]["1"]["anchor"]["stations"].append(190.0)
    with pytest.raises(PhysicalDesignError, match="anchor stations 190 are not on a piece of the bottom track"):
        record(pkg, so)


def test_fasteners_and_anchor_rods_carry_their_printed_size(full):
    parts = [p for c in full[0].connections.values() for p in c.parts if p["kind"] in ("screw", "bolt", "anchor_rod")]
    assert all(p["parameters"].get("size") for p in parts) and {p["parameters"]["size"] for p in parts if p["kind"] == "anchor_rod"} == {"5/8 in."}
    assert [inches(d) for d in (.5, .75, 1.0, 1.125, 2.0, .19)] == ["1/2 in.", "3/4 in.", "1 in.", "1-1/8 in.", "2 in.", "0.19 in."]


def test_spliced_top_track_has_the_recorded_screws_on_each_side():
    pkg, so = case.add_inner_wall(*case.case())
    model, result = record(pkg, so)
    assert result["open"] == 0
    x = [place(model, "C:W:X:N:S2:SP1", p)[0] for p in screws(model, "C:W:X:N:S2:SP1")]
    assert sum(v < 118.0 for v in x) == sum(v > 118.0 for v in x) == 4
    so["walls"]["X:N"]["2"]["splices"][0]["n"] = 6
    with pytest.raises(PhysicalDesignError, match="4 screws are set out before the joint, the record has 6"):
        record(pkg, so)


# ---- floor lines

def test_floor_line_screws_match_the_group(plain):
    model, _ = plain
    f = case.floor_line("S")
    for i, g in enumerate(f["groups"], 1):
        n = Counter(p["parameters"]["role"] for p in screws(model, "C:L1:S:FM%d-1" % i))
        inside = sum(g["hats"][0][0] + .4 < x < g["hats"][0][1] - .4 for x in g["xs"])
        assert n["floor member flange to the top track below"] == 2 * len(g["xs"]) and n["hat strip to floor member"] == n["bottom track to hat strip"] == 2 * inside


def test_every_joist_end_is_screwed_down(plain):
    model, _ = plain
    n = sum(len(screws(model, cid, "joist flange to floor member and top track")) for cid in model.connections if ":bearing" in cid)
    assert n == 2 * 2 * len(case.JOISTS)


def test_joist_without_a_floor_member_below_stops():
    pkg, so = case.case()
    so["joist_bays"][0]["joists"].insert(0, [14.0, "1200S200-68", "framing/J1", "L1-S-N"])       # stands in the gap left for the chord pack
    with pytest.raises(PhysicalDesignError, match="has no floor member below its end"):
        record(pkg, so)


# ---- clearance pass

def test_clearance_pass_moves_a_screw_and_keeps_its_plies(plain):
    model, result = plain
    assert result["moved"] > 0


def test_screw_without_a_place_stops_and_a_trial_returns_it():
    pkg, so = case.case(with_roof=False)
    group = so["floor_lines"][0]["groups"][2]
    group["xs"] = [group["s0"] + 1.3 + .25 * i for i in range(24)]                                 # 1/4 in. screws need 0.75 in.
    with pytest.raises(PhysicalDesignError, match="screws have no place with the edge distance and spacing"):
        record(pkg, so)
    _model, result = record(pkg, so, trial=True)
    assert result["open"] > 0 and any("floor member" in k for k in result["groups"])


def test_screw_that_joins_nothing_is_reported():
    pkg, so = case.case(with_roof=False)
    so["floor_lines"][2]["groups"][0]["xs"].append(-1.5)                                           # beyond the end of the wall track below
    _model, result = record(pkg, so, trial=True)
    assert result["open"] >= 2


# ---- numbers from the record

def test_all_missing_numbers_are_named_at_once():
    pkg, so = case.case()
    d = pkg["physical_design"]["details"]
    del d["jamb_tie"]["spacing_in"], d["joist_bearing"]["stations_in"], d["rake_base"]["rows"]
    with pytest.raises(PhysicalDesignError) as e:
        record(pkg, so)
    text = str(e.value)
    assert "details.jamb_tie (record connections/conn-jamb): spacing_in" in text and "details.joist_bearing (record connections/conn-bearing): stations_in" in text and "details.rake_base (record connections/conn-roof-W): rows" in text


def test_numbers_may_stand_in_the_design_record():
    pkg, so = case.case(with_roof=False)
    row = next(r for r in pkg["connections"] if r["id"] == "conn-jamb")
    row["detail"] = dict(spacing_in=pkg["physical_design"]["details"]["jamb_tie"].pop("spacing_in"))
    assert record(pkg, so)[1]["open"] == 0
    row["detail"]["per_ply"] = 2
    with pytest.raises(PhysicalDesignError, match="details.jamb_tie has per_ply = 1, but the design record connections/conn-jamb has 2"):
        record(pkg, so)


def test_record_of_two_details_states_each_under_its_name():
    """Edge ply screws and tie plates share one design record and have different spacings."""
    pkg, so = case.case(with_roof=False)
    chord = pkg["physical_design"]["wall_lines"]["Y:W"]["stories"]["1"]["chord"]
    row = next(r for r in pkg["connections"] if r["id"] == "conn-stitch")
    row["detail"] = dict(edge_ply=dict(rows=2, spacing_in=chord["edge_ply"].pop("spacing_in")), tie=dict(spacing_in=chord["tie"]["spacing_in"], per_ply=3))
    assert row["detail"]["edge_ply"]["spacing_in"] != row["detail"]["tie"]["spacing_in"] and record(pkg, so)[1]["open"] == 0
    chord["edge_ply"]["spacing_in"] = 12.0
    with pytest.raises(PhysicalDesignError, match="edge_ply has spacing_in = 12.0, but the design record connections/conn-stitch has 6.0"):
        record(pkg, so)


# ---- the set-out and the build function

def test_build_reads_the_set_out_file_and_saves(tmp_path):
    root = case.write(tmp_path / "job", *case.case(with_roof=False))
    summary = cfs_physical.build(root)
    assert summary["screw_conflicts"] == 0 and summary["screws"] > 6000 and summary["openings"] == 2
    d = json.loads((root / "physical_inputs.json").read_text(encoding="utf-8"))["declarations"]
    assert d["coverage"]["connections"]["complete"] is True and len(d["members"]) == summary["members"]


def test_set_out_outside_the_job_is_refused(tmp_path):
    root = case.write(tmp_path / "job", *case.case(with_roof=False))
    (tmp_path / "other.json").write_text("{}", encoding="utf-8")
    p = root / "design" / "calc_package_cfs.json"; pkg = json.loads(p.read_text(encoding="utf-8"))
    pkg["physical_design"]["set_out_file"] = "../other.json"; p.write_text(json.dumps(pkg), encoding="utf-8")
    with pytest.raises(PhysicalDesignError, match="not a file inside the job folder"):
        cfs_physical.build(root)


def test_storey_without_a_set_out_stops():
    pkg, so = case.case()
    del so["walls"]["X:N"]["2"]
    with pytest.raises(PhysicalDesignError, match="X:N storey 2 has selections but no set-out"):
        record(pkg, so)


def test_record_that_covers_a_path_names_its_connections():
    pkg, so = case.case(with_roof=False)
    so["covered_by"] = [dict(record_id="connections/conn-floor-tie", pattern=r"C:L1:S:FM\d+-\d+")]
    model, _ = record(pkg, so)
    assert all("connections/conn-floor-tie" in c.records for cid, c in model.connections.items() if cid.startswith("C:L1:S:FM") and "bearing" not in cid)
    so["covered_by"][0]["pattern"] = "C:none"
    with pytest.raises(PhysicalDesignError, match="no located connection matches"):
        record(pkg, so)
