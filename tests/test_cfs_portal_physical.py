"""Physical portal model (steel_engine/cfs_physical_portal.py and the portal_*.py modules).

The buildings are written out here: configuration and selections only, no finished job.  They are set-out cases, not designs.  The checks read the
exported declarations alone: where a fastener stands, which steel it passes, where a member ends.
"""
import copy
import math
import os
import sys
from collections import Counter, defaultdict

import pytest

ENGINE = os.path.join(os.path.dirname(__file__), "..", "steel_engine")
if ENGINE not in sys.path:
    sys.path.insert(0, ENGINE)

import bim_assemblies          # noqa: E402
import bim_contract            # noqa: E402
import cfs_physical            # noqa: E402
import cfs_physical_portal     # noqa: E402
import cfs_sections            # noqa: E402
import physical_inputs         # noqa: E402

STOP = cfs_physical.PhysicalDesignError
ZEE, PL, BO, AN, SC, WE = "ZEE50", "PL50", "A325", "ROD36", "NO12", "E70"
MATERIALS = {m: dict(specification=m, record="materials/@%d" % i) for i, m in enumerate((ZEE, PL, BO, AN, SC, WE))}
COVERAGE = dict(primary_members="Frames", secondary_members="Purlins and girts", openings="None", connections="All connections of the modelled members")
FOUNDATION = dict(responsible_party="Foundation engineer", detail_ref=dict(id="ANCHORAGE", revision="1"))
SCREW = dict(screw_d_in=0.216, screw_material=SC)
HALF = dict(bolt_d_in=0.5, bolt_material=BO)


# ---------------------------------------------------------------------------------------------- buildings

def design(frame, **more):
    return dict(schema=cfs_physical.SCHEMA, version=1, kind="portal", materials=copy.deepcopy(MATERIALS), foundation=copy.deepcopy(FOUNDATION), coverage=dict(COVERAGE), frame=frame, **more)


def interconnect(first=24.0, last=-24.0, gauge=7.0):
    return dict(HALF, record="schedules/frame", gap_in=0.5, first_in=first, last_in=last, spacing_in=36.0, gauge_in=gauge, plate_length_in=4.0, plate_edge_in=1.5, plate_material=PL)


def support(**kw):
    return dict(SCREW, plate_material=PL, sole_t_in=0.25, sole_w_in=[-3.75, 2.75], cleat_t_in=0.375, cleat_length_in=10.0, cleat_short_in=0.75, screw_x_in=[0.0], screw_rows_in=[-3.1, 1.3], weld_leg_in=0.1875, weld_material=WE, **kw)


def zees(record, lines, **kw):
    return dict(HALF, material=ZEE, record=record, section="800Z250-68", lines_in=lines, lap_in=18.0, lap_bolt_end_in=1.5, bolt_y_in=2.0, overhang_in=19.5, support=support(),
                brace=dict(leg_in=2.0, t_in=0.1017, material=ZEE, lines=[2], screws_in=[[x, y] for x in (-0.4, 0.4) for y in (-0.4, 0.4)], tie_screw_x_in=[-0.45, 0.45], node_in=2.0, node_y_in=-1.0, tie_past_in=3.5, end_in=1.2), **kw)


SEC, EAVE, SPAN, RISE = "1200S350-118", 168.0, 480.0, 36.0
CUT, RIDGE = 6.5, 1.25


def pack_frame(**kw):
    f = dict(column=dict(section=SEC, n=4, material=ZEE, record="members/column", cut_in=CUT, interconnect=interconnect()),
             rafter=dict(section=SEC, n=4, material=ZEE, record="members/rafter", cut_in=RIDGE, interconnect=interconnect()),
             knee=dict(plate_t_in=0.5, plate_material=PL, side_in=5.5, edge_in=1.5, column_bolts_in=[8.5, 12.0, 15.5], rafter_bolts_in=[4.5, 8.0, 11.5], gauge_in=7.0, bolt_d_in=0.75, bolt_material=BO, record="connections/knee"),
             apex=dict(plate_t_in=0.5, plate_material=PL, side_in=5.5, edge_in=1.5, rafter_bolts_in=[4.0, 7.5], gauge_in=7.0, bolt_d_in=0.75, bolt_material=BO, record="connections/apex"),
             base=dict(plate_in=[13.0, 28.0], plate_t_in=0.75, plate_material=PL, anchors_in=[[0.0, -12.0], [0.0, 12.0]], anchor_d_in=0.75, anchor_material=AN, embed_in=12.0, projection_in=2.5, cleat_t_in=0.5, cleat_height_in=8.0,
                       cleat_side_in=5.5, bolts_z_in=[2.5, 6.0], gauge_in=7.0, bolt_d_in=0.75, bolt_material=BO, weld_leg_in=0.25, weld_material=WE, record="anchorage/column"))
    f.update(kw)
    return f


def straps(**kw):
    s = dict(SCREW, width_in=4.0, t_in=0.0713, material=ZEE, gauge_in=2.0, flanges=4, screw_x_in=[0.0], end_in=2.0, record="schedules/strap")
    s.update(kw)
    return s


def pack_cfg(n_frames=5, cuts=True, cut=CUT):
    slope = math.atan2(RISE, SPAN / 2)
    x = (SPAN / 2 - RIDGE * math.cos(slope)) / 12.0
    y = (EAVE - cut) / 12.0
    loads = [dict(case="D", on="col_L", y_ft=y, P_kip=0.1), dict(case="D", on="col_R", y_ft=y, P_kip=0.1), dict(case="D", x_ft=x, P_kip=0.05), dict(case="D", x_ft=SPAN / 12.0 - x, P_kip=0.05)]
    return dict(structure_kind="portal", span_ft=SPAN / 12.0, eave_ft=EAVE / 12.0, apex_ft=(EAVE + RISE) / 12.0, spacing_ft=15.0, n_frames=n_frames, purlin_spacing_ft=5.0, girt_spacing_ft=6.0, col_section="4x" + SEC, raf_section="4x" + SEC,
                base="pinned", D_roof=3.0, Lr=20.0, snow_pg=10.0, point_loads=loads if cuts else [])


