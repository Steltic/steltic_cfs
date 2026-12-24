"""End walls of the portal builder: posts under the end frame, girts, corner connections, door header and straps.

Selections (``physical_design.end_walls``): one block for both end walls, or a list of blocks with ``at`` (["first"], ["last"]).  Positions in
inches; y is measured from the line of the end frame, positive towards the inside of the building unless stated otherwise.

  record, corner_start_in (start of the end-wall girts outside the corner column line)
  post            section, n (2), material, x_in, y_in [inner face, outer face], roles, brace_sides (+1 / -1: side on which the flange brace stands), interconnect
  head            plate_t_in, plate_width_in, plate_length_in (one per post), flange_bolt_x_in (one list per post, each side of the post axis),
                  flange_bolt_d_in, plate_material, tongue_t_in, tongue_side_in, tongue_edge_in, bolt_d_in, bolt_material, bolts_from_top_in, gauge_in,
                  gap_in (free height below the plate), slot_in
  base            plate_in [x, y], plate_t_in, plate_material, cleat_t_in, cleat_side_in, cleat_height_in, bolts_z_in, gauge_in, bolt_d_in, bolt_material,
                  anchors_in, anchor_d_in, anchor_material, embed_in, projection_in, record
  girts           as physical_design.girts without lines_in, with lines [{z_in, role, runs [{posts, laps, ends}]}]; ends are x positions or "corner"
  corner_clip     t_in, leg_column_in, leg_girt_in, column_y_in [from, to] (outwards), girt_side_in, column_screws_in [[y outwards, below the web], ..],
                  girt_bolts_in [[from the column flange, from the web centreline], ..], material, screw_d_in, screw_material, bolt_d_in, bolt_material, record
  corner_splice   t_in, width_in, end_bolt_in (from the end of the end-wall girt), bolt_side_in, edge_in [past the side-wall girt, past the end bolts],
                  material, bolt_d_in, bolt_material, record
  header          section, material, z_in, posts [left, right], lap_in, post_flange_x_in, screw_z_in, screw_d_in, screw_material, record
  door            x_in [left, right], height_in, label
  straps          width_in, t_in, material, x_in (foot and head, from the corner column), y_in (0, or the gap of another pair), side_in, lap_half_width_in,
                  plate_t_in, plate_material, web_bolt_d_in, strap_bolt_d_in, bolt_material, gauge_in, strap_bolt_pitch_in, strap_bolt_gauge_in, strap_bolt_end_in,
                  plate_edge_in, web_edge_in, rafter_edge_in, ends_in {foot, column_top, column_foot, rafter}, column_top_bolts_z_in, column_foot_bolts_z_in,
                  column_foot_plate_bottom_in, rafter_bolts_in, record, foot {plate_in, plate_t_in, gusset_x_in, anchors_in, anchor_d_in, anchor_material,
                  embed_in, projection_in, weld_leg_in, weld_material, record}
"""
import math

try:
    from . import cfs_sections
    from .cfs_physical import need, r6, neg, cyl, box, Z, PhysicalDesignError
    from .portal_geometry import X, Y, unit, cross, comb, plate, moved, as_list, floats, Host, screw
except ImportError:                                   # engine modules are also imported flat
    import cfs_sections
    from cfs_physical import need, r6, neg, cyl, box, Z, PhysicalDesignError
    from portal_geometry import X, Y, unit, cross, comb, plate, moved, as_list, floats, Host, screw


def dig(d, where, *keys):
    for k in keys:
        d = need(d, k, where)
        where += "." + str(k)
    return d


