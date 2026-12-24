"""Purlins, girts, their supports and flange braces, bridging and tension straps of the portal builder.

The zees stand on sole plates outside the frame member, so no plate cuts a zee; every bolt and screw position comes from the selection and is
checked against the parts it has to join.  A position that meets no steel stops the build.

Selections (all positions in inches; x runs along the zee from the frame line, w across it from the web towards the outer flange):

  purlins / girts   material, record, section (or sections [{section, lines, bays}], first match wins), lines_in (stations on the host from its lower
                    end) or lines_in_by_host {"1": [..], "2": [..]}, lap_in, lap_bolt_end_in, overhang_in, outer_flange ("up" | "down"), bolt_d_in,
                    bolt_y_in (each side of the web centreline), bolt_material, support, brace, bridging, omit [{host_line, bays, below_in}] with
                    end_past_in; girts only: column_lines (default: the two outer column lines)
  support           plate_material, sole_t_in, sole_w_in [from, to], cleat_t_in, cleat_length_in, cleat_short_in (clear of the outer flange),
                    screw_x_in (from the centre of each flange), screw_rows_in (w), screw_d_in, screw_material, weld_leg_in, weld_material,
                    strut {at [{frames, lines}], screw_x_in, cleat_length_in, bolt_x_in} for the supports that pass strut force;
                    on an existing frame host_bolts_in [[x, w], ..], host_bolt_d_in, host_bolt_material instead of the screws
  brace             leg_in, t_in, material, lines, screws_in [[x, y], ..] about the node at each end, tie_screw_x_in (from the centre of each inside
                    flange), node_in (lower node beyond the member), node_y_in (upper node from the web centreline), tie_past_in, end_in,
                    heavy {lines, frames, and the fields that differ}
  bridging          width_in, t_in, material, n_lines (equal parts of the bay), screw_x_in (from the flange centre), end_in, screw_d_in, screw_material, record
  straps [..]       plane ("wall" | "roof"), face ("inside" | "outside"), bays, panels [[from, to], ..] stations on the host, host_lines (default: wall the
                    two outer column lines, roof all), width_in, t_in, material, gauge_in (between the two screw lines), flanges (number of nearest flanges
                    each end is screwed to), screw_x_in (from the centre of each flange), least_screw_offset_in, end_in, screw_d_in, screw_material, record
"""
import math
from collections import defaultdict

try:
    from . import cfs_sections
    from .cfs_physical import need, add, r6, neg, cyl, box, PhysicalDesignError
    from .portal_geometry import Y, unit, cross, dot, comb, local, as_list, floats, replaced, Host, screw, screw_size
except ImportError:                                   # engine modules are also imported flat
    import cfs_sections
    from cfs_physical import need, add, r6, neg, cyl, box, PhysicalDesignError
    from portal_geometry import Y, unit, cross, dot, comb, local, as_list, floats, replaced, Host, screw, screw_size

OLD_LINES = {"spacing_ft": "lines_in, the stations of the lines on the host", "lap_ft": "lap_in", "overhang_ft": "overhang_in", "flange_brace": "brace",
             "cleat_material": "support.plate_material", "lines": "column_lines"}