PURLINS, GIRTS = [6.0, 64.0, 122.0, 180.0, 234.0], [20.0, 90.0, 142.0]


def pack_design(**kw):
    d = design(pack_frame(), purlins=zees("schedules/purlin", list(PURLINS), outer_flange="up"), girts=zees("schedules/girt", list(GIRTS), outer_flange="down"),
               straps=[straps(plane="wall", face="inside", bays=[2], panels=[[14.0, 146.0]]), straps(plane="roof", face="outside", bays=[2], panels=[[20.0, 108.0], [136.0, 220.0]])])
    d.update(kw)
    return d


def model(cfg, pd, pkg=None):
    rec = cfs_physical.Recorder(physical_inputs.PhysicalModel("CFS", physical_inputs.empty("CFS")))
    cfs_physical_portal.PortalModel(cfg, dict(pkg or {}, physical_design=pd), pd, rec).build()
    return rec.m.value["declarations"]


# ---------------------------------------------------------------------------------------------- reading the declarations

def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def sub(a, b):
    return [x - y for x, y in zip(a, b)]


def unit(a):
    n = math.sqrt(dot(a, a))
    return [x / n for x in a]


class Model(object):
    """Declarations with members, templates and the world position of every cylinder."""

    def __init__(self, d):
        self.d = d
        self.members = {m["id"]: m for m in d["members"]}
        self.templates = {a["id"]: a for a in d["assemblies"]}
        self.profiles = {p["id"]: p for p in d["profiles"]}

    def of(self, family):
        return [c for c in self.d["connections"] if c.get("family") == family]

    def world(self, c, p, vector=False):
        i = c["assembly_instance"]
        axes = (i["x_axis"], i["y_axis"], cross(i["x_axis"], i["y_axis"]))
        v = [sum(p[k] * axes[k][j] for k in range(3)) for j in range(3)]
        return v if vector else [a + b for a, b in zip(i["origin"], v)]

    def rods(self, c, role=""):
        """(role, start, end, diameter) of every cylinder of a connection whose role contains the text."""
        out = []
        for p in self.templates[c["assembly_instance"]["template_id"]]["parts"]:
            g = p["geometry"]
            if g["type"] == "cylinder" and role in p["parameters"].get("role", ""):
                a, v = self.world(c, g["origin"]), self.world(c, g["axis"], True)
                out.append((p["parameters"]["role"], a, [q + g["length"] * w for q, w in zip(a, v)], 2.0 * g["radius"]))
        return out

    def local(self, mid, P):
        """Station along a member, position along its local y and its local z."""
        m = self.members[mid]
        A, B = m["axis"]
        x = unit(sub(B, A))
        y = m["local_y"]
        q = sub(P, A)
        return dot(q, x), dot(q, y), dot(q, cross(x, y))

    def length(self, mid):
        return math.dist(*self.members[mid]["axis"])


def pack_cover(M, mid, rod, across, half_depth):
    """The rod passes the webs of one pair of a pack member inside its length and between its flanges."""
    a, b = M.local(mid, rod[1]), M.local(mid, rod[2])
    r = rod[3] / 2.0
    webs = [s * (0.25 + 0.0621) + u for u in across for s in (-1.0, 1.0)]
    lo, hi = sorted((a[1], b[1]))
    return r <= a[0] <= M.length(mid) - r and abs(a[2]) <= half_depth - r and sum(lo < w < hi for w in webs) >= 2


def closed(d):
    """Every member end sits in one joint or is a recorded free end, every joint is connected or disposed of, every binding names something declared."""
    known = {m["id"] for m in d["members"]} | {i["id"] for i in d.get("interfaces", [])}
    ends = Counter((e["member_id"], e["end"]) for j in d["joints"] for e in j.get("member_ends", []))
    missing = [(m["id"], e) for m in d["members"] for e in ("start", "end") if ends[(m["id"], e)] < 1]
    covered = {c["joint_id"] for c in d["connections"]} | {x["joint_id"] for x in d.get("joint_dispositions", [])}
    bad = [c["id"] for c in d["connections"] if any(v not in known for v in (c.get("assembly_instance") or {}).get("bindings", {}).values())]
    return missing, sorted({j["id"] for j in d["joints"]} - covered), bad


@pytest.fixture(scope="module")
def pack():
    return Model(model(pack_cfg(), pack_design()))


POST = "1200S300-118"
POST_X, DOOR_X, DOOR_Z = [100.0, 162.75, 317.25, 380.0], (166.0, 314.0), 118.0


