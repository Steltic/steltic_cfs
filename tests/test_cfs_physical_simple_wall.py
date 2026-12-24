"""Wall model from plain selections (no set-out): every screw goes through the steel it joins, parts do not share one place,
and number, rows and spacing come from the selection.  The small building is built in code; its values are invented."""
import copy

import pytest

from steel_engine import cfs_physical, physical_inputs
from steel_engine.cfs_physical import PhysicalDesignError

T = {54: .0566, 68: .0713, 97: .1017}
SCREW = dict(screw="No. 10", screw_d_in=.19, screw_material="SCREW")


def selections():
    track = dict(section="600T200-68", material="STEEL")
    stud = dict(section="600S162-54", material="STEEL", spacing_in=24.0, record="studs/stud")
    tie = dict(t_in=T[54], height_in=4.0, per_ply=2, pitch_in=2.0, spacing_in=24.0, clear_ends_in=20.0)
    chord = dict(section="600S162-54", material="STEEL", n=4, record="studs/chord", stitch_record="connections/stitch", tie=tie, stitch=dict(rows=2, gauge_in=3.0, spacing_in=12.0, end_in=6.0))
    base = dict(track=track, stud=stud, chord=chord, rod=dict(d_in=.75, material="ROD", record="holddowns/hd"), anchor=dict(d_in=.625, spacing_in=32.0, material="ROD", embed_in=8.0, record="anchorage/anchor"))
    sheathing = dict(SCREW, thickness_in=.4375, material="OSB", faces=2, edge_in=4.0, field_in=12.0, record="wall_lines/wall")
    strap = dict(SCREW, width_in=4.0, t_in=T[54], faces=2, material="STEEL", record="wall_lines/wall", gusset=dict(t_in=T[54], size_in=20.0, material="STEEL"), n_strap=12, per_row=3, first_in=5.0, pitch_in=1.0, gauge_in=1.25,
                 n_gusset=32, chord_pitch_in=1.5, track_pitch_in=1.0, connection_record="connections/strap")
    header = dict(section="1000S162-54", material="STEEL", n=2, record="framing/header")
    opening = dict(header=header, jamb=dict(section="600S162-54", material="STEEL", n=3), clip_record="connections/clip", clip_screws=8, story=1, width_ft=3.0, head_ft=7.0)
    line = lambda d, pos, end, storey: dict(direction=d, pos_ft=pos, start_ft=0.0, end_ft=end, stories={"1": storey})
    return dict(
        schema="steltic.cfs_physical_design", version=1, kind="wall", floor_zone_in=12.0, wall_depth_in=6.0, materials={m: dict(specification=m.lower()) for m in ("STEEL", "SCREW", "ROD", "OSB", "DECK")},
        fasteners=dict(frame_screw=dict(size="No. 10", d_in=.19, material="SCREW", record="connections/frame")), foundation=dict(responsible_party="foundation designer", detail_ref=dict(id="F", revision="1")),
        details=dict(header_clip=dict(t_in=T[54], leg_in=2.0, height_in=8.0), joist_bearing=dict(stations_in=[.85, 2.35])), coverage={k: "test" for k in ("primary_members", "secondary_members", "openings", "connections")},
        wall_lines={"X:S": line("X", 0.0, 24.0, dict(base, segments_ft=[[1.0, 9.0]], sheathing=sheathing)), "X:N": line("X", 12.0, 24.0, dict(base, segments_ft=[[1.0, 11.0]], strap=strap))},
        openings=[dict(opening, id="D1", line="X:S", start_ft=14.0, sill_ft=0.0, kind="door"), dict(opening, id="W1", line="X:N", start_ft=16.0, sill_ft=3.0, kind="window")],
        floors=[dict(level=1, kind="roof", sheathing=dict(thickness_in=.71875, material="DECK", records=["diaphragms/dia"]),
                     zones=[dict(id="Z1", x_ft=[0.0, 24.0], y_ft=[0.0, 12.0], span="Y", supports=["X:S", "X:N"], bearing_record="connections/bearing", joist=dict(section="1000S162-54", material="STEEL", spacing_in=24.0, record="framing/joist"))])])


PACKAGE = {t: [dict(id=i) for i in ids] for t, ids in dict(wall_lines=["wall"], studs=["stud", "chord"], holddowns=["hd"], anchorage=["anchor"], framing=["header", "joist"], diaphragms=["dia"],
                                                           connections=["frame", "stitch", "strap", "clip", "bearing"]).items()}


