"""Built-up channel frames of the portal builder: members at their cut length, one gusset per pair with its true outline, cleat bases.

Selections (``physical_design.frame``), all positions in inches:

  column / rafter   section, n, material, record, cut_in, interconnect.  column.cut_in: from the work point down to the square cut below the rafter.
                    rafter.cut_in: from the ridge work point to the cut end (only with a ridge joint); rafter.valley_cut_in: the same at a column that
                    carries two rafters.  The analysis needs a node at every cut end: the part beyond it is the rigid length inside the bracket.
  interconnect      gap_in, first_in, last_in (negative: measured from the far end), spacing_in, or at_in with every station; gauge_in, plate_length_in, plate_edge_in,
                    bolt_d_in, bolt_material, plate_material, record
  knee / valley     plate_t_in, plate_material, side_in (half width of the gusset, clear of the flanges), edge_in, column_bolts_in (distances
                    below the work point), rafter_bolts_in (stations from the work point), gauge_in, bolt_d_in, bolt_material, record
  apex              plate_t_in, plate_material, side_in, edge_in, rafter_bolts_in (stations from the ridge), gauge_in, bolt_d_in, bolt_material, record
  base              plate_in [x, y], plate_t_in, plate_material, anchors_in [[x, y], ..], anchor_d_in, anchor_material, embed_in, projection_in,
                    cleat_t_in, cleat_height_in, cleat_side_in (half length), bolts_z_in, gauge_in, bolt_d_in, bolt_material, weld_leg_in, record
"""
import math
from collections import defaultdict

try:
    from .cfs_physical import need, add, r6, cyl, box, Z, PhysicalDesignError
    from .portal_geometry import X, Y, unit, dot, comb, plate, floats, replaced, meet, stations_of
except ImportError:                                   # engine modules are also imported flat
    from cfs_physical import need, add, r6, cyl, box, Z, PhysicalDesignError
    from portal_geometry import X, Y, unit, dot, comb, plate, floats, replaced, meet, stations_of