def end_walls(**kw):
    outer = -11.25                                       # outer face of the posts, inches outside the end frame
    g = zees("schedules/endwall", None, brace_lines=None)
    for k in ("lines_in", "brace_lines", "overhang_in"):
        g.pop(k)
    g["support"].update(cleat_length_in=6.0, screw_x_in=[0.0])
    g["lines"] = [dict(z_in=z, runs=[dict(posts=[1, 2], laps=[1], ends=["corner", DOOR_X[0] - 0.5]), dict(posts=[3, 4], laps=[4], ends=[DOOR_X[1] + 0.5, "corner"])]) for z in GIRTS[:2]] + \
                 [dict(z_in=GIRTS[2], runs=[dict(posts=[1, 2, 3, 4], laps=[1, 2, 3, 4], ends=["corner", "corner"])])]
    e = dict(record="schedules/endwall", corner_start_in=6.0,
             post=dict(section=POST, n=2, material=ZEE, x_in=list(POST_X), y_in=[0.75, outer], roles=["end-wall post", "door jamb post", "door jamb post", "end-wall post"], brace_sides=[1, -1, 1, -1], interconnect=interconnect(gauge=5.0)),
             head=dict(plate_t_in=0.5, plate_width_in=22.0, plate_length_in=[24.0] * 4, flange_bolt_x_in=[[5.0, 10.0]] * 4, flange_bolt_d_in=0.5, plate_material=PL, tongue_t_in=0.5, tongue_side_in=5.5, tongue_edge_in=1.75, bolt_d_in=0.625, bolt_material=BO,
                       bolts_from_top_in=[2.0, 5.0], gauge_in=5.0, gap_in=1.6, slot_in=2.25),
             base=dict(plate_in=[7.0, 17.0], plate_t_in=0.5, plate_material=PL, cleat_t_in=0.5, cleat_side_in=5.5, cleat_height_in=7.75, bolts_z_in=[2.5, 6.0], gauge_in=5.0, bolt_d_in=0.625, bolt_material=BO, anchors_in=[[0.0, -7.25], [0.0, 7.25]],
                       anchor_d_in=0.75, anchor_material=AN, embed_in=12.0, projection_in=2.5, record="anchorage/post"),
             girts=g,
             corner_clip=dict(SCREW, **dict(HALF, t_in=0.1242, leg_column_in=4.0, leg_girt_in=4.0, column_y_in=[4.3, 7.3], girt_side_in=2.75, column_screws_in=[[y, v] for y in (5.2, 6.3) for v in (1.4, 3.0)], girt_bolts_in=[[2.1242, -1.75], [2.1242, 1.75]],
                                              material=ZEE, record="schedules/endwall")),
             corner_splice=dict(HALF, t_in=0.1242, width_in=5.0, end_bolt_in=2.5, bolt_side_in=1.25, edge_in=[2.25, 2.5], material=ZEE, record="schedules/endwall"),
             header=dict(SCREW, section="800S250-97", material=ZEE, z_in=DOOR_Z, posts=[2, 3], lap_in=2.75, post_flange_x_in=[-1.75, 1.75], screw_z_in=[0.6, 1.25, 1.9], record="schedules/endwall"),
             door=dict(x_in=list(DOOR_X), height_in=DOOR_Z, label="Overhead door"))
    e.update(kw)
    return e


def side_doors(**kw):
    s = dict(bays=[3], walls=[1], width_in=36.0, height_in=84.0, girt_gap_in=0.25, frame_gap_in=0.5, label="Personnel door", record="schedules/door", jamb=dict(section="800S162-68", material=ZEE, top_line=2, top_in=86.9),
             head=dict(section="800S162-68", material=ZEE),
             clip=dict(SCREW, t_in=0.0713, leg_in=3.0, leg_long_in=5.0, width_in=6.0, screw_x_in=[-1.6, 1.6], screw_toe_in=[0.6, 1.7], jamb_head_toe_in=[0.45, 1.45], door_head_toe_in=[1.0, 2.1], material=ZEE, half=dict(width_in=3.0, screw_x_in=[-0.75, 0.75], offset_in=1.7)),
             foot=dict(leg_in=3.0, screw_toe_in=[0.6, 1.7], anchor_x_in=1.8, anchor_d_in=0.5, anchor_material=AN, embed_in=6.0, projection_in=0.9, record="anchorage/door"))
    s.update(kw)
    return s


def full_design(**kw):
    return pack_design(**dict(dict(end_walls=end_walls(), side_doors=side_doors()), **kw))


@pytest.fixture(scope="module")
def full():
    return Model(model(pack_cfg(), full_design()))


# ---- other frame forms ----

def valley_cfg():
    c = pack_cfg()
    slope = math.atan2(RISE, SPAN / 2)
    y, r, v = (EAVE - CUT) / 12.0, (SPAN / 2 - RIDGE * math.cos(slope)) / 12.0, RIDGE * math.cos(slope) / 12.0
    s = SPAN / 12.0
    c.update(spans=[dict(span_ft=s, apex_ft=c["apex_ft"])] * 2, span_ft=2 * s,
             point_loads=[dict(case="D", x_ft=x, y_ft=y, P_kip=0.1) for x in (0.0, s, 2 * s)] + [dict(case="D", x_ft=x, P_kip=0.05) for x in (r, s - r, s + r, 2 * s - r, s - v, s + v)])
    return c


def valley_design():
    d = pack_design(straps=[])
    d["frame"]["rafter"]["valley_cut_in"] = RIDGE
    d["frame"]["valley"] = dict(d["frame"]["knee"], rafter_bolts_in=[5.5, 9.0, 12.5], record="connections/valley")
    return d


def single_cfg():
    c = pack_cfg()
    c.update(monoslope=True, eave_ft=14.0, apex_ft=17.0, point_loads=[dict(case="D", x_ft=0.0, y_ft=14.0 - CUT / 12.0, P_kip=0.1), dict(case="D", x_ft=SPAN / 12.0, y_ft=17.0 - CUT / 12.0, P_kip=0.1)] +
             [dict(case="D", x_ft=SPAN / 24.0 + s * math.cos(math.atan2(RISE, SPAN)) / 12.0, P_kip=0.05) for s in (-1.0, 1.0)])
    return c


def moment_cfg():
    return dict(structure_kind="portal", system="sbmf", monoslope=True, span_ft=40.0, eave_ft=16.0, apex_ft=16.8, spacing_ft=10.0, n_frames=4, purlin_spacing_ft=5.0, girt_spacing_ft=6.0, col_section="HSS10X10X1/2", raf_section="2x1200S350-118", base="pinned",
                D_roof=5.0, Lr=20.0, sbmf=dict(bolt_pattern=4, N=2, bolt_dia_in=0.75, n_bolts=8))


