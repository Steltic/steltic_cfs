"""Floor framing at the walls, joists, tie-down rods and the blocks and straps that cross a floor (inches).

Input: ``set_out.floor_lines``, ``joist_bays``, ``rods``, ``jamb_blocks``, ``floor_ties`` and ``wall_top_straps``.
"""
import math

try:
    from . import physical_located as PL
    from .physical_details import PhysicalDesignError, need
    from .physical_located import DOWN, HEAD, UP, Connection, Frame, beside, both_ways, screw_row, section, thickness, tie_plates, tie_strap
except ImportError:
    import physical_located as PL
    from physical_details import PhysicalDesignError, need
    from physical_located import DOWN, HEAD, UP, Connection, Frame, beside, both_ways, screw_row, section, thickness, tie_plates, tie_strap

BLOCK_CLIP = ("t_in", "leg_in", "height_in", "screw", "per_leg", "pitch_in")


def floor_details(model, so):
    """Details of the floor framing with the fields the builder reads."""
    out = []
    for f in so.get("floor_lines", []):
        out.append((model.detail("floor_member_stitch", dict(f.get("stitch") or {}, record=f["record"])), ("screw", "rows", "gauge_in", "spacing_in", "end_in")))
    for y in so.get("joist_bays", []):
        out += [(model.detail("joist_stiffener", dict(y["stiffener"])), ("section", "screw", "heights_in", "gauge_in")), (model.detail("joist_bearing", dict(y.get("bearing") or {}, record=y["bearing_record"])), ("screw", "stations_in"))]
        if y.get("brace"):
            out += [(model.detail("joist_brace", dict(y["brace"])), ("width_in", "t_in", "screw", "block", "block_every_in", "lines", "zones")), (model.detail("joist_block_clip", y["brace"].get("clip")), BLOCK_CLIP)]
    for q in so.get("rods", []):
        out.append((model.detail("rod_plate", dict(need(q, "plate", "rod"))), ("length_in", "width_in", "t_in", "take_up_in")))
        if any(u.get("blocks") for u in q["stories"]):
            out.append((model.detail("chord_block_tie", dict(q.get("block_tie") or {}, record=q.get("block_record"))), ("t_in", "height_in", "per_ply", "screw")))
    for q in so.get("jamb_blocks", []):
        out.append((model.detail("jamb_block_tie", q.get("tie")), ("t_in", "height_in", "per_ply", "screw")))
    for q in so.get("floor_ties", []):
        out.append((model.detail("floor_tie", dict(q.get("tie") or {}, record=q["record"])), ("width_in", "t_in", "cols", "rows", "pitch_in", "up_from_in", "down_from_in", "screw", "faces")))
    return out


# ---- floor members on the wall top, hat strips below the bottom track above, drag straps
def drag_strap(model, mid, f, s0, s1, z, width, t, level, record, tags):
    m = model.member(mid, "drag_strap", f.at(s0, 0.0, z), f.at(s1, 0.0, z), ("flat", width, t), f.n, level, [record], role="drag strap on the top track", **tags)
    model.drag_straps.setdefault((level, f.d, round(f.pos, 2)), []).append(m)
    return m


