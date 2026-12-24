"""Native physical model of a completed CFS portal-frame design (see cfs_physical for the recorder and the wall path).

``PortalModel`` turns the structured selections in ``calc_package_cfs.json#/physical_design`` (kind "portal") into located members and
assemblies.  The frame members take their axes and analysis identities from the planar frame the analysis solved (``bim_adapter.portal``), so the
physical columns and rafters are the analysed ones, frame by frame.  The builder records: a number, row, spacing or edge distance that is missing
from the selections stops it with a message that names the field, and so does a fastener that would meet no steel.

    physical_design = {
      "schema": "steltic.cfs_physical_design", "version": 1, "kind": "portal",
      "materials": {id: {"specification": str, "record": "materials/@i"}},
      "frame":      column, rafter, knee, valley, apex, base                      # portal_frames
      "purlins":    lines, sections, laps, supports, flange braces, bridging      # portal_secondary
      "girts":      the same for the walls                                        # portal_secondary
      "straps":     [side-wall and roof straps]                                   # portal_secondary
      "end_walls":  posts, heads, bases, girts, corner connections, header, straps # portal_end_walls
      "side_doors": jambs, head, clips                                            # portal_doors
      "struts", "hanger_posts": see the builders below
      "foundation": {"responsible_party": str, "detail_ref": {"id", "revision"}, "representation": str},
      "coverage":   {"primary_members", "secondary_members", "openings", "connections"},
      "record_dispositions": [...]
    }

The field lists stand in the docstrings of the named modules and in contract/BIM_EXPORT.md.  Other frame forms:

    "frame": {"existing": {...}}                    existing shell of a component design: context members, delegated joints
    "frame": {"canopy": true, ...}                  box columns, continuous rafter, knee braces (portal_canopy)
    "frame": {"sbmf": true, "column": {"hss": {"h", "b", "t"}, "past_in": column end above the beam centreline}, "rafter" (two channels, "interconnect": {"gap_in": column width}),
              "joint": {"bolt_d_in", "a_in", "b_in", "c_in", "record", "record_interior"},
              "splice": {"at_ft": [...], plate and bolt set-out, "record"},                  # optional shipping splices at analysis nodes
              "base": {pinned plate, "anchors_in", "weld_leg_in", "weld_material"}}
                                                    cold-formed steel special bolted moment frames (AISI S400 E4), one or more bays

Coordinates are inches, Z up; frames stand in X-Z planes at y = frame position.  Bay k lies between frames k and k + 1.
"""
import math
from collections import defaultdict

try:
    from . import cfs_sections, bim_adapter
    from .cfs_physical import need, add, r6, neg, cyl, box, Z, PhysicalDesignError
    from .portal_geometry import Y, unit, lerp, floats, replaced
    from .portal_frames import PackFrames
    from .portal_canopy import CanopyFrames
    from .portal_secondary import SecondaryMembers
    from .portal_end_walls import EndWalls
    from .portal_doors import SideDoors
except ImportError:                                   # engine modules are also imported flat
    import cfs_sections, bim_adapter
    from cfs_physical import need, add, r6, neg, cyl, box, Z, PhysicalDesignError
    from portal_geometry import Y, unit, lerp, floats, replaced
    from portal_frames import PackFrames
    from portal_canopy import CanopyFrames
    from portal_secondary import SecondaryMembers
    from portal_end_walls import EndWalls
    from portal_doors import SideDoors