def built(pd=None, package=None, height=9.0):
    model = physical_inputs.PhysicalModel("CFS")
    cfs_physical.WallModel(dict(heights_ft=[height], plan_ft=(24.0, 12.0)), package or PACKAGE, pd or selections(), cfs_physical.Recorder(model)).build()
    return model.value["declarations"]


@pytest.fixture(scope="module")
def d():
    return built()


def parts(d, cid):
    """Parts of a connection with global coordinates: (part, function from local to global)."""
    a = next(c for c in d["connections"] if c["id"] == cid)["assembly_instance"]
    t = next(t for t in d["assemblies"] if t["id"] == a["template_id"]); x, y, o = a["x_axis"], a["y_axis"], a["origin"]
    z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
    turn = lambda v: [v[0] * x[i] + v[1] * y[i] + v[2] * z[i] for i in range(3)]
    for p in t["parts"]:
        g = p["geometry"]; start = [o[i] + turn(g["origin"])[i] for i in range(3)]
        far = turn([g["length"] * v for v in g["axis"]]) if g["type"] == "cylinder" else turn(g["size"])
        yield p, sorted_box(start, [a + b for a, b in zip(start, far)])


def sorted_box(a, b):
    return [min(p, q) for p, q in zip(a, b)], [max(p, q) for p, q in zip(a, b)]


def row(d, mid):
    return next(m for m in d["members"] if m["id"] == mid)


def studs(d, line, role):
    """(station of the web, direction of the flange) of the studs of one role."""
    return sorted((m["axis"][0][0], m["local_y"][0]) for m in d["members"] if m["kind"] == "stud" and m["wall_line"] == line and m["role"] == role)


# ---- chord packs

def test_webs_that_touch_stand_one_thickness_apart(d):
    s = [x for x, _ in studs(d, "X:S", "chord stud")][:4]
    assert [round(x, 4) for x in s] == [round(12.0 + v, 4) for v in (.0283, 3.25 - .0283, 3.25 + .0283, 6.5 - .0283)]


def test_chord_plies_are_tied_by_plates_on_both_faces(d):
    row_ = list(parts(d, "C:X:S:S1:G1:A:stitch"))
    plates = [b for p, b in row_ if p["kind"] == "tie_plate"]
    assert plates and len(plates) % 2 == 0 and all(b[0][0] == pytest.approx(12.0) and b[1][0] == pytest.approx(18.5) for b in plates)
    screws = [b for p, b in row_ if p["parameters"]["role"] == "tie plate to the plies"]
    assert len(screws) == len(plates) * 4 * 2
    assert {round((b[0][0] - 12.0) / 1.625 - .5, 3) for b in screws} == {0.0, 1.0, 2.0, 3.0}             # in the middle of a flange, never on a seam
    centres = sorted({round((b[0][2] + b[1][2]) / 2, 3) for b in plates})
    assert max(q - p for p, q in zip(centres, centres[1:])) <= 24.0 + 1e-6


def test_web_screws_run_along_the_wall_through_touching_webs(d):
    own = [(p, b) for p, b in parts(d, "C:X:S:S1:G1:A:stitch") if p["parameters"]["role"] == "chord ply interconnection"]
    assert own and all(abs(p["geometry"]["axis"][0]) == 1.0 and b[0][0] < 15.25 - T[54] and b[1][0] > 15.25 + T[54] for p, b in own)
    heights = sorted({round(b[0][2], 3) for _p, b in own})
    assert len(own) == 2 * len(heights) and max(q - p for p, q in zip(heights, heights[1:])) <= 12.0 + 1e-6


def test_chord_pack_without_tie_numbers_stops():
    pd = selections(); pd["wall_lines"]["X:S"]["stories"]["1"]["chord"] = {k: v for k, v in pd["wall_lines"]["X:S"]["stories"]["1"]["chord"].items() if k != "tie"}
    with pytest.raises(PhysicalDesignError, match="X:S storey 1 chord.tie .record connections/stitch.: t_in, height_in, per_ply, pitch_in, spacing_in, clear_ends_in"):
        built(pd)


# ---- tracks, sheathing, anchors

def test_bottom_track_stops_at_the_door_and_runs_below_the_window(d):
    low = lambda line: sorted((m["axis"][0][0], m["axis"][1][0]) for m in d["members"] if m["kind"] == "bottom_track" and m["wall_line"] == line)
    assert low("X:S") == [(0.0, 168.0), (204.0, 288.0)] and low("X:N") == [(0.0, 288.0)]


def test_studs_are_joined_to_the_track_piece_they_stand_in(d):
    axis = {m["id"]: m["axis"] for m in d["members"]}
    for j in d["joints"]:
        for a in j.get("attachments", []):
            p, q = axis[a["member_id"]]
            assert max(abs(v - (x + (y - x) * a["station"] + o)) for v, x, y, o in zip(j["point"], p, q, a["offset"])) < 1e-5