def floor_line(model, q):
    """q: id, wall_line, direction, pos_in, level, z_track (top of the wall track), z_above (underside of the bottom track above or None),
    section, record, pieces [[s0, s1]], groups [{s0, s1, xs, screw, gauge_in, record, basis, hats [[s0, s1]]}], strap {plies, width_in, t_in, record, ends},
    hat {t_in, half_in, out_in} when the wall above stands on hat strips, avoid [[s0, s1]]."""
    f, level, tags = Frame(q["direction"], q["pos_in"]), int(q["level"]), dict(wall_line=q["wall_line"], storey=int(q["level"]))
    t, depth, z0 = thickness(q["section"]), PL.outside_depth(q["section"]), float(q["z_track"])
    kind = "rim_track" if section(q["section"]).get("style") == "T" else "floor_member"
    stitch, straps, strap = model.detail("floor_member_stitch", dict(q.get("stitch") or {}, record=q["record"])), [], q.get("strap")
    if strap:
        for i in range(int(strap["plies"])):
            straps.append(drag_strap(model, "L%d:%s:DS%d" % (level, q["id"], i + 1), f, strap["ends"][0], strap["ends"][1], z0 + float(strap["t_in"]) * (i + 0.5), float(strap["width_in"]), float(strap["t_in"]), level, strap["record"], tags))
        z0 += int(strap["plies"]) * float(strap["t_in"])
    t_straps, z_top, first, hold, where = z0 - float(q["z_track"]), z0 + depth, None, None, (level, f.d, round(f.pos, 2))
    for i, (a, e) in enumerate(q["pieces"], 1):
        pair = [model.member("L%d:%s:FM%d%s" % (level, q["id"], i, "ab"[j]), kind, f.at(a, g * t / 2.0, z0 + depth / 2.0), f.at(e, g * t / 2.0, z0 + depth / 2.0), q["section"], [g * x for x in f.n], level, [q["record"]], role="floor member at the wall", **tags) for j, g in enumerate((1.0, -1.0))]
        model.floor_pieces.setdefault(where, []).append((a, e, pair, z0))
        hold = None
        for j, g in enumerate([g for g in q["groups"] if a - 0.01 <= g["s0"] and g["s1"] <= e + 0.01], 1):
            s0, s1, gauge, key = g["s0"], g["s1"], float(need(g, "gauge_in", "floor line group")), need(g, "screw", "floor line group")
            low = model.on_line("top_track", f.d, f.pos, s0, s1, q["z_track"] - 0.3, q["z_track"])
            high = model.on_line("bottom_track", f.d, f.pos, s0, s1, q["z_above"] - 0.1, q["z_above"] + 0.2) if q.get("z_above") is not None else []
            c = Connection(model, "C:L%d:%s:FM%d-%d" % (level, q["id"], i, j), f, f.at(s0 + 0.01 if j > 1 else a, t / 2.0, z0 + depth / 2.0), pair[0], [g["record"]] + ([q["record"]] if g["record"] != q["record"] else []), level,
                           "floor member to wall", g["basis"], ends=[(pair[0], "start")] if j == 1 else [], also=[pair[1]] + low + high + straps)
            model.passes(c.id, model.under_track(f.d, f.pos, s0, s1, q["z_track"]))
            model.screws_from_below(f.d, f.pos, s0, s1, q["z_track"], pair + straps)
            model.floor_screws.setdefault(where, []).append((c.id, g["xs"]))
            hold, first = hold or c, first or c
            t_low = max([thickness(model.members[m]["sec"]) for m in low] or [0.1])
            for x in g["xs"]:
                for w in (-gauge, gauge):
                    c.screw(x, w, z0 + t + HEAD, DOWN, HEAD + t + t_straps + t_low + 0.25, key, "floor member flange to the top track below", 2.2, 5)
            stitching(c, stitch, s0, s1, t, z0 + depth / 2.0, q.get("avoid", []))
            if high:
                sill_screws(c, model, q, g, z_top, t, thickness(model.members[high[0]]["sec"]), gauge, key)
        if hold is None:
            raise PhysicalDesignError("physical_design: floor line %s, level %d: the piece %.1f to %.1f in. has no screw group" % (q["id"], level, a, e))
        model.held(pair[0], hold.id, "End of the floor member held by its screws to the track below", ("end",))
        model.held(pair[1], hold.id, "Second floor member stitched back to back to the first")
    for m in straps:
        model.held(m, first.id, "Drag strap end screwed through the floor member to the top track", ("start",))
        model.held(m, hold.id, "Drag strap end screwed through the floor member to the top track", ("end",))