class PortalModel(PackFrames, CanopyFrames, SecondaryMembers, EndWalls, SideDoors):
    def __init__(self, cfg, pkg, pd, rec):
        self.cfg, self.pkg, self.pd, self.r = cfg, pkg, pd, rec
        for mid, spec in need(pd, "materials", "root").items():
            rec.material(mid, spec)
        self.fr = need(pd, "frame", "root")
        self.rafters = defaultdict(list)       # frame index -> [(member id, A, B)]
        self.columns = defaultdict(list)
        self.fid = None
        self.axis = {}                         # member id -> modelled axis (cut length)
        self.wp = {}                           # frame member id -> work points
        self.lines, self.host_lines = {}, {}   # purlin and girt lines by (kind, host line, line)
        self.cut_girts = []                    # girt ends at doors

    # ---- recorder calls that know the modelled axes ----
    def put(self, mid, kind, A, B, profile, material, local_y, level, record, **props):
        self.r.member(mid, kind, [A, B], profile, material, local_y, level, [record], reference_line=props.pop("reference_line", "section centroid"), **props)
        self.axis[mid] = (list(A), list(B))
        return mid

    def joint_at(self, jid, point, level, ends=(), attachments=()):
        """Joint at a point; member ends that stop short of it carry their offset, attachments their station."""
        P, offsets = r6(point), {}
        for mid, end in ends:
            off = r6([p - v for p, v in zip(P, r6(self.axis[mid][0 if end == "start" else 1]))])
            if max(map(abs, off)) > 1e-6:
                offsets[mid] = off
        return self.r.joint(jid, P, level, ends=ends, attachments=[(mid,) + tuple(self.att(self.axis[mid], P)) for mid in attachments], offsets=offsets)

    def free(self, mid, end, level, reason):
        self.free_end(mid, end, self.axis[mid][0 if end == "start" else 1], level, reason)

    # ---- profiles ----
    def built_up(self, sel):
        base = self.r.channel(need(sel, "section", "frame member")); n = int(need(sel, "n", "frame member"))
        p = cfs_sections.parse_designator(base)
        if n == 1:
            return base, p
        gap = float((sel.get("interconnect") or {}).get("gap_in", 0.0))
        boxed = sel.get("arrangement") == "box"
        sp = sel.get("pair_spacing_in")
        if sp:
            p["pair_spacing"] = float(sp)
        name = "%dx%s%s%s" % (n, base, "/box" if boxed else "", "@%g" % float(sp) if sp else "")
        if name not in self.r.profiles:
            t = p["t"]; B = p["flange"]
            comps = []
            for u in self.pair_offsets(n, B, gap, sp):
                if boxed:                       # toe to toe: the webs are the outer faces, the lips meet at the seam plane u
                    comps.append(dict(profile_id=base, rotation_deg=0.0, offset=[round(u - gap / 2.0 - B + t / 2.0, 6), 0.0]))
                    comps.append(dict(profile_id=base, rotation_deg=180.0, offset=[round(u + gap / 2.0 + B - t / 2.0, 6), 0.0]))
                else:
                    comps.append(dict(profile_id=base, rotation_deg=180.0, offset=[round(u - gap / 2.0 - t / 2.0, 6), 0.0]))
                    comps.append(dict(profile_id=base, rotation_deg=0.0, offset=[round(u + gap / 2.0 + t / 2.0, 6), 0.0]))
            if boxed:
                des = "%d x %s in %d toe-to-toe box(es)%s%s" % (n, base, n // 2, " side by side" if n > 2 else "", ", lips %g in. apart on batten plates" % gap if gap else "")
                basis = "Toe-to-toe boxes; in-plane properties are n times the single channel, each box acts on its own out of plane"
            else:
                des = "%d x %s in %d back-to-back pairs side by side%s%s" % (n, base, n // 2, ", webs of each pair %g in. apart" % gap if gap else "", ", pairs at %g in. centres" % float(sp) if sp else "")
                basis = "Back-to-back pairs side by side%s; in-plane properties are n times the single channel" % ("" if sp else " with flange tips touching")
            self.r.m.profile(name, "built_up", {}, components=comps, designation=des, source=dict(kind="engine_section_catalog", name=base, basis=basis))
            self.r.profiles.add(name)
        return name, p

    def existing_profile(self, ex):
        name = "EXISTING-%gx%g" % (float(ex["width_in"]), float(ex["depth_in"]))
        if name not in self.r.profiles:
            self.r.m.profile(name, "box_envelope", dict(width=float(ex["width_in"]), depth=float(ex["depth_in"])), designation=need(ex, "designation", "existing frame"), scope="delegated",
                             basis="Outline of the existing frame member for context; the section is not surveyed and is not designed here",
                             source=dict(kind="design_envelope", name=ex["designation"], basis="Outline of the existing frame member; flange width as assumed for purlin bearing"))
            self.r.profiles.add(name)
        return name

    def zee(self, name):
        return self.r.zee(name), cfs_sections.parse_designator(name)

    def foundation(self):
        if self.fid is None:
            fd = need(self.pd, "foundation", "root")
            self.fid = "IF:foundation"
            self.r.m.record("interfaces", dict(id=self.fid, scope="delegated", responsible_party=need(fd, "responsible_party", "foundation"),
                                               representation=fd.get("representation") or "Foundations and concrete anchorage outside the cold-formed steel design; base reactions are tabulated in the anchorage schedule",
                                               detail_ref=need(fd, "detail_ref", "foundation")))
        return self.fid

    # ---- frames ----
    def frames(self, cands):
        r = self.r
        by_frame = defaultdict(list)
        for c in cands:
            by_frame[int(c["id"].split(":")[2])].append(c)
        if self.fr.get("canopy"):
            return self.canopy_frames(by_frame)
        if self.fr.get("sbmf"):
            return self.sbmf_frames(by_frame)
        if self.fr.get("existing"):
            return self.existing_frames(by_frame)
        return self.pack_frames(by_frame)

    # ---- existing shell of a component design: the frame members are context, shown as outline envelopes; nothing of them is designed here ----
    def existing_frames(self, by_frame):
        r, ex = self.r, self.fr["existing"]
        prof = self.existing_profile(ex)
        self.cp = self.rp = dict(depth=float(ex["depth_in"]), flange=float(ex["width_in"]), t=0.0, lip=0.0)
        self.ncol = self.nraf = 0
        self.gcol = self.graf = 0.0
        it = need(ex, "interface", "existing frame")
        iid = "IF:%s" % need(it, "id", "existing interface")
        declared = {i_.get("id") for i_ in (self.pkg.get("bim") or {}).get("interfaces", [])}        # the calculation package may already declare it
        if iid not in declared:
            r.m.record("interfaces", dict(id=iid, scope="existing", **{k: need(it, k, "existing interface") for k in ("responsible_party", "representation", "detail_ref")}))
        for fi in sorted(by_frame):
            ends, nlab = defaultdict(list), defaultdict(int)
            for c in by_frame[fi]:
                nlab[c["id"].split(":")[4]] += 1
            for c in by_frame[fi]:
                label, serial = c["id"].split(":")[4:6]
                col = c["kind"] == "column"
                A, B = [float(v) for v in c["axis"][0]], [float(v) for v in c["axis"][1]]
                mid = self.put("FR%02d:%s" % (fi, label if nlab[label] == 1 else label + serial), "column" if col else "rafter", A, B, prof, ex["material"], Y, 0 if col else 1, ex["column_record"] if col else ex["rafter_record"],
                               analysis_ids=c["analysis_ids"], frame=fi, role="existing column" if col else "existing rafter", scope="existing_context")
                lo, hi = (A, B) if A[2] <= B[2] else (B, A)          # hosts are set out from their lower end
                (self.columns if col else self.rafters)[fi].append((mid, lo, hi))
                self.wp[mid] = (lo, hi)
                for end, P in (("start", A), ("end", B)):
                    ends[tuple(round(v, 3) for v in P)].append((mid, end, "column" if col else "rafter", P))
            for _pt, es in sorted(ends.items()):
                P, kinds = es[0][3], [e[2] for e in es]
                what = "base" if (kinds == ["column"] and P[2] < 1.0) else ("knee" if "column" in kinds else "apex")
                at = "FR%02d:%d:%d" % (fi, int(round(P[0])), int(round(P[2])))
                jid = self.joint_at("J:" + at, P, 0 if what == "base" else 1, [e[:2] for e in es])
                r.m.record("connections", dict(id="C:" + at.replace(":", ":existing:", 1), joint_id=jid, scope="delegated", design_record_ids=r.link([need(need(ex, "records", "existing frame"), what, "existing records")]), parts=[],
                                               level=0 if what == "base" else 1, responsible_party=it["responsible_party"], detail_ref=it["detail_ref"],
                                               representation="Existing %s of the existing frame; not surveyed and not part of this component design" % ("column base and anchorage" if what == "base" else what + " connection"),
                                               interface_id=iid, family="existing frame %s" % ("base" if what == "base" else "joint")))

    # ---- special bolted moment frames: one-piece hollow columns between the webs of two beam channels, eight bolts per joint, pinned bases ----
    def sbmf_frames(self, by_frame):
        r = self.r; fr = self.fr
        cs_ = need(fr, "column", "frame"); h = need(cs_, "hss", "column")
        cprof = need(cs_, "section", "column")
        if cprof not in r.profiles:
            r.m.profile(cprof, "rhs", dict(h=float(h["h"]), b=float(h["b"]), t=float(h["t"])), designation=cprof,
                        source=dict(kind="engine_section_catalog", name=cprof, basis="AISC shapes database, ASTM A500 design wall thickness (0.93 times nominal)"))
            r.profiles.add(cprof)
        cp = dict(depth=float(h["h"]), flange=float(h["b"]), t=float(h["t"]), lip=0.0, half_width=float(h["b"]) / 2.0)
        rprof, rp = self.built_up(need(fr, "rafter", "frame"))
        self.cp, self.rp = cp, rp
        self.ncol, self.nraf = 1, int(fr["rafter"]["n"])
        self.gcol, self.graf = 0.0, float((fr["rafter"].get("interconnect") or {}).get("gap_in", 0.0))
        for fi in sorted(by_frame):
            cs = by_frame[fi]
            rafs = [c for c in cs if c["kind"] == "rafter"]
            pts = sorted([[float(v) for v in q] for c in rafs for q in c["axis"]], key=lambda q: q[0])
            A, B = pts[0], pts[-1]
            L = math.dist(A, B)
            for q in pts:                                        # one beam, one piece in the model: every analysis node must lie on the line A-B
                t_ = sum((q[i] - A[i]) * (B[i] - A[i]) for i in range(3)) / L ** 2
                if math.dist(q, lerp(A, B, t_)) > 0.05:
                    raise PhysicalDesignError("bolted moment frame %d: the beam is not straight between its ends (node at %s); use a flat or single-slope beam" % (fi, q))
            dr = unit([B[0] - A[0], 0.0, B[2] - A[2]])
            sp = fr.get("splice")
            cuts = sorted(float(v) * 12.0 for v in (sp or {}).get("at_ft") or [])
            nodes = [A] + [lerp(A, B, (x - A[0]) / (B[0] - A[0])) for x in cuts] + [B]
            pieces = []
            for c in rafs:                                      # a splice inside an analysis element would split its design record between two pieces
                x0, x1 = min(q[0] for q in c["axis"]), max(q[0] for q in c["axis"])
                if any(x0 + 0.05 < float(n_[0]) < x1 - 0.05 for n_ in nodes[1:-1]):
                    raise PhysicalDesignError("bolted moment frame %d: a beam splice must stand at an analysis node (mid-bay or column), not inside the element %s" % (fi, c["id"]))
            for k in range(len(nodes) - 1):
                Pa, Pb = nodes[k], nodes[k + 1]
                pid = "FR%02d:raf" % fi if len(nodes) == 2 else "FR%02d:raf%d" % (fi, k + 1)
                aids = sorted({a for c in rafs for a in c["analysis_ids"] if min(q[0] for q in c["axis"]) >= Pa[0] - 0.05 and max(q[0] for q in c["axis"]) <= Pb[0] + 0.05})
                if not aids:
                    raise PhysicalDesignError("bolted moment frame %d: a beam splice must stand at an analysis node (mid-bay or column)" % fi)
                r.member(pid, "rafter", [Pa, Pb], rprof, fr["rafter"]["material"], Y, 1, [need(fr["rafter"], "record", "rafter")], analysis_ids=aids, frame=fi,
                         role="moment frame beam: two channels, one each side of the columns", reference_line="section centroid")
                self.rafters[fi].append((pid, Pa, Pb)); self.axis[pid] = self.wp[pid] = (Pa, Pb)
                pieces.append((pid, Pa, Pb))
            for k in range(len(pieces) - 1):
                Pj = pieces[k][2]
                js_ = r.joint("J:FR%02d:%d:%d" % (fi, int(round(Pj[0])), int(round(Pj[2]))), Pj, 1, ends=[(pieces[k][0], "end"), (pieces[k + 1][0], "start")])
                self.beam_splice(fi, js_, Pj, pieces[k][0], pieces[k + 1][0], dr)
            used = set()
            past = self.moment_column_top(dr)
            for c in sorted((c for c in cs if c["kind"] == "column"), key=lambda c: float(c["axis"][0][0])):
                label = c["id"].split(":")[4]
                P0, P1 = [float(v) for v in c["axis"][0]], [float(v) for v in c["axis"][1]]
                mid = "FR%02d:%s" % (fi, label)
                if mid in self.axis:
                    mid = "%s%s" % (mid, c["id"].split(":")[5])
                lo, hi = (P0, P1) if P0[2] <= P1[2] else (P1, P0)
                self.put(mid, "column", lo, add(hi, Z, past), cprof, cs_["material"], Y, 0, need(cs_, "record", "column"), frame=fi, role="moment frame column, pinned base, no splice")
                self.analysis_only(c["analysis_ids"], "Represented by the column %s, which runs on above the work point so that all bolts of the joint pass through it" % mid)
                self.columns[fi].append((mid, lo, hi)); self.wp[mid] = (lo, hi)
                jb = self.joint_at("J:FR%02d:%d:0" % (fi, int(round(lo[0]))), lo, 0, [(mid, "start")])
                self.base_sbmf(fi, jb, lo, mid)
                end = "start" if math.dist(hi, A) < 0.05 else ("end" if math.dist(hi, B) < 0.05 else None)
                if end:
                    used.add(end)
                    rid = pieces[0][0] if end == "start" else pieces[-1][0]
                    jh = self.joint_at("J:FR%02d:%d:%d" % (fi, int(round(hi[0])), int(round(hi[2]))), hi, 1, [(mid, "end"), (rid, end)])
                    self.sbmf_joint(fi, jh, hi, mid, rid, dr, dr if end == "start" else neg(dr), False)
                else:
                    rid, Pa, Pb = next(q for q in pieces if q[1][0] - 0.05 <= hi[0] <= q[2][0] + 0.05)
                    jh = self.joint_at("J:FR%02d:%d:%d" % (fi, int(round(hi[0])), int(round(hi[2]))), hi, 1, [(mid, "end")], [rid])
                    self.sbmf_joint(fi, jh, hi, mid, rid, dr, dr, True)
            for end, P, q in (("start", A, pieces[0]), ("end", B, pieces[-1])):
                if end not in used:
                    self.free_end(q[0], end, P, 1, "Beam end beyond the last column")

    def bolt_group(self, dr):
        """[x, z] of the eight bolts of a joint about the joint point."""
        a, b, c = [float(need(need(self.fr, "joint", "frame"), k, "frame.joint")) for k in ("a_in", "b_in", "c_in")]
        return [[(sx * c / 2.0 * dr[0] - v * dr[2], sx * c / 2.0 * dr[2] + v * dr[0]) for v in (-(b / 2.0 + a), -b / 2.0, b / 2.0, b / 2.0 + a)] for sx in (-1.0, 1.0)]

    def moment_column_top(self, dr):
        """Column end above the beam centreline: all bolts pass through the column, and the column stays below the top of the beam."""
        past, d, (cp, rp) = float(need(self.fr["column"], "past_in", "frame.column")), float(need(self.fr["joint"], "bolt_d_in", "frame.joint")), (self.cp, self.rp)
        bolts = [q for line in self.bolt_group(dr) for q in line]
        least = max(z for _x, z in bolts) + d / 2.0
        most = rp["depth"] / 2.0 / dr[0] - cp["depth"] / 2.0 * abs(dr[2] / dr[0])
        if past < least - 1e-6 or past > most + 1e-6:
            raise PhysicalDesignError("physical_design: frame.column.past_in = %g in.: the column must end between %.3f in. (all bolts of the joint pass through it) and %.3f in. (top of the beam) above the beam centreline" % (past, least, most))
        if max(abs(x) for x, _z in bolts) > cp["depth"] / 2.0 - cp["t"] - d / 2.0 or max(abs(z) for _x, z in bolts) > rp["depth"] / 2.0 - rp["t"]:
            raise PhysicalDesignError("physical_design: frame.joint: a bolt misses the walls of the column or the webs of the beam")
        return past

    def base_sbmf(self, fi, jid, P, mid):
        r = self.r; bs = need(self.fr, "base", "frame"); cp = self.cp
        tp = float(need(bs, "plate_t_in", "base")); pw, pl = [float(v) for v in need(bs, "plate_in", "base")]
        replaced(bs, "frame.base", {"n_anchors": "anchors_in, the [x, y] of every rod"})
        d, emb, proj, leg = [float(need(bs, k, "frame.base")) for k in ("anchor_d_in", "embed_in", "projection_in", "weld_leg_in")]
        rods = [floats(v, 2, "frame.base.anchors_in") for v in need(bs, "anchors_in", "frame.base")]
        na = len(rods)
        h, b = cp["depth"], cp["flange"]
        parts = [box("base-plate", "base_plate", bs["plate_material"], [-pw / 2.0, -pl / 2.0, -tp], [pw, pl, tp], role="base plate", thickness_in=tp)]
        for i, (x, y) in enumerate(rods, 1):
            if abs(x) > pw / 2.0 - d / 2.0 or abs(y) > pl / 2.0 - d / 2.0 or (abs(x) < h / 2.0 + d / 2.0 and abs(y) < b / 2.0 + d / 2.0):
                raise PhysicalDesignError("physical_design: frame.base.anchors_in: the rod at [%g, %g] misses the base plate or stands inside the column" % (x, y))
            parts.append(cyl("anchor-%d" % i, "anchor_rod", bs["anchor_material"], [x, y, -tp - emb], Z, emb + tp + proj, d / 2.0, diameter_in=d, role="anchor rod"))
        for j, (ox, oy, lx, ly) in enumerate(((-h / 2.0 - leg, -b / 2.0, leg, b), (h / 2.0, -b / 2.0, leg, b), (-h / 2.0, -b / 2.0 - leg, h, leg), (-h / 2.0, b / 2.0, h, leg)), 1):
            parts.append(self.weld("weld-base-%d" % j, bs["weld_material"], [ox, oy, 0.0], [lx, ly, leg], leg, "column to base plate, all round"))
        receivers = [dict(id="column", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 24.0]]), dict(id="foundation", kind="interface")]
        tpl = r.template("BASE-PINNED-HSS", parts, receivers, [bs["record"]],
                         "Pinned column base: %g in. base plate %g in. x %g in. on %d x %g in. anchor rods, column welded to the plate all round (%g in. fillet)"
                         % (tp, pw, pl, na, d, leg))
        r.instance("C:FR%02d:base:%d" % (fi, int(round(P[0]))), jid, tpl, P, [1.0, 0.0, 0.0], Y, dict(column=mid, foundation=self.foundation()), [bs["record"]], 0, family="column base")

    def beam_splice(self, fi, jid, P, ra, rb, dr):
        """Web splice of the two beam channels: one plate on the outside of each web, bolts each side of the splice line."""
        r = self.r; sp = need(self.fr, "splice", "frame"); rp = self.rp
        tp, d = float(need(sp, "plate_t_in", "splice")), float(need(sp, "bolt_d_in", "splice"))
        Lp, dp = [float(v) for v in need(sp, "plate_in", "splice")]
        rows, gauge, pitch = int(need(sp, "rows", "splice")), float(need(sp, "gauge_in", "splice")), float(need(sp, "pitch_in", "splice"))
        nrm = [-dr[2], 0.0, dr[0]]
        parts = []
        for k, sy in enumerate((-1.0, 1.0), 1):
            yw = sy * (self.graf / 2.0 + rp["t"])                 # outside face of the web of this channel (the flanges turn outward)
            y0 = yw if sy > 0 else yw - tp
            o = [-Lp / 2.0 * dr[0] - dp / 2.0 * nrm[0], y0, -Lp / 2.0 * dr[2] - dp / 2.0 * nrm[2]]
            parts.append(box("splice-plate-%d" % k, "splice_plate", sp["plate_material"], o, [Lp, tp, dp], x_axis=dr, y_axis=Y, role="web splice plate", thickness_in=tp))
            for side, sg in (("a", -1.0), ("b", 1.0)):
                for i, gx in enumerate((-gauge / 2.0, gauge / 2.0), 1):
                    for j in range(rows):
                        u, v = sg * Lp / 4.0 + gx, (j - (rows - 1) / 2.0) * pitch
                        yb = min(yw, yw - sy * rp["t"], yw + sy * tp) - 0.75
                        parts.append(cyl("bolt-%d%s-%d-%d" % (k, side, i, j + 1), "bolt", sp["bolt_material"], [u * dr[0] + v * nrm[0], yb, u * dr[2] + v * nrm[2]], Y, rp["t"] + tp + 1.5, d / 2.0, diameter_in=d,
                                         role="beam web to splice plate"))
        receivers = [dict(id="rafter1", kind="member", axis=[[-24.0 * dr[0], 0.0, -24.0 * dr[2]], [0.0, 0.0, 0.0]]), dict(id="rafter2", kind="member", axis=[[0.0, 0.0, 0.0], [24.0 * dr[0], 0.0, 24.0 * dr[2]]])]
        tpl = r.template("BEAM-SPLICE", parts, receivers, [sp["record"]], "Web splice: one %g in. plate %g in. x %g in. on each channel web, %d x %g in. bolts each side of the splice in each web (2 lines at %g in., %d rows at %g in.)"
                         % (tp, dp, Lp, 2 * rows, d, gauge, rows, pitch))
        r.instance("C:FR%02d:splice:%d" % (fi, int(round(P[0]))), jid, tpl, P, [1.0, 0.0, 0.0], Y, dict(rafter1=ra, rafter2=rb), [sp["record"]], 1, family="beam splice")

    def sbmf_joint(self, fi, jid, P, mid, rid, dr, into, interior=False):
        """Eight bolts through the two beam webs and the two walls of the column; the bolt group centre is the joint point."""
        r = self.r; js = need(self.fr, "joint", "frame"); cp, rp = self.cp, self.rp
        rec = js.get("record_interior") if (interior and js.get("record_interior")) else js["record"]
        d, a, b, c = [float(need(js, k, "joint")) for k in ("bolt_d_in", "a_in", "b_in", "c_in")]
        Lb = cp["flange"] + 2.0 * rp["t"] + 2.5
        parts = [cyl("bolt-%d-%d" % (i, j), "bolt", js["bolt_material"], [x, -Lb / 2.0, z], Y, Lb, d / 2.0, diameter_in=d, role="beam webs to column walls, snug-tight") for i, line in enumerate(self.bolt_group(dr), 1) for j, (x, z) in enumerate(line, 1)]
        receivers = [dict(id="column", kind="member", axis=[[0.0, 0.0, -24.0], [0.0, 0.0, 0.0]]), dict(id="rafter", kind="member", axis=[[0.0, 0.0, 0.0], [24.0 * into[0], 0.0, 24.0 * into[2]]])]
        tpl = r.template(("SBMF-JOINT-I" if interior else "SBMF-JOINT") if into is dr else "SBMF-JOINT-R", parts, receivers, [rec],
                         "8 x %g in. snug-tight high-strength bolts through both beam webs and both walls of the column: two vertical lines %g in. apart, four bolts in each line at %g in., %g in. and %g in." % (d, c, a, b, a))
        r.instance("C:FR%02d:joint:%d" % (fi, int(round(P[0]))), jid, tpl, P, [1.0, 0.0, 0.0], Y, dict(column=mid, rafter=rid), [rec], 1, family="bolted moment connection")

    def free_end(self, mid, end, P, level, reason):
        jid = self.r.joint("J:%s:%s" % (mid, "tipA" if end == "start" else "tipB"), P, level, ends=[(mid, end)])
        self.r.decl["joint_dispositions"].append(dict(joint_id=jid, kind="free_end", reason=reason))

    def weld(self, pid, material, origin, size, leg, role, **kw):
        return box(pid, "fillet_weld", material, origin, size, role=role, leg_in=leg, **kw)

    @staticmethod
    def pair_offsets(n, b, gap=0.0, sp=None):
        """Out-of-plane positions of the mid-plane between the two webs of each back-to-back pair (or of the seam plane of each toe-to-toe box).
        sp: centre-to-centre spacing of the pairs where they are set apart to line up with another member (default: flange tips touching)."""
        m = max(1, n // 2)
        return [(k - (m - 1) / 2.0) * (sp or (2.0 * b + gap)) for k in range(m)]

    def half_width(self, n, p, gap):
        if p.get("half_width") is not None:
            return p["half_width"]
        if n < 2:
            return p["flange"]
        m = n // 2
        return (m - 1) * (p.get("pair_spacing") or (2.0 * p["flange"] + gap)) / 2.0 + p["flange"] + gap / 2.0

    @staticmethod
    def att(axis, P):
        """Station and offset of point P relative to a member axis."""
        A, B, P = r6(axis[0]), r6(axis[1]), r6(P)          # the recorded (6-decimal) geometry, so the declared station and offset reproduce the joint point
        d = [B[i] - A[i] for i in range(3)]; L2 = sum(v * v for v in d)
        t = sum((P[i] - A[i]) * d[i] for i in range(3)) / L2
        t = round(min(1.0, max(0.0, t)), 12)
        return t, [P[i] - (A[i] + t * d[i]) for i in range(3)]

    # ---- longitudinal struts on a column line (discrete bracing of the columns) ----
    def struts(self):
        r = self.r
        frames = sorted(self.columns)
        for sel in self.pd.get("struts") or []:
            prof, p = self.built_up(dict(section=need(sel, "section", "strut"), n=int(sel.get("n", 1))))
            hi = int(need(sel, "line", "strut")) - 1
            z = float(need(sel, "height_ft", "strut")) * 12.0
            d = float(need(sel, "bolt_d_in", "strut"))
            hw = self.half_width(self.ncol, self.cp, self.gcol)
            rec = need(sel, "record", "strut")
            replaced(sel, "struts", {"n_bolts": "bolts_in, the [distance from the column, height from the web centreline] of every bolt"})
            Lcl, tc = float(need(sel, "clip_length_in", "strut")), float(need(sel, "clip_t_in", "strut"))
            bolts = [floats(v, 2, "struts.bolts_in") for v in need(sel, "bolts_in", "strut")]
            nbt = len(bolts)
            if any(not d / 2.0 <= x <= Lcl - d / 2.0 or abs(y) > p["depth"] / 2.0 - p["t"] - d / 2.0 for x, y in bolts):
                raise PhysicalDesignError("physical_design: struts.bolts_in: a bolt misses the clip or the web of the strut")
            parts = [box("clip", "clip_angle", sel["clip_material"], [0.0, -p["depth"] / 2.0 + 0.5, p["t"] / 2.0], [Lcl, p["depth"] - 1.0, tc], role="strut end clip on the column", thickness_in=tc)]
            parts += [cyl("bolt-%d" % k_, "bolt", sel["bolt_material"], [x, y, -0.5], Z, 0.5 + p["t"] / 2.0 + tc + 0.5, d / 2.0, diameter_in=d, role="strut web to clip") for k_, (x, y) in enumerate(bolts, 1)]
            receivers = [dict(id="strut", kind="member", axis=[[0.0, 0.0, 0.0], [12.0, 0.0, 0.0]]), dict(id="column", kind="member", axis=[[-hw, -3.0, 0.0], [-hw, 3.0, 0.0]])]
            tpl = r.template("STRUT-END", parts, receivers, [rec], "Strut end: clip on the column pack with %d x %g in. bolts through the strut web" % (nbt, d))
            bays = sel.get("bays") or list(range(1, len(frames)))
            for bay in bays:
                fa, fb = frames[int(bay) - 1], frames[int(bay)]
                ca, cb = self.columns[fa][hi], self.columns[fb][hi]
                A = [ca[1][0], ca[1][1] + hw, z]; B = [cb[1][0], cb[1][1] - hw, z]
                mid = r.member("ST:L%d:B%02d" % (hi + 1, int(bay)), "strut", [A, B], prof, sel["material"], [1.0, 0.0, 0.0], 1, [rec], bay=int(bay), role=sel.get("role") or "column-line strut",
                               reference_line="web mid-depth centre", host_line=hi + 1)
                for end, P, host, sg in (("start", A, ca[0], 1.0), ("end", B, cb[0], -1.0)):
                    t_, o_ = self.att(self.axis[host], P)
                    jid = r.joint("J:%s:%s" % (mid, "A" if end == "start" else "B"), P, 1, ends=[(mid, end)], attachments=[(host, t_, o_)])
                    r.instance("C:%s:%s" % (mid, "A" if end == "start" else "B"), jid, tpl, P, [0.0, sg, 0.0], [0.0, 0.0, 1.0], dict(strut=mid, column=host), [rec], 1, family="strut end connection")

    # ---- hanger posts under the rafters (monorail / equipment supports carried by the frames) ----
    def hangers(self):
        r = self.r
        for hp in self.pd.get("hanger_posts") or []:
            x = float(need(hp, "x_ft", "hanger post")) * 12.0
            L = float(need(hp, "drop_ft", "hanger post")) * 12.0
            cn = need(hp, "connection", "hanger post"); rec = need(hp, "record", "hanger post")
            tp = float(need(cn, "plate_t_in", "hanger connection"))
            prof, p = self.built_up(dict(section=need(hp, "section", "hanger post"), n=int(hp.get("n", 2)), interconnect=dict(gap_in=tp)))
            d = p["depth"]; dr = self.rp["depth"]
            it = need(hp, "interface", "hanger post")
            iid = "IF:%s" % it["id"]
            if iid not in getattr(self, "_ifaces", set()):
                r.m.record("interfaces", dict(id=iid, scope="delegated", responsible_party=need(it, "responsible_party", "interface"), representation=need(it, "representation", "interface"), detail_ref=need(it, "detail_ref", "interface")))
                self._ifaces = getattr(self, "_ifaces", set()) | {iid}
            npb, db, gauge, pitch = int(need(cn, "n_post_bolts", "hanger connection")), float(need(cn, "bolt_d_in", "hanger connection")), float(need(cn, "gauge_in", "hanger connection")), float(need(cn, "pitch_in", "hanger connection"))
            replaced(cn, "hanger_posts.connection", {"n_rafter_bolts": "rafter_bolts_in, the [station along the rafter, height] of every bolt", "n_clamp_bolts": "clamp_bolts_in, the [x, y] of every bolt"})
            rb = [floats(v, 2, "hanger_posts.connection.rafter_bolts_in") for v in need(cn, "rafter_bolts_in", "hanger connection")]
            cb = [floats(v, 2, "hanger_posts.connection.clamp_bolts_in") for v in need(cn, "clamp_bolts_in", "hanger connection")]
            cx, cy = floats(need(cn, "clamp_plate_in", "hanger connection"), 2, "hanger_posts.connection.clamp_plate_in")
            first, edge, dcb = [float(need(cn, k, "hanger connection")) for k in ("first_bolt_in", "edge_in", "clamp_bolt_d_in")]          # first_bolt_in: below the underside of the rafter
            nrb, ncb = len(rb), len(cb)
            for fi in sorted(self.rafters):
                host = next((q for q in self.rafters[fi] if min(q[1][0], q[2][0]) - 1e-6 <= x <= max(q[1][0], q[2][0]) + 1e-6), None)
                if host is None:
                    raise PhysicalDesignError("hanger post at x = %g ft is not under a rafter of frame %d" % (x / 12.0, fi))
                hid, lo, hi_ = host
                f = (x - lo[0]) / (hi_[0] - lo[0])
                Pt = lerp(lo, hi_, f); Pb = add(Pt, Z, -L)
                mid = r.member("HP%02d:%d" % (fi, int(round(x))), "hanger_post", [Pb, Pt], prof, hp["material"], Y, 1, [rec], frame=fi, role=hp.get("role") or "hanger post", reference_line="section centroid")
                # top: hanger plate between the post webs and the webs of the rafter pair, bolted to both
                away = lo if math.dist(lo, Pt) > 1.0 else hi_
                dv = unit([away[0] - Pt[0], 0.0, away[2] - Pt[2]])
                rows = max(1, npb // 2)
                Lp = dr / 2.0 + first + (rows - 1) * pitch + edge
                parts = [box("hanger-plate", "hanger_plate", cn["plate_material"], [-d / 2.0, -tp / 2.0, -Lp], [d, tp, Lp + dr / 2.0], role="hanger plate between the webs", thickness_in=tp)]
                for i in range(rows):
                    for j, sg in enumerate((-1.0, 1.0), 1):
                        parts.append(cyl("bolt-p-%d-%d" % (i + 1, j), "bolt", cn["bolt_material"], [sg * gauge / 2.0, -tp / 2.0 - 0.75, -(dr / 2.0 + first + i * pitch)], Y, tp + 1.5, db / 2.0, diameter_in=db, role="post webs to hanger plate"))
                for i, (a, v) in enumerate(rb, 1):
                    parts.append(cyl("bolt-r-%d" % i, "bolt", cn["bolt_material"], [a * dv[0] - v * dv[2], -tp / 2.0 - 0.75, a * dv[2] + v * dv[0]], Y, tp + 1.5, db / 2.0, diameter_in=db, role="hanger plate to rafter webs"))
                receivers = [dict(id="post", kind="member", axis=[[0.0, 0.0, -24.0], [0.0, 0.0, 0.0]]), dict(id="rafter", kind="member", axis=[[0.0, 0.0, 0.0], r6([12.0 * dv[0], 0.0, 12.0 * dv[2]])])]
                tpl = r.template("HANGER-TOP", parts, receivers, [rec], "%g in. hanger plate between the webs: %d x %g in. bolts to the post, %d x %g in. bolts to the rafter webs" % (tp, 2 * rows, db, nrb, db))
                t_, o_ = self.att(self.axis[hid], Pt)
                jt = r.joint("J:%s:top" % mid, Pt, 1, ends=[(mid, "end")], attachments=[(hid, t_, o_)])
                r.instance("C:%s:top" % mid, jt, tpl, Pt, [1.0, 0.0, 0.0], Y, dict(post=mid, rafter=hid), [rec], 1, family="hanger post top connection")
                # bottom: clamp plate and bolts to the supported runway (by others)
                parts = [box("clamp-plate", "clamp_plate", cn["plate_material"], [-cx / 2.0, -cy / 2.0, -tp], [cx, cy, tp], role="runway clamp plate", thickness_in=tp)]
                parts += [cyl("bolt-c-%d" % i, "bolt", cn["bolt_material"], [x_, y_, -tp - 1.5], Z, tp + 2.0, dcb / 2.0, diameter_in=dcb, role="clamp bolts to the runway beam flange") for i, (x_, y_) in enumerate(cb, 1)]
                receivers = [dict(id="post", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 24.0]]), dict(id="runway", kind="interface")]
                tpl = r.template("HANGER-BOTTOM", parts, receivers, [rec], "Clamp plate with %d x %g in. bolts to the top flange of the runway beam" % (ncb, dcb))
                jb = r.joint("J:%s:bottom" % mid, Pb, 1, ends=[(mid, "start")])
                r.instance("C:%s:bottom" % mid, jb, tpl, Pb, [1.0, 0.0, 0.0], Y, dict(post=mid, runway=iid), [rec], 1, family="hanger post runway connection")

    def wall_normal(self, A, B, hi):
        return [-1.0, 0.0, 0.0] if A[0] <= self.xmid else [1.0, 0.0, 0.0]

    def roof_normal(self, A, B, hi=0):
        d = unit([B[0] - A[0], 0.0, B[2] - A[2]])
        n = [-d[2], 0.0, d[0]]
        return n if n[2] > 0 else neg(n)

    # ---- whole building ----
    def build(self):
        self.snap = snap = bim_adapter.portal(self.cfg, self.pkg)
        self.r.decl["analysis_only"] = []
        if snap.get("findings"):
            raise PhysicalDesignError("portal frame layout: %s" % snap["findings"][0])
        ys = snap["layout_evidence"]["frame_positions_in"]
        self.frames(snap["physical"]["members"])
        frames = sorted(self.columns)
        for fi in frames:                                   # host lines are numbered across the frame, left to right
            self.columns[fi].sort(key=lambda c: c[1][0])
            self.rafters[fi].sort(key=lambda c: min(c[1][0], c[2][0]))
        xs = sorted({round(c[1][0], 3) for c in self.columns[frames[0]]})
        self.xmid = (xs[0] + xs[-1]) / 2.0
        if self.pd.get("purlins"):
            self.secondary("purlins", "purlin", self.rafters, self.roof_normal)
        if self.pd.get("girts"):
            want = [int(v) for v in (self.pd["girts"].get("column_lines") or [1, len(xs)])]         # column lines (numbered across the frame) that carry girts
            ext = {fi: [c for i_, c in enumerate(cols, 1) if i_ in want] for fi, cols in self.columns.items()}
            self.secondary("girts", "girt", ext, self.wall_normal)
        self.straps()
        if (self.pd.get("end_walls") or self.pd.get("side_doors")) and any(self.fr.get(k) for k in ("canopy", "sbmf", "existing")):
            raise PhysicalDesignError("physical_design: end_walls and side_doors are built only for frames of back-to-back channel packs")
        self.end_walls()
        self.side_doors()
        if self.pd.get("struts"):
            self.struts()
        if self.pd.get("hanger_posts"):
            self.hangers()
        eaves = sorted({round(c[2][2], 3) for fi in frames for c in self.columns[fi]})
        top = max(round(q[2][2], 3) for fi in frames for q in self.rafters[fi])
        tops = [z for z in eaves if z < top - 1e-6] + [top]
        names = ["Eave" if len(tops) == 2 else "Eave %d" % i for i in range(1, len(tops))] + ["Apex" if len(tops) > 1 else "Roof"]
        if len(tops) == 2 and abs(tops[0] - tops[1]) < 1e-6:
            tops, names = tops[:1], ["Roof"]
        if self.fr.get("canopy") and len(tops) == 3:
            names = ["Low eave", "High eave", "Roof edge"]
        levels = [dict(level=0, name="Base", elevation_in=0.0)] + [dict(level=i, name=names[i - 1], elevation_in=z) for i, z in enumerate(tops, 1)]
        grids = [dict(id="F%d" % fi, label=str(fi), direction="V", points_in=[[xs[0], ys[fi - 1], 0.0], [xs[-1], ys[fi - 1], 0.0]]) for fi in frames] + \
                [dict(id="C%s" % chr(65 + i), label=chr(65 + i), direction="U", points_in=[[x, ys[0], 0.0], [x, ys[-1], 0.0]]) for i, x in enumerate(xs)]
        self.r.decl["reference_system"] = dict(basis="Frame lines and column lines of the analysed portal frames; member worklines are section centroids", levels=levels, grids=grids)
        cov = need(self.pd, "coverage", "root")
        self.r.decl["coverage"] = {k: dict(complete=True, basis=need(cov, k, "coverage")) for k in ("primary_members", "secondary_members", "openings", "connections")}
