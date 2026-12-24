"""Shared recorder functions of the CFS physical builders: profiles, joints with offsets, numbers of repeated details."""
import copy
import json
from pathlib import Path

import pytest

from steel_engine import cfs_physical, physical_catalog, physical_details, physical_inputs
from steel_engine.bim_contract import validate


def recorder():
    return cfs_physical.Recorder(physical_inputs.PhysicalModel("CFS"))


def rows(r, collection):
    return {x["id"]: x for x in r.decl[collection]}


def two_members(offsets):
    """A joist whose modelled end stops 2.5 in. short of the joint point on the wall line."""
    r = recorder()
    r.material("S", dict(specification="steel"))
    c = r.channel("600S162-54")
    r.member("post", "stud", [[0, 0, 0], [0, 0, 100]], c, "S", [1, 0, 0], 0)
    r.member("joist", "joist", [[2.5, 0, 100], [80, 0, 100]], c, "S", [0, 1, 0], 0)
    r.joint("J1", [0, 0, 100], 1, [("post", "end"), ("joist", "start")], offsets=offsets)
    return r


def contract_codes(r, joint):
    """Findings of the BIM contract for the recorded members and this joint, inside the synthetic package of the contract tests."""
    p = json.loads((Path(__file__).parent / "fixtures" / "synthetic_bim_package.json").read_text(encoding="utf-8"))
    for k in ("members", "profiles", "materials"):
        p["physical"][k] = [dict(x, status="declared") for x in copy.deepcopy(r.decl[k])]
    p["physical"]["joints"], p["physical"]["joint_dispositions"] = [joint], []
    return {f["code"] for f in validate(p)}


def test_joint_offset_is_joint_point_minus_modelled_member_end():
    r = two_members({"joist": [-2.5, 0, 0], "post": [0, 0, 0]})
    joint = rows(r, "joints")["J1"]
    by = {e["member_id"]: e for e in joint["member_ends"]}
    assert by["joist"]["joint_offset"] == [-2.5, 0.0, 0.0]
    assert "joint_offset" not in by["post"]                       # a zero offset is left out: present output stays the same
    codes = contract_codes(r, joint)
    assert "schema" not in codes and "joint_placement" not in codes
    turned = copy.deepcopy(joint)
    next(e for e in turned["member_ends"] if e["member_id"] == "joist")["joint_offset"] = [2.5, 0.0, 0.0]
    assert "joint_placement" in contract_codes(r, turned)


def test_joint_offset_with_the_wrong_sign_stops():
    with pytest.raises(cfs_physical.PhysicalDesignError, match="joint J1: the offset .* of joist"):
        two_members({"joist": [2.5, 0, 0]})


def test_joint_without_offsets_is_written_as_before():
    r = recorder()
    r.joint("J", [1, 2, 3], 0, [("a", "start")])
    assert rows(r, "joints")["J"] == dict(id="J", point=[1.0, 2.0, 3.0], level=0, member_ends=[dict(member_id="a", end="start")])


def test_zee_lips_slope_outward_in_every_recorder():
    r = recorder()
    assert r.zee("800Z250-68") == r.channel("800Z250-68") == "800Z250-68"
    z = rows(r, "profiles")["800Z250-68"]
    assert z["family"] == "z" and z["lip_inside"] is False and z["lip_angle_deg"] == 130.0
    assert "outward" in z["selection_source"]["basis"]
    m = physical_inputs.PhysicalModel("CFS")
    physical_catalog.selected_profile(m, "800Z250-68")
    c = m.value["declarations"]["profiles"][0]
    assert (c["family"], c["lip_inside"], c["lip_angle_deg"], c["dimensions"]) == ("z", False, 130.0, z["dimensions"])


def test_zee_lips_follow_the_section_library(monkeypatch):
    """The recorders state no angle of their own: another lip in the library is another lip in the model."""
    monkeypatch.setattr(cfs_physical.cfs_sections, "lip_profile_fields", lambda p: dict(lip_angle_deg=135.0, lip_inside=False))
    r = recorder(); r.zee("800Z250-68")
    m = physical_inputs.PhysicalModel("CFS"); physical_catalog.selected_profile(m, "800Z250-68")
    assert rows(r, "profiles")["800Z250-68"]["lip_angle_deg"] == m.value["declarations"]["profiles"][0]["lip_angle_deg"] == 135.0


def test_channel_profiles_are_unchanged():
    r = recorder()
    r.channel("600S162-54"); r.channel("600T200-54")
    p = rows(r, "profiles")
    assert p["600S162-54"]["family"] == "channel" and p["600S162-54"]["lip_inside"] is True and "lip_angle_deg" not in p["600S162-54"]
    assert p["600T200-54"]["dimensions"]["d"] == pytest.approx(6.0 + 2 * .0566)
    with pytest.raises(cfs_physical.PhysicalDesignError, match="not a zee"):
        r.zee("600S162-54")


def test_angle_profile():
    r = recorder()
    assert r.angle(2, 1.5, .0566) == r.angle(2, 1.5, .0566)
    p = [x for x in r.decl["profiles"]]
    assert len(p) == 1 and p[0]["family"] == "angle" and p[0]["dimensions"] == dict(h=2.0, b=1.5, t=.0566)


def test_detail_numbers_come_from_the_record_or_the_selection():
    pkg = dict(connections=[dict(id="conn-tie", detail=dict(per_ply=3, spacing_in=24))])
    pd = dict(details=dict(jamb_tie=dict(record="connections/conn-tie", t_in=.0566)))
    d = physical_details.Details(pd, pkg).get("jamb_tie")
    assert (d["per_ply"], d["spacing_in"], d["t_in"], d.record) == (3, 24, .0566, "connections/conn-tie")
    with pytest.raises(physical_details.PhysicalDesignError, match="details.jamb_tie needs 'end_in'.*connections/conn-tie"):
        d["end_in"]


def test_detail_that_contradicts_its_record_stops():
    pkg = dict(connections=[dict(id="conn-tie", detail=dict(per_ply=3))])
    pd = dict(details=dict(jamb_tie=dict(record="connections/conn-tie", per_ply=4)))
    with pytest.raises(physical_details.PhysicalDesignError, match="per_ply = 4, but the design record connections/conn-tie has 3"):
        physical_details.Details(pd, pkg).get("jamb_tie")


def test_missing_numbers_are_named_in_one_message():
    pd = dict(details=dict(a=dict(x=1), b=dict(record="connections/c")))
    ds = physical_details.Details(pd, {})
    with pytest.raises(physical_details.PhysicalDesignError) as e:
        physical_details.require([(ds.get("a"), ["x", "y", "z"]), (ds.get("b"), ["n"])])
    assert "details.a: y, z" in str(e.value) and "details.b (record connections/c): n" in str(e.value)