def stitching(c, d, s0, s1, t, z_mid, avoid):
    """Screws web to web between the two floor members: rows at the recorded spacing, on every piece."""
    end = min(float(d["end_in"]), (s1 - s0) / 2.0)
    for s in PL.spread(s0 + end, s1 - end, float(d["spacing_in"])) if s1 - s0 > 2.0 * end + 1e-6 else [(s0 + s1) / 2.0]:
        s = beside(s, both_ways(0.7, 4), lambda x: s0 + 0.4 < x < s1 - 0.4 and not any(p < x < q for p, q in avoid))
        for z in screw_row(float(d["gauge_in"]), int(d["rows"])):
            c.screw(s, t + HEAD, z_mid + z, [0.0, -1.0, 0.0], HEAD + 2.0 * t + 0.3, d["screw"], "the two floor members back to back", 2.2, 5)


def sill_screws(c, model, q, g, z_top, t, t_up, gauge, key):
    """Bottom track of the wall above to the floor member, through a hat strip or through the deck."""
    z_up, hat = float(q["z_above"]), q.get("hat")
    for h0, h1 in g["hats"]:
        xs = [x for x in g["xs"] if h0 + 0.4 < x < h1 - 0.4]
        if hat:
            th, half, out, m = float(need(hat, "t_in", "hat strip")), float(need(hat, "half_in", "hat strip")), float(need(hat, "out_in", "hat strip")), model.material("clip")
            c.box("hat_strip", h0, h1, -half, half, z_top, z_top + th, "hat strip, web on the floor members", m, part="web")
            for face in (1.0, -1.0):
                c.box("hat_strip", h0, h1, face * (half - th), face * half, z_top + th, z_up - th, "hat strip, side", m, part="side")
                c.box("hat_strip", h0, h1, face * (half - th), face * out, z_up - th, z_up, "hat strip, brim below the bottom track", m, part="brim")
            for x in xs:
                for face in (1.0, -1.0):
                    c.screw(x, face * gauge, z_top + th + HEAD, DOWN, HEAD + th + t + 0.3, key, "hat strip to floor member", 2.2, 5)
                    c.screw(x, face * (half + out) / 2.0, z_up + t_up + HEAD, DOWN, HEAD + t_up + th + 0.3, key, "bottom track to hat strip", 2.2, 5)
        else:
            w = float(need(g, "gauge_above_in", "floor line group"))
            for x in xs:
                for face in (1.0, -1.0):
                    c.screw(x, face * w, z_up + t_up + HEAD, DOWN, HEAD + t_up + (z_up - z_top) + t + 0.3, key, "bottom track through the deck to the floor member", 2.2, 5)