class PackFrames(object):
    """Mixin of ``PortalModel``: frames of back-to-back channel packs."""

    # ---- members ----
    def pack_frames(self, by_frame):
        fr = self.fr
        sel = dict(column=need(fr, "column", "frame"), rafter=need(fr, "rafter", "frame"))
        if fr.get("by_frames"):
            raise PhysicalDesignError("physical_design: frame.by_frames is not supported; all frames of a portal building have one column and one rafter section")
        prof = {}
        prof["column"], self.cp = self.built_up(sel["column"])
        prof["rafter"], self.rp = self.built_up(sel["rafter"])
        self.ncol, self.nraf = int(sel["column"]["n"]), int(sel["rafter"]["n"])
        for k in sel:
            if int(sel[k]["n"]) < 2 or int(sel[k]["n"]) % 2:
                raise PhysicalDesignError("physical_design: frame.%s.n must be an even number of channels in back-to-back pairs" % k)
        self.gcol, self.graf = [float(need(need(sel[k], "interconnect", "frame.%s" % k), "gap_in", "frame.%s.interconnect" % k)) for k in ("column", "rafter")]
        if abs(self.gcol - self.graf) > 1e-9 or self.ncol != self.nraf or abs(self.cp["flange"] - self.rp["flange"]) > 1e-9:
            raise PhysicalDesignError("physical_design: column and rafter need the same number of channels, flange width and gap, so that one gusset stands between the webs of both")
        for fi in sorted(by_frame):
            self._pack_frame(fi, by_frame[fi], sel, prof)

    def _pack_frame(self, fi, cands, sel, prof):
        count = defaultdict(int)
        for c in cands:
            count[c["id"].split(":")[4]] += 1
        rows, points = [], defaultdict(list)
        for c in cands:
            _a, _b, _c, _d, label, serial = c["id"].split(":")[:6]
            lo, hi = sorted([[float(v) for v in q] for q in c["axis"]], key=lambda q: (q[2], q[0]))
            row = dict(id="FR%02d:%s" % (fi, label if count[label] == 1 else label + serial), kind=c["kind"], lo=lo, hi=hi, ids=c["analysis_ids"])
            rows.append(row)
            for end, P in (("start", lo), ("end", hi)):
                points[tuple(round(v, 3) for v in P)].append((row, end))
        joints = []
        for pt, es in sorted(points.items()):
            kinds = sorted(r_["kind"] for r_, _e in es)
            what = {("column",): "base", ("column", "rafter"): "knee", ("column", "rafter", "rafter"): "valley", ("rafter", "rafter"): "apex"}.get(tuple(kinds))
            if what is None or (what == "base") != (pt[2] < 1.0):
                raise PhysicalDesignError("portal frame %d: joint at %s joins %s; no connection family covers it" % (fi, list(pt), kinds))
            joints.append((what, list(es[0][0]["lo" if es[0][1] == "start" else "hi"]), es))
            for row, end in es:
                row[end] = self._cut(what, row["kind"], sel)
        for row in rows:
            self._pack_member(fi, row, sel[row["kind"]], prof[row["kind"]])
        nb = nk = 0
        for what, P, es in sorted(joints, key=lambda j: (j[1][0], j[1][2])):
            ends = [(row["id"], end) for row, end in es]
            if what == "base":
                nb += 1
                self.pack_base(fi, self.joint_at("J:FR%02d:B%d" % (fi, nb), P, 0, ends), P, es[0][0]["id"])
                continue
            col = next((row["id"] for row, _e in es if row["kind"] == "column"), None)
            rafters = [(row["id"], unit([b - a for a, b in zip(P, row["hi"] if end == "start" else row["lo"])])) for row, end in es if row["kind"] == "rafter"]
            rafters.sort(key=lambda q: q[1][0])
            if what == "apex":
                self.pack_apex(fi, self.joint_at("J:FR%02d:A%s" % (fi, "" if sum(j[0] == "apex" for j in joints) == 1 else "%d" % round(P[0])), P, 1, ends), P, rafters)
            else:
                nk += 1
                self.pack_knee(fi, what, self.joint_at("J:FR%02d:K%d" % (fi, nk), P, 1, ends), P, col, rafters)

    @staticmethod
    def _cut(what, kind, sel):
        if what == "base" or (what == "knee" and kind == "rafter"):
            return 0.0
        key = "valley_cut_in" if (what == "valley" and kind == "rafter") else "cut_in"
        return float(need(sel[kind], key, "frame.%s" % kind))

    def analysis_only(self, ids, reason):
        self.r.decl["analysis_only"] += [dict(analysis_id=a, reason=reason) for a in ids]

    def cut_axis(self, fi, mid, kind, lo, hi, cut0, cut1, aids):
        """(start, end, analysis ids) of a member between its cut ends; analysis elements inside a bracket are declared as rigid lengths."""
        elements = {e["id"]: e for e in self.snap["analysis"]["elements"]}
        nodes = {n["id"]: n["point"] for n in self.snap["analysis"]["nodes"]}
        L = math.dist(lo, hi)
        s0, s1 = cut0, L - cut1
        ids, seen = [], []
        for a in aids:
            st = sorted(math.dist(lo, nodes[n]) for n in elements[a]["node_ids"])
            if st[0] >= s0 - 1e-4 and st[1] <= s1 + 1e-4:
                ids.append(a)
                seen += [(st[0], elements[a]), (st[1], elements[a])]
            elif st[1] <= s0 + 1e-4 or st[0] >= s1 - 1e-4:
                self.analysis_only([a], "Rigid length inside the bracket, between the cut end of the %s and the work point" % kind)
            else:
                raise PhysicalDesignError("frame %d, %s: the analysis has no node at the cut end (station %.3f in. of %.3f in.); a point load at that station, for example the weight of the bracket, sets one. "
                                          "The analysis merges points within 0.75 in. of each other, so a cut end must stand further than that from the work point and from the next station"
                                          % (fi, mid, s1 if st[1] > s1 else s0, L))
        if not ids or abs(min(q[0] for q in seen) - s0) > 1e-4 or abs(max(q[0] for q in seen) - s1) > 1e-4:
            raise PhysicalDesignError("frame %d, %s: the analysis has no node at the cut end" % (fi, mid))
        at = {round(math.dist(lo, nodes[n]), 6): nodes[n] for _s, e in seen for n in e["node_ids"]}
        return at[min(at)], at[max(at)], ids                                 # the analysed points themselves, so member and analysis agree exactly

    def _pack_member(self, fi, row, sel, prof):
        lo, hi, column = row["lo"], row["hi"], row["kind"] == "column"
        A, B, ids = self.cut_axis(fi, row["id"], row["kind"], lo, hi, row["start"], row["end"], row["ids"])
        self.r.member(row["id"], row["kind"], [A, B], prof, sel["material"], Y, 0 if column else 1, [need(sel, "record", "frame member")], analysis_ids=ids, frame=fi,
                      role="portal column" if column else "portal rafter", reference_line="section centroid")
        self.axis[row["id"]], self.wp[row["id"]] = (list(A), list(B)), (lo, hi)
        (self.columns if column else self.rafters)[fi].append((row["id"], lo, hi))
        self.interconnect(row["id"], (A, B), sel, self.cp if column else self.rp, fi, column)

    def interconnect(self, mid, axis, sel, p, fi, level0, across=Y):
        """Spacer plates and bolts that make each back-to-back pair act as one section. across: direction in which the pairs stand side by side."""
        n = int(sel["n"])
        ic = sel.get("interconnect")
        if not ic or n < 2:
            return
        w = "%s: interconnect" % mid
        g = lambda k: need(ic, k, w)
        A, B = axis
        L = math.dist(A, B)
        gap, d, gauge, Lp, edge = [float(g(k)) for k in ("gap_in", "bolt_d_in", "gauge_in", "plate_length_in", "plate_edge_in")]
        stations = stations_of(ic, L, w)
        widest = max(b - a for a, b in zip(stations, stations[1:])) if len(stations) > 1 else 0.0
        hs = gauge / 2.0 + edge
        parts = []
        for i, x in enumerate(stations, 1):
            for k, u in enumerate(self.pair_offsets(n, p["flange"], gap, p.get("pair_spacing")), 1):
                if gap > 0:
                    parts.append(box("spacer-%02d-%d" % (i, k), "spacer_plate", g("plate_material"), [x - Lp / 2.0, u - gap / 2.0, -hs], [Lp, gap, 2.0 * hs],
                                     role="spacer plate between the webs of a pair", thickness_in=gap))
                for j, sg in enumerate((-1.0, 1.0), 1):
                    parts.append(cyl("bolt-%02d-%d-%d" % (i, k, j), "bolt", g("bolt_material"), [x, u - gap / 2.0 - 0.75, sg * gauge / 2.0], Y, gap + 1.5, d / 2.0, diameter_in=d, role="pair interconnection"))
        rec, level = ic.get("record") or need(sel, "record", mid), 0 if level0 else 1
        tpl = self.r.template("PAIR-INTERCONNECT", parts, [dict(id="member", kind="member", axis=[[0.0, 0.0, 0.0], [r6([L])[0], 0.0, 0.0]])], [rec],
                              "%s between the webs of each back-to-back pair with 2 x %g in. bolts, %d stations at %.4g in. or less" % ("%g in. spacer plates" % gap if gap > 0 else "Bolts", d, len(stations), widest))
        jid = self.joint_at("J:%s:interconnect" % mid, A, level, attachments=[mid])
        self.r.instance("C:%s:interconnect" % mid, jid, tpl, A, unit([q - v for q, v in zip(B, A)]), across, dict(member=mid), [rec], level, family="built-up member interconnection")

    # ---- joints of the frame: local x across the building, y along it, z up ----
    @staticmethod
    def web_bolts(tag, u, origin, along, normal, stations, gauge, d, material, role, length=2.5):
        """Two lines of bolts through the web pair at out-of-plane offset u, at the given stations along a member."""
        return [cyl("bolt-%s-%d-%d" % (tag, i, j), "bolt", material, add(comb(origin, (s, along), (sg * gauge / 2.0, normal)), Y, u - length / 2.0), Y, length, d / 2.0, diameter_in=d, role=role)
                for i, s in enumerate(stations, 1) for j, sg in enumerate((-1.0, 1.0), 1)]

    def pack_base(self, fi, jid, P, mid):
        bs = need(self.fr, "base", "frame")
        replaced(bs, "frame.base", {"n_anchors": "anchors_in, the [x, y] of every rod", "bolts_per_pair": "bolts_z_in, the heights of the bolt rows"})
        g = lambda k: need(bs, k, "frame.base")
        px, py = floats(g("plate_in"), 2, "frame.base.plate_in")
        tp, d, emb, proj, tc, h, w, gauge, db, leg = [float(g(k)) for k in ("plate_t_in", "anchor_d_in", "embed_in", "projection_in", "cleat_t_in", "cleat_height_in", "cleat_side_in", "gauge_in", "bolt_d_in", "weld_leg_in")]
        rods, zs = [floats(a, 2, "frame.base.anchors_in") for a in g("anchors_in")], floats(g("bolts_z_in"), None, "frame.base.bolts_z_in")
        self.fits(self.cp, w, "frame.base.cleat_side_in")
        if tc > self.gcol + 1e-9:
            raise PhysicalDesignError("physical_design: frame.base.cleat_t_in is thicker than the gap between the webs of a pair")
        for x, y in rods:
            if abs(x) > px / 2.0 - d / 2.0 or abs(y) > py / 2.0 - d / 2.0:
                raise PhysicalDesignError("physical_design: frame.base.anchors_in: the rod at [%g, %g] does not pass through the base plate" % (x, y))
        parts = [box("base-plate", "base_plate", g("plate_material"), [-px / 2.0, -py / 2.0, -tp], [px, py, tp], role="base plate", thickness_in=tp)]
        parts += [cyl("anchor-%d" % i, "anchor_rod", g("anchor_material"), [x, y, -tp - emb], Z, emb + tp + proj, d / 2.0, diameter_in=d, role="anchor rod") for i, (x, y) in enumerate(rods, 1)]
        for k, u in enumerate(self.pair_offsets(self.ncol, self.cp["flange"], self.gcol), 1):
            parts.append(box("cleat-%d" % k, "cleat_plate", g("plate_material"), [-w, u - tc / 2.0, 0.0], [2.0 * w, tc, h], role="base cleat between the webs of a pair", thickness_in=tc))
            parts += self.web_bolts("c%d" % k, u, [0.0, 0.0, 0.0], Z, X, zs, gauge, db, g("bolt_material"), "column webs to base cleat")
        tpl = self.r.template("BASE", parts, [dict(id="column", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 24.0]]), dict(id="foundation", kind="interface")], [g("record")],
                              "Pinned column base: %g in. base plate %g in. x %g in. on %d x %g in. anchor rods, one %g in. cleat between the webs of each pair with %d x %g in. bolts through the column webs, %g in. bevel groove and fillet welds"
                              % (tp, px, py, len(rods), d, tc, 2 * len(zs), db, leg))
        self.r.instance("C:%s" % jid[2:], jid, tpl, P, X, Y, dict(column=mid, foundation=self.foundation()), [g("record")], 0, family="column base")

    @staticmethod
    def fits(p, half, where):
        """A plate between the webs must stay inside the flanges of the channels."""
        if half > p["depth"] / 2.0 - p["t"] + 1e-9:
            raise PhysicalDesignError("physical_design: %s = %g in. reaches into the flanges; the clear half depth between them is %.3f in." % (where, half, p["depth"] / 2.0 - p["t"]))

    def _gusset(self, key):
        js = self.fr.get(key) or (self.fr.get("knee") if key == "valley" else None)
        if js is None:
            need(self.fr, key, "frame")
        replaced(js, "frame.%s" % key, dict.fromkeys(("rows", "pitch_in"), "the bolt positions " + ("rafter_bolts_in" if key == "apex" else "column_bolts_in and rafter_bolts_in")))
        g = lambda k: need(js, k, "frame.%s" % key)
        w = float(g("side_in"))
        self.fits(self.cp, w, "frame.%s.side_in" % key)
        self.fits(self.rp, w, "frame.%s.side_in" % key)
        if float(g("plate_t_in")) > self.graf + 1e-9:
            raise PhysicalDesignError("physical_design: frame.%s.plate_t_in is thicker than the gap between the webs of a pair" % key)
        return g, w

    def pack_knee(self, fi, key, jid, W, col, rafters):
        """Gusset at a column head with one rafter (knee) or two (valley or interior ridge). Outline: column leg, then each rafter leg along its edges."""
        g, w = self._gusset(key)
        t, e, gauge, d = [float(g(k)) for k in ("plate_t_in", "edge_in", "gauge_in", "bolt_d_in")]
        cz = [-v for v in floats(g("column_bolts_in"), None, "frame.%s.column_bolts_in" % key)]
        rs = floats(g("rafter_bolts_in"), None, "frame.%s.rafter_bolts_in" % key)
        if max(cz) > -float(self.fr["column"]["cut_in"]) - d / 2.0:
            raise PhysicalDesignError("physical_design: frame.%s.column_bolts_in: a bolt lies above the cut end of the column" % key)
        low, far = min(cz) - e, max(rs) + e
        legs = {}
        for mid, dv in rafters:
            sg, c, s = (1.0 if dv[0] > 0 else -1.0), abs(dv[0]), dv[2]
            legs[sg] = dict(mid=mid, d=dv, n=[-s * sg, 0.0, c], at=(lambda a, v, sg=sg, c=c, s=s: (sg * (a * c - v * s), a * s + v * c)), c=c, s=s)
            self._column_clear(legs[sg], sg, key)
        if len(legs) != len(rafters):
            raise PhysicalDesignError("frame %d: two rafters leave the column on the same side" % fi)
        right, left = legs.get(1.0), legs.get(-1.0)
        inner = lambda q: q["at"]((w - w * q["s"]) / q["c"], -w)                # rafter edge below meets the column edge on its side
        outer = lambda q: q["at"]((-w + w * q["s"]) / q["c"], w)                # rafter edge above meets the far column edge
        out = [(-w, low), (w, low)]                                          # counter-clockwise from the foot of the column leg
        if right:
            out += [inner(right), right["at"](far, -w), right["at"](far, w)]
        if right and left:
            out.append(meet(right["at"](0.0, w), (right["d"][0], right["d"][2]), left["at"](0.0, w), (left["d"][0], left["d"][2])) or (0.0, w))
        else:
            out.append(outer(right or left))
        if left:
            out += [left["at"](far, w), left["at"](far, -w), inner(left)]
        parts = []
        for q, u in enumerate(self.pair_offsets(self.nraf, self.rp["flange"], self.graf), 1):
            parts.append(plate("gusset-%d" % q, "gusset_plate", g("plate_material"), out, t, "%s gusset between the webs of a pair" % key, [0.0, u, 0.0]))
            parts += self.web_bolts("c%d" % q, u, [0.0, 0.0, 0.0], Z, X, cz, gauge, d, g("bolt_material"), "column webs to gusset")
            for tag, leg in (("r", right), ("l", left)):
                if leg:
                    parts += self.web_bolts("%s%d" % (tag if len(legs) > 1 else "r", q), u, [0.0, 0.0, 0.0], leg["d"], leg["n"], rs, gauge, d, g("bolt_material"), "rafter webs to gusset")
        receivers, bind = [dict(id="column", kind="member", axis=[[0.0, 0.0, -36.0], [0.0, 0.0, -12.0]])], dict(column=col)
        near = max(6.0, float(self.fr["rafter"].get("valley_cut_in") or 0.0)) if key == "valley" else 0.0      # behind the cut end of the rafter
        for i, (mid, dv) in enumerate(rafters, 1):
            nm = "rafter" if len(rafters) == 1 else "rafter%d" % i
            receivers.append(dict(id=nm, kind="member", axis=[r6([near * v for v in dv]), r6([24.0 * v for v in dv])]))
            bind[nm] = mid
        tpl = self.r.template(key.upper(), parts, receivers, [g("record")], "One %g in. gusset between the webs of each pair, %d x %g in. bolts through the column webs and %d x %g in. bolts through the webs of %s in each plate; the column is cut square below the rafter"
                              % (t, 2 * len(cz), d, 2 * len(rs), d, "the rafter" if len(rafters) == 1 else "each rafter"))
        self.r.instance("C:%s" % jid[2:], jid, tpl, W, X, Y, bind, [g("record")], 1, family="%s bracket" % key)

    def _column_clear(self, leg, sg, key):
        """The square cut of the column must lie below the rafter over the whole depth of the column."""
        hc, hr, c, s = self.cp["depth"] / 2.0, self.rp["depth"] / 2.0, leg["c"], leg["s"]
        start = float(self.fr["rafter"].get("valley_cut_in") or 0.0) if key == "valley" else 0.0
        reach = (hc - hr * s) / c                                           # station where the lower edge of the rafter leaves the column
        low = min(a * s - hr * c for a in (start, max(start, reach)))
        cut = float(self.fr["column"]["cut_in"])
        if -cut > low + 1e-6:
            raise PhysicalDesignError("physical_design: frame.column.cut_in = %g in. leaves the column inside the rafter; at least %.3f in. is needed" % (cut, -low))

    def pack_apex(self, fi, jid, W, rafters):
        g, w = self._gusset("apex")
        t, gauge, d = float(g("plate_t_in")), float(g("gauge_in")), float(g("bolt_d_in"))
        rs = floats(g("rafter_bolts_in"), None, "frame.apex.rafter_bolts_in")
        far, cut = max(rs) + float(g("edge_in")), float(self.fr["rafter"]["cut_in"])
        (ma, da), (mb, db) = rafters
        if da[0] > 0 or db[0] < 0:
            raise PhysicalDesignError("frame %d: the two rafters at the ridge must leave it on opposite sides" % fi)
        turn = math.acos(max(-1.0, min(1.0, -dot(da, db)))) / 2.0
        clear = self.rp["depth"] / 2.0 * math.tan(turn)
        if cut < clear - 1e-6:
            raise PhysicalDesignError("physical_design: frame.rafter.cut_in = %g in. leaves the two rafters inside each other at the ridge; at least %.3f in. is needed" % (cut, clear))
        if min(rs) < cut + d / 2.0:
            raise PhysicalDesignError("physical_design: frame.apex.rafter_bolts_in: a bolt lies beyond the cut end of the rafter")
        na, nb = [da[2], 0.0, -da[0]], [-db[2], 0.0, db[0]]                 # upward normals of the two rafters
        at = lambda dv, nv, s, v: (s * dv[0] + v * nv[0], s * dv[2] + v * nv[2])
        mid = lambda v: meet(at(da, na, 0.0, v), (da[0], da[2]), at(db, nb, 0.0, v), (db[0], db[2])) or (0.0, v)
        out = [at(da, na, far, -w), mid(-w), at(db, nb, far, -w), at(db, nb, far, w), mid(w), at(da, na, far, w)]
        parts = []
        for q, u in enumerate(self.pair_offsets(self.nraf, self.rp["flange"], self.graf), 1):
            parts.append(plate("gusset-%d" % q, "gusset_plate", g("plate_material"), out, t, "ridge gusset between the webs of a pair", [0.0, u, 0.0]))
            for tag, dv, nv in (("a", da, na), ("b", db, nb)):
                parts += self.web_bolts("%s%d" % (tag, q), u, [0.0, 0.0, 0.0], dv, nv, rs, gauge, d, g("bolt_material"), "rafter webs to gusset")
        receivers = [dict(id="rafter%d" % i, kind="member", axis=[r6([24.0 * v for v in dv]), r6([6.0 * v for v in dv])]) for i, dv in enumerate((da, db), 1)]
        tpl = self.r.template("APEX", parts, receivers, [g("record")], "One %g in. gusset between the webs of each pair, %d x %g in. bolts through the webs of each rafter in each plate" % (t, 2 * len(rs), d))
        self.r.instance("C:%s" % jid[2:], jid, tpl, W, X, Y, dict(rafter1=ma, rafter2=mb), [g("record")], 1, family="ridge bracket")