def moment_design(**kw):
    f = dict(sbmf=True, column=dict(section="HSS10X10X1/2", n=1, hss=dict(h=10.0, b=10.0, t=0.465), past_in=5.75, material=ZEE, record="members/column"),
             rafter=dict(section="1200S350-118", n=2, material=ZEE, record="members/rafter", interconnect=dict(gap_in=10.0)),
             joint=dict(bolt_d_in=0.75, a_in=2.5, b_in=3.0, c_in=6.0, bolt_material=BO, record="connections/knee"),
             base=dict(plate_in=[12.0, 20.0], plate_t_in=0.75, plate_material=PL, anchors_in=[[-3.0, -7.5], [3.0, -7.5], [-3.0, 7.5], [3.0, 7.5]], anchor_d_in=0.75, anchor_material=AN, embed_in=12.0, projection_in=3.0, weld_leg_in=0.25,
                       weld_material=WE, record="anchorage/column"))
    d = design(f, purlins=zees("schedules/purlin", [10.0, 70.0, 130.0, 190.0, 250.0, 310.0, 370.0, 430.0, 470.0], outer_flange="up"), girts=zees("schedules/girt", [20.0, 90.0, 160.0], outer_flange="down"),
               straps=[straps(plane="wall", face="outside", bays=[2], panels=[[36.0, 144.0]], flanges=1, screw_x_in=[-3.0, 0.0, 3.0])])
    d.update(kw)
    return d


def single_design():
    d = pack_design(straps=[])
    d["frame"]["rafter"]["cut_in"] = 1.0                 # the analysis divides a single slope at midspan: shop splice between square ends
    return d


def canopy_cfg():
    return dict(structure_kind="portal", monoslope=True, span_ft=24.0, eave_ft=12.0, apex_ft=13.2, overhang_ft=5.0, spacing_ft=15.0, n_frames=3, purlin_spacing_ft=5.0, girt_spacing_ft=6.0, col_section="2x1000S350-118/box", raf_section="2x1200S350-118", base="fixed",
                D_roof=3.0, Lr=20.0, wind=dict(V=110.0, exposure="C", enclosure="open"), knee_braces=dict(section="2x600S250-97", col_drop_ft=3.5, raf_run_ft=3.5),
                point_loads=[dict(case="D", on="col_L", y_ft=12.0 - CUT / 12.0, P_kip=0.05), dict(case="D", on="col_R", y_ft=13.2 - CUT / 12.0, P_kip=0.05)])


def canopy_design():
    f = dict(canopy=True,
             column=dict(section="1000S350-118", n=2, arrangement="box", interconnect=dict(gap_in=0.5), cut_in=CUT, material=ZEE, record="members/column",
                         batten=dict(plate_material=PL, plate_t_in=0.5, length_in=4.0, width_in=1.2, weld_leg_in=0.125, weld_material=WE, at_in=[24.0, 48.0, 72.0])),
             rafter=dict(section="1200S350-118", n=2, material=ZEE, record="members/rafter", interconnect=dict(interconnect(), at_in=[24.0, 84.0, 140.0, 180.0, 204.0, 264.0, 324.0, -24.0])),
             knee_brace=dict(section="600S250-97", n=2, material=ZEE, record="members/brace", cut_in=[12.0, 14.0], interconnect=interconnect(12.0, -12.0, 3.0)),
             head=dict(plate_t_in=0.5, plate_material=PL, column_side_in=6.0, rafter_side_in=5.5, edge_in=1.5, bolt_d_in=0.75, bolt_material=BO, rafter_bolts_in=[8.0, 11.0], gauge_in=7.0, weld_leg_in=0.1875, weld_len_in=10.0, weld_material=WE, record="connections/head"),
             kb_end=dict(plate_t_in=0.5, plate_material=PL, bolt_d_in=0.625, bolt_material=BO, brace_bolts_in=[15.5, 18.0], gauge_in=3.0, brace_side_in=2.75, edge_in=1.5, column_side_in=6.0, rafter_side_in=5.5, rafter_bolts_in=[-1.5, 1.5], rafter_gauge_in=7.0,
                         weld_leg_in=0.1875, weld_len_in=8.0, weld_material=WE, record="connections/brace"),
             base=dict(plate_in=[18.0, 16.0], plate_t_in=1.0, plate_material=PL, anchors_in=[[x, y] for x in (-7.5, 7.5) for y in (-6.0, 6.0)], anchor_d_in=0.75, anchor_material=AN, embed_in=15.0, projection_in=3.0, fin_t_in=0.5, fin_h_in=12.0, fin_side_in=6.0,
                       weld_leg_in=0.1875, perimeter_weld_leg_in=0.1875, weld_material=WE, record="anchorage/column"))
    p = zees("schedules/purlin", [10.0 + 48.0 * i for i in range(9)], outer_flange="up")
    p["support"]["cleat_length_in"] = 6.0
    p.pop("brace")
    return design(f, purlins=p)


def existing_cfg():
    c = pack_cfg(cuts=False)
    c.update(structure_kind="component", bim=dict(interfaces=[dict(id="IF:EXISTING", scope="existing", responsible_party="Owner")]), col_section="2x" + SEC, raf_section="2x" + SEC)
    return c