# ---- joists between two supports
def joist_bay(model, y):
    """y: id, level, direction ("Y": the joists run along Y), pos [first, second support], z_bottom, seat_in, end_gap, joists [[station, section, record, zone]],
    bearing_record, anchorage_record, stiffener, bearing, brace.  A joist has its web at the station and its flanges towards the higher stations."""
    if y.get("direction", "Y") != "Y":
        raise PhysicalDesignError("physical_design: joist bay %s: only joists along Y are supported" % y["id"])
    level, zb, gap = int(y["level"]), float(y["z_bottom"]), float(y["end_gap"])
    lines, joists = [Frame("X", p) for p in y["pos"]], []
    for i, (x, sec, record, zone) in enumerate(y["joists"], 1):
        p = section(sec); w = x + p["t"] / 2.0
        m = model.member("F:L%d:%s:J%03d" % (level, y["id"], i), "joist", [w, y["pos"][0] + gap, zb + p["depth"] / 2.0], [w, y["pos"][1] - gap, zb + p["depth"] / 2.0], sec, [1.0, 0.0, 0.0], level, [record], zone=zone, role="floor joist")
        joists.append((x, m, p))
    st, bearing = model.detail("joist_stiffener", dict(y["stiffener"])), model.detail("joist_bearing", dict(y.get("bearing") or {}, record=y["bearing_record"]))
    ps = section(st["section"]); ts, made, plate = ps["t"], {}, model.material("clip")
    size_b, size_s = model.fastener(bearing["screw"])["size"], model.fastener(st["screw"])["size"]
    for side, (f, g) in enumerate(((lines[0], 1.0), (lines[1], -1.0))):
        for x, m, p in joists:
            t, b, depth, mid = p["t"], p["flange"], p["depth"], x + p["flange"] / 2.0
            hit = [r for r in model.floor_pieces.get((level, "X", round(f.pos, 2)), []) if r[0] - 0.1 <= mid <= r[1] + 0.1]
            if not hit:
                raise PhysicalDesignError("physical_design: joist %s has no floor member below its end at y = %.1f in." % (m, f.pos))
            a, e, pair, z0 = hit[0]; rim = pair[0] if g > 0 else pair[1]
            if (side, rim) not in made:
                made[(side, rim)] = Connection(model, "C:%s:bearing%d" % (rim, side), f, f.at(a + 1.0, g * thickness(model.members[rim]["sec"]) / 2.0, zb + 6.0), rim, [y["bearing_record"], y.get("anchorage_record")], level, "joist bearing",
                                               "%d %s screws through each joist bottom flange, the floor member flange and the wall top track; web stiffener with %d %s screws at each joist end" % (len(bearing["stations_in"]), size_b, 2 * len(st["heights_in"]), size_s),
                                               also=model.on_line("top_track", "X", f.pos, a, e, zb - 0.6, zb) + model.under_track("X", f.pos, a, e, zb - float(y["seat_in"])))
            c = made[(side, rim)]
            model.held(m, c.id, "Joist end seated on the wall and held by the located bearing screws and web stiffener", ("start" if g > 0 else "end",))
            for cid, xs in model.floor_screws.get((level, "X", round(f.pos, 2)), []):
                if any(x - 0.15 < s < x + b + 0.15 for s in xs):
                    model.passes(cid, [m], "Screws of the floor member that also pass through the joist flange")
            c.hold(m)
            z_low, w0, s0 = zb + t, gap + 0.17, x + t; w1 = w0 + ps["depth"]
            c.box("stiffener", s0, s0 + ts, g * w0, g * w1, z_low, zb + depth - t, "joist web stiffener, web", plate, part="web", section=st["section"])
            for u0, u1 in ((w0, w0 + ts), (w1 - ts, w1)):
                c.box("stiffener", s0 + ts, s0 + ps["flange"], g * u0, g * u1, z_low, zb + depth - t, "joist web stiffener, flange", plate, part="flange", section=st["section"])
            for z in st["heights_in"]:
                for u in screw_row(float(st["gauge_in"]), 2):
                    c.screw(x - HEAD, g * ((w0 + w1) / 2.0 + u), zb + z, [1.0, 0.0, 0.0], HEAD + t + ts + 0.2, st["screw"], "joist web to stiffener", 0.0, 0)
            t_low = max([thickness(model.members[v]["sec"]) for v in c.also if model.members[v]["kind"] == "top_track"] or [0.1])
            for u in bearing["stations_in"]:
                c.screw(x + b - 0.42, g * u, z_low + HEAD, DOWN, HEAD + t + thickness(model.members[rim]["sec"]) + t_low + 0.2, bearing["screw"], "joist flange to floor member and top track", 0.7, 4)
    if y.get("brace"):
        joist_brace(model, y, joists, level, zb)