def test_sheathing_lies_outside_the_track_flange(d):
    inner = [min(abs(v[1]) for v in p["vertices"]) - p["thickness"] / 2.0 for p in d["panels"] if p["kind"] == "wall_sheathing"]
    assert len(inner) == 2 and all(y >= 3.0 + T[68] - 1e-6 for y in inner)


def test_spacing_is_never_wider_than_the_record(d):
    rods = sorted(b[0][0] for p, b in parts(d, "C:X:S:S1:G1:anchors") if p["kind"] == "anchor_rod")
    assert max(q - p for p, q in zip(rods, rods[1:])) <= 32.0 + 1e-6
    bottom = sorted(b[0][0] for p, b in parts(d, "C:P:X:S:S1:G1:F1") if p["kind"] == "screw" and abs(b[0][2] - 1.0) < .15)
    assert max(q - p for p, q in zip(bottom, bottom[1:])) <= 4.0 + 1e-6


def test_horizontal_sheet_joint_comes_from_the_selection_with_its_blocking():
    pd = selections()
    with pytest.raises(PhysicalDesignError, match="sheet_height_in"):
        built(pd, height=10.0)
    for line in pd["wall_lines"].values():
        if "sheathing" in line["stories"]["1"]:
            line["stories"]["1"]["sheathing"] = dict(line["stories"]["1"]["sheathing"], sheet_height_in=96.0)
    with pytest.raises(PhysicalDesignError, match="needs 'blocking'"):
        built(pd, height=10.0)
    pd["wall_lines"]["X:S"]["stories"]["1"]["sheathing"]["blocking"] = dict(width_in=4.0, t_in=T[54], material="STEEL")
    own = list(parts(built(pd, height=10.0), "C:P:X:S:S1:G1:F1"))
    strap = next(b for p, b in own if p["parameters"]["role"].startswith("strap blocking"))
    row_ = [b for p, b in own if p["kind"] == "screw" and abs((b[0][2] + b[1][2]) / 2 - 96.0) < .15]
    assert len(row_) > 10 and all(b[0][1] < strap[0][1] and b[1][1] > strap[1][1] and strap[0][2] < 96.0 < strap[1][2] for b in row_)


# ---- strap ends

def test_gusset_lies_on_the_track_flange_and_its_chord_screws_hit_the_plies(d):
    own = list(parts(d, "C:B:X:N:S1:G1:F1U:A"))
    gusset = next(b for p, b in own if p["kind"] == "gusset_plate")
    assert gusset[0][1] == pytest.approx(144.0 + 3.0 + T[68])
    x = [(b[0][0] + b[1][0]) / 2 - 12.0 for p, b in own if p["parameters"]["role"] == "gusset to chord stud"]
    assert len(x) == 16 and {round(v / 1.625 - .5, 3) for v in x} == {0.0, 1.0, 2.0, 3.0}


def test_strap_screws_follow_the_selected_rows(d):
    own = [p["geometry"]["origin"] for p, _b in parts(d, "C:B:X:N:S1:G1:F1U:A") if p["parameters"]["role"] == "strap to gusset"]
    m = row(d, "B:X:N:S1:G1:F1U"); a, b = m["axis"]; n = sum((q - p) ** 2 for p, q in zip(a, b)) ** .5; cx, cz = (b[0] - a[0]) / n, (b[2] - a[2]) / n
    assert len(own) == 12 and sorted({round(x * cx + z * cz, 3) for x, _y, z in own}) == [5.0, 6.0, 7.0, 8.0] and sorted({round(z * cx - x * cz, 3) for x, _y, z in own}) == [-1.25, 0.0, 1.25]


@pytest.mark.parametrize("change, text", [(dict(pitch_in=5.0), "leave the 20 in. gusset plate"), (dict(gauge_in=2.0), "do not fit across the 4 in. strap"), (dict(chord_pitch_in=6.5), "do not fit on the 20 in. plate")])
def test_strap_end_that_does_not_fit_stops(change, text):
    pd = selections(); storey = pd["wall_lines"]["X:N"]["stories"]["1"]; storey["strap"] = dict(storey["strap"], **change)
    with pytest.raises(PhysicalDesignError, match=text):
        built(pd)


# ---- headers and joists