def existing_design():
    iface = dict(id="EXISTING", responsible_party="Owner", representation="Existing steel frame, context only", detail_ref=dict(id="SURVEY", revision="1"))
    f = dict(existing=dict(designation="Existing W12 frame", depth_in=12.0, width_in=8.0, material=PL, column_record="existing/columns", rafter_record="existing/rafters", records=dict(base="existing/base", knee="existing/knee", apex="existing/apex"), interface=iface))
    p = zees("schedules/purlin", list(PURLINS), outer_flange="up")
    p.pop("brace")
    p["support"] = dict(plate_material=PL, sole_t_in=0.25, sole_w_in=[-3.75, 2.75], cleat_t_in=0.375, cleat_length_in=6.0, cleat_short_in=0.75, host_bolts_in=[[-2.5, -3.0], [2.5, 1.5]], host_bolt_d_in=0.5, host_bolt_material=BO, weld_leg_in=0.1875, weld_material=WE)
    return design(f, purlins=p)


# ---------------------------------------------------------------------------------------------- tests

FORMS = dict(pack=(pack_cfg, pack_design), full=(pack_cfg, full_design), single=(single_cfg, single_design), valley=(valley_cfg, valley_design), moment=(moment_cfg, moment_design), canopy=(canopy_cfg, canopy_design), existing=(existing_cfg, existing_design))


@pytest.fixture(scope="module")
def forms():
    return {k: (c(), Model(model(c(), d()))) for k, (c, d) in FORMS.items()}


@pytest.mark.parametrize("form", sorted(FORMS))
def test_every_member_end_joint_and_analysis_element_is_accounted_for(forms, form):
    cfg, M = forms[form]
    assert closed(M.d) == ([], [], [])
    for j in M.d["joints"]:                                   # contract rule: modelled end + joint_offset = joint point
        for e in j.get("member_ends", []):
            end = M.members[e["member_id"]]["axis"][0 if e["end"] == "start" else 1]
            assert [a + b for a, b in zip(end, e.get("joint_offset", [0.0] * 3))] == pytest.approx(j["point"], abs=1e-5), (j["id"], e)
    analysis = cfs_physical_portal.bim_adapter.portal(cfg, {})["analysis"]
    elements = [e["id"] for e in analysis["elements"]]
    claimed = [a for m in M.d["members"] for a in m.get("analysis_ids", [])] + [a["analysis_id"] for a in M.d.get("analysis_only", [])]
    assert sorted(claimed) == sorted(elements)
    members = [dict(m, status="declared") for m in M.d["members"]]
    assert bim_contract.mapping_geometry_findings(dict(analysis=analysis, physical=dict(members=members))) == []          # the analysed length is the modelled length


@pytest.mark.parametrize("form", sorted(FORMS))
def test_every_bracket_passes_the_assembly_contract(forms, form):
    """The bracket at an interior column line used to name a stretch of the rafter that starts at the work point, where the cut rafter does not reach."""
    M = forms[form][1]
    found = [q for q in bim_assemblies.findings(dict(physical=dict(M.d), design_records=[])) if q["code"].startswith("assembly_") and q["code"] != "assembly_design"]
    assert found == []


def test_members_stop_at_their_cut_ends(pack):
    """Column and rafter packs used to run to the common work point, one through the other."""
    s, c = RISE / math.hypot(RISE, SPAN / 2), SPAN / 2 / math.hypot(RISE, SPAN / 2)
    col, raf = pack.members["FR01:col_L"], pack.members["FR01:raf_L"]
    assert max(p[2] for p in col["axis"]) == pytest.approx(EAVE - CUT)
    assert pack.length("FR01:raf_L") == pytest.approx(math.hypot(RISE, SPAN / 2) - RIDGE, abs=1e-6)
    for x in (-6.0, 0.0, 6.0):                                # underside of the rafter over the whole depth of the column
        assert EAVE - CUT < EAVE + max(x, 0.0) * s / c - 6.0 * c
    ridge = max(raf["axis"], key=lambda p: p[2])
    assert ridge[0] + 6.0 * s < SPAN / 2                       # the two square cuts clear each other at the ridge
    joint = next(j for j in pack.d["joints"] if any(e["member_id"] == "FR01:col_L" and e["end"] == "end" for e in j.get("member_ends", [])))
    assert next(e for e in joint["member_ends"] if e["member_id"] == "FR01:col_L")["joint_offset"] == pytest.approx([0.0, 0.0, CUT])


@pytest.mark.parametrize("form", ["pack", "single", "valley"])
def test_frame_bolts_pass_through_the_webs_they_join(forms, form):
    """Knee bolts used to stand beyond the end of the member, in the gusset alone."""
    M, count = forms[form][1], Counter()
    for family in ("knee bracket", "valley bracket", "ridge bracket", "column base"):
        for c in M.of(family):
            bound = c["assembly_instance"]["bindings"]
            for rod in M.rods(c):
                if "webs" not in rod[0]:
                    continue
                hosts = [bound["column"]] if rod[0].startswith("column") else [m for k, m in bound.items() if k.startswith("rafter")]
                assert any(pack_cover(M, m, rod, (-3.75, 3.75), 6.0 - 0.1242) for m in hosts), (c["id"], rod)
                count[family] += 1
    n = {"pack": 5, "single": 5, "valley": 5}[form]
    assert count["column base"] == n * (3 if form == "valley" else 2) * 2 * 4 and count["knee bracket"] == n * 2 * 2 * 12
    assert count["ridge bracket"] == n * (2 if form == "valley" else 1) * 2 * 8 and count["valley bracket"] == (n * 2 * 18 if form == "valley" else 0)


def test_columns_of_different_height_get_the_same_knee(forms):
    """Bolt positions of a knee count from the work point, so the taller column of a single slope is no special case."""
    M = forms["single"][1]
    for c in M.of("knee bracket"):
        z = c["assembly_instance"]["origin"][2]
        assert sorted({round(z - (r[1][2]), 3) for r in M.rods(c, "column webs")}) == [8.5, 12.0, 15.5]


