"""Personnel doors in the side walls of the portal builder: jambs, head, clips, and the girts cut at the opening.

Selections (``physical_design.side_doors``): one block or a list of blocks, one block per door size.  Positions in inches.

  bays, walls (1: left, 2: right), width_in, height_in, label, record
  girt_gap_in (cut girt to the jamb flange), frame_gap_in (door opening to the jamb web)
  jamb            section, material, top_line (girt line above the door that holds the jamb head), top_in
  head            section, material
  clip            t_in, leg_in, leg_long_in, width_in, material, screw_d_in, screw_material, screw_x_in, screw_toe_in (two rows, from the toe of a leg),
                  jamb_head_toe_in (two rows on the jamb leg of the jamb-head clip, from its lower edge), door_head_toe_in (two rows on the jamb leg of the
                  door-head clip), half {width_in, screw_x_in, offset_in} (clips side by side at the jamb)
  foot            leg_in, screw_toe_in, anchor_d_in, anchor_material, anchor_x_in (from the jamb web), embed_in, projection_in, record
"""
try:
    from . import cfs_sections
    from .cfs_physical import need, r6, neg, cyl, box, Z, PhysicalDesignError
    from .portal_geometry import as_list, floats, replaced, screw
except ImportError:                                   # engine modules are also imported flat
    import cfs_sections
    from cfs_physical import need, r6, neg, cyl, box, Z, PhysicalDesignError
    from portal_geometry import as_list, floats, replaced, screw


