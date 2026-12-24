"""Detailed model of a wall-framed building from a set-out: every member, plate and screw at its real place.

``physical_design`` names the selections (sections, materials, numbers of the details, design records); the set-out gives the
positions.  It stands in ``physical_design.set_out`` or in a JSON file inside the job, named by ``physical_design.set_out_file``.
See contract/BIM_EXPORT.md, "Detailed wall model from a set-out".
"""
import json
import re
from pathlib import Path

try:
    from .physical_details import PhysicalDesignError, need, require
    from .physical_fasteners import settle
    from .physical_floor import blocks, floor_details, floor_line, floor_tie, joist_bay, rod, wall_top_strap
    from .physical_located import Frame, LocatedModel
    from .physical_roof import build_roof, roof_details
    from .physical_wall import WallStorey, storey_details
except ImportError:                                   # engine modules are also imported flat
    from physical_details import PhysicalDesignError, need, require
    from physical_fasteners import settle
    from physical_floor import blocks, floor_details, floor_line, floor_tie, joist_bay, rod, wall_top_strap
    from physical_located import Frame, LocatedModel
    from physical_roof import build_roof, roof_details
    from physical_wall import WallStorey, storey_details


def read_set_out(root, pd):
    """The set-out of a job, or None when the job has only the plain selections."""
    inline, name = pd.get("set_out"), pd.get("set_out_file")
    if inline is not None and name:
        raise PhysicalDesignError("physical_design: give 'set_out' or 'set_out_file', not both")
    if not name:
        return inline
    root = Path(root).resolve()
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file():
        raise PhysicalDesignError("physical_design: set_out_file '%s' is not a file inside the job folder" % name)
    return json.loads(path.read_text(encoding="utf-8"))


def storeys(pd, so):
    """(line key, line, storey, selections with their set-out, openings) of every wall storey, from the base up."""
    walls, openings = need(so, "walls", "set_out"), so.get("openings", [])
    unknown = [key for key in walls if key not in need(pd, "wall_lines", "root")] + sorted({o["line"] for o in openings} - set(walls))
    if unknown:
        raise PhysicalDesignError("physical_design: the set-out names unknown wall lines: %s" % ", ".join(unknown))
    out = []
    for key, line in pd["wall_lines"].items():
        for k in sorted(need(line, "stories", key), key=int):
            placed = (walls.get(key) or {}).get(k)
            if placed is None:
                raise PhysicalDesignError("physical_design: %s storey %s has selections but no set-out" % (key, k))
            out.append((key, line, int(k), dict(line["stories"][k], set_out=placed), [o for o in openings if o["line"] == key and int(o["story"]) == int(k)]))
    return out


def build_located(pd, pkg, so, recorder, cyl, box, trial=False):
    """Record the model.  trial: return the screws that are still in conflict instead of stopping."""
    model = LocatedModel(pd, pkg, recorder, cyl, box)
    walls, roof = storeys(pd, so), so.get("roof") or {}
    needed = [q for _key, _line, _k, st, openings in walls for q in storey_details(model, st, openings, st["set_out"].get("posts"))]
    if so.get("jamb_blocks"):
        needed.append((model.detail("jamb_block_tie"), ("t_in", "height_in", "per_ply", "screw")))
    require(needed + floor_details(model, so) + roof_details(model, roof))
    for row in so.get("interfaces", []):
        recorder.m.record("interfaces", row)
    for key, line, k, st, openings in walls:
        WallStorey(model, key, line, k, st, openings).build()
    for q in so.get("floor_lines", []):
        floor_line(model, q)
    for q in so.get("joist_bays", []):
        joist_bay(model, q)
    for q in so.get("wall_top_straps", []):
        wall_top_strap(model, q)
    for q in so.get("rods", []):
        rod(model, q)
    for q in so.get("jamb_blocks", []):
        blocks(model, q["key"], Frame(q["direction"], q["pos_in"]), q["plies"], int(q["level"]), q["wall_line"], q["records"], "jamb block through the floor zone", model.detail("jamb_block_tie", q.get("tie")))
    build_roof(model, roof)
    for q in so.get("floor_ties", []):
        floor_tie(model, q)
    for p in so.get("decks", []):
        recorder.m.panel(p["id"], p["kind"], [[round(float(v), 6) for v in q] for q in p["vertices"]], p["thickness_in"], p["material"], level=p["level"], role=p["role"], design_record_ids=recorder.link(p["records"]))
    result = settle(model)
    if result["open"] and not trial:
        raise PhysicalDesignError("physical_design: %d screws have no place with the edge distance and spacing they need: %s" % (
            result["open"], "; ".join("%d x %s, e.g. %s" % (n, name, result["examples"][name]) for name, n in sorted(result["groups"].items())[:12])))
    for d in so.get("covered_by", []):               # a record that describes a path through connections designed under other records too
        found = [c for cid, c in model.connections.items() if re.fullmatch(d["pattern"], cid)]
        if not found:
            raise PhysicalDesignError("physical_design: record %s: no located connection matches '%s'" % (d["record_id"], d["pattern"]))
        for c in found:
            if d["record_id"] not in c.records:
                c.records.append(d["record_id"])
    model.finish()
    if so.get("reference_system"):
        recorder.decl["reference_system"] = so["reference_system"]
    recorder.decl["coverage"] = {k: dict(complete=True, basis=v) for k, v in need(pd, "coverage", "root").items()}
    return result