def host_faces(M, mid, P):
    """Distance of P from the axis of a frame member in the frame plane, and its position along the building from the frame line."""
    _s, y, z = M.local(mid, P)
    return abs(z), y


@pytest.mark.parametrize("family, kind", [("purlin support", "purlin"), ("girt support", "girt")])
def test_zees_stand_clear_of_the_frame_on_their_sole_plates(pack, family, kind):
    """Sole plates and cleats used to cut through the zees."""
    for m in (m for m in pack.d["members"] if m["kind"] == kind):
        host = next(c for c in pack.of(family) if m["id"] in c["assembly_instance"]["bindings"].values())["assembly_instance"]["bindings"]
        frame = next(v for v in host.values() if v.startswith("FR"))
        assert host_faces(pack, frame, m["axis"][0])[0] == pytest.approx(6.0 + 0.25 + 4.0, abs=1e-6)            # half column, sole plate, half zee


@pytest.mark.parametrize("family", ["purlin support", "girt support"])
def test_support_fasteners_meet_both_parts(pack, family):
    """Screws of the sole plates and flange braces lie in a flange of the frame member; cleat bolts lie in a zee, at the end frames too."""
    flanges = (-5.75, -1.75, 1.75, 5.75)
    seen = Counter()
    for c in pack.of(family):
        bound = c["assembly_instance"]["bindings"].values()
        frame, zs = next(v for v in bound if v.startswith("FR")), [v for v in bound if not v.startswith("FR")]
        for role, a, b, d in pack.rods(c):
            if "sole plate" in role or "inside flange" in role:
                (za, y), (zb, _y) = host_faces(pack, frame, a), host_faces(pack, frame, b)
                assert min(za, zb) < 6.0 - 0.1242 and max(za, zb) > 6.0 + 0.1, (c["id"], role)                      # through the flange and the part on it
                assert min(abs(y - f) for f in flanges) <= 1.75 - d / 2.0
                seen["screw"] += 1
            elif "cleat" in role or "web" in role:
                on = [m for m in zs if d * 1.5 <= pack.local(m, a)[0] <= pack.length(m) - d * 1.5]
                assert on, (c["id"], role, a)
                seen["bolt"] += 1
    assert seen["screw"] and seen["bolt"]


def test_strap_screws_reach_the_flanges(pack):
    """Strap screws used to stand in the strap alone."""
    n = 0
    for c in pack.of("strap end, screwed"):
        bound = c["assembly_instance"]["bindings"].values()
        frame, strap = next(v for v in bound if v.startswith("FR")), next(v for v in bound if not v.startswith("FR"))
        for role, a, b, d in pack.rods(c):
            (za, y), (zb, _y) = host_faces(pack, frame, a), host_faces(pack, frame, b)
            assert min(za, zb) < 6.0 - 0.1242 and max(za, zb) > 6.0 + 0.0713
            assert min(abs(y - f) for f in (-5.75, -1.75, 1.75, 5.75)) <= 1.75 - d / 2.0
            s, w, _h = pack.local(strap, a)
            assert 0.0 < s < pack.length(strap) and abs(w) <= 2.0 - 1.5 * d
            n += 1
    assert n == 24 * 4 * 2


def test_lines_bays_and_steps_come_from_the_record(pack):
    """The first and the last girt used to stand at fixed distances whatever the calculation said."""
    z = sorted({round(m["axis"][0][2], 6) for m in pack.d["members"] if m["kind"] == "girt"})
    assert z == GIRTS
    pd = pack_design()
    pd["girts"]["lines_in"] = [24.0, 80.0, 140.0]
    assert sorted({round(m["axis"][0][2], 6) for m in model(pack_cfg(), pd)["members"] if m["kind"] == "girt"}) == [24.0, 80.0, 140.0]


def test_zee_lips_slope_outward(pack):
    p = pack.profiles["800Z250-68"]
    assert p["family"] == "z" and p["lip_inside"] is False and p["lip_angle_deg"] == pytest.approx(130.0)
    assert p["dimensions"]["lip"] == pytest.approx(cfs_sections.parse_designator("800Z250-68")["lip"])


def test_every_screw_states_its_nominal_size(full):
    screws = [p for a in full.d["assemblies"] for p in a["parts"] if p["kind"] == "screw"]
    assert screws and {(p["parameters"]["size"], p["parameters"]["diameter_in"]) for p in screws} == {("No. 12", 0.216)}


def test_end_walls_are_built_from_their_selections(full):
    roles = Counter(m["role"] for m in full.d["members"])
    assert roles["end-wall post"] == 4 and roles["door jamb post"] == 4 and roles["door header"] == 2
    families = Counter(c["family"] for c in full.d["connections"])
    assert families["end-wall post head"] == families["end-wall post base"] == 8 and families["girt corner splice"] == 12 and families["end-wall girt at corner column"] == 12
    left = [m for m in full.d["members"] if m["kind"] == "beam" and m["axis"][0][2] < DOOR_Z - 10.0 and m.get("frame") == 1]
    assert left and all(max(p[0] for p in m["axis"]) <= DOOR_X[0] or min(p[0] for p in m["axis"]) >= DOOR_X[1] for m in left)          # nothing crosses the door
    for c in full.of("end-wall post head"):
        for role, a, b, d in full.rods(c):
            bound = c["assembly_instance"]["bindings"]
            if "flange" in role:
                assert host_faces(full, bound["rafter"], a)[0] > 6.0 - 0.1242 or host_faces(full, bound["rafter"], b)[0] > 6.0 - 0.1242
    assert not [m for m in model(pack_cfg(), pack_design())["members"] if m["kind"] in ("post", "beam")]                                  # nothing is invented


