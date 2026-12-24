"""Open canopies of the portal builder: toe-to-toe box columns on fixed bases, one continuous rafter over the column heads, knee braces.

The column ends under the rafter and each brace ends before the member it props; one plate per box joins them, in the seam between the lips of the
column box and between the webs of the rafter and brace pairs.

Selections (``physical_design.frame`` with ``canopy: true``), positions in inches:

  column        section, n, arrangement "box", material, record, cut_in (from the work point down to the square cut below the rafter; the analysis needs
                a node there), interconnect {gap_in} (opening between the lips), batten {plate_t_in, plate_material, length_in, width_in, weld_leg_in,
                weld_material, first_in, last_in, spacing_in or at_in}
  rafter        section, n, material, record, interconnect (see portal_frames)
  knee_brace    section, n, material, record, cut_in [at the column, at the rafter] (from the work points along the brace), interconnect
  head          plate_t_in, plate_material, column_side_in, rafter_side_in (half widths of the plate), edge_in, rafter_bolts_in (stations each side of
                the column axis), gauge_in, bolt_d_in, bolt_material, weld_len_in, weld_leg_in, weld_material, record
  kb_end        plate_t_in, plate_material, brace_side_in, column_side_in, rafter_side_in, edge_in, brace_bolts_in (stations from the work point),
                gauge_in, rafter_bolts_in (stations along the rafter, both signs), rafter_gauge_in, bolt_d_in, bolt_material, weld_len_in, weld_leg_in,
                weld_material, record or record_column and record_rafter
  base          plate_in [x, y], plate_t_in, plate_material, anchors_in [[x, y], ..], anchor_d_in, anchor_material, embed_in, projection_in, fin_t_in,
                fin_h_in, fin_side_in, weld_leg_in, perimeter_weld_leg_in, weld_material, record
"""
import math

try:
    from .cfs_physical import need, neg, r6, cyl, box, Z, PhysicalDesignError
    from .portal_geometry import X, Y, unit, dot, floats, replaced, plate, hull, stations_of
except ImportError:                                   # engine modules are also imported flat
    from cfs_physical import need, neg, r6, cyl, box, Z, PhysicalDesignError
    from portal_geometry import X, Y, unit, dot, floats, replaced, plate, hull, stations_of


def stop(text, *a):
    raise PhysicalDesignError("physical_design: " + text % a)