class EndWalls(object):
    """Mixin of ``PortalModel``."""

    def end_walls(self):
        frames, done = sorted(self.columns), set()
        for ew in as_list(self.pd.get("end_walls")):
            for at in as_list(ew.get("at")) or ["first", "last"]:
                if at not in ("first", "last") or at in done:
                    raise PhysicalDesignError("physical_design: end_walls.at must name 'first' and 'last' once each")
                done.add(at)
                self._end_wall(ew, frames[0] if at == "first" else frames[-1], -1.0 if at == "first" else 1.0)

    def _end_wall(self, ew, fi, sy):
        """sy: direction of the outside of the building along y."""
        g = lambda *k: dig(ew, "end_walls", *k)
        rec, sel, gs = g("record"), g("post"), g("girts")
        sec = self.r.channel(g("post", "section"))
        gap = float(g("post", "interconnect", "gap_in"))
        if int(g("post", "n")) != 2:
            raise PhysicalDesignError("physical_design: end_walls.post.n must be 2 (one back-to-back pair)")
        prof, pp = self.built_up(dict(section=sec, n=2, interconnect=dict(gap_in=gap)))
        D = pp["depth"]
        y_in, y_out = floats(g("post", "y_in"), 2, "end_walls.post.y_in")
        if abs(y_in - y_out - D) > 1e-6:
            raise PhysicalDesignError("physical_design: end_walls.post.y_in: the two faces must be one section depth (%g in.) apart" % D)
        host = Host(D, self.flange_centres(2, pp["flange"], gap), pp["flange"], self.half_width(2, pp, gap), pp["t"])
        yf = self.columns[fi][0][1][1]
        xs = floats(g("post", "x_in"), None, "end_walls.post.x_in")
        wall = dict(fi=fi, sy=sy, yf=yf, yc=yf - sy * (y_in + y_out) / 2.0, y_out=y_out, xs=xs, host=host, pp=pp, posts={})
        for k, x in enumerate(xs, 1):
            self._post(ew, wall, k, x, prof, dict(sel, record=rec))
        self._wall_girts(ew, gs, wall)
        if ew.get("header") or ew.get("door"):
            self._header(ew, wall)
        if ew.get("straps"):
            self._end_straps(ew["straps"], wall)

    def _assembly(self, cid, jid, key, parts, receivers, rec, basis, O, bind, level, family, x_axis=X, y_axis=Y):
        return self.r.instance(cid, jid, self.r.template(key, parts, receivers, [rec], basis), O, x_axis, y_axis, bind, [rec], level, family=family)

    # ---- posts ----
    def _post(self, ew, wall, k, x, prof, sel):
        fi, yc, yf, hw = wall["fi"], wall["yc"], wall["yf"], wall["host"].half_width
        h = lambda q: dig(ew, "end_walls", "head", q)
        b = lambda q: dig(ew, "end_walls", "base", q)
        try:
            rid, lo, hi = next(q for q in self.rafters[fi] if min(q[1][0], q[2][0]) <= x <= max(q[1][0], q[2][0]))
        except StopIteration:
            raise PhysicalDesignError("physical_design: end_walls.post.x_in: no rafter above x = %g in." % x)
        a, n = unit([q - v for v, q in zip(lo, hi)]), self.roof_normal(lo, hi)
        half, slope = self.rp["depth"] / 2.0, abs(a[2] / a[0])
        S = comb(lo, ((x - lo[0] + half * n[0]) / a[0], a), (-half, n))       # point of the inside flange above the post axis
        tp = float(h("plate_t_in"))
        top = S[2] - tp / n[2] - hw * slope - float(h("gap_in"))
        pid = "EP:F%02d:%d" % (fi, k)
        roles = dig(ew, "end_walls", "post", "roles")
        self.put(pid, "post", [x, yc, 0.0], [x, yc, top], prof, need(sel, "material", "end_walls.post"), X, 0, sel["record"], frame=fi, role=roles[k - 1])
        wall["posts"][k] = pid
        self.interconnect(pid, self.axis[pid], dict(sel, n=2), wall["pp"], fi, True, across=X)
        self._post_base(b, pid, [x, yc, 0.0])

        w, td, d, df = [float(h(q)) for q in ("tongue_side_in", "tongue_t_in", "bolt_d_in", "flange_bolt_d_in")]
        self.fits(wall["pp"], w, "end_walls.head.tongue_side_in")
        la, lb = float(h("plate_length_in")[k - 1]), float(h("plate_width_in"))
        fx = floats(h("flange_bolt_x_in")[k - 1], None, "end_walls.head.flange_bolt_x_in")
        along, up = a if a[0] > 0 else neg(a), n
        oy, zt = yc - yf, top - S[2]
        rows = [zt - v for v in floats(h("bolts_from_top_in"), None, "end_walls.head.bolts_from_top_in")]
        low = min(rows) - float(h("tongue_edge_in"))
        parts = [box("head-plate", "head_plate", h("plate_material"), comb([0.0, -lb / 2.0, 0.0], (-la / 2.0, along), (-tp, up)), [la, lb, tp], x_axis=along, y_axis=Y,
                     role="plate on the inside flanges of the rafter", thickness_in=tp),
                 box("head-tongue", "head_plate", h("plate_material"), [-td / 2.0, oy - w, low], [td, 2.0 * w, -tp / n[2] - td / 2.0 * slope - low],
                     role="plate between the post webs with vertical slots %g in. long" % float(h("slot_in")), thickness_in=td, slot_length_in=float(h("slot_in")))]
        rafter = self.host_of(False)
        if lb / 2.0 < rafter.flanges[-1] + df / 2.0 or la / 2.0 < max(fx) + df / 2.0:
            raise PhysicalDesignError("physical_design: end_walls.head: the head plate does not reach all bolts in the rafter flanges")
        parts += [cyl("bolt-f-%02d" % i, "bolt", h("bolt_material"), comb([0.0, f, 0.0], (q, along), (-tp - 0.5, up)), up, tp + 1.25, df / 2.0, diameter_in=df, role="head plate to rafter flange")
                  for i, (f, q) in enumerate([(f, sg * v) for f in rafter.flanges for v in fx for sg in (-1.0, 1.0)], 1)]
        parts += [cyl("bolt-p-%d-%d" % (i, j), "bolt", h("bolt_material"), [-1.25, oy + sg * float(h("gauge_in")) / 2.0, z], X, 2.5, d / 2.0, diameter_in=d, role="post webs to slotted plate")
                  for i, z in enumerate(rows, 1) for j, sg in enumerate((-1.0, 1.0), 1)]
        T = [x, yc, top]
        shift = [p - q for p, q in zip(T, S)]
        moved(parts, neg(shift))
        jid = self.joint_at("J:%s:head" % pid, T, 1, [(pid, "end")], [rid])
        self._assembly("C:%s:head" % pid, jid, "POST-HEAD", parts,
                       [dict(id="post", kind="member", axis=[[0.0, 0.0, -24.0], [0.0, 0.0, 0.0]]), dict(id="rafter", kind="member", axis=[r6(comb(neg(shift), (half, up), (s, along))) for s in (-6.0, 6.0)])], sel["record"],
                       "Post head: %g in. plate, %g in. long, with %d x %g in. bolts to the inside flanges of the rafter; %d x %g in. bolts through the post webs in vertical slots %g in. long, with %g in. free height above the post"
                       % (tp, la, 2 * len(fx) * len(rafter.flanges), df, 2 * len(rows), d, float(h("slot_in")), float(h("gap_in"))), T, dict(post=pid, rafter=rid), 1, "end-wall post head")

    def _post_base(self, b, pid, P):
        px, py = floats(b("plate_in"), 2, "end_walls.base.plate_in")
        t, tc, w, h, gauge, d, da, emb, proj = [float(b(q)) for q in ("plate_t_in", "cleat_t_in", "cleat_side_in", "cleat_height_in", "gauge_in", "bolt_d_in", "anchor_d_in", "embed_in", "projection_in")]
        zs, rods = floats(b("bolts_z_in"), None, "end_walls.base.bolts_z_in"), [floats(v, 2, "end_walls.base.anchors_in") for v in b("anchors_in")]
        parts = [box("base-plate", "base_plate", b("plate_material"), [-px / 2.0, -py / 2.0, -t], [px, py, t], role="base plate", thickness_in=t),
                 box("cleat", "cleat_plate", b("plate_material"), [-tc / 2.0, -w, 0.0], [tc, 2.0 * w, h], role="base cleat between the webs", thickness_in=tc)]
        parts += [cyl("anchor-%d" % i, "anchor_rod", b("anchor_material"), [x, y, -t - emb], Z, emb + t + proj, da / 2.0, diameter_in=da, role="anchor rod") for i, (x, y) in enumerate(rods, 1)]
        parts += [cyl("bolt-%d-%d" % (i, j), "bolt", b("bolt_material"), [-1.25, sg * gauge / 2.0, z], X, 2.5, d / 2.0, diameter_in=d, role="post webs to base cleat") for i, z in enumerate(zs, 1) for j, sg in enumerate((-1.0, 1.0), 1)]
        jid = self.joint_at("J:%s:base" % pid, P, 0, [(pid, "start")])
        self._assembly("C:%s:base" % pid, jid, "POST-BASE", parts, [dict(id="post", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 24.0]]), dict(id="foundation", kind="interface")], b("record"),
                       "End-wall post base: %g in. plate, %d x %g in. anchor rods, %g in. cleat between the webs with %d x %g in. bolts through the post webs" % (t, len(rods), da, tc, 2 * len(zs), d), P,
                       dict(post=pid, foundation=self.foundation()), 0, "end-wall post base")

    # ---- girts ----
    def _wall_girts(self, ew, gs, wall):
        fi, sy, yf, xs = wall["fi"], wall["sy"], wall["yf"], wall["xs"]
        where = "end_walls.girts"
        ts, lap = float(need(need(gs, "support", where), "sole_t_in", where + ".support")), float(need(gs, "lap_in", where))
        corner = float(need(ew, "corner_start_in", "end_walls"))
        xl, xr = self.columns[fi][0][1][0], self.columns[fi][-1][1][0]
        sides = dig(ew, "end_walls", "post", "brace_sides")
        tip = ("free", "End of the girt just past its last post; the panel and the jamb trim close the wall there")
        for li, ln in enumerate(need(gs, "lines", where), 1):
            dp = cfs_sections.parse_designator(self.pick(gs, li, None, where))["depth"]
            off = ts + dp / 2.0 - wall["y_out"]                              # outwards from the frame line to the centre of the girt
            O = [0.0, yf + sy * off, float(need(ln, "z_in", where + ".lines"))]
            wall["face"] = max(wall.get("face", 0.0), off + dp / 2.0)
            for ri, run in enumerate(need(ln, "runs", where + ".lines"), 1):
                name = "EG:F%02d:L%02d" % (fi, li)
                a, c = run["ends"]
                stops = [xl - corner if a == "corner" else float(a)] + [xs[i - 1] for i in run["posts"] if i in run["laps"]] + [xr + corner if c == "corner" else float(c)]
                m, pieces = len(stops) - 1, []
                for q in range(m):
                    start = None if q else (self._corner_splice(ew, 0, sy, li) if a == "corner" else tip)
                    end = None if q < m - 1 else (self._corner_splice(ew, 1, sy, li) if c == "corner" else tip)
                    pieces.append(dict(id="%s:R%d:%d" % (name, ri, q + 1), t0=stops[q] - (lap if q else 0.0), t1=stops[q + 1] + (lap if q < m - 1 else 0.0), section=self.pick(gs, li, None, where), start=start, end=end, props=dict(line=li)))
                sups = [dict(self.support_of(gs, li, fi, where), t=xs[i - 1], key="P%d" % i, member=wall["posts"][i], host=wall["host"], side=float(sides[i - 1]), brace=self.brace_of(gs, li, fi, where), family="end-wall girt support") for i in run["posts"]]
                ids = self.zee_line("%s:R%d" % (name, ri), O, X, [0.0, sy, 0.0], neg(Z), pieces, sups, gs, where, "girt", ln.get("role") or "end-wall girt", 1, member_kind="beam", frame=fi)
                for side, stop, gid in ((0, a, ids[0]), (1, c, ids[-1])):
                    if stop == "corner":
                        self._corner_clip(ew, wall, side, gid, O, li)

    def _corner_clip(self, ew, wall, side, gid, Og, li):
        """Clip angle from the inside flange of the corner column to the web of the end-wall girt."""
        q = lambda k: dig(ew, "end_walls", "corner_clip", k)
        fi, sy, yf, rec = wall["fi"], wall["sy"], wall["yf"], q("record")
        cid, c0, _c1 = self.columns[fi][0 if side == 0 else -1]
        sx, half = 1.0 if side == 0 else -1.0, self.cp["depth"] / 2.0
        t, lv, lh, wide, d, db = [float(q(k)) for k in ("t_in", "leg_column_in", "leg_girt_in", "girt_side_in", "screw_d_in", "bolt_d_in")]
        ya, yb = floats(q("column_y_in"), 2, "end_walls.corner_clip.column_y_in")
        z_ = cfs_sections.parse_designator(self.pick(ew["girts"], li, None, "end_walls.girts"))
        out, zt = abs(Og[1] - yf), -z_["t"] / 2.0
        O = [c0[0] + sx * (half + lh / 2.0), Og[1], Og[2]]
        fx, fy = (lambda x: sx * (x - lh / 2.0)), (lambda y: sy * (y - out))  # x from the column flange, y outwards from the frame line

        def leg(pid, x0, x1, z0, z1, role):
            xa, xb = sorted((fx(x0), fx(x1)))
            y0, y1 = sorted((fy(ya), fy(out + wide)))
            return box(pid, "clip_angle", q("material"), [xa, y0, z0], [xb - xa, y1 - y0, z1 - z0], role=role, thickness_in=t)

        screws, bolts = [floats(v, 2, "end_walls.corner_clip.column_screws_in") for v in q("column_screws_in")], [floats(v, 2, "end_walls.corner_clip.girt_bolts_in") for v in q("girt_bolts_in")]
        column = self.host_of(True)
        for y, v in screws:
            if not ya + d / 2.0 <= y <= yb - d / 2.0 or not t + d / 2.0 <= v <= lv - d / 2.0 or min(abs(y - f) for f in column.flanges) > column.flange_width / 2.0:
                raise PhysicalDesignError("physical_design: end_walls.corner_clip.column_screws_in: the screw at [%g, %g] misses the clip or the column flange" % (y, v))
        for x, v in bolts:
            if not t + db / 2.0 <= x <= lh - db / 2.0 or abs(v) > min(wide, z_["depth"] / 2.0 - z_["t"]) - db / 2.0:
                raise PhysicalDesignError("physical_design: end_walls.corner_clip.girt_bolts_in: the bolt at [%g, %g] misses the clip or the girt web" % (x, v))
        parts = [leg("clip-a", 0.0, t, zt - lv, zt, "clip angle, leg on the column flange"), leg("clip-b", t, lh, zt - t, zt, "clip angle, leg under the girt web")]
        parts += [screw("scr-%d" % i, q("screw_material"), [fx(t + 0.2), fy(y), zt - v], [-sx, 0.0, 0.0], 0.75, d, role="clip to column flange") for i, (y, v) in enumerate(screws, 1)]
        parts += [cyl("bolt-%d" % i, "bolt", q("bolt_material"), [fx(x), v, zt - t - 0.6], Z, 1.3 + t, db / 2.0, diameter_in=db, role="girt web to clip") for i, (x, v) in enumerate(bolts, 1)]
        name = "EC:F%02d:%d:L%02d" % (fi, side + 1, li)
        jid = self.joint_at("J:" + name, O, 1, attachments=[cid, gid])
        xc, y0 = -sx * (half + lh / 2.0), -sy * out
        self._assembly("C:" + name, jid, "CORNER-CLIP", parts, [dict(id="column", kind="member", axis=[r6([xc, y0, -6.0]), r6([xc, y0, 4.0])]), dict(id="girt", kind="member", axis=[[-3.0, 0.0, 0.0], [3.0, 0.0, 0.0]])], rec,
                       "Clip angle at the corner column: %d screws from the clip to the column flange and %d x %g in. bolts through the girt web and the clip" % (len(screws), len(bolts), db), O, dict(column=cid, girt=gid), 1, "end-wall girt at corner column")

    def _corner_splice(self, ew, side, sy, li):
        """Flat plate under the webs of the side-wall and the end-wall girt where they meet at the corner of the building."""
        def make(mid, end):
            q = lambda k: dig(ew, "end_walls", "corner_splice", k)
            ln = self.lines.get(("girt", 0 if side == 0 else self.host_lines.get("girt", 1) - 1, li))
            Q = self.axis[mid][0 if end == "start" else 1]
            if ln is None or abs(ln["O"][2] - Q[2]) > 1e-6:
                raise PhysicalDesignError("physical_design: end_walls.girts: line %d ends at the corner, but the side wall has no girt line %d at that height" % (li, li))
            sg = ln["pieces"][0] if sy < 0 else ln["pieces"][-1]
            t, wide, first, half, d = [float(q(k)) for k in ("t_in", "width_in", "end_bolt_in", "bolt_side_in", "bolt_d_in")]
            e0, e1 = floats(q("edge_in"), 2, "end_walls.corner_splice.edge_in")
            sx, xs = 1.0 if side == 0 else -1.0, ln["O"][0] - Q[0]
            y = Q[1] - ln["O"][1]
            if not sg["t0"] + d / 2.0 <= y - half or not y + half <= sg["t1"] - d / 2.0:
                raise PhysicalDesignError("physical_design: girts.overhang_in: the side-wall girt ends before the bolts of the corner splice at line %d" % li)
            tw = max(cfs_sections.parse_designator(self.pick(ew["girts"], li, None, "end_walls.girts"))["t"], sg["z"]["t"])
            x0, x1 = sorted((xs - sx * e0, sx * (first + e1)))
            parts = [box("splice", "splice_plate", q("material"), [x0, -wide / 2.0, -tw / 2.0 - t], [x1 - x0, wide, t], role="plate under the webs of both girts at the corner", thickness_in=t)]
            parts += [cyl("bolt-%d-%d" % (i, j), "bolt", q("bolt_material"), [x, v, -tw / 2.0 - t - 0.6], Z, 1.3 + t, d / 2.0, diameter_in=d, role="girt web to corner plate") for i, x in enumerate((xs, sx * first), 1) for j, v in enumerate((-half, half), 1)]
            jid = self.joint_at("J:ES:%s" % mid, Q, 1, [(mid, end)], [sg["id"]])
            self._assembly("C:ES:%s" % mid, jid, "CORNER-SPLICE", parts, [dict(id="girt", kind="member", axis=[[0.0, 0.0, 0.0], [6.0 * sx, 0.0, 0.0]]), dict(id="side", kind="member", axis=[r6([xs, -3.0, 0.0]), r6([xs, 3.0, 0.0])])], q("record"),
                           "Flat plate joining the webs of the side-wall and the end-wall girt at the corner of the building, 2 x %g in. bolts through each girt web" % d, Q, dict(girt=mid, side=sg["id"]), 1, "girt corner splice")
        return make

    # ---- door header ----
    def _header(self, ew, wall):
        q = lambda k: dig(ew, "end_walls", "header", k)
        fi, sy, yf, xs = wall["fi"], wall["sy"], wall["yf"], wall["xs"]
        sec, rec = self.r.channel(q("section")), q("record")
        p = cfs_sections.parse_designator(sec)
        (i0, i1), lap, d = q("posts"), float(q("lap_in")), float(q("screw_d_in"))
        y, z = yf + sy * (p["depth"] / 2.0 - wall["y_out"]), float(q("z_in")) + p["t"] / 2.0
        mid = self.put("EH:F%02d" % fi, "beam", [xs[i0 - 1] - lap, y, z], [xs[i1 - 1] + lap, y, z], sec, q("material"), Z, 1, rec, frame=fi, role="door header", reference_line="web mid-depth centre")
        ux, vz = floats(q("post_flange_x_in"), None, "end_walls.header.post_flange_x_in"), floats(q("screw_z_in"), None, "end_walls.header.screw_z_in")
        host = wall["host"]
        for u in ux:
            if min(abs(u - f) for f in host.flanges) > host.flange_width / 2.0 or abs(u) > lap - d / 2.0:
                raise PhysicalDesignError("physical_design: end_walls.header.post_flange_x_in: the screw at %g in. misses the post flange or the header" % u)
        if max(vz) > p["flange"] - d / 2.0 or min(vz) < p["t"]:
            raise PhysicalDesignError("physical_design: end_walls.header.screw_z_in: a screw misses the header flange")
        for end, i, sg in (("start", i0, 1.0), ("end", i1, -1.0)):
            E, pid = self.axis[mid][0 if end == "start" else 1], wall["posts"][i]
            pc = self.axis[pid][0]
            pts = [(u, v) for u in ux for v in vz]
            parts = [screw("scr-%d" % k, q("screw_material"), [pc[0] - E[0] + u, sy * (-p["depth"] / 2.0 + p["t"] + 0.2), v], [0.0, -sy, 0.0], 0.75, d, role="header flange to post flanges") for k, (u, v) in enumerate(pts, 1)]
            jid = self.joint_at("J:%s:%s" % (mid, end), E, 1, [(mid, end)], [pid])
            self._assembly("C:%s:%s" % (mid, end), jid, "HEADER-END", parts,
                           [dict(id="header", kind="member", axis=[[0.0, 0.0, 0.0], [6.0 * sg, 0.0, 0.0]]), dict(id="post", kind="member", axis=[r6([pc[0] - E[0], pc[1] - E[1], v]) for v in (-6.0, 6.0)])], rec,
                           "Door header: %d screws through the header flange into the outside flanges of the jamb post" % len(pts), E, dict(header=mid, post=pid), 1, "door header end")
        o = lambda k: dig(ew, "end_walls", "door", k)
        x0, x1 = floats(o("x_in"), 2, "end_walls.door.x_in")
        H, face = float(o("height_in")), yf + sy * wall["face"]
        self.r.m.opening("OP:F%02d" % fi, mid, [r6(v) for v in ([x0, face, 0.0], [x1, face, 0.0], [x1, face, H], [x0, face, H])], kind="door", level=0, label=o("label"), design_record_ids=self.r.link([rec]), frame=fi)

    # ---- tension straps between the corner column, the rafter and the foundation ----
    def _end_straps(self, s, wall):
        """Two straps at each corner column: one from its own foot plate up to the column head, one from the column foot up to the rafter.
        The plates stand in the gap of one pair of channels, y_in inside the frame line."""
        q = lambda k: need(s, k, "end_walls.straps")
        fi, rec = wall["fi"], q("record")
        yp = wall["yf"] - wall["sy"] * float(q("y_in"))
        if min(abs(float(q("y_in")) - u) for u in self.pair_offsets(self.ncol, self.cp["flange"], self.gcol)) > 1e-3:
            raise PhysicalDesignError("physical_design: end_walls.straps.y_in = %g in. is not the gap of a pair; the pairs stand at %s in." % (float(q("y_in")), ", ".join("%g" % u for u in self.pair_offsets(self.ncol, self.cp["flange"], self.gcol))))
        wd, t, tg, xf, w, half = [float(q(k)) for k in ("width_in", "t_in", "plate_t_in", "x_in", "side_in", "lap_half_width_in")]
        self.fits(self.cp, w, "end_walls.straps.side_in")
        if tg > self.gcol + 1e-9:
            raise PhysicalDesignError("physical_design: end_walls.straps.plate_t_in is thicker than the gap between the webs of a pair")
        prof, ends = self.r.flat(wd, t), q("ends_in")
        L_ = lambda k: float(need(ends, k, "end_walls.straps.ends_in"))
        for k in (0, -1):
            cid, C0, C1 = self.columns[fi][k]
            rid, R0, R1 = self.rafters[fi][k]
            sx = 1.0 if k == 0 else -1.0
            u = unit([b - a for a, b in zip(R0, R1)])
            if u[0] * sx < 0:
                raise PhysicalDesignError("physical_design: end_walls.straps need a rafter that rises from the corner column")
            H, x_ = C1[2], C0[0] + sx * xf
            top = (x_, H + xf * u[2] / abs(u[0]))
            for tag, lo, hi, a0, a1, sg in (("A", (x_, 0.0), (C0[0], H), L_("foot"), L_("column_top"), 1.0), ("B", (C0[0], 0.0), top, L_("column_foot"), L_("rafter"), -1.0)):
                n = math.hypot(hi[0] - lo[0], hi[1] - lo[1])
                a, y = [(hi[0] - lo[0]) / n, 0.0, (hi[1] - lo[1]) / n], yp + sg * (tg / 2.0 + t / 2.0)
                A, B = [lo[0] + a0 * a[0], y, lo[1] + a0 * a[2]], [hi[0] - a1 * a[0], y, hi[1] - a1 * a[2]]
                mid = self.put("BR:endwall:F%02d:%d%s" % (fi, 1 if k == 0 else 2, tag), "strap", A, B, prof, q("material"), cross(Y, a), 1, rec, frame=fi, plane="endwall", role="end-wall strap", reference_line="strap centreline")
                self._strap_plate(s, tag, "start", mid, lo, A, a, a0, sx, u, H, cid, rid, yp, w, half, wd, tg, wall["yf"])
                self._strap_plate(s, tag, "end", mid, hi, B, neg(a), a1, sx, u, H, cid, rid, yp, w, half, wd, tg, wall["yf"])

    def _strap_plate(self, s, tag, end, mid, W, E, a, L, sx, u, H, cid, rid, yp, w, half, wd, tg, yf):
        """Plate at one strap end. Outlines are drawn with +u towards the inside of the building and mirrored at the right-hand column."""
        q = lambda k: need(s, k, "end_walls.straps")
        mat, bm, gauge, db, ds, pitch, first, edge, web = q("plate_material"), q("bolt_material"), *[float(q(k)) for k in ("gauge_in", "web_bolt_d_in", "strap_bolt_d_in", "strap_bolt_pitch_in", "strap_bolt_end_in", "plate_edge_in", "web_edge_in")]
        d2 = (a[0] * sx, a[2])                                              # direction of the strap away from the joint, and its normal turned upwards
        nv = (abs(d2[1]), -d2[0] if d2[1] > 0 else d2[0])
        pt = lambda s_, v: (s_ * d2[0] + v * nv[0], s_ * d2[1] + v * nv[1])
        far, O, parts, host, level = L + first + pitch + edge, [W[0], yp, W[1]], [], cid, 1
        if tag == "B" and end == "end":
            ss = floats(q("rafter_bolts_in"), None, "end_walls.straps.rafter_bolts_in")
            c, sl, reach = abs(u[0]), u[2], max(ss) + float(q("rafter_edge_in"))
            f, n = (lambda s_, v: (s_ * c - v * sl, s_ * sl + v * c)), [-u[2] * sx, 0.0, c]
            p, r = sorted((pt(far, half), pt(far, -half)))
            out = [f(-reach, w), f(reach, w), f(reach, -w), r, p, f(-reach, -w)]
            parts += self.web_bolts("w", 0.0, [0.0, 0.0, 0.0], u, n, ss, gauge, db, bm, "rafter webs to strap plate")
            host, family, line = rid, "end-wall strap plate at rafter", [r6([-6.0 * v for v in u]), r6([6.0 * v for v in u])]
        elif tag == "A" and end == "start":
            host, family, level = None, "end-wall strap foot", 0
            out = self._strap_foot(parts, s, pt, far, half, sx, tg)
        else:
            foot = tag == "B"
            zs = [float(v) - W[1] for v in q("column_foot_bolts_z_in" if foot else "column_top_bolts_z_in")]
            level = 0 if foot else 1
            if foot:
                low = float(q("column_foot_plate_bottom_in"))
                p, r, r2 = pt(L - 0.5, half), pt(far, half), pt(far, -half)
                out = [(-w, low), (w, low), p, r, r2, (-w, r2[1])]
            else:
                low = min(zs) - web
                p0, p1, r, r2 = pt(L - 0.3, -half), pt(L - 0.3, half), pt(far, half), pt(far, -half)
                out = [(-w, low), (w, low), r2, r, p1, p0, (-w, p0[1])]
            parts += self.web_bolts("w", 0.0, [0.0, 0.0, 0.0], Z, X, zs, gauge, db, bm, "column webs to strap plate")
            family, line = "end-wall strap plate at column", [[0.0, 0.0, low], [0.0, 0.0, max(zs)]]
        parts.insert(0, plate("strap-plate", "gusset_plate", mat, [(sx * p_[0], p_[1]) for p_ in out], tg, "plate of the end-wall strap" + (" in the gap of a pair" if host else "")))
        for i in (0, 1):
            for j, v in enumerate((-float(q("strap_bolt_gauge_in")) / 2.0, float(q("strap_bolt_gauge_in")) / 2.0), 1):
                p_ = pt(L + first + i * pitch, v)
                parts.append(cyl("bolt-s-%d-%d" % (i + 1, j), "bolt", bm, [sx * p_[0], -0.8, p_[1]], Y, 1.6, ds / 2.0, diameter_in=ds, role="strap to plate"))
        shift = [E[i] - O[i] for i in range(3)]
        moved(parts, neg(shift))
        receivers, bind, rec = [dict(id="strap", kind="member", axis=[[0.0, 0.0, 0.0], r6([12.0 * v for v in a])])], dict(strap=mid), q("record")
        if host:
            back = [shift[0], shift[1] - (yf - yp), shift[2]]                # the member axis stands on the frame line, the plate yf - yp beside it
            receivers.append(dict(id="host", kind="member", axis=[r6(comb(v, (-1.0, back))) for v in line]))
            bind["host"] = host
            text = "%d x %g in. bolts through both webs of the pair" % (sum(p_["id"].startswith("bolt-w") for p_ in parts), db)
        else:
            receivers.append(dict(id="foundation", kind="interface"))
            bind["foundation"], rec = self.foundation(), dig(s, "end_walls.straps", "foot", "record")
            text = "welded to its own base plate on %d x %g in. anchor rods" % (len(s["foot"]["anchors_in"]), float(s["foot"]["anchor_d_in"]))
        jid = self.joint_at("J:%s:%s" % (mid, end), E, level, [(mid, end)], [host] if host else [])
        self._assembly("C:%s:%s" % (mid, end), jid, "ENDWALL-STRAP", parts, receivers, rec, "Strap end: 4 x %g in. bolts from the strap to a %g in. plate, %s" % (ds, tg, text), E, bind, level, family)

    @staticmethod
    def _strap_foot(parts, s, pt, far, half, sx, tg):
        g = lambda k: dig(s, "end_walls.straps", "foot", k)
        px, py = floats(g("plate_in"), 2, "end_walls.straps.foot.plate_in")
        x0, x1 = floats(g("gusset_x_in"), 2, "end_walls.straps.foot.gusset_x_in")
        tp, leg, da, emb, proj = [float(g(k)) for k in ("plate_t_in", "weld_leg_in", "anchor_d_in", "embed_in", "projection_in")]
        parts.append(box("base-plate", "base_plate", s["plate_material"], [-px / 2.0, -py / 2.0, -tp], [px, py, tp], role="base plate of the strap", thickness_in=tp))
        parts += [cyl("anchor-%d" % i, "anchor_rod", g("anchor_material"), [float(x), float(y), -tp - emb], Z, emb + tp + proj, da / 2.0, diameter_in=da, role="anchor rod") for i, (x, y) in enumerate(g("anchors_in"), 1)]
        xa, xb = sorted((sx * x0, sx * x1))
        parts += [box("weld-%d" % i, "fillet_weld", g("weld_material"), [xa, y, 0.0], [xb - xa, leg, leg], role="gusset to base plate", leg_in=leg) for i, y in enumerate((-tg / 2.0 - leg, tg / 2.0), 1)]
        p, r = sorted((pt(far, half), pt(far, -half)))
        return [(x0, 0.0), (x1, 0.0), r, p]