def test_side_doors_cut_the_girts_and_frame_the_opening(full):
    door = [o for o in full.d["openings"] if o["label"] == "Personnel door"]
    assert len(door) == 1
    y0, y1 = [f(v[1] for v in door[0]["vertices"]) for f in (min, max)]
    assert y1 - y0 == pytest.approx(36.0) and max(v[2] for v in door[0]["vertices"]) == pytest.approx(84.0)
    for m in (m for m in full.d["members"] if m["kind"] == "girt" and m["axis"][0][0] < 0 and m["axis"][0][2] < 84.0):
        lo, hi = sorted(p[1] for p in m["axis"])
        assert hi <= y0 or lo >= y1, m["id"]
    assert len(full.of("door jamb foot")) == len(full.of("door jamb head")) == len(full.of("girt end at door jamb")) == 2


def test_bolted_moment_joint_passes_through_the_column(forms):
    """The column used to end at the beam centreline, below the upper four bolts."""
    M = forms["moment"][1]
    assert len(M.of("bolted moment connection")) == 8
    for c in M.of("bolted moment connection"):
        col, raf = [c["assembly_instance"]["bindings"][k] for k in ("column", "rafter")]
        rods = M.rods(c)
        assert len(rods) == 8
        for _role, a, _b, d in rods:
            s, _y, z = M.local(col, a)
            assert s <= M.length(col) - 1.5 * d and abs(z) <= 5.0 - 0.465 - d / 2.0 and abs(M.local(raf, a)[2]) <= 6.0 - 0.1242 - d / 2.0
    pd = moment_design()
    for past in (3.0, 7.0):                                  # below the upper bolts; above the top of the beam
        pd["frame"]["column"]["past_in"] = past
        with pytest.raises(STOP, match="past_in"):
            model(moment_cfg(), pd)


def test_moment_frame_of_two_bays_with_a_beam_splice():
    c = moment_cfg()
    c.pop("monoslope")
    c.update(spans=[dict(span_ft=30.0, apex_ft=16.0), dict(span_ft=30.0, apex_ft=16.0)], span_ft=60.0, eave_ft=16.0, apex_ft=16.0)
    d = moment_design(straps=[])
    d["frame"]["joint"]["record_interior"] = "connections/interior"
    d["frame"]["splice"] = dict(at_ft=[45.0], plate_t_in=0.25, plate_in=[16.0, 9.0], plate_material=PL, bolt_d_in=0.5, bolt_material=BO, rows=2, gauge_in=3.0, pitch_in=5.0, record="connections/splice")
    d["purlins"]["lines_in"] = [10.0, 70.0, 130.0]
    M = Model(model(c, d))
    assert closed(M.d) == ([], [], [])
    assert Counter(m["kind"] for m in M.d["members"])["column"] == 12 and Counter(m["kind"] for m in M.d["members"])["rafter"] == 8
    joints = M.of("bolted moment connection")
    assert len(joints) == 12 and len(M.of("beam splice")) == 4 and sum(c_["design_record_ids"] == ["connections/interior"] for c_ in joints) == 4
    for c_ in joints:
        col = c_["assembly_instance"]["bindings"]["column"]
        assert all(M.local(col, r[1])[0] <= M.length(col) - 1.5 * r[3] for r in M.rods(c_))


def test_canopy_members_end_at_their_plates(forms):
    """Columns used to run into the rafter, braces into both members, and overlapping plates stood for one plate."""
    M = forms["canopy"][1]
    for c in M.of("column head connection") + M.of("knee brace end connection"):
        assert len([p for p in M.templates[c["assembly_instance"]["template_id"]]["parts"] if p["kind"] == "gusset_plate"]) == 1
    for c in M.of("column head connection"):
        col = M.members[c["assembly_instance"]["bindings"]["column"]]
        assert max(p[2] for p in col["axis"]) == pytest.approx(c["assembly_instance"]["origin"][2] - CUT)
    for c in M.of("knee brace end connection"):
        brace, host = [c["assembly_instance"]["bindings"][k] for k in ("brace", "host")]
        for role, a, _b, d in M.rods(c):
            mid = brace if role.startswith("brace") else host
            assert 1.5 * d <= M.local(mid, a)[0] <= M.length(mid) - 1.5 * d
    pd = canopy_design()
    pd["frame"]["knee_brace"]["cut_in"] = [3.0, 14.0]
    with pytest.raises(STOP, match="inside the column"):
        model(canopy_cfg(), pd)


def strut_and_hanger_design():
    d = pack_design()
    d["struts"] = [dict(section="600S162-54", n=1, material=ZEE, line=1, height_ft=7.0, bays=[1, 2], clip_length_in=4.0, clip_t_in=0.25, clip_material=PL, bolt_d_in=0.5, bolt_material=BO, bolts_in=[[1.5, -1.5], [1.5, 1.5]], record="schedules/strut")]
    d["hanger_posts"] = [dict(section="600S162-97", n=2, material=ZEE, x_ft=12.0, drop_ft=3.0, record="connections/hanger", interface=dict(id="RUNWAY", responsible_party="Crane supplier", representation="Runway beam", detail_ref=dict(id="RUNWAY", revision="1")),
                              connection=dict(plate_t_in=0.5, plate_material=PL, bolt_d_in=0.625, bolt_material=BO, n_post_bolts=4, gauge_in=3.0, pitch_in=2.5, first_bolt_in=2.5, edge_in=1.5, rafter_bolts_in=[[-2.0, -2.0], [2.0, -2.0], [-2.0, 2.0], [2.0, 2.0]],
                                              clamp_plate_in=[10.0, 7.0], clamp_bolts_in=[[-3.5, 2.0], [3.5, 2.0]], clamp_bolt_d_in=0.625))]
    return d