class CanopyFrames(object):
    """Mixin of ``PortalModel``: canopy frames."""

    def canopy_frames(self, by_frame):
        fr = self.fr
        sel = {k: need(fr, k, "frame") for k in ("column", "rafter", "knee_brace")}
        if sel["column"].get("arrangement") != "box":
            stop("frame.column.arrangement of a canopy must be 'box': the plates stand in the seam between the lips")
        (cprof, self.cp), (rprof, self.rp), (kprof, self.kp) = [self.built_up(sel[k]) for k in ("column", "rafter", "knee_brace")]
        self.ncol, self.nraf, self.nkb = [int(sel[k]["n"]) for k in ("column", "rafter", "knee_brace")]
        self.gcol, self.graf, self.gkb = [float(need(need(sel[k], "interconnect", "frame.%s" % k), "gap_in", "frame.%s.interconnect" % k)) for k in ("column", "rafter", "knee_brace")]
        self.box_u = self.pair_offsets(self.ncol, self.cp["flange"], self.gcol)          # seam planes of the column boxes
        if self.box_u != self.pair_offsets(self.nraf, self.rp["flange"], self.graf) or self.box_u != self.pair_offsets(self.nkb, self.kp["flange"], self.gkb) and len(self.box_u) > 1:
            stop("frame: the pairs of rafter and knee brace must line up with the column boxes, so that one plate joins them")
        for fi in sorted(by_frame):
            self._canopy_frame(fi, by_frame[fi], sel, cprof, rprof, kprof)

    def _canopy_frame(self, fi, cands, sel, cprof, rprof, kprof):
        xyz = lambda c: [[float(v) for v in q] for q in c["axis"]]
        rafs = [c for c in cands if c["kind"] == "rafter"]
        ends = sorted((q for c in rafs for q in xyz(c)), key=lambda q: q[0])
        A, B = ends[0], ends[-1]
        dr = unit([b - a for a, b in zip(A, B)])
        rid = self.put("FR%02d:raf" % fi, "rafter", A, B, rprof, sel["rafter"]["material"], Y, 1, need(sel["rafter"], "record", "frame.rafter"), analysis_ids=sorted({a for c in rafs for a in c["analysis_ids"]}), frame=fi,
                       role="canopy rafter, continuous over the column heads")
        self.rafters[fi].append((rid, A, B))
        self.wp[rid] = (A, B)
        self.interconnect(rid, (A, B), sel["rafter"], self.rp, fi, False)
        for end in ("start", "end"):
            self.free(rid, end, 1, "Rafter overhang tip: free end of the cantilever beyond the column")
        cut = float(need(sel["column"], "cut_in", "frame.column"))
        low = self.rp["depth"] / 2.0 / abs(dr[0]) + self.cp["depth"] / 2.0 * abs(dr[2] / dr[0])
        if cut < low - 1e-6:
            stop("frame.column.cut_in = %g in. leaves the column inside the rafter; at least %.3f in. is needed", cut, low)
        for c in (c for c in cands if c["kind"] == "column"):
            lo, hi = sorted(xyz(c), key=lambda q: q[2])
            mid = "FR%02d:%s" % (fi, c["id"].split(":")[4])
            P0, P1, ids = self.cut_axis(fi, mid, "column", lo, hi, 0.0, cut, c["analysis_ids"])
            self.put(mid, "column", P0, P1, cprof, sel["column"]["material"], Y, 0, need(sel["column"], "record", "frame.column"), analysis_ids=ids, frame=fi, role="canopy column (box), fixed base")
            self.columns[fi].append((mid, lo, hi))
            self.wp[mid] = (lo, hi)
            self.battens(mid, P0, P1)
            self.base_fixed(fi, self.joint_at("J:FR%02d:%d:0" % (fi, int(round(lo[0]))), lo, 0, [(mid, "start")]), lo, mid)
            self.head(fi, self.joint_at("J:FR%02d:%d:%d" % (fi, int(round(hi[0])), int(round(hi[2]))), hi, 1, [(mid, "end")], [rid]), hi, mid, rid, dr, cut)
        for c in (c for c in cands if c["kind"] == "knee_brace"):
            self._knee_brace(fi, c, xyz(c), sel["knee_brace"], kprof, rid, dr)

    # ---- columns ----
    @staticmethod
    def lip_line(p):
        """Distance of the middle of a lip from the centre of the channel."""
        return p["depth"] / 2.0 - (p["t"] + p["lip"]) / 2.0

    def battens(self, mid, lo, hi):
        """Batten plates between the lips of each column box, welded to both lips, at both seams."""
        sel = self.fr["column"]
        bt = need(sel, "batten", "frame.column")
        Lb, w, tp, leg = [float(need(bt, k, "frame.column.batten")) for k in ("length_in", "width_in", "plate_t_in", "weld_leg_in")]
        if tp > self.gcol + 1e-9:
            stop("frame.column.batten.plate_t_in is thicker than the opening between the lips")
        L, z = math.dist(lo, hi), self.lip_line(self.cp)
        xs = stations_of(bt, L, "frame.column.batten", Lb / 2.0)
        parts = []
        for i, x in enumerate(xs, 1):
            for k, u in enumerate(self.box_u, 1):
                for j, sg in enumerate((-1.0, 1.0), 1):
                    parts.append(box("batten-%02d-%d-%d" % (i, k, j), "spacer_plate", need(bt, "plate_material", "frame.column.batten"), [x - Lb / 2.0, u - tp / 2.0, sg * z - w / 2.0], [Lb, tp, w], role="batten plate between the lips of a column box", thickness_in=tp))
                    for n, sy in enumerate((-1.0, 1.0), 1):
                        parts.append(self.weld("weld-%02d-%d-%d-%d" % (i, k, j, n), need(bt, "weld_material", "frame.column.batten"), [x - Lb / 2.0, u + sy * tp / 2.0 - (leg if sy < 0 else 0.0), sg * z - leg / 2.0], [Lb, leg, leg], leg, "batten plate to channel lip"))
        tpl = self.r.template("BOX-BATTEN", parts, [dict(id="member", kind="member", axis=[[0.0, 0.0, 0.0], [r6([L])[0], 0.0, 0.0]])], [sel["record"]],
                              "%g in. batten plates between the lips of each box at both seams, %g in. x %g in., %d stations, %g in. fillet welds to both lips" % (tp, Lb, w, len(xs), leg))
        jid = self.joint_at("J:%s:battens" % mid, lo, 0, attachments=[mid])
        self.r.instance("C:%s:battens" % mid, jid, tpl, lo, unit([b - a for a, b in zip(lo, hi)]), Y, dict(member=mid), [sel["record"]], 0, family="built-up member interconnection")

    def lip_welds(self, tag, u, t, leg, length, bottom, material, role):
        """Fillet welds from a plate in the seam to the four lips, over a length along the column."""
        x = self.lip_line(self.cp)
        return [self.weld("weld-%s-%d-%d" % (tag, j, n), material, [sx * x - leg / 2.0, u + sy * t / 2.0 - (leg if sy < 0 else 0.0), bottom], [leg, leg, length], leg, role) for j, sx in enumerate((-1.0, 1.0), 1) for n, sy in enumerate((-1.0, 1.0), 1)]

    def base_fixed(self, fi, jid, P, mid):
        bs, depth, B = need(self.fr, "base", "frame"), self.cp["depth"], self.cp["flange"]
        replaced(bs, "frame.base", {"n_anchors": "anchors_in, the [x, y] of every rod", "anchor_pattern_in": "anchors_in, the [x, y] of every rod"})
        g = lambda k: need(bs, k, "frame.base")
        px, py = floats(g("plate_in"), 2, "frame.base.plate_in")
        tp, d, emb, proj, tf, hf, wf, leg, legp = [float(g(k)) for k in ("plate_t_in", "anchor_d_in", "embed_in", "projection_in", "fin_t_in", "fin_h_in", "fin_side_in", "weld_leg_in", "perimeter_weld_leg_in")]
        rods = [floats(v, 2, "frame.base.anchors_in") for v in g("anchors_in")]
        half = max(self.box_u) + B + self.gcol / 2.0
        for x, y in rods:
            if abs(x) > px / 2.0 - d / 2.0 or abs(y) > py / 2.0 - d / 2.0 or (abs(x) < max(wf, depth / 2.0) + d / 2.0 and abs(y) < half + d / 2.0):
                stop("frame.base.anchors_in: the rod at [%g, %g] misses the base plate or stands inside the column", x, y)
        if tf > self.gcol + 1e-9:
            stop("frame.base.fin_t_in is thicker than the opening between the lips")
        parts = [box("base-plate", "base_plate", g("plate_material"), [-px / 2.0, -py / 2.0, -tp], [px, py, tp], role="base plate", thickness_in=tp)]
        parts += [cyl("anchor-%d" % i, "anchor_rod", g("anchor_material"), [x, y, -tp - emb], Z, emb + tp + proj, d / 2.0, diameter_in=d, role="anchor rod") for i, (x, y) in enumerate(rods, 1)]
        w1 = B + self.gcol / 2.0
        for k, u in enumerate(self.box_u, 1):
            parts.append(box("fin-%d" % k, "fin_plate", g("plate_material"), [-wf, u - tf / 2.0, 0.0], [2.0 * wf, tf, hf], role="base fin plate between the lips of a column box", thickness_in=tf))
            parts += self.lip_welds("fin-%d" % k, u, tf, leg, hf - legp, legp, g("weld_material"), "fin plate to channel lip")
            for j, (ox, oy, lx, ly) in enumerate(((-depth / 2.0 - legp, u - w1, legp, 2.0 * w1), (depth / 2.0, u - w1, legp, 2.0 * w1), (-depth / 2.0, u - w1 - legp, depth, legp), (-depth / 2.0, u + w1, depth, legp)), 1):
                parts.append(self.weld("weld-base-%d-%d" % (k, j), g("weld_material"), [ox, oy, 0.0], [lx, ly, legp], legp, "column box to base plate, all round"))
        tpl = self.r.template("BASE-FIXED", parts, [dict(id="column", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 24.0]]), dict(id="foundation", kind="interface")], [g("record")],
                              "Fixed column base: %g in. base plate %g in. x %g in. on %d x %g in. anchor rods, one %g in. fin plate per column box welded to the four lips over %g in., column welded to the base plate all round (%g in. fillet)"
                              % (tp, px, py, len(rods), d, tf, hf - legp, legp))
        self.r.instance("C:FR%02d:base:%d" % (fi, int(round(P[0]))), jid, tpl, P, X, Y, dict(column=mid, foundation=self.foundation()), [g("record")], 0, family="column base")

    # ---- column heads and knee braces ----
    def _bolts_in(self, p, stations, gauge, d, side, where):
        """Bolts through the webs of a pair must stay between its flanges and on the plate."""
        if abs(gauge) / 2.0 + d / 2.0 > min(side, p["depth"] / 2.0 - p["t"]):
            stop("%s: a bolt line misses the plate or the web", where)
        return stations

    def head(self, fi, jid, P, mid, rid, dr, cut):
        """One plate per column box: welded between the lips of the box, bolted between the webs of the rafter pair on both sides of the column."""
        js = need(self.fr, "head", "frame")
        rows = "rafter_bolts_in, the stations of the bolts from the column axis"
        replaced(js, "frame.head", {"rows": rows, "pitch_in": rows, "first_bolt_in": rows})
        g = lambda k: need(js, k, "frame.head")
        t, wc, w, edge, gauge, d, Lw, leg = [float(g(k)) for k in ("plate_t_in", "column_side_in", "rafter_side_in", "edge_in", "gauge_in", "bolt_d_in", "weld_len_in", "weld_leg_in")]
        rs = self._bolts_in(self.rp, floats(g("rafter_bolts_in"), None, "frame.head.rafter_bolts_in"), gauge, d, w, "frame.head")
        self.fits(self.rp, w, "frame.head.rafter_side_in")
        if t > min(self.gcol, self.graf) + 1e-9:
            stop("frame.head.plate_t_in is thicker than the gap between the webs or the lips")
        nr, far, low = [-dr[2], 0.0, dr[0]], max(rs) + edge, -(cut + Lw + edge)
        at = lambda s, v: (s * dr[0] + v * nr[0], s * dr[2] + v * nr[2])
        under = lambda x: at((x + w * nr[0]) / dr[0], -w)                      # lower edge of the rafter leg at the column edge
        out = [(-wc, low), (wc, low), under(wc), at(far, -w), at(far, w), at(-far, w), at(-far, -w), under(-wc)]
        parts = []
        for k, u in enumerate(self.box_u, 1):
            parts.append(plate("head-%d" % k, "gusset_plate", g("plate_material"), out, t, "head plate between the lips of a column box and the webs of the rafter pair", [0.0, u, 0.0]))
            parts += self.web_bolts("a%d" % k, u, [0.0, 0.0, 0.0], dr, nr, rs, gauge, d, g("bolt_material"), "rafter webs to head plate")
            parts += self.web_bolts("b%d" % k, u, [0.0, 0.0, 0.0], dr, nr, [-s for s in rs], gauge, d, g("bolt_material"), "rafter webs to head plate")
            parts += self.lip_welds("%d" % k, u, t, leg, Lw, -cut - Lw, g("weld_material"), "head plate to channel lip")
        receivers = [dict(id="column", kind="member", axis=[[0.0, 0.0, -cut - 24.0], [0.0, 0.0, -cut]]), dict(id="rafter", kind="member", axis=[r6([-12.0 * v for v in dr]), r6([12.0 * v for v in dr])])]
        tpl = self.r.template("HEAD", parts, receivers, [g("record")], "One %g in. head plate per column box welded to the four lips over %g in. (%g in. fillet welds), %d x %g in. bolts through the webs of each rafter pair each side of the column"
                              % (t, Lw, leg, 2 * len(rs), d))
        self.r.instance("C:FR%02d:head:%d" % (fi, int(round(P[0]))), jid, tpl, P, X, Y, dict(column=mid, rafter=rid), [g("record")], 1, family="column head connection")

    def _knee_brace(self, fi, c, axis, sel, prof, rid, dr):
        """Brace between its cut ends.  The analysis has one pin-ended strut between the work points, so it is declared by reason, not by length."""
        kid = "FR%02d:%s" % (fi, c["id"].split(":")[4])
        cuts, work = floats(need(sel, "cut_in", "frame.knee_brace"), 2, "frame.knee_brace.cut_in"), []
        for P in axis:
            col = next((q for q in self.columns[fi] if abs(q[1][0] - P[0]) < 0.5 and q[1][2] - 0.5 <= P[2] <= q[2][2] + 0.5), None)
            work.append((P, col[0] if col else rid, bool(col)))
        if sum(at_col for _p, _h, at_col in work) != 1:
            stop("frame %d: a knee brace must run from a column to the rafter", fi)
        work.sort(key=lambda w: not w[2])                                        # from the column to the rafter
        (Pa, ha, _c), (Pb, hb, _r) = work
        d = unit([b - a for a, b in zip(Pa, Pb)])
        half = self.kp["depth"] / 2.0
        sine = abs(d[0] * -dr[2] + d[2] * dr[0])                                # angle between brace and rafter
        least = ((self.cp["depth"] / 2.0 + half * abs(d[2])) / abs(d[0]), (self.rp["depth"] / 2.0 + half * abs(dot(d, dr))) / sine)
        for cut, low, what in zip(cuts, least, ("column", "rafter")):
            if cut < low - 1e-6:
                stop("frame.knee_brace.cut_in: %g in. leaves the brace inside the %s; at least %.3f in. is needed", cut, what, low)
        A, B = [a + cuts[0] * v for a, v in zip(Pa, d)], [b - cuts[1] * v for b, v in zip(Pb, d)]
        self.put(kid, "knee_brace", A, B, prof, need(sel, "material", "frame.knee_brace"), Y, 1, need(sel, "record", "frame.knee_brace"), frame=fi, role="knee brace")
        self.analysis_only(c["analysis_ids"], "Pin-ended strut between the work points of the knee brace %s, which is cut short of both members" % kid)
        self.interconnect(kid, (A, B), sel, self.kp, fi, False)
        for end, P, host, at_col, v in (("start", Pa, ha, True, d), ("end", Pb, hb, False, neg(d))):
            jid = self.joint_at("J:%s:%s" % (kid, "A" if at_col else "B"), P, 1, [(kid, end)], [host])
            self.kb_end(jid, P, kid, end, host, at_col, v, dr, cuts[0 if at_col else 1])

    def kb_end(self, jid, P, kid, end, host, at_column, dk, dr, cut):
        """One plate per pair at each end of a knee brace: bolted between the brace webs, welded into the column seam or bolted between the rafter webs."""
        ks = need(self.fr, "kb_end", "frame")
        rows = "brace_bolts_in, the stations from the work point, and rafter_bolts_in, the stations along the rafter"
        replaced(ks, "frame.kb_end", {k: rows for k in ("n_bolts_brace", "n_bolts_rafter", "pitch_in", "first_bolt_in")})
        g = lambda k: need(ks, k, "frame.kb_end")
        t, edge, d, wb, gauge = [float(g(k)) for k in ("plate_t_in", "edge_in", "bolt_d_in", "brace_side_in", "gauge_in")]
        bs = self._bolts_in(self.kp, floats(g("brace_bolts_in"), None, "frame.kb_end.brace_bolts_in"), gauge, d, wb, "frame.kb_end")
        self.fits(self.kp, wb, "frame.kb_end.brace_side_in")
        if min(bs) < cut + d / 2.0:
            stop("frame.kb_end.brace_bolts_in: a bolt lies beyond the cut end of the brace")
        if t > min(self.gkb, self.gcol if at_column else self.graf) + 1e-9:
            stop("frame.kb_end.plate_t_in is thicker than the gap between the webs or the lips")
        nk, far = [-dk[2], 0.0, dk[0]], max(bs) + edge
        leg = [(far * dk[0] + sg * wb * nk[0], far * dk[2] + sg * wb * nk[2]) for sg in (-1.0, 1.0)]
        if at_column:
            w, Lw, lw = float(g("column_side_in")), float(g("weld_len_in")), float(g("weld_leg_in"))
            root, rec = [(sx * w, sz * (Lw / 2.0 + edge)) for sx in (-1.0, 1.0) for sz in (-1.0, 1.0)], ks.get("record_column") or need(ks, "record", "frame.kb_end")
            role = "knee brace plate between the lips of a column box"
        else:
            w, gr = float(g("rafter_side_in")), float(g("rafter_gauge_in"))
            rs = self._bolts_in(self.rp, floats(g("rafter_bolts_in"), None, "frame.kb_end.rafter_bolts_in"), gr, d, w, "frame.kb_end")
            self.fits(self.rp, w, "frame.kb_end.rafter_side_in")
            nr = [-dr[2], 0.0, dr[0]]
            root, rec = [(s * dr[0] + sg * w * nr[0], s * dr[2] + sg * w * nr[2]) for s in (min(rs) - edge, max(rs) + edge) for sg in (-1.0, 1.0)], ks.get("record_rafter") or need(ks, "record", "frame.kb_end")
            role = "knee brace plate between the webs of a rafter pair"
        out, parts = hull(root + leg), []
        for k, u in enumerate(self.box_u, 1):
            parts.append(plate("gusset-%d" % k, "gusset_plate", g("plate_material"), out, t, role, [0.0, u, 0.0]))
            parts += self.web_bolts("k%d" % k, u, [0.0, 0.0, 0.0], dk, nk, bs, gauge, d, g("bolt_material"), "brace webs to gusset plate")
            if at_column:
                parts += self.lip_welds("%d" % k, u, t, lw, Lw, -Lw / 2.0, g("weld_material"), "knee brace plate to channel lip")
            else:
                parts += self.web_bolts("r%d" % k, u, [0.0, 0.0, 0.0], dr, nr, rs, gr, d, g("bolt_material"), "rafter webs to gusset plate")
        axis = [[0.0, 0.0, -6.0], [0.0, 0.0, 6.0]] if at_column else [r6([-6.0 * v for v in dr]), r6([6.0 * v for v in dr])]
        receivers = [dict(id="brace", kind="member", axis=[r6([cut * v for v in dk]), r6([(cut + 24.0) * v for v in dk])]), dict(id="host", kind="member", axis=axis)]
        if at_column:
            basis = "Knee brace to column: one %g in. plate per column box welded to the four lips over %g in. (%g in. fillet welds), %d x %g in. bolts through the webs of each brace pair" % (t, Lw, lw, 2 * len(bs), d)
        else:
            basis = "Knee brace to rafter: one %g in. plate per rafter pair with %d x %g in. bolts through the rafter webs and %d x %g in. bolts through the webs of the brace pair" % (t, 2 * len(rs), d, 2 * len(bs), d)
        tpl = self.r.template("KB-END-COLUMN" if at_column else "KB-END-RAFTER", parts, receivers, [rec], basis)
        self.r.instance("C:%s" % jid[2:], jid, tpl, P, X, Y, dict(brace=kid, host=host), [rec], 1, family="knee brace end connection")