def joist_brace(model, y, joists, level, zb):
    br = model.detail("joist_brace", dict(y["brace"])); clip, tb = model.detail("joist_block_clip", y["brace"].get("clip")), float(br["t_in"])
    for iy, pos in enumerate(br["lines"], 1):
        for iz, (x0, x1) in enumerate(br["zones"], 1):
            f, own = Frame("X", pos), [j for j in joists if x0 < j[0] < x1]
            m = model.member("F:L%d:%s:BS%d-%d" % (level, y["id"], iy, iz), "brace_strap", f.at(x0, 0.0, zb - tb / 2.0), f.at(x1, 0.0, zb - tb / 2.0), ("flat", float(br["width_in"]), tb), f.n, level, [br["record"]], role="joist bracing strap")
            c = Connection(model, "C:" + m, f, f.at(x0, 0.0, zb - tb / 2.0), m, [br["record"]], level, "joist bracing", br["basis"], ends=[(m, "start")], also=[j[1] for j in own])
            model.held(m, c.id, "Strap end screwed to the end joist", ("end",))
            last = -1e9
            for n, (j, nx) in enumerate(zip(own, own[1:] + [None])):
                c.screw(j[0] + 1.1, 0.0, zb - tb - HEAD, UP, HEAD + tb + j[2]["t"] + 0.3, br["screw"], "bracing strap to joist flange", 2.2, 5)
                if nx is None or nx[0] - j[0] < 9.0:
                    continue
                if j[0] - last > float(br["block_every_in"]) - (nx[0] - j[0]) - 1.0 or n == len(own) - 2:
                    last = j[0]
                    k = model.member("%s:K%d" % (m, n), "brace_block", f.at(j[0] + j[2]["t"], 0.0, zb + j[2]["depth"] / 2.0), f.at(nx[0], 0.0, zb + j[2]["depth"] / 2.0), br["block"], f.n, level, [br["record"]], role="solid block between joists")
                    c.hold(k); model.held(k, c.id, "Block end clipped to the joist web")
                    end_clips(c, j[0] + j[2]["t"], nx[0], zb + j[2]["depth"] / 2.0, thickness(br["block"]), j[2]["t"], nx[2]["t"], clip, "joist web")


def end_clips(c, x0, x1, z, t_block, t0, t1, d, web):
    """Clip angle at each end of an upright block between two webs, on the smooth side of the block."""
    t, leg, half, m = float(d["t_in"]), float(d["leg_in"]), float(d["height_in"]) / 2.0, c.model.material("clip")
    for x, sx, tw in ((x0, 1.0, t0), (x1, -1.0, t1)):
        c.box("clip_angle", x, x + sx * leg, -t_block / 2.0 - t, -t_block / 2.0, z - half, z + half, "block clip angle, leg on the block", m, leg=1)
        c.box("clip_angle", x, x + sx * t, -t_block / 2.0 - leg, -t_block / 2.0 - t, z - half, z + half, "block clip angle, leg on the web", m, leg=2)
        n = int(d["per_leg"])
        for dz in screw_row(float(d["pitch_in"]) * (n - 1), n):
            c.screw(x + sx * 0.63 * leg, -t_block / 2.0 - t - HEAD, z + dz, [0.0, 1.0, 0.0], HEAD + t + t_block + 0.3, d["screw"], "clip angle to block", 0.7, 3)
            c.screw(x + sx * (t + HEAD), -t_block / 2.0 - 0.6 * leg, z + dz, [-sx, 0.0, 0.0], HEAD + t + tw + 0.3, d["screw"], "clip angle to " + web, 0.7, 3)