def test_struts_and_hanger_posts_take_their_bolt_positions_from_the_record():
    """Bolt positions, clip and clamp plate used to be fixed numbers of the builder."""
    M = Model(model(pack_cfg(), strut_and_hanger_design()))
    assert closed(M.d) == ([], [], []) and len([m for m in M.d["members"] if m["kind"] == "strut"]) == 2 and len([m for m in M.d["members"] if m["kind"] == "hanger_post"]) == 5
    c = M.of("strut end connection")[0]
    strut = c["assembly_instance"]["bindings"]["strut"]
    assert sorted((round(min(q, M.length(strut) - q), 3), round(abs(z), 3)) for q, _y, z in (M.local(strut, r[1]) for r in M.rods(c))) == [(1.5, 1.5), (1.5, 1.5)]
    clamp = next(a for a in M.d["assemblies"] if a["id"].startswith("HANGER-BOTTOM"))
    assert next(p for p in clamp["parts"] if p["kind"] == "clamp_plate")["geometry"]["size"][:2] == [10.0, 7.0]
    assert sorted(p["geometry"]["origin"][0] for p in clamp["parts"] if p["kind"] == "bolt") == [-3.5, 3.5]
    for path in ("struts.0.bolts_in", "struts.0.clip_t_in", "hanger_posts.0.connection.rafter_bolts_in", "hanger_posts.0.connection.clamp_plate_in"):
        pd = strut_and_hanger_design()
        drop(pd, path)
        with pytest.raises(STOP, match=path.split(".")[-1]):
            model(pack_cfg(), pd)
    for path, instead in (("struts.0.n_bolts", "bolts_in"), ("hanger_posts.0.connection.n_clamp_bolts", "clamp_bolts_in")):
        pd = strut_and_hanger_design()
        put(pd, path, 2)
        with pytest.raises(STOP, match=instead):
            model(pack_cfg(), pd)


# ---- a missing number stops the build; a superseded field says what replaced it ----

def drop(d, path):
    keys = path.split(".")
    for k in keys[:-1]:
        d = d[int(k) if k.isdigit() else k]
    d.pop(keys[-1])


def put(d, path, value):
    keys = path.split(".")
    for k in keys[:-1]:
        d = d[int(k) if k.isdigit() else k]
    d[keys[-1]] = value


NEEDED = ["frame.column.cut_in", "frame.rafter.cut_in", "frame.column.interconnect.spacing_in", "frame.column.interconnect.first_in", "frame.knee.column_bolts_in", "frame.knee.rafter_bolts_in", "frame.knee.gauge_in", "frame.knee.side_in", "frame.apex.rafter_bolts_in",
          "frame.base.anchors_in", "frame.base.bolts_z_in", "frame.base.projection_in", "purlins.lines_in", "purlins.lap_bolt_end_in", "purlins.bolt_y_in", "purlins.support.screw_x_in", "purlins.support.screw_rows_in", "purlins.brace.screws_in", "girts.lines_in",
          "girts.support.sole_t_in", "straps.0.gauge_in", "straps.0.screw_x_in", "straps.0.flanges", "straps.0.end_in", "end_walls.post.x_in", "end_walls.head.flange_bolt_x_in", "end_walls.head.slot_in", "end_walls.base.anchors_in", "end_walls.corner_clip.column_screws_in",
          "end_walls.corner_splice.end_bolt_in", "end_walls.header.screw_z_in", "side_doors.clip.screw_x_in", "side_doors.foot.anchor_x_in"]


@pytest.mark.parametrize("path", NEEDED)
def test_a_missing_number_stops_with_its_name(path):
    pd = full_design()
    drop(pd, path)
    with pytest.raises(STOP, match=path.split(".")[-1]):
        model(pack_cfg(), pd)


OLD = [("frame.knee.rows", 3, "column_bolts_in"), ("frame.apex.pitch_in", 3.0, "rafter_bolts_in"), ("frame.base.n_anchors", 2, "anchors_in"), ("frame.base.bolts_per_pair", 4, "bolts_z_in"), ("purlins.spacing_ft", 5.0, "lines_in"), ("purlins.brace.n_screws", 4, "screws_in"),
       ("frame.by_frames", [dict(frames=[1])], "by_frames"), ("bracing", dict(wall={}), "straps")]


@pytest.mark.parametrize("path, value, instead", OLD)
def test_a_superseded_field_names_its_replacement(path, value, instead):
    pd = full_design()
    put(pd, path, value)
    with pytest.raises(STOP, match=instead):
        model(pack_cfg(), pd)


@pytest.mark.parametrize("path, value, text", [
    ("frame.knee.side_in", 6.2, "flanges"), ("frame.knee.column_bolts_in", [2.0, 12.0], "cut end"), ("frame.base.anchors_in", [[0.0, -15.0], [0.0, 15.0]], "base plate"), ("purlins.lines_in", [6.0, 400.0], "beyond"),
    ("purlins.support.screw_x_in", [2.2], "misses the flange"), ("straps.0.screw_x_in", [2.5], "screw_x_in"), ("end_walls.corner_clip.column_screws_in", [[9.0, 1.4]], "column_screws_in")])
def test_a_fastener_or_cut_that_does_not_fit_stops(path, value, text):
    pd = full_design()
    put(pd, path, value)
    with pytest.raises(STOP, match=text):
        model(pack_cfg(), pd)


def test_a_cut_that_leaves_the_column_inside_the_rafter_stops():
    pd = pack_design()
    pd["frame"]["column"]["cut_in"] = 3.0
    with pytest.raises(STOP, match="inside the rafter"):
        model(pack_cfg(cut=3.0), pd)


def test_a_cut_end_needs_an_analysis_node():
    with pytest.raises(STOP, match="no node at the cut end"):
        model(pack_cfg(cuts=False), pack_design())