class SideDoors(object):
    """Mixin of ``PortalModel``."""

    def _door(self, hi, bay):
        for sd in as_list(self.pd.get("side_doors")):
            if bay in need(sd, "bays", "side_doors") and hi + 1 in need(sd, "walls", "side_doors"):
                fr = sorted(self.columns)
                y = (self.columns[fr[bay - 1]][0][1][1] + self.columns[fr[bay]][0][1][1]) / 2.0
                return sd, y, float(need(sd, "width_in", "side_doors")), float(need(sd, "height_in", "side_doors"))
        return None

    def door_cut(self, hi, bay, z):
        """Where a girt line at height z is cut for a door: (end of the first part, start of the second, joint maker)."""
        d = self._door(hi, bay)
        if not d or z >= d[3]:
            return None
        sd, y, w, _h = d
        p = cfs_sections.parse_designator(need(need(sd, "jamb", "side_doors"), "section", "side_doors.jamb"))
        half = w / 2.0 + float(need(sd, "frame_gap_in", "side_doors")) + p["t"] + p["flange"] + float(need(sd, "girt_gap_in", "side_doors"))

        def joint(li):
            return lambda mid, end: self.cut_girts.append((hi, bay, li, mid, end))
        return y - half, y + half, joint

    def side_doors(self):
        for sd in as_list(self.pd.get("side_doors")):
            for bay in need(sd, "bays", "side_doors"):
                for wall in need(sd, "walls", "side_doors"):
                    self._side_door(sd, int(wall) - 1, int(bay))

    def _side_door(self, sd, hi, bay):
        q = lambda *k: _dig(sd, "side_doors", *k)
        c, f = (lambda k: q("clip", k)), (lambda k: q("foot", k))
        replaced(q("clip"), "side_doors.clip", {"head_screws_z_in": "jamb_head_toe_in, two rows above the lower edge of the jamb-head clip"})
        rec, sec = q("record"), self.r.channel(q("jamb", "section"))
        t = cfs_sections.parse_designator(sec)["t"]
        tc, width, d, short, long_ = [float(c(k)) for k in ("t_in", "width_in", "screw_d_in", "leg_in", "leg_long_in")]
        wh, off = float(c("half")["width_in"]), float(c("half")["offset_in"])
        xs, xh = floats(c("screw_x_in"), None, "side_doors.clip.screw_x_in"), floats(c("half")["screw_x_in"], None, "side_doors.clip.half.screw_x_in")
        toe, jamb_toe, head_toe = [floats(c(k), 2, "side_doors.clip.%s" % k) for k in ("screw_toe_in", "jamb_head_toe_in", "door_head_toe_in")]
        if max(map(abs, xs)) > width / 2.0 - d / 2.0 or max(map(abs, xh)) > wh / 2.0 - d / 2.0:
            raise PhysicalDesignError("physical_design: side_doors.clip: a screw misses the clip angle")

        def screws(tag, points, axis):
            return [screw("scr-%s-%d" % (tag, i), c("screw_material"), p, axis, 0.6, d, role="clip screws") for i, p in enumerate(points, 1)]

        def clip(pid, sg, y0, y1, z0, z1, role, at=None):
            a, b = sorted((sg * y0, sg * y1))
            return box(pid, "clip_angle", c("material"), [-width / 2.0 if at is None else at - wh / 2.0, a, z0], [width if at is None else wh, b - a, z1 - z0], role=role, thickness_in=tc)

        _s, yc, w, h = self._door(hi, bay)
        li, fg = int(q("jamb", "top_line")), float(q("frame_gap_in"))
        ln = self.lines.get(("girt", hi, li))
        if ln is None:
            raise PhysicalDesignError("physical_design: side_doors.jamb.top_line: wall %d has no girt line %d" % (hi + 1, li))
        xg, zg, tag, jamb = ln["O"][0], ln["O"][2], "DR:H%d:B%02d" % (hi + 1, bay), {}
        for nm, sg in (("L", -1.0), ("R", 1.0)):
            y = yc + sg * (w / 2.0 + fg + t / 2.0)
            mid = self.put("%s:J%s" % (tag, nm), "post", [xg, y, 0.0], [xg, y, float(q("jamb", "top_in"))], sec, q("jamb", "material"), [0.0, sg, 0.0], 0, rec, bay=bay, role="personnel-door jamb", reference_line="web mid-depth centre")
            jamb[nm] = mid
            self._jamb_foot(f, mid, [xg, y, 0.0], sg, t, tc, xs, clip, screws)
            girt = next((p for p in ln["pieces"] if p["props"]["bay"] == bay and p["t0"] + ln["O"][1] <= y - long_ and p["t1"] + ln["O"][1] >= y + long_), None)
            T = self.axis[mid][1]
            if girt is None or T[2] > zg - girt["z"]["t"] / 2.0:
                raise PhysicalDesignError("physical_design: side_doors.jamb: no girt of line %d above the jamb head at bay %d" % (li, bay))
            zu = zg - girt["z"]["t"] / 2.0 - T[2]                           # underside of the girt web above the jamb end
            rows = [zu - long_ + v for v in jamb_toe]
            if max(rows) > -d / 2.0:
                raise PhysicalDesignError("physical_design: side_doors.clip.jamb_head_toe_in: a screw stands above the end of the jamb")
            at = [off + v for v in xh]
            parts = [clip("clip-a", sg, t / 2.0, t / 2.0 + tc, zu - long_, zu, "clip angle, leg on the jamb", off), clip("clip-b", sg, t / 2.0 + tc, t / 2.0 + short, zu - tc, zu, "clip angle, leg under the girt", off)]
            parts += screws("j", [[a, sg * (t / 2.0 + tc + 0.2), z] for a in at for z in rows], [0.0, -sg, 0.0]) + screws("g", [[a, sg * (t / 2.0 + short - v), zu - tc - 0.2] for a in at for v in toe], Z)
            jid = self.joint_at("J:%s:top" % mid, T, 0, [(mid, "end")], [girt["id"]])
            self._assembly("C:%s:top" % mid, jid, "DOOR-TOP", parts, [dict(id="jamb", kind="member", axis=[[0.0, 0.0, -12.0], [0.0, 0.0, 0.0]]), dict(id="girt", kind="member", axis=[r6([0.0, v, zg - T[2]]) for v in (-6.0, 6.0)])], rec,
                           "Jamb head: clip angle to the web of the girt above, %d screws to the jamb and %d to the girt" % (len(at) * len(rows), len(at) * len(toe)), T, dict(jamb=mid, girt=girt["id"]), 0, "door jamb head")
        zh = h + fg + t / 2.0
        A, B = [xg, yc - w / 2.0 - fg, zh], [xg, yc + w / 2.0 + fg, zh]
        hm = self.put(tag + ":H", "beam", A, B, self.r.channel(q("head", "section")), q("head", "material"), Z, 0, rec, bay=bay, role="personnel-door head", reference_line="web mid-depth centre")
        th = cfs_sections.parse_designator(q("head", "section"))["t"]
        for end, E, sg, nm in (("start", A, 1.0, "L"), ("end", B, -1.0, "R")):
            at = [v - off for v in xh]
            parts = [clip("clip-a", sg, 0.0, tc, th / 2.0, th / 2.0 + short, "clip angle, leg on the jamb", -off), clip("clip-b", sg, tc, long_, th / 2.0, th / 2.0 + tc, "clip angle, leg on the head", -off)]
            parts += screws("j", [[a, sg * (tc + 0.2), th / 2.0 + short - v] for a in at for v in head_toe], [0.0, -sg, 0.0]) + screws("h", [[a, sg * (long_ - v), th / 2.0 + tc + 0.2] for a in at for v in toe], neg(Z))
            yj = self.axis[jamb[nm]][0][1] - E[1]
            jid = self.joint_at("J:%s:%s" % (hm, end), E, 0, [(hm, end)], [jamb[nm]])
            self._assembly("C:%s:%s" % (hm, end), jid, "DOOR-HEAD", parts, [dict(id="head", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 12.0 * sg, 0.0]]), dict(id="jamb", kind="member", axis=[r6([0.0, yj, -6.0]), r6([0.0, yj, 1.0])])], rec,
                           "Door head: clip angle to each jamb, %d screws to the jamb and %d to the head" % (len(at) * 2, len(at) * 2), E, dict(head=hm, jamb=jamb[nm]), 0, "door head end")
        x = xg + ln["nrm"][0] * ln["dp"] / 2.0
        self.r.m.opening("OP:" + tag, hm, [r6(v) for v in ([x, yc - w / 2.0, 0.0], [x, yc + w / 2.0, 0.0], [x, yc + w / 2.0, h], [x, yc - w / 2.0, h])], kind="door", level=0, label=q("label"), design_record_ids=self.r.link([rec]))
        for _hi, _bay, cut, mid, end in [v for v in self.cut_girts if v[:2] == (hi, bay)]:
            E = self.axis[mid][0 if end == "start" else 1]
            nm = "L" if E[1] < yc else "R"
            sg = 1.0 if nm == "L" else -1.0                                  # towards the door
            yj = self.axis[jamb[nm]][0][1] - E[1]
            yw = yj - sg * t / 2.0                                          # face of the jamb web towards the girt; the clip lies between the jamb flanges
            zt = -next(p["z"]["t"] for p in self.lines[("girt", hi, cut)]["pieces"] if p["id"] == mid) / 2.0
            if abs(yw) > long_ - toe[1]:
                raise PhysicalDesignError("physical_design: side_doors: the clip at the jamb does not reach the cut girt %s" % mid)

            def leg(pid, y0, y1, z0, z1, role):
                a, b = sorted((yw - sg * y0, yw - sg * y1))
                return box(pid, "clip_angle", c("material"), [-width / 2.0, a, z0], [width, b - a, z1 - z0], role=role, thickness_in=tc)
            parts = [leg("clip-a", 0.0, tc, zt - short, zt - tc, "clip angle, leg on the jamb"), leg("clip-b", 0.0, long_, zt - tc, zt, "clip angle, leg under the girt")]
            parts += screws("j", [[a, yw - sg * (tc + 0.2), zt - short + v] for a in xs for v in toe], [0.0, sg, 0.0]) + screws("g", [[a, yw - sg * (long_ - v), zt - tc - 0.2] for a in xs for v in toe], Z)
            jid = self.joint_at("J:DG:%s:%s" % (mid, end), E, 0, [(mid, end)], [jamb[nm]])
            self._assembly("C:DG:%s:%s" % (mid, end), jid, "DOOR-GIRT", parts, [dict(id="girt", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, -sg * 12.0, 0.0]]), dict(id="jamb", kind="member", axis=[r6([0.0, yj, v]) for v in (-6.0, 6.0)])], rec,
                           "Girt cut at the door: clip angle to the jamb, %d screws to the jamb and %d to the girt" % (2 * len(xs), 2 * len(xs)), E, dict(girt=mid, jamb=jamb[nm]), 0, "girt end at door jamb")

    def _jamb_foot(self, f, mid, P, sg, t, tc, xs, clip, screws):
        leg, da, xa, emb, proj = [float(f(k)) for k in ("leg_in", "anchor_d_in", "anchor_x_in", "embed_in", "projection_in")]
        toe = floats(f("screw_toe_in"), 2, "side_doors.foot.screw_toe_in")
        parts = [clip("foot-a", sg, t / 2.0, t / 2.0 + tc, 0.0, leg, "clip angle, leg on the jamb"), clip("foot-b", sg, t / 2.0 + tc, t / 2.0 + leg, 0.0, tc, "clip angle, leg on the slab"),
                 cyl("anchor-1", "anchor_rod", f("anchor_material"), [0.0, sg * (t / 2.0 + xa), -emb], Z, emb + tc + proj, da / 2.0, diameter_in=da, role="anchor rod")]
        parts += screws("j", [[a, sg * (t / 2.0 + tc + 0.2), leg - v] for a in xs for v in toe], [0.0, -sg, 0.0])
        jid = self.joint_at("J:%s:foot" % mid, P, 0, [(mid, "start")])
        self._assembly("C:%s:foot" % mid, jid, "DOOR-FOOT", parts, [dict(id="jamb", kind="member", axis=[[0.0, 0.0, 0.0], [0.0, 0.0, 12.0]]), dict(id="foundation", kind="interface")], f("record"),
                       "Jamb foot: clip angle with one %g in. anchor rod and %d screws to the jamb" % (da, len(xs) * len(toe)), P, dict(jamb=mid, foundation=self.foundation()), 0, "door jamb foot")


def _dig(d, where, *keys):
    for k in keys:
        d = need(d, k, where)
        where += "." + str(k)
    return d