# ---- tie-down rods and the blocks through the floor zone
def rod(model, q):
    """q: key, wall_line, direction, pos_in, s, d_in, material, nut_material, record, anchor_record, block_record, embedment_text, plate, block_tie,
    stories [{k, z0, z_plate, z_joint, blocks [[lo, side, section, z0, z1]]}] from the base up.  The rod is one continuous line with a coupler above each floor."""
    f, s, d, stories, record = Frame(q["direction"], q["pos_in"]), float(q["s"]), float(q["d_in"]), q["stories"], q["record"]
    pl, prev = model.detail("rod_plate", dict(q["plate"])), None
    nut, tp, take, plate = q["nut_material"], float(pl["t_in"]), float(pl["take_up_in"]), pl.get("material") or model.material("plate")
    for i, u in enumerate(stories):
        k, zp, top = int(u["k"]), float(u["z_plate"]), i == len(stories) - 1
        za = float(u["z0"]) if i == 0 else float(stories[i - 1]["z_joint"])
        zc = zp + tp + take + d + 0.5 if top else float(u["z_joint"])
        m = model.member("R:%s:S%d" % (q["key"], k), "tie_rod", f.at(s, 0.0, za), f.at(s, 0.0, zc), ("round", d), f.u, k - 1, [record], material=q["material"], role="continuous tie-down rod", reference_line="rod centreline", storey=k, wall_line=q["wall_line"])
        if i == 0:
            fd = model.pd["foundation"]
            jid = model.r.joint("J:" + m + ":A", f.at(s, 0.0, za), k - 1, ends=[(m, "start")])
            model.done.add((m, "start"))
            model.r.m.record("connections", dict(id="C:" + m + ":foundation", joint_id=jid, scope="delegated", design_record_ids=model.r.link([record, q.get("anchor_record")]), parts=[], level=k - 1, responsible_party=fd["responsible_party"],
                                                 detail_ref=fd["detail_ref"], representation=need(q, "embedment_text", "rod"), interface_id=model.foundation, family="tie-down rod foundation anchorage"))
        else:
            c = Connection(model, "C:%s:coupler" % m, f, f.at(s, 0.0, za), prev, [record], k - 1, "tie-down coupler", "Coupler nut above the floor joining the rods of two storeys", ends=[(prev, "end"), (m, "start")])
            c.cylinder("coupler", s, 0.0, za - 1.25 * d, UP, 2.5 * d, 0.8 * d, "rod coupler", nut, diameter_in=d)
        c = Connection(model, "C:%s:plate" % m, f, f.at(s, 0.0, zp), m, [pl["record"], record], k - 1 if top else k, "tie-down plate", "Bearing plate on the wall top with take-up device and heavy hex nut",
                       also=model.on_line("top_track", f.d, f.pos, s - 1.0, s + 1.0, zp - 0.6, zp) + model.straps_at(k, f.d, f.pos))
        L, W = float(pl["length_in"]) / 2.0, float(pl["width_in"]) / 2.0
        c.box("bearing_plate", s - L, s + L, -W, W, zp, zp + tp, "bearing plate on the wall top", plate, thickness_in=tp)
        c.cylinder("take_up_device", s, 0.0, zp + tp, UP, take, 0.85 * d, "shrinkage take-up device", nut, diameter_in=d)
        c.cylinder("nut", s, 0.0, zp + tp + take, UP, d, 0.8 * d, "heavy hex nut", nut, diameter_in=d)
        if top:
            model.held(m, c.id, "Rod end above the nut and bearing plate at the top of the wall", ("end",))
        if u.get("blocks"):
            tie = model.detail("chord_block_tie", dict(q.get("block_tie") or {}, record=q["block_record"]))
            blocks(model, "BK:%s:S%d" % (q["key"], k + 1), f, u["blocks"], k, q["wall_line"], [q["block_record"]], "chord block through the floor zone", tie)
        prev = m