def test_header_clips_have_a_leg_on_the_header_and_one_on_the_jamb_web(d):
    for cid, face, inward in (("C:W:X:S:S1:H:D1:A", 168.0, 1.0), ("C:W:X:S:S1:H:D1:B", 204.0, -1.0)):
        own = list(parts(d, cid))
        legs = {leg: [b for p, b in own if p["parameters"].get("leg") == leg] for leg in (1, 2)}
        assert len(legs[1]) == len(legs[2]) == 2
        assert sorted(round(b[0][1] if b[0][1] > 0 else b[1][1], 4) for b in legs[1]) == [-T[54], T[54]]          # on the outside of the two header webs
        web = next(x for x, _f in studs(d, "X:S", "jamb stud") if abs(x - (face - inward * T[54] / 2)) < 1e-4)
        jamb = [b for p, b in own if p["parameters"]["role"] == "clip to jamb"]
        assert len(jamb) == 8 and all(b[0][0] < web - T[54] / 2 + 1e-6 and b[1][0] > web + T[54] / 2 - 1e-6 for b in jamb)
        assert all(any(leg[0][1] < b[0][1] and leg[1][1] > b[1][1] for leg in legs[2]) for b in jamb)


def test_header_clip_numbers_are_required():
    pd = selections(); del pd["openings"][0]["clip_screws"], pd["details"]["header_clip"]["leg_in"]
    with pytest.raises(PhysicalDesignError, match="details.header_clip .record connections/clip.: clip_screws, leg_in"):
        built(pd)


def test_joist_bearing_screws_pass_the_joist_flange_over_the_track(d):
    for tag, wall, inward in (("A", 0.0, 1.0), ("B", 144.0, -1.0)):
        own = [b for p, b in parts(d, "C:L1:Z1:%s:bearing" % tag) if p["kind"] == "screw"]
        joists = [m["axis"][0][0] for m in d["members"] if m["kind"] == "joist"]
        assert len(own) == 2 * len(joists)
        for b in own:
            x, y = (b[0][0] + b[1][0]) / 2, (b[0][1] + b[1][1]) / 2
            assert .285 <= inward * (y - wall) <= 3.0 - .285 and any(j < x < j + 1.625 for j in joists)


def test_joist_bearing_beyond_the_track_stops():
    pd = selections(); pd["details"]["joist_bearing"]["stations_in"] = [.85, 3.5]
    with pytest.raises(PhysicalDesignError, match="do not all pass the joist flange"):
        built(pd)


# ---- numbers

def test_all_missing_numbers_stand_in_one_message():
    pd = selections(); storey = pd["wall_lines"]["X:N"]["stories"]["1"]
    storey["strap"] = {k: v for k, v in storey["strap"].items() if k not in ("pitch_in", "gauge_in")}; del pd["details"]
    with pytest.raises(PhysicalDesignError) as e:
        built(pd)
    assert all(t in str(e.value) for t in ("X:N storey 1 strap (record connections/strap): pitch_in, gauge_in", "details.header_clip", "details.joist_bearing (record connections/bearing): stations_in"))


def test_numbers_of_the_design_record_are_used():
    pd, package = selections(), copy.deepcopy(PACKAGE); del pd["details"]["joist_bearing"]
    next(r for r in package["connections"] if r["id"] == "bearing")["detail"] = dict(stations_in=[.6, 1.5, 2.4])
    assert len([1 for p, _b in parts(built(pd, package), "C:L1:Z1:A:bearing") if p["kind"] == "screw"]) == 3 * 11


def test_one_record_may_state_two_details():
    pd, package = selections(), copy.deepcopy(PACKAGE); chord = pd["wall_lines"]["X:S"]["stories"]["1"]["chord"]
    chord["tie"], chord["stitch"] = {k: v for k, v in chord["tie"].items() if k != "spacing_in"}, {k: v for k, v in chord["stitch"].items() if k != "spacing_in"}
    pd["wall_lines"]["X:N"]["stories"]["1"]["chord"] = chord
    row_ = next(r for r in package["connections"] if r["id"] == "stitch"); row_["detail"] = dict(tie=dict(spacing_in=24.0), stitch=dict(spacing_in=6.0))
    own = [b for p, b in parts(built(pd, package), "C:X:S:S1:G1:A:stitch") if p["parameters"]["role"] == "chord ply interconnection"]
    heights = sorted({round(b[0][2], 3) for b in own})
    assert max(q - p for p, q in zip(heights, heights[1:])) <= 6.0 + 1e-6


def test_every_member_end_has_one_joint(d):
    ends = [(e["member_id"], e["end"]) for j in d["joints"] for e in j["member_ends"]]
    assert len(ends) == len(set(ends)) and {m for m, _e in ends} == {m["id"] for m in d["members"]} and len(ends) == 2 * len(d["members"])