class SecondaryMembers(object):
    """Mixin of ``PortalModel``."""

    # ---- what the zees and straps are fastened to ----
    def flange_centres(self, n, b, gap, sp=None):
        out = []
        for u in self.pair_offsets(n, b, gap, sp):
            out += [u - gap / 2.0 - b / 2.0, u + gap / 2.0 + b / 2.0]
        return out

    def host_of(self, column):
        p, n, gap = (self.cp, self.ncol, self.gcol) if column else (self.rp, self.nraf, self.graf)
        if n == 0:
            return Host(p["depth"], [0.0], p["flange"], p["flange"] / 2.0, 0.0, screwed=False)
        if p.get("half_width") is not None:
            return Host(p["depth"], [0.0], 2.0 * p["half_width"], p["half_width"], p["t"])
        if n == 1:
            return Host(p["depth"], [p["flange"] / 2.0], p["flange"], p["flange"], p["t"])
        return Host(p["depth"], self.flange_centres(n, p["flange"], gap, p.get("pair_spacing")), p["flange"], self.half_width(n, p, gap), p["t"])

    @staticmethod
    def pick(sel, line, bay, where):
        """Section of one bay of one line."""
        if sel.get("section") and not sel.get("sections"):
            return sel["section"]
        for q in need(sel, "sections", where):
            if (not q.get("lines") or line in q["lines"]) and (not q.get("bays") or bay in q["bays"]):
                return need(q, "section", where)
        raise PhysicalDesignError("physical_design: %s: no section selected for line %s, bay %s" % (where, line, bay))

    @staticmethod
    def support_of(sel, line, fi, where):
        """Selections of one support: the standard one, or that of the supports that pass strut force."""
        q = need(sel, "support", where)
        v = q.get("strut")
        for w in as_list(need(v, "at", where + ".support.strut") if v else []):
            if fi in need(w, "frames", where + ".support.strut.at") and (not w.get("lines") or line in w["lines"]):
                return dict(xs=floats(need(v, "screw_x_in", where + ".support.strut"), None, where + ".support.strut.screw_x_in"), cleat=float(need(v, "cleat_length_in", where + ".support.strut")),
                            bolts=floats(need(v, "bolt_x_in", where + ".support.strut"), None, where + ".support.strut.bolt_x_in"), role="strut ")
        return dict(xs=q.get("screw_x_in"), cleat=float(need(q, "cleat_length_in", where + ".support")), bolts=[0.0], role="")

    @staticmethod
    def brace_of(sel, line, fi, where):
        b = sel.get("brace")
        if not b or line not in need(b, "lines", where + ".brace"):
            return None
        h = b.get("heavy")
        if h and line in need(h, "lines", where + ".brace.heavy") and fi in need(h, "frames", where + ".brace.heavy"):
            return dict(b, **{k: v for k, v in h.items() if k not in ("lines", "frames")})
        return b

    # ---- purlins and girts ----
    def secondary(self, key, kind, hosts_by_frame, normal_of):
        """hosts_by_frame: {frame: [(host id, lower end, upper end)]} with the same order of hosts in every frame."""
        sel = need(self.pd, key, "root")
        replaced(sel, key, OLD_LINES)
        frames = sorted(hosts_by_frame)
        host = self.host_of(kind != "purlin")
        lap, ovh = float(need(sel, "lap_in", key)), float(need(sel, "overhang_in", key))
        ts = float(need(need(sel, "support", key), "sole_t_in", key + ".support"))
        flange = need(sel, "outer_flange", key)
        if flange not in ("up", "down"):
            raise PhysicalDesignError("physical_design: %s.outer_flange must be 'up' or 'down'" % key)
        nb, tag, geo = len(frames) - 1, "PU" if kind == "purlin" else "GI", defaultdict(list)
        ys = [hosts_by_frame[f][0][1][1] for f in frames]
        for hi in range(len(hosts_by_frame[frames[0]])):
            _m, A0, B0 = hosts_by_frame[frames[0]][hi]
            Lh, u, nrm = math.dist(A0, B0), unit([b - a for a, b in zip(A0, B0)]), normal_of(A0, B0, hi)
            w = u if flange == "up" else neg(u)
            by_host = sel.get("lines_in_by_host")
            stations = floats(need(by_host, str(hi + 1), key + ".lines_in_by_host") if by_host else need(sel, "lines_in", key), None, key + ".lines_in")
            for li, s in enumerate(stations, 1):
                if not -1e-6 <= s <= Lh + 1e-6:
                    raise PhysicalDesignError("physical_design: %s: line %d at %.3f in. lies beyond host line %d, which is %.3f in. long" % (key, li, s, hi + 1, Lh))
                dp = cfs_sections.parse_designator(self.pick(sel, li, 1, key))["depth"]
                O = comb(A0, (s, u), (host.depth / 2.0 + ts + dp / 2.0, nrm))
                t = [y - O[1] for y in ys]
                line = "%s:H%d:L%02d" % (tag, hi + 1, li)
                pieces = self._bays(sel, key, kind, line, hi, li, t, lap, ovh, O[2], O[1])
                sups = []
                for i, f in enumerate(frames):
                    if not any(p["t0"] - 1e-6 <= t[i] <= p["t1"] + 1e-6 for p in pieces):
                        continue
                    after = any(p["t0"] - 1e-6 <= t[i] and p["t1"] > t[i] + ovh + 1.0 for p in pieces) and i < nb
                    q = self.support_of(sel, li, f, key)
                    sups.append(dict(q, t=t[i], key="F%02d" % f, member=hosts_by_frame[f][hi][0], host=host, side=1.0 if after else -1.0, brace=self.brace_of(sel, li, f, key),
                                     family="%s %ssupport" % (kind, q["role"])))
                role = "roof purlin" if kind == "purlin" else "side-wall girt"
                self.zee_line(line, O, Y, nrm, w, pieces, sups, sel, key, kind, role, 1)
                self.lines[(kind, hi, li)] = dict(pieces=pieces, ids=[p["id"] for p in pieces], O=O, nrm=nrm, w=w, dp=dp, li=li)
                geo[hi].append((li, self.lines[(kind, hi, li)]))
        self.host_lines[kind] = len(hosts_by_frame[frames[0]])
        if sel.get("bridging"):
            for hi, rows in sorted(geo.items()):
                self.bridging(key, kind, sel["bridging"], hi, rows, ys)

    def _bays(self, sel, key, kind, line, hi, li, t, lap, ovh, z, y0):
        """One zee per bay, lapped over the frames; bays without a zee and doors interrupt the line."""
        nb = len(t) - 1

        def omitted(b):
            for q in as_list(sel.get("omit")):
                if int(need(q, "host_line", key + ".omit")) == hi + 1 and b in need(q, "bays", key + ".omit") and z < float(q.get("below_in", 1e9)):
                    return True
            return False

        def tip(b):
            return ("free", "Free end of the %s, %g in. beyond the frame line" % (kind, ovh if b in (0, nb) else float(need(sel, "end_past_in", key))))

        past = lambda b: ovh if b in (0, nb) else float(need(sel, "end_past_in", key))      # b: frame index, 0-based
        pieces = []
        for b in range(1, nb + 1):
            if omitted(b):
                continue
            first, last = b == 1 or omitted(b - 1), b == nb or omitted(b + 1)
            base = dict(section=self.pick(sel, li, b, key), props=dict(bay=b, line=li, host_line=hi + 1))
            a, c = t[b - 1] - (past(b - 1) if first else lap), t[b] + (past(b) if last else lap)
            start, end = tip(b - 1) if first else None, tip(b) if last else None
            cut = self.door_cut(hi, b, z) if kind == "girt" else None
            if cut:
                c0, c1, joint = cut
                pieces.append(dict(base, id="%s:B%02da" % (line, b), t0=a, t1=c0 - y0, start=start, end=joint(li)))
                pieces.append(dict(base, id="%s:B%02db" % (line, b), t0=c1 - y0, t1=c, start=joint(li), end=end))
            else:
                pieces.append(dict(base, id="%s:B%02d" % (line, b), t0=a, t1=c, start=start, end=end))
        return pieces

    def zee_line(self, line, O, e, nrm, w, pieces, supports, sel, key, kind, role, level, member_kind=None, **props):
        """Zees along e through O, web on the line, outer flange outside (nrm) and turned towards w, with an assembly at every support.

        pieces: dict(t0, t1, section, id, start, end, props); start / end is None for a lap, ("free", reason), or a callable(member, end).
        """
        rec = need(sel, "record", key)
        lap = float(need(sel, "lap_in", key))
        ly = cross(nrm, e)
        forward = dot(ly, w) > 0
        for p in pieces:
            prof, z = self.zee(p["section"])
            A, B = add(O, e, p["t0"]), add(O, e, p["t1"])
            self.put(p["id"], member_kind or kind, A if forward else B, B if forward else A, prof, need(sel, "material", key), ly, level, rec, role=role, **dict(props, **p.get("props", {})))
            p.update(z=z, lo="start" if forward else "end", hi="end" if forward else "start")
        made = {}
        for s in supports:
            cover = sorted((p for p in pieces if p["t0"] - 1e-6 <= s["t"] <= p["t1"] + 1e-6), key=lambda p: p["t0"])
            if not cover or len(cover) > 2:
                raise PhysicalDesignError("%s: %d members at the support on %s" % (line, len(cover), s["member"]))
            Q = add(O, e, s["t"])
            sw = 1.0 if dot(w, cross(e, nrm)) > 0 else -1.0
            names = ("before", "after") if len(cover) == 2 else ("through",)
            tpl = self.zee_support(line, sel, key, kind, s, cover, names, sw, lap, rec)
            bind = dict({"host": s["member"]}, **{nm: p["id"] for nm, p in zip(names, cover)})
            jid = self.joint_at("J:%s:%s" % (line, s["key"]), Q, level, attachments=[s["member"]] + [p["id"] for p in cover])
            made[s["t"]] = self.r.instance("C:%s:%s" % (line, s["key"]), jid, tpl, Q, e, nrm, bind, [rec], level, family=s["family"])
        for p in pieces:
            for t, end, what in ((p["t0"], p["lo"], p.get("start")), (p["t1"], p["hi"], p.get("end"))):
                other = next((q for q in pieces if q is not p and q["t0"] - 1e-6 <= t <= q["t1"] + 1e-6), None)
                if what is None and other and made:
                    near = min(made, key=lambda q: abs(q - t))
                    jid = self.joint_at("J:%s:%s:lap" % (p["id"], end), add(O, e, t), level, [(p["id"], end)], [other["id"]])
                    self.r.shared(jid, [made[near]], "Lap end bolted through both nested webs by the lap bolts of this support assembly")
                elif callable(what):
                    what(p["id"], end)
                elif what:
                    self.free(p["id"], end, level, what[1])
                else:
                    raise PhysicalDesignError("%s: the end at %.2f in. has neither a lap nor a connection" % (p["id"], t))
        return [p["id"] for p in pieces]

    def zee_support(self, line, sel, key, kind, s, cover, names, sw, lap, rec):
        """Local frame: x along the zee, y along the outward normal of the host, z across; w = distance from the web towards the outer flange (z times sw)."""
        where = "%s.support" % key
        sp, host = need(sel, "support", key), s["host"]
        g = lambda k: need(sp, k, where)
        dp, tw = cover[0]["z"]["depth"], max(p["z"]["t"] for p in cover)
        wf, two = tw / 2.0, len(cover) == 2
        ts, tc, short, leg = [float(g(k)) for k in ("sole_t_in", "cleat_t_in", "cleat_short_in", "weld_leg_in")]
        w0, w1 = floats(g("sole_w_in"), 2, where + ".sole_w_in")
        Lc, hw, D, mat = s["cleat"], host.half_width, host.depth, g("plate_material")
        d, yb, bm = float(need(sel, "bolt_d_in", key)), float(need(sel, "bolt_y_in", key)), need(sel, "bolt_material", key)

        def slab(pid, k, m, x0, x1, y0, y1, a, b, **kw):
            z0, z1 = sorted((sw * a, sw * b))
            return box(pid, k, m, [x0, y0, z0], [x1 - x0, y1 - y0, z1 - z0], **kw)

        def pin(pid, k, m, x, y, a, b, dia, **kw):
            return cyl(pid, k, m, [x, y, sw * a], [0.0, 0.0, sw * (1.0 if b > a else -1.0)], abs(b - a), dia / 2.0, diameter_in=dia, **kw)

        def on_zee(p, x, y, what):
            if not (p["t0"] - s["t"] + d / 2.0 <= x <= p["t1"] - s["t"] - d / 2.0) or abs(y) > dp / 2.0 - p["z"]["t"] - d / 2.0:
                raise PhysicalDesignError("%s at %s: %s at x = %.3f in., y = %.3f in. does not pass through the web of %s" % (line, s["member"], what, x, y, p["id"]))

        parts = [slab("sole", "sole_plate", mat, -hw, hw, -dp / 2.0 - ts, -dp / 2.0, w0, w1, role="sole plate on the outside flanges", thickness_in=ts),
                 slab("cleat", "cleat_plate", mat, -Lc / 2.0, Lc / 2.0, -dp / 2.0, dp / 2.0 - short, wf, wf + tc, role="support cleat welded to the sole plate", thickness_in=tc),
                 slab("weld-cleat", "fillet_weld", g("weld_material"), -Lc / 2.0, Lc / 2.0, -dp / 2.0, -dp / 2.0 + leg, wf + tc, wf + tc + leg,
                      role="cleat to sole plate, with a bevel groove weld of the same size on the web side", leg_in=leg)]
        if not (w0 <= wf and wf + tc + leg <= w1) or Lc / 2.0 > hw + 1e-9:
            raise PhysicalDesignError("physical_design: %s: the cleat and its weld do not stand on the sole plate" % where)
        n = 0
        for x in s["bolts"]:
            if abs(x) > Lc / 2.0 - d / 2.0 or yb > dp / 2.0 - short - d / 2.0:
                raise PhysicalDesignError("%s at %s: a bolt at x = %.3f in. does not pass through the cleat" % (line, s["member"], x))
            for y in (-yb, yb):
                n += 1
                for p in cover:
                    on_zee(p, x, y, "the cleat bolt")
                parts.append(pin("bolt-c-%d" % n, "bolt", bm, x, y, -wf - 0.5, wf + tc + 0.5, d, role="%s web%s to cleat" % (kind, "s" if two else "")))
        if two:
            back = float(need(sel, "lap_bolt_end_in", key))
            for i, x in enumerate((-(lap - back), lap - back), 1):
                for j, y in enumerate((-yb, yb), 1):
                    for p in cover:
                        on_zee(p, x, y, "the lap bolt")
                    parts.append(pin("bolt-l-%d-%d" % (i, j), "bolt", bm, x, y, -0.6, 0.6, d, role="lap end, through both nested webs"))
        fixed = self._to_host(parts, sp, where, s, host, dp, ts, w0, w1, sw)
        text = ""
        if s.get("brace"):
            text = self._flange_brace(parts, line, sel, key, s, cover, host, dp, ts, wf, sw, slab, pin)
        off = D / 2.0 + ts + dp / 2.0
        receivers = [dict(id="host", kind="member", axis=[[0.0, -off, -2.0], [0.0, -off, 2.0]])]
        for nm, p in zip(names, cover):
            receivers.append(dict(id=nm, kind="member", axis=[[r6([max(p["t0"] - s["t"], -12.0)])[0], 0.0, 0.0], [r6([min(p["t1"] - s["t"], 12.0)])[0], 0.0, 0.0]]))
        return self.r.template("%s-SUPPORT" % kind.upper(), parts, receivers, [rec],
                               "%g in. sole plate with %s, welded %g in. cleat %g in. long, %d x %g in. bolts through the web%s and the cleat%s%s"
                               % (ts, fixed, tc, Lc, n, d, "s" if two else "", "; lap of %g in. each side of the frame with 2 x %g in. bolts through both nested webs at each lap end" % (lap, d) if two else "", text))

    @staticmethod
    def _to_host(parts, sp, where, s, host, dp, ts, w0, w1, sw):
        """Screws from the sole plate into every outside flange, or bolts to the flange of an existing member."""
        g = lambda k: need(sp, k, where)
        if not host.screwed:
            d = float(g("host_bolt_d_in"))
            bolts = [floats(v, 2, where + ".host_bolts_in") for v in g("host_bolts_in")]
            for i, (x, w) in enumerate(bolts, 1):
                if abs(x) > host.half_width - d / 2.0 or not w0 + d / 2.0 <= w <= w1 - d / 2.0:
                    raise PhysicalDesignError("physical_design: %s.host_bolts_in: the bolt at [%g, %g] misses the sole plate or the flange" % (where, x, w))
                parts.append(cyl("bolt-h-%d" % i, "bolt", g("host_bolt_material"), [x, -dp / 2.0 + 0.4, sw * w], [0.0, -1.0, 0.0], 0.4 + ts + 1.2, d / 2.0, diameter_in=d, role="sole plate to the existing flange"))
            return "%d x %g in. bolts to the flange of the existing frame member" % (len(bolts), d)
        d, k = float(g("screw_d_in")), 0
        xs = floats(s["xs"] if s["xs"] is not None else g("screw_x_in"), None, where + ".screw_x_in")
        rows = floats(g("screw_rows_in"), None, where + ".screw_rows_in")
        for u in host.flanges:
            for w in rows:
                for dx in xs:
                    if not host.carries(dx) or not w0 + d / 2.0 <= w <= w1 - d / 2.0:
                        raise PhysicalDesignError("physical_design: %s: the screw at %g in. from the flange centre, row %g in., misses the flange or the sole plate" % (where, dx, w))
                    k += 1
                    parts.append(screw("scr-sole-%02d" % k, g("screw_material"), [u + dx, -dp / 2.0 + 0.2, sw * w], [0.0, -1.0, 0.0], 0.45 + ts + host.t, d, role="sole plate to outside flange"))
        return "%d %s screws, %d to each outside flange" % (k, screw_size(d), len(rows) * len(xs))

    def _flange_brace(self, parts, line, sel, key, s, cover, host, dp, ts, wf, sw, slab, pin):
        """Angle at 45 degrees from the web of the zee to an angle across all inside flanges of the host."""
        br, where, sp = s["brace"], "%s.brace" % key, sel["support"]
        g = lambda k: need(br, k, where)
        replaced(br, where, {"n_screws": "screws_in, the [x, y] of every screw about the node at each end"})
        lg, tb, node, ny, past, back = [float(g(k)) for k in ("leg_in", "t_in", "node_in", "node_y_in", "tie_past_in", "end_in")]
        mat, sm, sd = g("material"), need(sp, "screw_material", key + ".support"), float(need(sp, "screw_d_in", key + ".support"))
        screws, ties = [floats(v, 2, where + ".screws_in") for v in g("screws_in")], floats(g("tie_screw_x_in"), None, where + ".tie_screw_x_in")
        side, hw, yi = float(s["side"]), host.half_width, -dp / 2.0 - ts - host.depth
        name = "%g x %g x %.4f in. angle" % (lg, lg, tb)
        x0, x1 = sorted((-side * hw, side * (hw + past)))
        parts += [slab("tie-a", "tie_angle", mat, x0, x1, yi - tb, yi, wf - lg, wf, role="angle across the inside flanges, leg on the flanges", section=name, thickness_in=tb),
                  slab("tie-b", "tie_angle", mat, x0, x1, yi - lg, yi - tb, wf - tb, wf, role="angle across the inside flanges, outstanding leg", section=name, thickness_in=tb)]
        for i, u in enumerate(host.flanges, 1):
            for j, dx in enumerate(ties, 1):
                if not host.carries(dx):
                    raise PhysicalDesignError("physical_design: %s.tie_screw_x_in: the screw at %g in. misses the flange" % (where, dx))
                parts.append(screw("scr-tie-%d-%d" % (i, j), sm, [u + dx, yi - tb - 0.2, sw * (wf - lg / 2.0)], [0.0, 1.0, 0.0], 0.45 + tb + host.t, sd, role="angle to inside flange"))
        N0 = [side * (hw + node), yi - lg / 2.0]                             # node on the outstanding leg of the tie angle
        rise = ny - N0[1]
        N1 = [N0[0] + side * rise, ny]                                       # node on the web of the zee
        c45 = math.sqrt(0.5)
        a, p_ = [side * c45, c45, 0.0], [side * c45, -c45, 0.0]              # along the brace; across it, away from the host
        O = [N0[0] - back * a[0], N0[1] - back * a[1], 0.0]
        Lb, up = math.dist(N0, N1) + 2.0 * back, cross(a, p_)[2] * sw        # up = +1 where a x p_ points towards the outer flange
        for x, y in screws:
            along, across = x * a[0] + y * a[1], x * p_[0] + y * p_[1]
            if abs(across) > lg / 2.0 - sd / 2.0 or abs(along) > back - sd / 2.0 or abs(y) > lg / 2.0 - tb - sd / 2.0 or abs(ny + y) > dp / 2.0 - wf * 2.0 - sd / 2.0 or abs(N0[0] + x) > hw + past - sd / 2.0:
                raise PhysicalDesignError("physical_design: %s.screws_in: the screw at [%g, %g] does not pass through both the brace and the part it is fastened to" % (where, x, y))
        far = max((p["t1"] - s["t"]) if side > 0 else (s["t"] - p["t0"]) for p in cover)
        if abs(N1[0]) + back > far + 1e-6:
            raise PhysicalDesignError("%s at %s: the flange brace reaches %.2f in. from the frame, beyond the end of the member" % (line, s["member"], abs(N1[0]) + back))

        def leg_box(pid, q0, q1, z0, z1, role):
            o = comb(O, (q0, p_))
            o[2] = sw * (z0 if up > 0 else z1)
            return box(pid, "flange_brace", mat, o, [Lb, q1 - q0, z1 - z0], x_axis=a, y_axis=p_, role=role, section=name, length_in=round(Lb, 2), thickness_in=tb)

        parts += [leg_box("brace-a", -lg / 2.0, lg / 2.0, wf, wf + tb, "flange brace, leg on the web and on the tie angle"),
                  leg_box("brace-b", lg / 2.0 - tb, lg / 2.0, wf + tb, wf + lg, "flange brace, outstanding leg")]
        for tag, N in (("f", N0), ("p", N1)):
            parts += [screw("scr-%s-%d" % (tag, i), sm, [N[0] + x, N[1] + y, sw * (wf + tb + 0.2)], [0.0, 0.0, -sw], 2.0 * wf + tb + 0.5, sd, role="flange brace end") for i, (x, y) in enumerate(screws, 1)]
        return "; %s as flange brace with %d screws at each end and an angle across the inside flanges, %d screws to each flange" % (name, len(screws), len(ties))

    # ---- flat straps across the flanges of all lines, in every bay ----
    def bridging(self, key, kind, bg, hi, rows, ys):
        where = key + ".bridging"
        replaced(bg, where, {"n_screws": "screw_x_in, the positions from the flange centre"})
        g = lambda k: need(bg, k, where)
        w, t, d, past, nl = float(g("width_in")), float(g("t_in")), float(g("screw_d_in")), float(g("end_in")), int(g("n_lines"))
        xs, prof, rec = floats(g("screw_x_in"), None, where + ".screw_x_in"), self.r.flat(w, t), g("record")
        nrm, across = rows[0][1]["nrm"], rows[0][1]["w"]
        for b in range(1, len(ys)):
            for j in range(1, nl + 1):
                y = ys[b - 1] + (ys[b] - ys[b - 1]) * j / (nl + 1.0)
                at = []
                for li, ln in rows:
                    p = next((p for p in ln["pieces"] if p["props"]["bay"] == b and p["t0"] + w / 2.0 <= y - ln["O"][1] <= p["t1"] - w / 2.0), None)
                    if p:
                        at.append((p, [ln["O"][0], y, ln["O"][2]]))
                if len(at) < 2:
                    continue
                for name, sg in (("O", 1.0), ("I", -1.0)):
                    b_ = [p["z"]["flange"] / 2.0 for p, _q in at]
                    pts = [comb(q, (sg * f, across), (sg * (p["z"]["depth"] / 2.0 + t / 2.0), nrm)) for (p, q), f in zip(at, b_)]
                    if any(abs(x) > f - d / 2.0 for x in xs for f in b_):
                        raise PhysicalDesignError("physical_design: %s.screw_x_in: a screw misses the flange" % where)
                    xa = unit([q - v for v, q in zip(pts[0], pts[-1])])
                    ya = unit(cross(nrm, xa))
                    A, B = add(pts[0], xa, -past), add(pts[-1], xa, past)
                    mid = "BG:%s:H%d:B%02d:L%d%s" % ("PU" if kind == "purlin" else "GI", hi + 1, b, j, name)
                    self.put(mid, "bridging", A, B, prof, g("material"), ya, 1, rec, bay=b, host_line=hi + 1, role="%s brace strap" % kind, reference_line="strap centreline",
                             plane="roof" if kind == "purlin" else "wall", flange="outer" if sg > 0 else "inner")
                    parts, receivers, bind = [], [dict(id="strap", kind="member", axis=[[0.0, 0.0, 0.0], [r6([math.dist(A, B)])[0], 0.0, 0.0]])], dict(strap=mid)
                    for i, ((p, q), Q) in enumerate(zip(at, pts), 1):
                        s0 = math.dist(A, Q)
                        parts += [screw("scr-%02d-%d" % (i, k), g("screw_material"), [s0 + x, 0.0, sg * (t / 2.0 + 0.2)], [0.0, 0.0, -sg], t + 0.6, d, role="brace strap to %s flange" % kind)
                                  for k, x in enumerate(xs, 1)]
                        c = local([v - o for o, v in zip(A, q)], xa, ya)
                        receivers.append(dict(id="m%d" % i, kind="member", axis=[r6([c[0], c[1] - 6.0, c[2]]), r6([c[0], c[1] + 6.0, c[2]])]))
                        bind["m%d" % i] = p["id"]
                    tpl = self.r.template("%s-BRIDGING" % kind.upper(), parts, receivers, [rec], "%g in. x %.4f in. flat strap across the %s flanges of %d %ss, %d screws to each flange" % (w, t, "outer" if sg > 0 else "inner", len(at), kind, len(xs)))
                    ja = self.joint_at("J:%s:A" % mid, A, 1, [(mid, "start")], [at[0][0]["id"]])
                    jb = self.joint_at("J:%s:B" % mid, B, 1, [(mid, "end")], [at[-1][0]["id"]])
                    cid = self.r.instance("C:%s" % mid, ja, tpl, A, xa, ya, bind, [rec], 1, family="%s brace line" % kind)
                    self.r.shared(jb, [cid], "Far end of the brace strap, fastened by the last screw group of this brace-line assembly")

    # ---- tension straps of the side walls and the roof ----
    def straps(self):
        if self.pd.get("bracing"):
            raise PhysicalDesignError("physical_design: 'bracing' is replaced by the list 'straps' with the panel stations, the screw lines and the flanges each end is fastened to (contract/BIM_EXPORT.md)")
        frames = sorted(self.columns)
        for sel in as_list(self.pd.get("straps")):
            g = lambda k: need(sel, k, "straps")
            plane, face = g("plane"), g("face")
            if plane not in ("wall", "roof") or face not in ("inside", "outside"):
                raise PhysicalDesignError("physical_design: straps.plane must be 'wall' or 'roof' and straps.face 'inside' or 'outside'")
            wall = plane == "wall"
            hosts, host = (self.columns if wall else self.rafters), self.host_of(wall)
            if not host.screwed:
                raise PhysicalDesignError("physical_design: straps cannot be screwed to an existing frame member")
            nh, n = len(hosts[frames[0]]), int(g("flanges"))
            if n > len(host.flanges):
                raise PhysicalDesignError("physical_design: straps.flanges = %d, but the member has %d flanges on that face" % (n, len(host.flanges)))
            xs, zo = floats(g("screw_x_in"), None, "straps.screw_x_in"), host.depth / 2.0 + float(g("t_in")) / 2.0
            least = float(sel.get("least_screw_offset_in") or 0.0)
            offsets = {sg: sorted(math.copysign(max(abs(v + dx), least), v + dx) for v in host.nearest(n, sg) for dx in xs) for sg in (1.0, -1.0)}
            for sg, vs in offsets.items():
                if any(min(abs(v - f) for f in host.flanges) > host.flange_width / 2.0 for v in vs):
                    raise PhysicalDesignError("physical_design: straps: a screw misses the flanges of the frame member; change screw_x_in or least_screw_offset_in")
            at = defaultdict(list)
            for hl in sel.get("host_lines") or ([1, nh] if wall else range(1, nh + 1)):
                hi = int(hl) - 1
                for bay in g("bays"):
                    fa, fb = frames[int(bay) - 1], frames[int(bay)]
                    (ha, A0, A1), (hb, B0, _b1) = hosts[fa][hi], hosts[fb][hi]
                    u, nrm = unit([q - v for v, q in zip(A0, A1)]), self._face(wall, face, A0, A1, hi)
                    for pi, panel in enumerate(g("panels"), 1):
                        s0, s1 = floats(panel, 2, "straps.panels")
                        for tag, sa, sb in (("U", s0, s1), ("D", s1, s0)):
                            Pa, Pb = comb(A0, (sa, u), (zo, nrm)), comb(B0, (sb, u), (zo, nrm))
                            ax = unit([q - v for v, q in zip(Pa, Pb)])
                            xa, xb = [(max(-v * sg for v in offsets[sg]) + float(g("end_in"))) / abs(ax[1]) for sg in (1.0, -1.0)]
                            mid = "BR:%s:H%d:B%02d:P%d%s" % (plane, hi + 1, int(bay), pi, tag)
                            self.put(mid, "strap", add(Pa, ax, -xa), add(Pb, ax, xb), self.r.flat(float(g("width_in")), float(g("t_in"))), g("material"), cross(nrm, ax), 1, g("record"), bay=int(bay),
                                     role=sel.get("role") or ("side-wall strap" if wall else "roof strap"), plane=plane, host_line=hi + 1, reference_line="strap centreline")
                            at[(ha, hi, tuple(r6(Pa)))].append((mid, "start", ax))
                            at[(hb, hi, tuple(r6(Pb)))].append((mid, "end", neg(ax)))
            for (member, hi, Q), ends in sorted(at.items()):
                self._strap_ends(sel, member, hi, list(Q), ends, wall, face, zo, offsets)

    def _face(self, wall, face, A, B, hi):
        nrm = self.wall_normal(A, B, hi) if wall else self.roof_normal(A, B, hi)
        return nrm if face == "outside" else neg(nrm)

    def _strap_ends(self, sel, member, hi, Q, ends, wall, face, zo, offsets):
        """One assembly at each point of a frame member, for one strap or for the straps of the two adjacent bays that cross there."""
        g = lambda k: need(sel, k, "straps")
        if len(ends) > 2:
            raise PhysicalDesignError("%s: more than two strap ends at one point" % member)
        wd, gauge, d = float(g("width_in")), float(g("gauge_in")), float(g("screw_d_in"))
        if gauge / 2.0 + d / 2.0 > wd / 2.0:
            raise PhysicalDesignError("physical_design: straps.gauge_in puts the screws outside the strap")
        A0, A1 = self.wp[member]
        u, nrm = unit([q - v for v, q in zip(A0, A1)]), self._face(wall, face, A0, A1, hi)
        ends = sorted(ends, key=lambda q: -q[2][1])
        xa = ends[0][2]
        ya = cross(nrm, xa)
        yv, parts, receivers, bind, each = local(Y, xa, ya), [], [], {}, 0
        flat = [(mid, local(ax, xa, ya)) for mid, _e, ax in ends]
        for k, (mid, _end, ax) in enumerate(ends, 1):
            al = local(ax, xa, ya)
            bl, tag, each = cross([0.0, 0.0, 1.0], al), "%d-" % k if len(ends) > 1 else "", 0
            for i, f in enumerate(offsets[1.0 if ax[1] > 0 else -1.0], 1):
                for j, v in enumerate((-gauge / 2.0, gauge / 2.0), 1):
                    s = (f - v * dot(bl, yv)) / dot(al, yv)
                    p = [s * al[0] + v * bl[0], s * al[1] + v * bl[1], 0.25]
                    for other, al2 in flat:                                 # a screw that meets the other strap keeps 1.5 d to its edge, or passes clear beside it
                        off = abs(dot([p[0], p[1], 0.0], cross([0.0, 0.0, 1.0], al2)))
                        if wd / 2.0 - 1.5 * d < off < wd / 2.0 + d:
                            raise PhysicalDesignError("%s: a strap screw lies %.3f in. from the edge of strap %s; change straps.gauge_in" % (member, abs(wd / 2.0 - off), other))
                    each += 1
                    parts.append(screw("scr-%s%d-%d" % (tag, i, j), g("screw_material"), p, [0.0, 0.0, -1.0], 0.75, d, role="strap to frame flange"))
            nm = "strap%d" % k if len(ends) > 1 else "strap"
            receivers.append(dict(id=nm, kind="member", axis=[[0.0, 0.0, 0.0], r6([12.0 * v for v in al])]))
            bind[nm] = mid
        hv = local(u, xa, ya)
        receivers.append(dict(id="host", kind="member", axis=[r6(comb([0.0, 0.0, -zo], (-3.0, hv))), r6(comb([0.0, 0.0, -zo], (3.0, hv)))]))
        bind["host"] = member
        n = int(g("flanges"))
        text = "%d screws through the strap into the %d nearest %s flange%s" % (each, n, face, "" if n == 1 else "s")
        if len(ends) > 1:
            text = "Straps of two adjacent bays cross over the frame member; each has %s, and the screws near the crossing hold both straps" % text
        tpl = self.r.template("STRAP-END", parts, receivers, [g("record")], text)
        level = 0 if wall and Q[2] < (A0[2] + A1[2]) / 2.0 else 1
        nm = "%s:%s" % ends[0][:2]
        jid = self.joint_at("J:" + nm, Q, level, [e[:2] for e in ends], [member])
        self.r.instance("C:" + nm, jid, tpl, Q, xa, ya, bind, [g("record")], level, family="strap end, screwed" if len(ends) == 1 else "strap ends of two bays, screwed")
