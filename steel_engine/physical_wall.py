"""One storey of one wall line with every stud, ply, track piece, screw and plate at its place (inches).

Input: the storey selections of ``physical_design.wall_lines`` and the matching set-out (``set_out.walls.<line>.<storey>``):
z_bottom, z_top, bottom_pieces, top_pieces, studs [[lo, side]], posts, splices.  ``lo`` is the lower station of a stud and
``side`` says where its web is: "lo" at that station, flanges towards +s, or "hi" at the other end, flanges towards -s.
"""
import math

try:
    from . import physical_located as PL
    from .physical_details import PhysicalDesignError, inches, need
    from .physical_located import DOWN, HEAD, TIP, UP, Connection, Frame, both_ways, beside, clip_angle, screw_row, section, thickness, tie_plates
except ImportError:
    import physical_located as PL
    from physical_details import PhysicalDesignError, inches, need
    from physical_located import DOWN, HEAD, TIP, UP, Connection, Frame, both_ways, beside, clip_angle, screw_row, section, thickness, tie_plates

SEAT = 0.75                  # stud-to-track screws: distance from the track web
CLIP = ("t_in", "leg_in", "per_leg", "gauge_in", "gauge_web_in", "width_in", "screw")


def storey_details(model, st, openings, posts):
    """Details that this storey needs, each with the fields the builder reads.  Used to list everything that is missing at once."""
    d = model.detail
    out = [(d("stud_track", dict(st.get("stud_track") or {}, record=need(st, "frame_record", "storey"))), ("screw", "per_flange"))]
    br = st.get("bridging")
    if br:
        out += [(d("bridging", br), ("levels", "block_every_in")), (d("bridging_clip", br.get("clip")), CLIP + ("leg_short_in",)), (d("bridging_block_clip", br.get("block_clip")), CLIP)]
    if openings or posts:
        out.append((d("jamb_tie", dict(st.get("jamb_tie") or {}, record=st.get("jamb_tie_record"))), ("screw", "per_ply", "t_in", "height_in", "spacing_in", "end_in")))
    for o in openings:
        out += [(header_clip(model, o), ("screw", "n", "t_in", "leg_in", "height_in")), (d("cap_track", dict(o.get("cap_track_screws") or {}, record=o["header"].get("clip_record"))), ("screw", "per_flange", "spacing_in", "end_in")),
                (d("header_track", dict(o.get("header_track_screws") or {}, record=o["header"].get("clip_record"))), ("screw", "spacing_in", "end_in"))]
        if o["kind"] == "window":
            out.append((d("sill", dict(o.get("sill") or {}, record=o.get("sill_record"))), CLIP + ("cripple_spacing_in", "per_flange")))
    ch = st.get("chord")
    if ch and st.get("segments_ft"):
        out.append((model.details.merge("chord.tie", need(ch, "tie", "chord")), ("plies", "spacing_in", "clear_ends_in", "t_in", "height_in", "per_ply", "screw")))
        if ch.get("edge_ply"):
            out.append((model.details.merge("chord.edge_ply", ch["edge_ply"]), ("spacing_in", "rows", "gauge_in", "end_in", "screw")))
    if st.get("strap"):
        out.append((model.details.merge("strap", dict(st["strap"], record=st["strap"].get("connection_record"))),
                    ("width_in", "t_in", "gusset_t_in", "filler_t_in", "cut_in", "rows", "per_row", "pitch_in", "gauge_in", "n_chord", "chord_pitch_in", "n_track", "track_rows", "track_len_in", "screw_key")))
    if st.get("sheathing"):
        out.append((model.details.merge("sheathing", st["sheathing"]), ("thickness_in", "edge_in", "field_in", "faces", "sheet_width_in", "screw_key", "material")))
    if st.get("anchor"):
        out.append((model.details.merge("anchor", st["anchor"]), ("stations", "d_in", "embed_in", "washer_in", "material")))
    return out


def header_clip(model, o):
    hd = o["header"]
    return model.detail("header_clip", dict(hd.get("clip") or {}, record=hd.get("clip_record"), n=hd.get("n_clip")))