def blocks(model, key, f, plies, level, wall_line, records, role, tie):
    """Short studs that carry the plies of a chord pack or jamb of the storey above through the floor zone.  plies: [[lo, side, section, z0, z1], ...]."""
    own = []
    for i, (lo, side, sec, z0, z1) in enumerate(plies, 1):
        p = section(sec); web = lo + p["t"] / 2.0 if side == "lo" else lo + p["flange"] - p["t"] / 2.0
        m = model.member("%s:%d" % (key, i), "floor_zone_block", f.at(web, 0.0, z0), f.at(web, 0.0, z1), sec, [(1.0 if side == "lo" else -1.0) * x for x in f.u], level, records, role=role, wall_line=wall_line, storey=level)
        own.append(dict(id=m, lo=lo, hi=lo + p["flange"], z0=z0, z1=z1, half=p["depth"] / 2.0))
    s0, s1, z_low, z_high = min(v["lo"] for v in own), max(v["hi"] for v in own), max(v["z0"] for v in own), own[0]["z1"]
    c = Connection(model, "C:" + key, f, model.members[own[0]["id"]]["B"], own[0]["id"], records, level, "blocks in the floor zone", "Blocks of the same section as the plies above, held together by a tie plate on each face", ends=[(own[0]["id"], "end")],
                   also=[v["id"] for v in own[1:]] + model.on_line("bottom_track", f.d, f.pos, s0, s1, z_high - 0.1, z_high + 0.2) + model.on_line("top_track", f.d, f.pos, s0, s1, z_low - 2.3, own[0]["z0"] + 0.1) + model.straps_at(level, f.d, f.pos))
    for i, v in enumerate(own):
        model.held(v["id"], c.id, "Block end bearing between the wall top below and the bottom track above, held by the tie plates", ("start",) if i == 0 else ("start", "end"))
    tie_plates(c, s0 + 0.05, s1 - 0.05, (z_low + z_high) / 2.0, own, tie, own[0]["half"], "blocks", 0.5 if int(tie["per_ply"]) == 1 else 0.0, 3)


# ---- straps that hold a jamb down across a floor
def floor_tie(model, q):
    """Flat straps on the wall faces from the studs of an opening jamb to the wall below, where the uplift at the jamb is larger than the floor screws can take.
    q: id, direction, pos_in, level, s (centre of the strap), above [stud ids], below [stud ids], z_above (upper face of the bottom track above),
    z_below (upper face of the top track below), record, basis, tie {width_in, t_in, cols, rows, pitch_in, up_from_in, down_from_in, screw, faces}."""
    f, s = Frame(q["direction"], q["pos_in"]), float(q["s"])
    d = model.detail("floor_tie", dict(q.get("tie") or {}, record=q["record"]))
    unknown = [m for m in list(q["above"]) + list(q["below"]) if m not in model.members]
    if unknown:
        raise PhysicalDesignError("physical_design: floor tie %s names unknown studs: %s" % (q["id"], ", ".join(unknown)))
    host, up, down = model.members[q["above"][0]], float(q["z_above"]), float(q["z_below"])
    upper = model.on_line("bottom_track", f.d, f.pos, s - 1.0, s + 1.0, up - 0.3, up)
    lower = model.on_line("top_track", f.d, f.pos, s - 1.0, s + 1.0, down - 0.3, down)
    t_up, t_low = [max([thickness(model.members[m]["sec"]) for m in part] or [0.0]) for part in (upper, lower)]
    c = Connection(model, "C:FT:%s" % q["id"], f, f.at(f.local(host["A"])[0], 0.0, up + float(d["up_from_in"])), q["above"][0], [q["record"]], int(q["level"]), "jamb tie across the floor", q["basis"], also=list(q["above"][1:]) + list(q["below"]) + upper + lower)
    half = section(host["sec"])["depth"] / 2.0
    for face in (1.0, -1.0)[:int(d["faces"])]:
        tie_strap(c, s, half + max(t_up, t_low), face, up, down, d, above=t_up + thickness(host["sec"]), below=t_low + max(thickness(model.members[m]["sec"]) for m in q["below"]))


def wall_top_strap(model, q):
    """Drag strap on a wall top without a floor above.  q: id, wall_line, direction, pos_in, level, z (mid-thickness), width_in, t_in, ends, record, held_by [connection at the start, at the end]."""
    f = Frame(q["direction"], q["pos_in"])
    m = drag_strap(model, q["id"], f, q["ends"][0], q["ends"][1], float(q["z"]), float(q["width_in"]), float(q["t_in"]), int(q["level"]), q["record"], dict(wall_line=q["wall_line"], storey=int(q["level"])))
    for cid, end in zip(q["held_by"], ("start", "end")):
        model.held(m, cid, "Drag strap end screwed between the bottom track above and the wall top track", (end,))