class WallStorey(object):
    def __init__(self, model, key, line, k, st, openings):
        self.model, self.key, self.line, self.k, self.st, self.openings = model, key, line, k, st, openings
        so = need(st, "set_out", "%s storey %d" % (key, k)); self.so = so
        self.f = Frame(need(line, "direction", key), float(need(line, "pos_ft", key)) * 12.0)
        self.zb, self.zt = float(need(so, "z_bottom", key)), float(need(so, "z_top", key))
        self.level, self.id = k - 1, "W:%s:S%d" % (key, k)
        self.sec_b, self.sec_t = need(need(st, "track", key), "section", key + " track"), need(need(st, "top_track", key), "section", key + " top track")
        self.tb, self.tt = thickness(self.sec_b), thickness(self.sec_t)
        self.half = section(need(need(st, "stud", key), "section", key + " stud"))["depth"] / 2.0
        self.tags = dict(storey=k, wall_line=key)
        self.studs, self.gussets, self.gusset_cols, self.later, self.apart, self.packs = [], [], {}, [], [], {}
        self.stud_track = model.detail("stud_track", dict(st.get("stud_track") or {}, record=need(st, "frame_record", key)))
        self.bottom = [self.track("BT", "bottom_track", i, a, e, self.sec_b, self.zb + self.tb / 2.0, UP, [st["track"].get("record")]) for i, (a, e) in enumerate(need(so, "bottom_pieces", key), 1)]
        self.top = [self.track("TT", "top_track", i, a, e, self.sec_t, self.zt - self.tt / 2.0, DOWN, [st["top_track"].get("record")]) for i, (a, e) in enumerate(need(so, "top_pieces", key), 1)]
        n, more = int(self.stud_track["per_flange"]), self.stud_track.get("per_flange_jamb")
        more = ", %s into each flange of a jamb stud" % count(more).lower() if more and int(more) != n else ""
        for pieces, tag in ((self.bottom, "bottom"), (self.top, "top")):
            for m, a, e, z in pieces:
                c = Connection(model, "C:%s:studs" % m, self.f, self.f.at(a, 0.0, z), m, [st["frame_record"]], self.level, "stud to track",
                               "%s %s screw%s through each %s track flange into each flange of every stud%s" % (count(n), model.fastener(self.stud_track["screw"])["size"], "" if n == 1 else "s", tag, more), ends=[(m, "start")])
                model.held(m, c.id, "The track end is held by the stud-to-track screws of this track piece", ("end",))

    # ---- tracks and studs
    def track(self, tag, kind, i, a, e, sec, z, local_y, records):
        m = self.model.member("%s:%s%d" % (self.id, tag, i), kind, self.f.at(a, 0.0, z), self.f.at(e, 0.0, z), sec, local_y, self.level, records, role=kind.replace("_", " "), **self.tags)
        return m, a, e, z

    @staticmethod
    def piece(pieces, s):
        return next((p for p in pieces if p[1] - 0.01 <= s <= p[2] + 0.01), None)

    def stud(self, tag, lo, side, sec, role, records, kind="stud", z0=None, z1=None, bottom=True, top=True):
        model, f, q = self.model, self.f, section(sec)
        t, b = q["t"], q["flange"]
        sign = 1.0 if side == "lo" else -1.0
        web = lo + t / 2.0 if side == "lo" else lo + b - t / 2.0
        z0 = self.zb + self.tb if z0 is None else z0
        if z1 is None:                                   # a stud below a splice plate of the top track is shorter by the plate
            z1 = self.zt - self.tt - next((float(p["section"][1]) for p in self.so.get("splices", []) if p["s0"] < lo + b and lo < p["s1"]), 0.0)
        m = model.member("%s:%s" % (self.id, tag), kind, f.at(web, 0.0, z0), f.at(web, 0.0, z1), sec, [sign * x for x in f.u], self.level, records, role=role, **self.tags)
        v = dict(id=m, lo=lo, hi=lo + b, side=side, web=web, t=t, sec=sec, z0=z0, z1=z1, role=role, kind=kind)
        self.studs.append(v)
        n = int(self.stud_track.get("per_flange_jamb") if role in ("jack stud", "king stud") and self.stud_track.get("per_flange_jamb") else self.stud_track["per_flange"]) if kind == "stud" else 1
        for wanted, pieces, z, tk, end in ((bottom, self.bottom, self.zb + self.tb + SEAT, self.tb, "start"), (top, self.top, self.zt - self.tt - SEAT, self.tt, "end")):
            if not wanted:
                continue
            p = self.piece(pieces, lo + b / 2.0)
            if p is None:
                raise PhysicalDesignError("physical_design: %s storey %d: no %s track below or above the stud at %.2f in." % (self.key, self.k, "bottom" if end == "start" else "top", lo))
            c = model.connections["C:%s:studs" % p[0]]
            model.held(m, c.id, "Stud end seated in the track and held by the stud-to-track screws", (end,))
            for face in (1.0, -1.0):
                for ds in [0.0] if n == 1 else screw_row(float(self.stud_track["gauge_in"]), n):
                    self.track_screw(c, lo + b / 2.0 + ds, face, z, tk, end)
        return v

    def track_screw(self, c, s, face, z, tk, end):
        if any(p < s < q for p, q in self.st.get("tie_spots" if end == "end" else "tie_spots_bottom", [])):
            return                                       # the screws of a tie strap hold this flange
        for g in self.gussets:                           # clear of the end of a gusset plate
            if g[2] == end:
                for x, d in ((g[0], -1.0), (g[1], 1.0)):
                    if abs(s - x) < 0.3:
                        s = x + d * 0.3 if abs(x + d * 0.3 - s) < 0.5 else x - d * 0.4
        g = next((g for g in self.gussets if g[0] - 0.1 < s < g[1] + 0.1 and g[2] == end), None)
        if g and any(abs(x - s) < 0.62 for x in g[3]):
            return                                       # the gusset-to-track screws hold this flange
        x = g[4] if g else 0.0
        c.screw(s, face * (self.half + tk + x + HEAD), z, [0.0, -face, 0.0], HEAD + tk + x + TIP, self.stud_track["screw"], "stud to track", 0.95, 3)

    # ---- chord packs
    def pack(self, i, a, e, end):
        """Plies of one end of a braced or sheathed segment, set out from its end: [[offset, side, section], ...]."""
        model, f, ch = self.model, self.f, self.st["chord"]
        plies = []
        for j, (off, side, sec) in enumerate(need(ch, "plies", "chord"), 1):
            b = section(sec)["flange"]
            lo, sd = (a + off, side) if end == "A" else (e - off - b, "hi" if side == "lo" else "lo")
            plies.append(self.stud("P%d%s:C%d" % (i, end, j), lo, sd, sec, "chord stud", [ch["record"]]))
        for p, q in zip(sorted(plies, key=lambda v: v["lo"]), sorted(plies, key=lambda v: v["lo"])[1:]):
            if q["lo"] < p["hi"] - 1e-3:
                raise PhysicalDesignError("physical_design: %s storey %d: chord plies %s and %s overlap" % (self.key, self.k, p["id"], q["id"]))
        tie = model.details.merge("chord.tie", ch["tie"])
        h0, h1 = self.zb + self.tb, self.zt - self.tt
        tied = [plies[j] for j in tie["plies"]]
        c = Connection(model, "C:%s:P%d%s:pack" % (self.id, i, end), f, f.at(plies[0]["web"], 0.0, h0 + 6.0), plies[0]["id"], [tie["record"], (ch.get("edge_ply") or {}).get("record")], self.level, "chord pack", tie["basis"], also=[v["id"] for v in plies[1:]])
        if ch.get("edge_ply"):
            self.edge_ply(c, plies, 1.0 if end == "A" else -1.0, h0, h1)
        s0, s1 = min(v["lo"] for v in tied) + 0.1, max(v["hi"] for v in tied) - 0.1
        for z in PL.spread(h0 + float(tie["clear_ends_in"]), h1 - float(tie["clear_ends_in"]), float(tie["spacing_in"])):
            tie_plates(c, s0, s1, z, tied, tie, self.half, "plies")
        return plies

    def edge_ply(self, c, plies, d, h0, h1):
        """Screws through the webs of the outer ply and the next one.  The two webs must touch."""
        e = self.model.details.merge("chord.edge_ply", self.st["chord"]["edge_ply"])
        v, w = plies[0], plies[1]
        gap = abs(w["web"] - v["web"]) - (v["t"] + w["t"]) / 2.0
        if gap > 0.03:
            raise PhysicalDesignError("physical_design: %s storey %d: the webs of the edge ply and the next ply stand %.2f in. apart, no screw can join them" % (self.key, self.k, gap))
        bridged = [self.zb + (self.zt - self.zb) * q + 0.7 for q in (self.st.get("bridging") or {}).get("levels", [])]
        for z in PL.spread(h0 + float(e["end_in"]), h1 - float(e["end_in"]), float(e["spacing_in"])):
            near = [q for q in bridged if abs(z - q) < 1.6]
            if near:
                z = near[0] + (1.7 if z >= near[0] else -1.7)
            for y in screw_row(float(e["gauge_in"]), int(e["rows"])):
                c.screw(v["web"] - d * (v["t"] / 2.0 + HEAD), y, z, [d, 0.0, 0.0], HEAD + v["t"] + w["t"] + 0.25, e["screw"], "edge ply to pack", 1.6, 3)

    # ---- strap X bracing: gusset, filler and strap lie on each other in layers
    def straps(self, i, a, e, number):
        model, f, st = self.model, self.f, self.st
        sp = model.details.merge("strap", dict(st["strap"], record=st["strap"].get("connection_record")))
        W, t, tg, tf, key = (sp[x] for x in ("width_in", "t_in", "gusset_t_in", "filler_t_in", "screw_key"))
        off = float(need(need(st, "rod", self.key), "offset_in", "rod"))           # workpoint at the tie-down rod
        h, run = self.zt - self.zb, e - a - 2.0 * off
        length = math.hypot(run, h); cx, cz = run / length, h / length
        back, rows, per, pitch, tk = float(sp["cut_in"]), int(sp["rows"]), int(sp["per_row"]), float(sp["pitch_in"]), self.tb
        lateral = screw_row(float(sp["gauge_in"]) * (per - 1), per)
        along = [back + pitch / 2.0 + pitch * j for j in range(rows)]
        w_gusset = self.half + tk; w_strap = w_gusset + tg + t / 2.0
        plies = [[o, o + section(sec)["flange"]] for o, _side, sec in st["chord"]["plies"]]
        g0 = plies[0][0]; end_al = back + rows * pitch
        g_len = max(off + end_al * cx + W / 2.0 * cz + 0.6, float(sp["track_len_in"])) - g0
        g_high = end_al * cz + W / 2.0 * cx + 0.6
        cols = [x for p, q in plies for x in (p + 0.32 * (q - p), p + 0.68 * (q - p))]
        cp, nc = float(sp["chord_pitch_in"]), int(sp["n_chord"])
        filler_rows = int(math.ceil(nc / float(len(cols))))
        f_high = g_high + 0.6 + (filler_rows - 1) * cp + 0.6
        f_low = section(self.sec_b)["flange"] + 0.05
        free = {}                                        # gusset-to-ply screws stay clear of the strap
        for x in cols:
            for q in range(int((g_high - 3.2 - 0.5) / cp) + 1):
                z = 3.2 + q * cp
                if not (((x - off) * cx + z * cz) > back - 0.5 and abs(-(x - off) * cz + z * cx) < W / 2.0 + 0.4):
                    free.setdefault(x, []).append(z)
        on_chord, q = [], 0
        while len(on_chord) < nc:
            row = [(x, free[x][q]) for x in sorted(free) if q < len(free[x])]; q += 1
            if not row:
                raise PhysicalDesignError("physical_design: %s storey %d: %d gusset-to-chord screws at %g in. do not fit on the gusset plate" % (self.key, self.k, nc, cp))
            on_chord += row[:nc - len(on_chord)]
        track_rows = int(sp["track_rows"]); more = int(sp["n_track"]) // track_rows - len(cols)
        x0, x1 = plies[-1][1] + 0.7, g0 + g_len - 0.6
        own = [x0 + (x1 - x0) * j / (more - 1) for j in range(more)] if more > 1 else [(x0 + x1) / 2.0] * max(0, more)
        bs = section(st["stud"]["section"])["flange"]
        for end in "AB":                                 # a column moves onto the flange of a stud inside the gusset length
            here = list(own)
            for lo, _side in self.so["studs"]:
                sx = lo + bs / 2.0 - a if end == "A" else e - lo - bs / 2.0
                if here and x0 - 0.3 < sx < x1 + 0.2:
                    here[min(range(len(here)), key=lambda y: abs(here[y] - sx))] = sx
            for lev in ("start", "end"):
                self.gussets.append((a + g0 if end == "A" else e - g0 - g_len, a + g0 + g_len if end == "A" else e - g0, lev, [a + x if end == "A" else e - x for x in cols + here], tg))
            self.gusset_cols[(i, end)] = cols + here
        if any(z < f_low + 0.4 or z > f_high - 0.4 for z in (al * cz + la * cx for al in along for la in lateral)):
            raise PhysicalDesignError("physical_design: %s storey %d: strap screws stand too close to an edge of the filler plate" % (self.key, self.k))
        ids = []

        def record():
            for face, name in ((1.0, "+"), (-1.0, "-")):
                for tag, ends in (("U", (("A", 1), ("B", -1))), ("D", (("A", -1), ("B", 1)))):
                    P = [(a + off + back * cx if end == "A" else e - off - back * cx, self.zb + back * cz if up > 0 else self.zt - back * cz, end, up) for end, up in ends]
                    A, B = f.at(P[0][0], face * w_strap, P[0][1]), f.at(P[1][0], face * w_strap, P[1][1])
                    d = math.dist(A, B); ax = [(B[j] - A[j]) / d for j in range(3)]; n = f.n
                    across = [n[1] * ax[2] - n[2] * ax[1], n[2] * ax[0] - n[0] * ax[2], n[0] * ax[1] - n[1] * ax[0]]
                    m = model.member("B:%s:S%d:G%d:%s%s" % (self.key, self.k, i, name, tag), "strap", A, B, ("flat", W, t), across, self.level, [st["strap"]["record"]], role="tension strap", face=name, segment=i, **self.tags)
                    ids.append(m)
                    for (_s, _z, end, up), which, point in zip(P, ("start", "end"), (A, B)):
                        self.strap_end(m, which, point, i, a, e, end, up, face, dict(sp=sp, plies=plies, cols=cols, on_chord=on_chord, along=along, lateral=lateral, off=off, cx=cx, cz=cz, g0=g0, g_len=g_len,
                                                                                     g_high=g_high, f_low=f_low, f_high=f_high, filler_rows=filler_rows, nc=nc, cp=cp, track_rows=track_rows, tk=tk, w_gusset=w_gusset, key=key))
        self.later.append(record)
        self.replaces(number, ids, "Braced panel recorded as located tension straps on both faces with their gusset connections")

    def strap_end(self, m, which, point, i, a, e, end, up, face, g):
        model, f, sp = self.model, self.f, g["sp"]
        t, tg, tf, tk, key = float(sp["t_in"]), float(sp["gusset_t_in"]), float(sp["filler_t_in"]), g["tk"], g["key"]
        sx, org = (1.0, a) if end == "A" else (-1.0, e)
        X = lambda v: org + sx * v
        Zz = lambda v: self.zb + v if up > 0 else self.zt - v
        track = self.piece(self.bottom if up > 0 else self.top, X(8.0))
        c = Connection(model, "C:%s:%s" % (m, which[0].upper()), f, point, m, [sp["connection_record"], self.st["strap"]["record"]], self.level, "strap end", sp["basis"], ends=[(m, which)], also=[track[0]] + [v["id"] for v in self.packs[(i, end)]])
        lo, hi = sorted((X(g["g0"]), X(g["g0"] + g["g_len"])))
        model.passes(c.id, [v["id"] for v in self.studs if v["id"] not in c.also and v["lo"] < hi and v["hi"] > lo and v["kind"] == "stud"])
        w0, inward, plate = g["w_gusset"], [0.0, -face, 0.0], model.material("plate_strap")
        c.box("gusset_plate", X(g["g0"]), X(g["g0"] + g["g_len"]), face * w0, face * (w0 + tg), Zz(0.0), Zz(g["g_high"]), "strap gusset plate", plate, thickness_in=tg)
        c.box("filler_plate", X(g["plies"][0][0]), X(g["g0"] + g["g_len"]), face * self.half, face * (self.half + tf), Zz(g["f_low"]), Zz(g["f_high"]), "filler plate behind the gusset, over the chord plies", plate, thickness_in=tf)
        for al in g["along"]:
            for la in g["lateral"]:
                c.screw(X(g["off"] + al * g["cx"] - la * g["cz"]), face * (w0 + tg + t + HEAD), Zz(al * g["cz"] + la * g["cx"]), inward, HEAD + t + tg + 0.25, key, "strap to gusset plate", 0.0, 0)
        for x, z in g["on_chord"]:
            c.screw(X(x), face * (w0 + tg + HEAD), Zz(z), inward, HEAD + tg + tf + 0.4, key, "gusset plate through filler to chord ply", 0.0, 0)
        for x, y in [(x, y) for y in range(g["filler_rows"]) for x in g["cols"]][:g["nc"]]:
            c.screw(X(x), face * (self.half + tf + HEAD), Zz(g["g_high"] + 0.6 + y * g["cp"]), inward, HEAD + tf + 0.4, key, "filler plate to chord ply", 0.0, 0)
        for x in self.gusset_cols[(i, end)]:
            for r in range(g["track_rows"]):
                c.screw(X(x), face * (w0 + tg + HEAD), Zz(0.8 + r), inward, HEAD + tg + tk + TIP, key, "gusset plate to track", 0.0, 0)

    def replaces(self, number, ids, basis):
        line = need(self.line, "analysis_line", self.key)
        self.model.r.decl["candidate_panel_replacements"].append(dict(candidate_id="cfs:wall:%s:story:%d:segment:%d" % (line, self.k, number), entity_ids=ids, basis=basis))

    # ---- sheathed panel
    def sheathing(self, i, a, e, number):
        model, f = self.model, self.f
        sh = model.details.merge("sheathing", self.st["sheathing"])
        t, edge, field, tk, high = float(sh["thickness_in"]), float(sh["edge_in"]), float(sh["field_in"]), self.tb, self.zt - self.zb
        sheet, spread, ids = float(sh["sheet_width_in"]), PL.spread, []
        joints = [j for j in (sheet * q for q in range(1, int((e - a) // sheet) + 1)) if j < e - a - 6.0]
        pts = [(x, z) for z in (0.9, high - 0.9) for x in spread(1.0, e - a - 1.0, edge)] + [(x, z) for x in (1.0, e - a - 1.0) for z in spread(0.9 + edge, high - 0.9 - edge, edge)]
        for j in joints:                                 # one row on each sheet, staggered
            pts += [(j - 0.45, z) for z in spread(0.9 + edge, high - 0.9 - edge, edge)] + [(j + 0.45, z) for z in spread(0.9 + edge / 2.0, high - 0.9 - edge / 2.0, edge)]
        for v in self.studs:
            m = (v["lo"] + v["hi"]) / 2.0 - a
            if v["role"] != "chord stud" and 0 < m < e - a and all(abs(m - j) > 2 for j in joints):
                pts += [(m, z) for z in spread(0.9 + field, high - 0.9 - field, field)]
        ties = self.st.get("tie_spots", [])
        pts = [(x, z) for x, z in sorted({(round(x, 3), round(z, 3)) for x, z in pts}) if not any(p - 0.3 < a + x < q + 0.3 and z > high - float(self.st["tie_depth_in"]) for p, q in ties)]
        low, top = self.piece(self.bottom, (a + e) / 2.0), self.piece(self.top, (a + e) / 2.0)
        for face, name in ((1.0, "+"), (-1.0, "-"))[:int(sh["faces"])]:
            off, pid = face * (self.half + tk + t / 2.0), "P:%s:S%d:G%d:%s" % (self.key, self.k, i, name)
            ring = [[round(v, 6) for v in f.at(x, off, z)] for x, z in ((a, self.zb), (e, self.zb), (e, self.zt), (a, self.zt))]
            model.r.m.panel(pid, "wall_sheathing", ring, t, sh["material"], level=self.level, face=name, design_record_ids=model.r.link([sh["record"]]), segment=i, sheets=sh.get("sheets"), fastener_schedule=sh.get("schedule"), **self.tags)
            ids.append(pid)
            c = Connection(model, "C:" + pid, f, f.at(a + 24.0, 0.0, low[3]), low[0], [sh["record"]], self.level, "sheathing screws", sh["basis"], also=[top[0]] + [v["id"] for v in self.studs if a - 0.1 <= v["lo"] <= e])
            c.panel = pid
            for x, z in pts:
                c.screw(a + x, face * (self.half + tk + t + HEAD), self.zb + z, [0.0, -face, 0.0], HEAD + t + tk + 0.45, sh["screw_key"], "sheathing to framing", 0.45, 1)
        self.replaces(number, ids, "Sheathed panel recorded as located sheathing with its screws")

    # ---- openings
    def jamb(self, name, edge, side, jack, king, section, record, jack_top=None):
        """Studs beside an opening edge; side -1 lies before the edge, +1 after it.  Without jack_top all plies are full-height posts."""
        model, b = self.model, PL.section(section)["flange"]
        plies = []
        for j in range(jack + king):
            lo = edge - (j + 1) * b if side < 0 else edge + j * b
            short = jack_top is not None and j < jack
            plies.append(self.stud("%s:%s%d" % (name, "J" if short else "K", j + 1), lo, "hi" if side < 0 else "lo", section, "jack stud" if short else "king stud" if jack_top is not None else "post under a jamb",
                                   [record], z1=jack_top if short else None, top=not short))
        tie = model.detail("jamb_tie", dict(self.st.get("jamb_tie") or {}, record=self.st.get("jamb_tie_record")))
        c = Connection(model, "C:%s:%s:ties" % (self.id, name), self.f, self.f.at(plies[0]["web"], 0.0, self.zb + 12.0), plies[0]["id"], [tie["record"]], self.level, "jamb ties",
                       "%g mil x %g in. tie plates on both faces of the jamb studs at %g in., %s %s screw%s in each stud" % (mils(tie["t_in"]), tie["height_in"], tie["spacing_in"], count(tie["per_ply"]).lower(), model.fastener(tie["screw"])["size"], "" if int(tie["per_ply"]) == 1 else "s"),
                       also=[v["id"] for v in plies[1:]])
        s0, s1 = min(v["lo"] for v in plies), max(v["hi"] for v in plies)
        for z in PL.spread(self.zb + float(tie["end_in"]), (jack_top or self.zt - self.tt) - float(tie["end_in"]), float(tie["spacing_in"])):
            tie_plates(c, s0 + 0.05, s1 - 0.05, z, plies, tie, self.half, "jamb studs", 0.5, 3)
        self.apart.append((s0, s1))
        return plies

    def opening(self, o):
        model, f, hd, jm = self.model, self.f, o["header"], o["jamb"]
        q = section(need(hd, "section", "header")); t, d = q["t"], q["depth"]
        a, e = float(o["start_ft"]) * 12.0, (float(o["start_ft"]) + float(o["width_ft"])) * 12.0
        name, z_top = o["id"].split(":")[-1], self.zt - self.tt
        zc, tc = z_top - d / 2.0, thickness(need(o, "cap_track", "opening"))
        z_jack, b = z_top - d - tc, section(jm["section"])["flange"]
        jambs = {sd: self.jamb("%s%s" % (name, "L" if sd < 0 else "R"), edge, sd, int(jm["n_jack"]), int(jm["n_king"]), jm["section"], jm["record"], z_jack) for sd, edge in ((-1, a), (1, e))}
        self.apart.append((min(v["lo"] for v in jambs[-1]), max(v["hi"] for v in jambs[1])))
        s0, s1 = a - int(jm["n_jack"]) * b, e + int(jm["n_jack"]) * b
        plies = [model.member("%s:%s:H%d" % (self.id, name, i), "header", f.at(s0, g * t / 2.0, zc), f.at(s1, g * t / 2.0, zc), hd["section"], [g * x for x in f.n], self.level, [hd["record"]], role="header ply", **self.tags) for i, g in enumerate((1.0, -1.0), 1)]
        cap = model.member("%s:%s:CT" % (self.id, name), "cap_track", f.at(s0, 0.0, z_jack + tc / 2.0), f.at(s1, 0.0, z_jack + tc / 2.0), o["cap_track"], DOWN, self.level, [hd["clip_record"]], role="cap track under the header", **self.tags)
        for end, s, sx, group in (("start", s0, 1.0, jambs[-1]), ("end", s1, -1.0, jambs[1])):
            self.header_end(o, name, end, s, sx, group, plies, cap, zc, z_jack, z_top, tc, t, (s1 - s0) / 2.0)
        window = o["kind"] == "window"
        z_sill = self.zb + float(o["sill_in"]) if window else self.zb
        if window:
            self.sill(o, name, a, e, z_sill, jambs)
        model.r.m.opening("O:%s:S%d:%s" % (self.key, self.k, name), plies[0], [[round(v, 6) for v in f.at(x, 0.0, z)] for x, z in ((a, z_sill), (e, z_sill), (e, z_jack), (a, z_jack))], level=self.level, kind=o["kind"],
                          design_record_ids=model.r.link([hd["record"]]), **self.tags)

    def header_end(self, o, name, end, s, sx, group, plies, cap, zc, z_jack, z_top, tc, t, half):
        model, f, hd, jm = self.model, self.f, o["header"], o["jamb"]
        cl, jack = header_clip(model, o), int(jm["n_jack"])
        ct = model.detail("cap_track", dict(o.get("cap_track_screws") or {}, record=hd["clip_record"]))
        ht = model.detail("header_track", dict(o.get("header_track_screws") or {}, record=hd["clip_record"]))
        n, tcl, leg, high, tj, side = int(cl["n"]) // 2, float(cl["t_in"]), float(cl["leg_in"]), float(cl["height_in"]) / 2.0, thickness(jm["section"]), "L" if sx > 0 else "R"
        c = Connection(model, "C:%s:%s:H%s" % (self.id, name, side), f, f.at(s, t / 2.0, zc), plies[0], [hd["clip_record"]], self.level, "header to jamb",
                       "Header on the jack studs with a cap track; %g mil clip angle on each side of the header to the king stud, %d %s screws in each leg pair" % (mils(tcl), int(cl["n"]), model.fastener(cl["screw"])["size"]),
                       ends=[(plies[0], end)], also=[plies[1], cap, self.piece(self.top, s + sx * half)[0]] + [v["id"] for v in group[jack:]])
        model.held(plies[1], c.id, "Second header ply held by the clip angles and screws at this jamb", (end,))
        cj = Connection(model, "C:%s:%s:J%s" % (self.id, name, side), f, f.at(s, 0.0, z_jack + tc / 2.0), cap, [jm["record"]], self.level, "cap track on jack studs",
                        "Cap track seated on the jack studs, %s %s screw%s in each flange of every jack stud" % (count(ct["per_flange"]).lower(), model.fastener(ct["screw"])["size"], "" if int(ct["per_flange"]) == 1 else "s"), ends=[(cap, end)], also=[v["id"] for v in group[:jack]])
        m = model.material("clip")
        for i, g in enumerate((1.0, -1.0)):
            c.box("clip_angle", s, s + sx * leg, g * t, g * (t + tcl), zc - high, zc + high, "header clip angle, leg on the header", m, leg=1)
            c.box("clip_angle", s, s + sx * tcl, g * (t + tcl), g * (t + leg), zc - high, zc + high, "header clip angle, leg on the king stud", m, leg=2)
            for j in range(n):
                z = zc + (2.0 * j / (n - 1) - 1.0) * (high - 0.5) if n > 1 else zc
                c.screw(s + sx * (0.4 + 0.35 * i) * leg, g * (t + tcl + HEAD), z, [0.0, -g, 0.0], HEAD + tcl + 2.0 * t + 0.1, cl["screw"], "clip angle to header webs", 0.7, 3)
                c.screw(s + sx * (tcl + HEAD), g * (t + (0.4 if j % 2 else 0.7) * leg), z, [-sx, 0.0, 0.0], HEAD + tcl + tj + 0.3, cl["screw"], "clip angle to king stud", 0.7, 3)
        half_w = section(jm["section"])["depth"] / 2.0
        for v in group[:jack]:
            for face in (1.0, -1.0):
                for ds in screw_row(float(ct["gauge_in"]) if int(ct["per_flange"]) > 1 else 0.0, int(ct["per_flange"])):
                    cj.screw((v["lo"] + v["hi"]) / 2.0 + ds, face * (half_w + tc + HEAD), z_jack - SEAT, [0.0, -face, 0.0], HEAD + tc + TIP, ct["screw"], "cap track to jack stud", 0.6, 4)
            model.held(v["id"], cj.id, "Jack stud top seated in the cap track below the header and screwed to it", ("end",))
        clear = o.get("keep_clear", [])
        for what, w, z, length in ((ct, 1.2, z_jack - HEAD, HEAD + tc + t + 0.3), (ht, 0.7, z_top - t - HEAD, HEAD + t + self.tt + float(o.get("above_in", 0.0)) + 0.015)):
            end_in, middle = float(what["end_in"]), s + sx * half
            for x in PL.spread(middle - half + end_in, middle + half - end_in, float(what["spacing_in"])):
                if (x > middle + 1e-6) == (sx > 0) or abs(x - middle) <= 1e-6 and sx < 0:
                    continue                             # each end of the header takes the screws of its half
                x = beside(x, both_ways(0.4, 6), lambda q: not any(p < q < r for p, r in clear))
                for g in (1.0, -1.0):
                    c.screw(x, g * w, z, UP, length, what["screw"], "cap track to header flange" if what is ct else "header flange to top track", 2.2, 5)

    def sill(self, o, name, a, e, z, jambs):
        model, f = self.model, self.f
        d = model.detail("sill", dict(o.get("sill") or {}, record=o["sill_record"]))
        ts, tcl, leg, half = thickness(o["sill_track"]), float(d["t_in"]), float(d["leg_in"]), float(d["width_in"]) / 2.0
        track = model.member("%s:%s:ST" % (self.id, name), "sill_track", f.at(a, 0.0, z - ts / 2.0), f.at(e, 0.0, z - ts / 2.0), o["sill_track"], DOWN, self.level, [o["sill_record"]], role="window sill track", **self.tags)
        made, m, size = [], model.material("clip"), model.fastener(d["screw"])["size"]
        for end, s, sx, group in (("start", a, 1.0, jambs[-1]), ("end", e, -1.0, jambs[1])):
            c = Connection(model, "C:%s:%s:S%s" % (self.id, name, "L" if sx > 0 else "R"), f, f.at(s, 0.0, z - ts / 2.0), track, [o["sill_record"]], self.level, "window sill",
                           "%g mil clip angle below the sill track with %d %s screws to the jack stud and %d to the sill track; %d %s screw in each track flange at the cripple studs" % (mils(tcl), int(d["per_leg"]), size, int(d["per_leg"]), int(d["per_flange"]), size), ends=[(track, end)], also=[group[0]["id"]])
            made.append(c)
            c.box("clip_angle", s, s + sx * leg, -half, half, z - ts - tcl, z - ts, "sill clip angle, leg on the sill track", m, leg=1)
            c.box("clip_angle", s, s + sx * tcl, -half, half, z - ts - leg, z - ts - tcl, "sill clip angle, leg on the jack stud", m, leg=2)
            for y in screw_row(float(d["gauge_in"]), int(d["per_leg"])):
                c.screw(s + sx * 0.6 * leg, y, z + HEAD, DOWN, HEAD + ts + tcl + 0.3, d["screw"], "sill track to clip angle", 0.0, 0)
            for y in screw_row(float(d["gauge_web_in"]), int(d["per_leg"])):
                c.screw(s + sx * (HEAD + tcl), y, z - ts - 0.6 * leg, [-sx, 0.0, 0.0], HEAD + tcl + thickness(o["jamb"]["section"]) + 0.3, d["screw"], "clip angle to jack stud", 0.7, 3)
        b = section(o["cripple"])["flange"]; n = max(2, int(math.ceil((e - a) / float(d["cripple_spacing_in"]))))
        for j in range(1, n):
            lo = a + (e - a) * j / n - b / 2.0
            v = self.stud("%s:CR%d" % (name, j), lo, "lo", o["cripple"], "cripple stud below the sill", [o["sill_record"]], kind="cripple_stud", z1=z - ts, top=False)
            made[0].hold(v["id"])
            model.held(v["id"], made[0].id, "Cripple stud top seated in the sill track and screwed to it", ("end",))
            for face in (1.0, -1.0):
                made[0].screw(lo + b / 2.0, face * (self.half + ts + HEAD), z - ts - SEAT, [0.0, -face, 0.0], HEAD + ts + TIP, d["screw"], "sill track to cripple stud", 2.2, 5)

    # ---- bridging rows
    def bridging(self):
        """Channel through the webs of all studs between two hard points, clipped to every stud, with blocks at the given distance."""
        br = self.model.detail("bridging", self.st["bridging"])
        studs = sorted((v for v in self.studs if not v["role"].startswith("cripple")), key=lambda v: v["lo"])
        gaps = [(p[2], q[1]) for p, q in zip(self.top, self.top[1:]) if q[1] - p[2] > 1.0]
        runs = [[]]
        for v, nx in zip(studs, studs[1:] + [None]):
            runs[-1].append(v)
            if nx is None:
                break
            in_pack = v["role"] == nx["role"] == "chord stud" and any(s0 - 0.1 <= v["lo"] and nx["hi"] <= s1 + 0.1 for s0, s1 in self.pack_zones)
            in_jamb = any(p <= v["lo"] + 0.1 and nx["hi"] - 0.1 <= q for p, q in self.apart)
            if in_pack or in_jamb or any(v["hi"] <= p + 0.1 and nx["lo"] >= q - 0.1 for p, q in gaps):
                runs.append([])
        number = 0
        for run in runs:
            twins = {"A": [], "B": []}                   # a stud web to web with the end stud shares its clip; the screws pass both webs
            while len(run) > 2 and abs(run[1]["web"] - run[0]["web"]) < 0.5:
                twins["A"].append(run[0]); run = run[1:]
            while len(run) > 2 and abs(run[-1]["web"] - run[-2]["web"]) < 0.5:
                twins["B"].append(run[-1]); run = run[:-1]
            if len(run) < 2:
                continue
            A, B = run[0], run[-1]
            s0 = A["lo"] + A["t"] if A["side"] == "lo" else A["hi"]
            s1 = B["lo"] if B["side"] == "lo" else B["hi"] - B["t"]
            if s1 - s0 < 3.4:
                continue
            number += 1
            for row, part in enumerate(br["levels"], 1):
                self.bridging_row(br, run, twins, studs, s0, s1, number, row, self.zb + (self.zt - self.zb) * part)

    def bridging_row(self, br, run, twins, studs, s0, s1, number, row, z):
        model, f, A, B = self.model, self.f, run[0], run[-1]
        clip, block_clip = model.detail("bridging_clip", br.get("clip")), model.detail("bridging_block_clip", br.get("block_clip"))
        tz, half = thickness(br["section"]), float(clip["width_in"]) / 2.0
        legs = (float(clip["leg_in"]), float(clip["leg_short_in"]))
        m = model.member("%s:BR%d-%d" % (self.id, number, row), "bridging", f.at(s0, 0.0, z), f.at(s1, 0.0, z), br["section"], DOWN, self.level, [br["record"]], role="stud bridging channel", **self.tags)
        c = Connection(model, "C:" + m, f, f.at(s0, 0.0, z), m, [br["record"]], self.level, "stud bridging", br["basis"], ends=[(m, "start")], also=[v["id"] for v in run])
        model.held(m, c.id, "Bridging end clipped to the last stud of the run", ("end",))
        c.hold(*[v["id"] for side in twins.values() for v in side])
        c.hold(*[v["id"] for v in studs for u in (A, B) if v is not u and abs(v["web"] - u["web"]) < 0.3])
        beyond = {id(e): max([abs(v["web"] - e["web"]) for v in twins[k]] or [0.0]) for k, e in (("A", A), ("B", B))}
        taken = [(v["id"], v["lo"], v["hi"]) for v in studs]
        webs = [(v["id"], v["web"] - v["t"] / 2.0 - 0.01, v["web"] + v["t"] / 2.0 + 0.01) for v in studs]
        hits = lambda table, own, p, q: any(o != own and u < max(p, q) and w > min(p, q) for o, u, w in table)
        last = -1e9
        for j, v in enumerate(run):
            if v is A or v is B:
                x, sx = (s0, 1.0) if v is A else (s1, -1.0)
                leg = next((g for g in legs if not hits(taken, v["id"], x, x + sx * g)), legs[-1])
            else:
                out = -1.0 if v["side"] == "lo" else 1.0           # on the smooth side of the web first, then inside the flanges
                options = [(v["web"] + out * v["t"] / 2.0, out, g, 0.0) for g in legs] + [(v["web"] - out * v["t"] / 2.0, -out, g, v["t"] + 0.22) for g in legs]
                free = [q for q in options if not hits(taken, v["id"], q[0], q[0] + q[1] * q[2]) and not (q[3] and hits(webs, v["id"], q[0], q[0] - q[1] * q[3])) and s0 + 0.02 < q[0] + q[1] * q[2] < s1 - 0.02]
                x, sx, leg = (free[0] if free else options[1])[:3]
            taken.append((None, min(x, x + sx * leg) - 0.02, max(x, x + sx * leg) + 0.02))
            clip_angle(c, x, sx, z + tz / 2.0, half, clip, tz, v["t"], "bridging channel", "stud web", leg=leg, more=beyond.get(id(v), 0.0))
            nx = run[j + 1] if j + 1 < len(run) else None
            plain = nx and v["role"] == nx["role"] == "stud" and v["side"] == nx["side"] == "lo" and nx["lo"] - v["lo"] > 9.0
            if plain and br.get("block") and v["lo"] - last >= float(br["block_every_in"]) - (nx["lo"] - v["lo"]) - 1.0:
                last = v["lo"]; self.block(c, m, j, v, nx, z + 2.6, br, block_clip)

    def block(self, c, m, j, v, nx, z, br, clip):
        model, f, t = self.model, self.f, thickness(br["block"])
        p0, p1 = v["web"] + v["t"] / 2.0, nx["web"] - nx["t"] / 2.0
        k = model.member("%s:K%d" % (m, j), "bridging_block", f.at(p0, 0.0, z), f.at(p1, 0.0, z), br["block"], UP, self.level, [br["record"]], role="block at the bridging", **self.tags)
        c.hold(k); model.held(k, c.id, "Block end clipped to the stud web")
        half = float(clip["width_in"]) / 2.0
        clip_angle(c, p0, 1.0, z + t / 2.0, half, clip, t, v["t"], "block", "stud web")
        clip_angle(c, p1, -1.0, z + t / 2.0, half, clip, t, nx["t"], "block", "stud web")

    # ---- base anchors and splices
    def anchors(self):
        model, f = self.model, self.f
        an = model.details.merge("anchor", self.st["anchor"])
        d, (wa, wb, wt) = float(an["d_in"]), [float(v) for v in an["washer_in"]]
        off = [x for x in an["stations"] if not any(a < x < e for _m, a, e, _z in self.bottom)]
        if off:
            raise PhysicalDesignError("physical_design: %s: anchor stations %s are not on a piece of the bottom track" % (self.id, ", ".join("%g" % x for x in off)))
        for m, a, e, z in self.bottom:
            xs = [x for x in an["stations"] if a < x < e]
            if not xs:
                continue
            c = Connection(model, "C:%s:anchors" % m, f, f.at(xs[0], 0.0, z), m, [an["record"]], self.level, "base anchors", an["basis"])
            c.foundation = True
            z0 = self.zb + self.tb
            for x in xs:
                c.cylinder("anchor_rod", x, 0.0, self.zb - float(an["embed_in"]), UP, float(an["embed_in"]) + self.tb + wt + 1.0 * d + 0.4, d / 2.0, "track anchor rod", an["material"], diameter_in=d, size=inches(d))
                c.washer(x, 0.0, z0, wa, wb, wt, "plate washer", model.material("plate"))
                c.cylinder("nut", x, 0.0, z0 + wt, UP, d, 0.8 * d, "hex nut", model.material("nut"))

    def splices(self):
        model, f = self.model, self.f
        for i, sp in enumerate(self.so.get("splices", []), 1):          # plate below the web of the top track
            w, t = [float(v) for v in need(sp, "section", "track splice")]; z = self.zt - self.tt - t / 2.0
            m = model.member("%s:SP%d" % (self.id, i), "track_splice", f.at(sp["s0"], 0.0, z), f.at(sp["s1"], 0.0, z), ("flat", w, t), f.n, self.level, [need(sp, "record", "track splice")], material=sp.get("material") or model.material("plate"), role="splice plate of the top track", **self.tags)
            screws, rows, key = need(sp, "screws", "track splice"), int(need(sp, "rows", "track splice")), need(sp, "screw", "track splice")
            for side, own in (("before", [s for s in screws if s < sp["at"]]), ("after", [s for s in screws if s > sp["at"]])):
                if len(own) * rows != int(need(sp, "n", "track splice")):
                    raise PhysicalDesignError("physical_design: %s: %d screws are set out %s the joint, the record has %d" % (m, len(own) * rows, side, int(sp["n"])))
            c = Connection(model, "C:" + m, f, f.at(sp["s0"], 0.0, z), m, [sp["record"]], self.level, "top track splice", "Splice plate below the web of the top track with %d screws of %s on each side of the joint" % (int(sp["n"]), model.fastener(key)["size"]),
                           ends=[(m, "start")], also=[self.piece(self.top, sp["at"] - 1.0)[0], self.piece(self.top, sp["at"] + 1.0)[0]])
            model.held(m, c.id, "Splice plate screwed to both track pieces", ("end",))
            for s in screws:
                for y in screw_row(float(need(sp, "gauge_in", "track splice")), rows):
                    c.screw(s, y, z - t / 2.0 - HEAD, UP, HEAD + t + self.tt + float(sp.get("above_in", 0.0)) + 0.015, key, "splice plate to track web", 0.8, 2)

    def build(self):
        st = self.st
        segments = [(float(a) * 12.0, float(e) * 12.0) for a, e in st.get("segments_ft", [])]
        numbers = st.get("segment_numbers") or list(range(1, len(segments) + 1))
        depth = max(o + section(sec)["flange"] for o, _side, sec in need(need(st, "chord", self.key), "plies", "chord")) if segments else 0.0
        self.pack_zones = [q for a, e in segments for q in ((a, a + depth), (e - depth, e))]
        for i, (a, e) in enumerate(segments, 1):
            if st.get("strap"):
                self.straps(i, a, e, numbers[i - 1])
        for i, (a, e) in enumerate(segments, 1):
            for end in "AB":
                self.packs[(i, end)] = self.pack(i, a, e, end)
        for q in self.so.get("posts", []):
            self.jamb(**q)
        for o in self.openings:
            self.opening(o)
        for j, (lo, side) in enumerate(self.so["studs"], 1):
            self.stud("ST%03d" % j, float(lo), side, st["stud"]["section"], "stud", [st["stud"]["record"]])
        for record in self.later:
            record()
        if st.get("sheathing"):
            for i, (a, e) in enumerate(segments, 1):
                self.sheathing(i, a, e, numbers[i - 1])
        if st.get("bridging"):
            self.bridging()
        if st.get("anchor"):
            self.anchors()
        self.splices()


def count(n):
    return {1: "One", 2: "Two", 3: "Three", 4: "Four"}.get(int(n), str(int(n)))


def mils(t):
    """Printed mil size of a sheet: the least delivered thickness, 95 percent of the design thickness."""
    return int(round(float(t) * 950.0))
