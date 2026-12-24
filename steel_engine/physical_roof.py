"""Single-slope roof trusses, rake end walls, roof-to-wall panels and the bracing at the truss bottom chords (inches).

Input: ``set_out.roof`` with the lists ``trusses``, ``transfer_panels``, ``rake_walls``, ``slip_clips``, ``panel_strips``,
``brace_sets``, ``brace_clips`` and ``chord_straps``.  The trusses run along Y, their bearing walls along X, and the underside
of the roof deck is z = z0 + slope * y.  A slope of zero gives a flat top chord.

Truss webs and panel points stay with the truss supplier: the model has the chords, the end verticals and their connections.
"""
import math

try:
    from . import physical_located as PL
    from .physical_details import PhysicalDesignError, need
    from .physical_floor import BLOCK_CLIP, end_clips
    from .physical_located import DOWN, HEAD, TIP, UP, Connection, Frame, beside, both_ways, screw_row, section, thickness, tie_strap
except ImportError:
    import physical_located as PL
    from physical_details import PhysicalDesignError, need
    from physical_floor import BLOCK_CLIP, end_clips
    from physical_located import DOWN, HEAD, TIP, UP, Connection, Frame, beside, both_ways, screw_row, section, thickness, tie_strap

TIE = ("width_in", "t_in", "cols", "rows", "pitch_in", "up_from_in", "down_from_in", "screw")
PANEL = ("thickness_in", "material", "screw_key", "edge_in", "sheet_height_in")


def roof_details(model, roof):
    """Details of the roof framing with the fields the builder reads."""
    d, out = model.detail, []
    for y in roof.get("trusses", []):
        out.append((d("truss_heel", dict(y.get("heel") or {}, record=y["heel_record"])), ("t_in", "width_in", "height_in", "leg_in", "screw", "web_heights_in", "flange_stations_in")))
        out += [(d("truss_joint", dict(sp.get("joint") or {}, record=sp["record"], n=sp.get("n_joint"))), ("n", "rows", "gauge_in", "length_in", "screw")) for sp in y["spans"]]
        if y.get("brace"):
            out += [(d("truss_brace", dict(y["brace"])), ("width_in", "t_in", "screw", "block", "block_every_in", "zones")), (d("truss_block_clip", y["brace"].get("clip")), BLOCK_CLIP)]
    for y in roof.get("transfer_panels", []):
        out += [(d("transfer_sheathing", dict(y["sheathing"], record=y["record"])), PANEL), (d("transfer_base", dict(y.get("base") or {}, record=y["record"])), ("screw", "spacing_in"))]
        if y.get("tie"):
            out.append((d("transfer_tie", dict(y["tie"], record=y["record"])), TIE))
        if y.get("post"):
            out.append((d("transfer_post", dict(y.get("post_screws") or {}, record=y["record"])), ("screw", "spacing_in")))
    for y in roof.get("rake_walls", []):
        out += [(d("rake_sheathing", dict(y["sheathing"], record=y["record"])), PANEL), (d("rake_base", dict(y.get("base") or {}, record=y["record"])), ("screw", "rows", "gauge_in", "spacing_in")), (d("rake_stud", dict(y.get("stud_screws") or {}, record=y["record"])), ("screw",))]
        if y.get("ends_of_panels"):
            out += [(d("rake_tie", dict(y["tie"], record=y["record"])), TIE), (d("rake_post", dict(y.get("post_screws") or {}, record=y["record"])), ("screw", "rows", "gauge_in", "spacing_in"))]
    for y in roof.get("slip_clips", []):
        out.append((d("slip_clip", dict(y.get("clip") or {}, record=y["record"])), ("t_in", "leg_in", "width_in", "height_in", "screw", "per_leg", "gauge_in")))
    for y in roof.get("panel_strips", []):
        out += [(d("strip_sheathing", dict(y["sheathing"], record=y["record"])), ("thickness_in", "material", "screw_key", "edge_in", "joint_in", "field_in")),
                (d("strip_blocking", dict(y["blocking"], record=y["record"])), ("width_in", "t_in", "per_chord", "gauge_in", "screw")),
                (d("strip_ledger", dict(y["ledger"], record=y["record"])), ("vertical_in", "horizontal_in", "t_in", "screw", "spacing_in", "sheathing_screw", "sheathing_spacing_in"))]
    for y in roof.get("brace_sets", []):
        out += [(d("brace_set", dict(y.get("strap") or {}, record=y["record"])), ("width_in", "t_in", "screw", "per_end", "pitch_in", "block")), (d("truss_block_clip", y.get("clip")), BLOCK_CLIP)]
    for y in roof.get("brace_clips", []):
        out.append((d("brace_clip", dict(y.get("clip") or {}, record=y["record"])), ("t_in", "width_in", "height_in", "leg_in", "screw", "heights_in", "gauge_in", "strap_screw", "strap_screws")))
    for y in roof.get("chord_straps", []):
        out.append((d("chord_strap", dict(y.get("strap") or {}, record=y["record"])), ("width_in", "t_in", "screw", "rows", "gauge_in", "spacing_in", "lap_in", "lap_screws", "end_screws", "grip_in")))
    return out


def web_faces(x, hand, t):
    """Faces of a chord web whose outer face is at x and whose flanges point to the side of the hand."""
    return (x, x + t) if hand > 0 else (x - t, x)


# ---- trusses
def trusses(model, y):
    """y: level, z_b (wall top), z0, slope, chord, vertical (sections), stations [[x, hand]] (common face of chord and end-vertical webs; the chord lies on the side of the hand,
    the end vertical on the other), heel_record, anchorage_record, heel {..., basis}, supplier, detail_ref, interface_id, web_text, brace,
    spans [{id, y0, y1 (centres of the end verticals), pos [wall lines], record, heel_u [[...], [...]], n_joint, joint, brace_lines, chord_screws}]."""
    p = section(y["chord"]); t, h = p["t"], p["depth"] / 2.0
    down = h / math.cos(math.atan(float(y["slope"])))
    deck = lambda v: float(y["z0"]) + float(y["slope"]) * v
    heel = model.detail("truss_heel", dict(y.get("heel") or {}, record=y["heel_record"]))
    for sp in y["spans"]:
        for i, (x, g) in enumerate(y["stations"], 1):
            truss(model, y, sp, i, x, g, t, h, down, deck, heel)
        if y.get("brace"):
            truss_brace(model, y, sp, t, h)


def truss(model, y, sp, i, x, g, t, h, down, deck, heel):
    level, zw, ya, yb = int(y["level"]), float(y["z_b"]), float(sp["y0"]), float(sp["y1"])
    X = lambda u: x + g * u
    w, name, zc, tags = X(t / 2.0), "F:L%d:%s:T%03d" % (level, sp["id"], i), zw + h, dict(zone=sp["id"])
    towards, away = [g, 0.0, 0.0], [-g, 0.0, 0.0]
    low = model.member(name, "joist", [w, ya - h, zc], [w, yb + h, zc], y["chord"], towards, level, [sp["record"]], role="roof truss bottom chord", **tags)
    top = model.member(name + ":TC", "joist", [w, ya - h, deck(ya - h) - down], [w, yb + h, deck(yb + h) - down], y["chord"], towards, level, [sp["record"]], role="roof truss top chord", **tags)
    joint = model.detail("truss_joint", dict(sp.get("joint") or {}, record=sp["record"], n=sp.get("n_joint")))
    tc, wide, high, leg, m, key = float(heel["t_in"]), float(heel["width_in"]) / 2.0, float(heel["height_in"]), float(heel["leg_in"]), model.material("clip"), heel["screw"]
    for tag, yv, end, wall in (("A", ya, "start", sp["pos"][0]), ("B", yb, "end", sp["pos"][1])):
        v = model.member("%s:V%s" % (name, tag), "truss_web", [X(-t / 2.0), yv, zw], [X(-t / 2.0), yv, deck(yv - h) - 0.02], y["vertical"], away, level, [sp["record"]], role="roof truss end vertical", **tags)
        f, ye = Frame("X", yv), yv - h if tag == "A" else yv + h
        below = model.on_line("top_track", "X", wall, x - 1.5, x + 1.5, zw - 0.3, zw)
        if not below:
            raise PhysicalDesignError("physical_design: truss %s has no wall top track below its heel at y = %.1f in." % (name, yv))
        t_low = max(thickness(model.members[q]["sec"]) for q in below)
        c = Connection(model, "C:%s:heel%s" % (name, tag), f, [w, ye, zc], low, [y["heel_record"], y.get("anchorage_record"), sp["record"]], level, "truss heel", heel["basis"], ends=[(low, end)], also=[v] + below)
        model.passes(c.id, model.under_track("X", wall, x - 1.6, x + 1.6, zw))
        model.held(v, c.id, "End vertical seated on the wall top and held by the heel clips", ("start",))
        c.box("clip_angle", X(t), X(t + tc), -wide, wide, zw + t + tc, zw + high, "heel clip angle, leg on the chord web", m, leg=1)
        c.box("clip_angle", X(t), X(leg), -wide, wide, zw + t, zw + t + tc, "heel clip angle, leg on the wall top", m, leg=2)
        c.box("clip_angle", X(-t - tc), X(-t), -wide, wide, zw + tc, zw + high, "heel clip angle, leg on the end vertical", m, leg=1)
        c.box("clip_angle", X(-leg), X(-t), -wide, wide, zw, zw + tc, "heel clip angle, leg on the wall top", m, leg=2)
        for u in sp["heel_u"][0 if tag == "A" else 1]:
            for z in heel["web_heights_in"]:
                c.screw(X(t + tc + HEAD), u, zw + z, away, HEAD + 2.0 * tc + 2.0 * t + 0.25, key, "clip angles through chord and end vertical", 0.7, 3)
            for s in heel["flange_stations_in"]:
                c.screw(X(s), u, zw + t + tc + HEAD, DOWN, HEAD + tc + t + t_low + 0.25, key, "clip angle and chord to the wall top track", 0.7, 3)
                c.screw(X(-s), u, zw + tc + HEAD, DOWN, HEAD + tc + t_low + 0.25, key, "clip angle to the wall top track", 0.7, 3)
        for q in sp.get("chord_screws", []):             # further screws through the chord flange where the heel also carries a sideways force
            if q["end"] == tag and i in q["trusses"]:
                for s, u in q["at"]:
                    c.screw(X(s), u, zw + t + HEAD, DOWN, HEAD + t + t_low + 0.25, q["screw"], "chord flange to the wall top track", 0.4, 3)
        n, rows = int(joint["n"]), int(joint["rows"])
        c = Connection(model, "C:%s:top%s" % (name, tag), f, [w, ye, deck(ye) - down], top, [sp["record"]], level, "truss chord to end vertical", "%d %s screws through the webs of the top chord and the end vertical, back to back" % (n, model.fastener(joint["screw"])["size"]), ends=[(top, end)], also=[v])
        model.held(v, c.id, "Top of the end vertical screwed to the top chord", ("end",))
        if n % rows:
            raise PhysicalDesignError("physical_design: truss joint of span %s: %d screws do not fill %d rows" % (sp["id"], n, rows))
        for z in screw_row(float(joint["gauge_in"]), rows):
            for u in screw_row(float(joint["length_in"]), n // rows):
                c.screw(X(t + HEAD), u, deck(yv + u) - down + z, away, HEAD + 2.0 * t + 0.3, joint["screw"], "top chord to end vertical", 0.7, 3)
    jid, point = "J:%s:webs" % name, [w, (ya + yb) / 2.0, zc]
    model.r.joint(jid, point, level, attachments=[model.place_on(low, point), model.place_on(top, point)])
    model.r.m.record("connections", dict(id="C:%s:webs" % name, joint_id=jid, scope="delegated", design_record_ids=model.r.link([sp["record"]]), parts=[], level=level, responsible_party=need(y, "supplier", "trusses"),
                                         detail_ref=need(y, "detail_ref", "trusses"), representation=need(y, "web_text", "trusses"), family="truss webs and panel points", interface_id=need(y, "interface_id", "trusses")))


def truss_brace(model, y, sp, t, h):
    """Flat straps below the bottom chords with blocks between two chords.  brace: width_in, t_in, screw, block, block_every_in, zones [[x0, x1]], clip, record, basis;
    a zone may end inside a panel strip: the strap then stops on the last chord inside its zone."""
    level, zw = int(y["level"]), float(y["z_b"])
    br, clip = model.detail("truss_brace", dict(y["brace"])), model.detail("truss_block_clip", y["brace"].get("clip"))
    tb, st = float(br["t_in"]), y["stations"]
    for iy, pos in enumerate(sp.get("brace_lines", []), 1):
        for iz, (x0, x1) in enumerate(br["zones"], 1):
            f = Frame("X", pos); own = [(j, x, g) for j, (x, g) in enumerate(st, 1) if x0 < x < x1]
            m = model.member("F:L%d:%s:BS%d-%d" % (level, sp["id"], iy, iz), "brace_strap", f.at(x0, 0.0, zw - tb / 2.0), f.at(x1, 0.0, zw - tb / 2.0), ("flat", float(br["width_in"]), tb), f.n, level, [br["record"]], role="truss bottom chord bracing strap", line_in=pos)
            c = Connection(model, "C:" + m, f, f.at(x0, 0.0, zw - tb / 2.0), m, [br["record"]], level, "truss bracing", br["basis"], ends=[(m, "start")], also=["F:L%d:%s:T%03d" % (level, sp["id"], j) for j, _x, _g in own])
            model.held(m, c.id, "Strap end screwed to the end truss", ("end",))
            last = -1e9
            for j, (_n, x, g) in enumerate(own):
                c.screw(x + g * 0.9, 0.0, zw - tb - HEAD, UP, HEAD + tb + t + 0.3, br["screw"], "bracing strap to bottom chord", 2.2, 5)
                if j + 1 < len(own) and (x - last > float(br["block_every_in"]) - (own[j + 1][1] - x) - 1.0 or j == len(own) - 2):
                    last = x
                    k = chord_block(model, "%s:K%d" % (m, j), f, (x, g), own[j + 1][1:], t, zw + h, br["block"], level, br["record"], "block between truss bottom chords")
                    c.hold(k); model.held(k, c.id, "Block end clipped to the chord web")
                    end_clips(c, web_faces(x, g, t)[1], web_faces(own[j + 1][1], own[j + 1][2], t)[0], zw + h, thickness(br["block"]), t, t, clip, "chord web")


def chord_block(model, mid, f, left, right, t, z, sec, level, record, role):
    return model.member(mid, "brace_block", f.at(web_faces(left[0], left[1], t)[1], 0.0, z), f.at(web_faces(right[0], right[1], t)[0], 0.0, z), sec, f.n, level, [record], role=role)


# ---- panel between a wall top and the roof deck, along the end verticals of the trusses
def transfer_panel(model, y):
    """y: id, level, pos_wall, y_v (centre of the verticals), face (+1 / -1), z_w, z_top, span, tag ("A" / "B"), stations [[x, hand]], vertical, chord, section (track pieces),
    sheathing {thickness_in, material, screw_key, edge_in, sheet_height_in}, base {screw, spacing_in}, holes [[s0, s1]] without a bottom piece, cross [[s0, s1, drop]] at crossing walls,
    post (section of the end posts, or None), post_screws {screw, spacing_in}, tie {...} or None, avoid [[s0, s1]], record, schedule, basis."""
    level, f, face, z0, z1, st = int(y["level"]), Frame("X", y["y_v"]), float(y["face"]), float(y["z_w"]), float(y["z_top"]), y["stations"]
    sh, base = model.detail("transfer_sheathing", dict(y["sheathing"], record=y["record"])), model.detail("transfer_base", dict(y.get("base") or {}, record=y["record"]))
    tie = model.detail("transfer_tie", dict(y["tie"], record=y["record"])) if y.get("tie") else None
    t, to, edge, pv = thickness(y["section"]), float(sh["thickness_in"]), float(sh["edge_in"]), section(y["vertical"])
    bv, tv, half, bc, key, spread = pv["flange"], pv["t"], pv["depth"] / 2.0, section(y["chord"])["flange"], sh["screw_key"], PL.spread
    posts_at = [(x - bv, x) if g > 0 else (x, x + bv) for x, g in st]
    chords_at = [(x, x + bc) if g > 0 else (x - bc, x) for x, g in st]
    ids = ["F:L%d:%s:T%03d:V%s" % (level, y["span"], i + 1, y["tag"]) for i in range(len(st))]
    seams = [z for z in (z0 + float(sh["sheet_height_in"]) * i for i in range(1, 9)) if z < z1 - 8.0]
    ends = {}
    if y.get("post"):
        for e, s in (("A", posts_at[0][0] - bv), ("B", posts_at[-1][1])):
            web = s + bv - tv / 2.0 if e == "A" else s + tv / 2.0
            ends[e] = (model.member("%s:P%s" % (y["id"], e), "roof_panel_post", f.at(web, 0.0, z0), f.at(web, 0.0, z1 - 0.02), y["post"], [-1.0 if e == "A" else 1.0, 0.0, 0.0], level, [y["record"]], role="end post of the roof transfer panel"), s, s + bv)
    s0, s1 = ends["A"][1] if ends else posts_at[0][0], ends["B"][2] if ends else posts_at[-1][1]
    outer, inward, length = face * (half + t + to + HEAD), [0.0, -face, 0.0], HEAD + to + t + 0.4
    ring = [(s0, z0), (s1, z0), (s1, z1)]
    for p, q, d in sorted(y.get("cross", []), reverse=True):
        ring += [(q, z1), (q, z1 - d), (p, z1 - d), (p, z1)]
    ring.append((s0, z1)); pid = "P:%s" % y["id"]
    model.r.m.panel(pid, "roof_transfer_panel", [[round(v, 6) for v in f.at(s, face * (half + t + to / 2.0), z)] for s, z in ring], to, sh["material"], level=level, face="+" if face > 0 else "-", design_record_ids=model.r.link([y["record"]]),
                    role="roof transfer panel", fastener_schedule=y["schedule"])
    strap_at = [posts_at[0][0], posts_at[-1][1]] if tie else []
    strap_top = z0 + float(tie["up_from_in"]) + float(tie["pitch_in"]) * (int(tie["rows"]) - 1) + 1.0 if tie else 0.0
    clear = lambda s, z: z >= strap_top or not any(abs(s - q) < float(tie["width_in"]) / 2.0 + 0.35 for q in strap_at)
    t_low = max([thickness(model.members[m]["sec"]) for m in model.on_line("top_track", "X", y["pos_wall"], s0, s1, z0 - 0.3, z0)] or [0.1])

    def vertical(c, i):
        s = (posts_at[i][0] + posts_at[i][1]) / 2.0
        if z1 - z0 > 8.0:
            for z in spread(z0 + 3.0, z1 - 3.0, edge):
                if clear(s, z):
                    c.screw(s, outer, z, inward, length, key, "sheathing to end vertical", 0.45, 1)
    for i in range(len(st) - 1):
        b0, b1 = max(posts_at[i][1], chords_at[i][1]) + 0.02, min(posts_at[i + 1][0], chords_at[i + 1][0]) - 0.02
        r0, r1 = max(posts_at[i][1], st[i][0]) + 0.02, min(posts_at[i + 1][0], st[i + 1][0]) - 0.02
        drop = max([d for p, q, d in y.get("cross", []) if p < b1 and q > b0] + [0.0])
        pieces = [("B%d" % u, p, q, z0 + t / 2.0, UP, "bottom") for u, (p, q) in enumerate(PL.cut([(b0, b1)], y.get("holes", [])))]
        pieces += [("R%d" % u, r0, r1, z - 1.0, UP, "row") for u, z in enumerate(seams, 1) if z < z1 - drop - 3.0]
        if z1 - z0 > 6.0:
            pieces.append(("T", b0, b1, z1 - drop - t / 2.0, DOWN, "top"))
        own = [(model.member("%s:%d:%s" % (y["id"], i + 1, tag), "roof_panel_track", f.at(p, 0.0, z), f.at(q, 0.0, z), y["section"], ly, level, [y["record"]], role="track piece of the roof transfer panel"), p, q, z, where) for tag, p, q, z, ly, where in pieces]
        if not own:
            continue
        first = own[0]
        c = Connection(model, "C:%s:%d" % (y["id"], i + 1), f, f.at(first[1], 0.0, first[3]), first[0], [y["record"]], level, "roof transfer panel", y["basis"], ends=[(first[0], "start")],
                       also=[q[0] for q in own[1:]] + [ids[i], ids[i + 1]] + model.on_line("top_track", "X", y["pos_wall"], posts_at[i][0], posts_at[i + 1][1], z0 - 0.3, z0))
        c.panel = pid
        model.held(first[0], c.id, "Track piece held by its screws and by the sheathing screws", ("end",))
        for q in own[1:]:
            model.held(q[0], c.id, "Track piece held by the sheathing screws of the panel")
        for m, p, q, z, where in own:
            if where == "bottom":
                model.passes(c.id, model.under_track("X", y["pos_wall"], p, q, z0))
                model.screws_from_below("X", y["pos_wall"], p, q, z0, [m])
                for s in spread(p + 0.6, q - 0.6, float(base["spacing_in"])):
                    s = beside(s, both_ways(0.4, 3), lambda v: p + 0.3 < v < q - 0.3 and not any(a < v < b for a, b in y.get("avoid", [])))
                    c.screw(s, 0.0, z + t / 2.0 + HEAD, DOWN, HEAD + t + t_low + 0.3, base["screw"], "bottom track piece to the wall top track", 2.2, 5)
            for zz in (z + 0.8,) if where == "bottom" else (z - 0.8,) if where == "top" else (z + 0.55, z + 1.45):
                for s in spread(p + 0.4, q - 0.4, edge):
                    if clear(s, zz):
                        c.screw(s, outer, zz, inward, length, key, "sheathing to track piece", 0.45, 1)
        if i == 0:
            vertical(c, 0)
        vertical(c, i + 1)
    if tie:
        for e, i in (("A", 0), ("B", len(st) - 1)):
            transfer_end(model, y, f, e, ids[i], ends.get(e), strap_at[0 if e == "A" else 1], half, tv, t_low, face, z0, z1, tie)


def transfer_end(model, y, f, e, vertical, post, s, half, tv, t_low, face, z0, z1, tie):
    c = Connection(model, "C:%s:tie%s" % (y["id"], e), f, f.at(model.members[vertical]["A"][0], 0.0, z0 + 5.0), vertical, [y["record"]], int(y["level"]), "roof transfer panel tie", tie["basis"],
                   also=([post[0]] if post else []) + model.on_line("top_track", "X", y["pos_wall"], s - 2.0, s + 2.0, z0 - 0.3, z0))
    tie_strap(c, s, half, face, z0, z0, tie, above=tv, below=t_low)
    if post:
        d = model.detail("transfer_post", dict(y.get("post_screws") or {}, record=y["record"]))
        model.held(post[0], c.id, "End post beside the truss vertical, screwed through its web to the lips of the vertical and tied down by the tie strap")
        sx = 1.0 if e == "A" else -1.0
        for z in PL.spread(z0 + 6.5, z1 - 1.5, float(d["spacing_in"])):
            for u in (-half + 0.27, half - 0.27):
                c.screw(s - sx * (tv + HEAD), u, z, [sx, 0.0, 0.0], HEAD + 2.0 * tv + 0.3, d["screw"], "end post web to the lips of the end vertical", 0.7, 3)


# ---- stud wall with a sloped top track between a wall top and the roof deck
def rake_wall(model, y):
    """y: id, wall_line, lines [[s0, s1, wall line]] (which wall line a part belongs to), direction, pos_in, level, z_w, z0, slope, ends, pieces (bottom track), track_runs (runs of the wall top track below),
    studs [[lo, side, section]], track, top_track, wall_track, block, under_in (plies between the bottom track and the underside of the wall top track), avoid [[s0, s1]],
    sheathing {thickness_in, material, screw_key, edge_in, sheet_height_in}, zones [[s0, s1]], faces [+1, -1], base {screw, rows, gauge_in, spacing_in}, stud_screws {screw},
    post_screws {screw, rows, gauge_in, spacing_in}, ends_of_panels [{s (strap centre), edge, post (stud numbers from 0), below (member id)}], tie, record, schedule, basis,
    covers [{face, s0, s1, t_in}] (angles on the outside of the bottom track flange: the stud screws pass them too),
    screws_replaced [{face, s0, s1}] (there the screws of a bent clip hold the stud in the bottom track)."""
    f, level, zw, record = Frame(y["direction"], y["pos_in"]), int(y["level"]), float(y["z_w"]), y["record"]
    t, tt, slope = thickness(y["track"]), thickness(y["top_track"]), float(y["slope"])
    deck, cs = lambda s: float(y["z0"]) + slope * s, math.cos(math.atan(slope))
    tags = lambda s: dict(wall_line=next((q[2] for q in y.get("lines", []) if q[0] - 0.01 <= s <= q[1] + 0.01), y["wall_line"]), storey=level)
    half = section(y["studs"][0][2])["depth"] / 2.0
    (a, e), under = y["ends"], float(y["under_in"])
    base, own = model.detail("rake_base", dict(y.get("base") or {}, record=record)), model.detail("rake_stud", dict(y.get("stud_screws") or {}, record=record))
    bottom = [(model.member("%s:BT%d" % (y["id"], i), "bottom_track", f.at(p, 0.0, zw + t / 2.0), f.at(q, 0.0, zw + t / 2.0), y["track"], UP, level, [record], role="rake wall bottom track", **tags((p + q) / 2.0)), p, q) for i, (p, q) in enumerate(y["pieces"], 1)]
    k, axis = tt / 2.0 / cs, [f.u[0] * cs, f.u[1] * cs, slope * cs]
    top = model.member("%s:TT" % y["id"], "top_track", f.at(a, 0.0, deck(a) - k), f.at(e, 0.0, deck(e) - k), y["top_track"], [axis[2] * f.u[0], axis[2] * f.u[1], -cs], level, [record], role="rake wall sloped top track", **tags(a))
    studs = []
    for i, (lo, side, sec) in enumerate(y["studs"], 1):
        p = section(sec); web = lo + p["t"] / 2.0 if side == "lo" else lo + p["flange"] - p["t"] / 2.0
        z_top = min(deck(lo), deck(lo + p["flange"])) - tt / cs
        m = model.member("%s:ST%02d" % (y["id"], i), "stud", f.at(web, 0.0, zw + t), f.at(web, 0.0, z_top), sec, [(1.0 if side == "lo" else -1.0) * x for x in f.u], level, [record], role="rake wall stud", **tags(web))
        studs.append(dict(id=m, lo=lo, hi=lo + p["flange"], web=web, top=z_top, side=side, t=p["t"]))
    size = model.fastener(own["screw"])["size"]
    ct = Connection(model, "C:%s:top" % y["id"], f, f.at(a, 0.0, deck(a) - k), top, [record], level, "rake wall top track", "One %s screw through each flange of the sloped top track into each stud" % size, ends=[(top, "start")], also=[v["id"] for v in studs])
    model.held(top, ct.id, "End of the sloped track held by its stud screws", ("end",))
    straps, z_wall, bases = model.straps_at(level, f.d, f.pos), zw - under + thickness(y["wall_track"]), []
    blocked = [(v["web"] - 0.4, v["web"] + 0.4) for v in studs] + [tuple(q) for q in y.get("avoid", [])]
    for m, p, q in bottom:
        model.screws_from_below(f.d, f.pos, p, q, z_wall, [m] + straps)
        c = Connection(model, "C:%s:base" % m, f, f.at(p, 0.0, zw + t / 2.0), m, [record], level, "rake wall base", "Bottom track screwed to the wall top track with %d rows of %s screws at %g in.; one %s screw in each stud flange" % (int(base["rows"]), model.fastener(base["screw"])["size"], base["spacing_in"], size),
                       ends=[(m, "start")], also=model.on_line("top_track", f.d, f.pos, p, q, zw - 0.5, zw) + straps)
        model.held(m, c.id, "Track end held by the screws of this track piece", ("end",))
        bases.append((c, p, q))
        model.passes(c.id, model.under_track(f.d, f.pos, p, q, z_wall))
        for s in PL.spread(p + 0.6, q - 0.6, float(base["spacing_in"])):
            if any(u + 0.5 < s < v - 0.5 for u, v in y["track_runs"]):
                s = beside(s, both_ways(0.4, 4), lambda x: p + 0.3 < x < q - 0.3 and not any(u < x < v for u, v in blocked))
                for w in screw_row(float(base["gauge_in"]), int(base["rows"])):
                    c.screw(s, w, zw + t + HEAD, DOWN, HEAD + t + under + 0.25, base["screw"], "bottom track through the drag strap to the wall top track" if straps else "bottom track to the wall top track", 2.2, 5)
    panel_ends = y.get("ends_of_panels", [])
    for v in studs:
        mid = (v["lo"] + v["hi"]) / 2.0
        c = next((c for c, p, q in bases if p - 0.01 <= mid <= q + 0.01), None)
        if c is None:
            raise PhysicalDesignError("physical_design: rake stud %s has no bottom track below it" % v["id"])
        c.hold(v["id"])
        model.held(v["id"], c.id, "Rake stud seated in the bottom track and screwed to it", ("start",))
        model.held(v["id"], ct.id, "Rake stud seated below the sloped track and screwed to it", ("end",))
        for face in (1.0, -1.0):
            if not any(abs(mid - q["s"]) < 1.0 for q in panel_ends) and not any(q["face"] * face > 0 and q["s0"] < mid < q["s1"] for q in y.get("screws_replaced", [])):
                over = next((float(q["t_in"]) for q in y.get("covers", []) if q["face"] * face > 0 and q["s0"] - 0.5 < mid < q["s1"] + 0.5), 0.0)
                c.screw(mid, face * (half + t + over + HEAD), zw + t + 0.7, [0.0, -face, 0.0], HEAD + over + t + TIP, own["screw"], "stud to bottom track", 0.95, 3)
            ct.screw(mid, face * (half + tt + HEAD), deck(mid) - tt / cs - 0.75, [0.0, -face, 0.0], HEAD + tt + TIP, own["screw"], "stud to sloped top track", 0.95, 3)
    if y.get("zones"):
        rake_panels(model, y, f, level, zw, half, t, tt, cs, deck, bottom, top, studs, tags)


def rake_panels(model, y, f, level, zw, half, t, tt, cs, deck, bottom, top, studs, tags):
    record, sh = y["record"], model.detail("rake_sheathing", dict(y["sheathing"], record=y["record"]))
    to, edge, key, tf, spread, ends = float(sh["thickness_in"]), float(sh["edge_in"]), sh["screw_key"], max(t, tt), PL.spread, y.get("ends_of_panels", [])
    tie = model.detail("rake_tie", dict(y["tie"], record=record)) if ends else None
    z_strap = zw + float(tie["up_from_in"]) + float(tie["pitch_in"]) * (int(tie["rows"]) - 1) + 1.0 if tie else 0.0
    clear = lambda s, z: z >= z_strap or not any(abs(s - q["s"]) < float(tie["width_in"]) / 2.0 + 0.35 for q in ends)
    posts, length = {q["post"] for q in ends}, HEAD + to + tf + 0.4
    for iz, (p0, p1) in enumerate(y["zones"], 1):
        own, rows = [(i, v) for i, v in enumerate(studs) if p0 - 0.01 <= v["lo"] and v["hi"] <= p1 + 0.01], []
        for u in range(1, 9):
            z = zw + float(sh["sheet_height_in"]) * u
            for (_i, v), (_j, nx) in zip(own, own[1:]):
                g0, g1 = v["hi"] + 0.02, nx["lo"] - 0.02
                if min(v["top"], nx["top"]) >= z + 4.0 and g1 - g0 >= 2.0:
                    rows.append((model.member("%s:Z%d:K%d-%d" % (y["id"], iz, u, len(rows) + 1), "roof_panel_track", f.at(g0, 0.0, z - 1.0), f.at(g1, 0.0, z - 1.0), y["block"], UP, level, [record], role="block of the roof transfer panel", **tags((g0 + g1) / 2.0)), g0, g1, z))
        for face in y["faces"]:
            outer, inward, name = face * (half + tf + to + HEAD), [0.0, -float(face), 0.0], "%s:%d%s" % (y["id"], iz, "+" if face > 0 else "-")
            model.r.m.panel("P:" + name, "roof_transfer_panel", [[round(v, 6) for v in f.at(s, face * (half + tf + to / 2.0), z)] for s, z in ((p0, zw), (p1, zw), (p1, deck(p1)), (p0, deck(p0)))], to, sh["material"], level=level, face="+" if face > 0 else "-",
                            design_record_ids=model.r.link([record]), role="roof transfer panel", fastener_schedule=y["schedule"])
            c = Connection(model, "C:" + name, f, f.at(own[0][1]["web"], 0.0, zw + t + 5.0), own[0][1]["id"], [record], level, "roof transfer panel", y["basis"], also=[v["id"] for _i, v in own[1:]] + [m for m, p, q in bottom if p < p1 and q > p0] + [top] + [r[0] for r in rows])
            c.panel = "P:" + name
            if face == y["faces"][0]:
                for r in rows:
                    model.held(r[0], c.id, "Block held by the sheathing screws of the panel")
            put = lambda s, z, role: c.screw(s, outer, z, inward, length, key, role, 0.45, 1)
            for _m, g0, g1, z in rows:
                for u in (-0.45, 0.45):
                    for s in spread(g0 + 0.4, g1 - 0.4, edge):
                        put(s, z + u, "sheathing to block")
            for _m, p, q in bottom:
                u0, u1 = max(p, p0) + 0.6, min(q, p1) - 0.6
                if u1 > u0:
                    for s in spread(u0, u1, edge):
                        if clear(s, zw + t + 1.4):
                            put(s, zw + t + 1.4, "sheathing to bottom track")
            for s in spread(p0 + 0.6, p1 - 0.6, edge):
                put(s, deck(s) - tt / cs - 1.2, "sheathing to sloped top track")
            for i, v in own:
                if v["top"] - zw > 12.0 and i not in posts:
                    s = (v["lo"] + v["hi"]) / 2.0
                    for z in spread(zw + t + 3.0, v["top"] - 3.0, edge):
                        if clear(s, z):
                            put(s + 0.3, z, "sheathing to rake stud")
    for j, q in enumerate(ends, 1):
        edge_stud, post = studs[q["edge"]], studs[q["post"]]
        c = Connection(model, "C:%s:tie%d" % (y["id"], j), f, f.at(post["web"], 0.0, zw + t + 6.0), post["id"], [record], level, "roof transfer panel tie", tie["basis"],
                       also=[edge_stud["id"], q["below"]] + model.on_line("top_track", f.d, f.pos, q["s"] - 1.0, q["s"] + 1.0, zw - 0.6, zw) + [m for m, p, r in bottom if p < q["s"] + 1.0 and r > q["s"] - 1.0])
        if q["below"] not in model.members:
            raise PhysicalDesignError("physical_design: rake wall %s: the tie strap at %.1f in. names an unknown stud %s" % (y["id"], q["s"], q["below"]))
        for face in (1.0, -1.0):
            tie_strap(c, q["s"], half + tf, face, zw, zw, tie, above=tf + post["t"], below=tf + thickness(model.members[q["below"]]["sec"]))
        d = model.detail("rake_post", dict(y.get("post_screws") or {}, record=record))
        sx = 1.0 if edge_stud["web"] < post["web"] else -1.0
        h0, h1 = zw + t + 3.0, min(edge_stud["top"], post["top"]) - 3.0
        for z in spread(h0, max(h1, h0 + 1.0), float(d["spacing_in"])):
            for w in screw_row(float(d["gauge_in"]), int(d["rows"])):
                c.screw(edge_stud["web"] - sx * (edge_stud["t"] / 2.0 + HEAD), w, z, [sx, 0.0, 0.0], HEAD + edge_stud["t"] + post["t"] + 0.3, d["screw"], "edge stud to end post", 0.7, 3)


def slip_clips(model, y):
    """Slotted clips between a wall top and the truss bottom chords above it.  y: id, pos_in, level, track_top, z_chord, span, stations [[truss number, x]], clip, record, basis."""
    f, z0, zc = Frame("X", y["pos_in"]), float(y["track_top"]), float(y["z_chord"])
    d = model.detail("slip_clip", dict(y.get("clip") or {}, record=y["record"]))
    t, leg, half, n, m = float(d["t_in"]), float(d["leg_in"]), float(d["width_in"]) / 2.0, int(d["per_leg"]), model.material("clip")
    for i, x in y["stations"]:
        track = model.on_line("top_track", "X", y["pos_in"], x - 1.6, x + 0.1, z0 - 0.3, z0)
        if not track:
            raise PhysicalDesignError("physical_design: slotted clips %s: no wall top track below truss %d at x = %.1f in.; name only trusses that cross the wall" % (y["id"], i, x))
        chord = "F:L%d:%s:T%03d" % (int(y["level"]), y["span"], i)
        c = Connection(model, "C:%s:%d" % (y["id"], i), f, f.at(x - 0.8, 0.0, z0 - 0.03), track[0], [y["record"]], int(y["level"]), "slotted top clip", y["basis"], also=[chord])
        model.passes(c.id, model.under_track("X", y["pos_in"], x - 1.6, x + 0.1, z0))
        c.box("clip_angle", x - leg, x, -half, half, z0, z0 + t, "slotted clip angle, leg on the wall track", m, leg=1)
        c.box("clip_angle", x - t, x, -half, half, z0 + t, zc + float(d["height_in"]), "slotted clip angle, slotted leg on the truss chord", m, leg=2)
        for u in screw_row(float(d["gauge_in"]), n):
            c.screw(x - 0.57 * leg, u, z0 + t + HEAD, DOWN, HEAD + t + thickness(model.members[track[0]]["sec"]) + 0.3, d["screw"], "clip angle to wall track", 0.7, 3)
            c.screw(x - t - HEAD, u, zc + float(d["height_in"]) - 1.0, [1.0, 0.0, 0.0], HEAD + t + thickness(model.members[chord]["sec"]) + 0.3, d["screw"], "clip angle to truss chord in the slot", 0.7, 3)


# ---- horizontal panel strip below the bottom chords beside an end wall
def panel_strip(model, y):
    """Sheathing below the first bottom chords beside a rake wall: it holds the joint between the wall and the rake wall against wind.
    y: id, wall_line, pos_in, level, z_top (upper face of the sheathing), across [x0, x1], zones [[y0, y1]], chords [[truss member, x of the screws, "edge" | "joint" | "field"]],
    lines [[y, "edge" | "joint"]] of the strap blocking, sheathing {thickness_in, material, screw_key, edge_in, joint_in, field_in}, blocking {width_in, t_in, per_chord, gauge_in, screw},
    ledger {side (+1 / -1: from the wall towards the strip, along X), x (outside corner), z (outside corner), pieces [[y0, y1]], vertical_in, horizontal_in, t_in, screw, spacing_in,
    sheathing_screw, sheathing_spacing_in}, record, schedule, basis."""
    f, level, record, spread = Frame("Y", y["pos_in"]), int(y["level"]), y["record"], PL.spread
    sh, bl, le = model.detail("strip_sheathing", dict(y["sheathing"], record=record)), model.detail("strip_blocking", dict(y["blocking"], record=record)), model.detail("strip_ledger", dict(y["ledger"], record=record))
    t, tb, tl, z_top, (x0, x1) = float(sh["thickness_in"]), float(bl["t_in"]), float(le["t_in"]), float(y["z_top"]), sorted(y["across"])
    W = lambda x: f.pos - x                                  # across coordinate of a Y line
    gone = [m for m, _x, _r in y["chords"] if m not in model.members]
    if gone:
        raise PhysicalDesignError("physical_design: panel strip %s names unknown truss chords: %s" % (y["id"], ", ".join(gone)))
    ledgers = strip_ledger(model, y, f, le, level, record)
    n, wide = int(bl["per_chord"]), float(bl["width_in"])
    straps = []
    for i, (s, rule) in enumerate(y["lines"], 1):
        g = Frame("X", s)
        m = model.member("%s:BL%d" % (y["id"], i), "strip_blocking", g.at(x0, 0.0, z_top + tb / 2.0), g.at(x1, 0.0, z_top + tb / 2.0), ("flat", wide, tb), g.n, level, [record], role="strap blocking of the panel strip")
        c = Connection(model, "C:" + m, g, g.at(x0, 0.0, z_top + tb / 2.0), m, [record], level, "strip blocking", "%d %s screws from the flat strap into the flange of each bottom chord" % (n, model.fastener(bl["screw"])["size"]), ends=[(m, "start")], also=[q[0] for q in y["chords"]])
        model.held(m, c.id, "Strap blocking screwed to the last chord", ("end",))
        for q, x, _rule in y["chords"]:
            for w in screw_row(float(bl["gauge_in"]), n):
                c.screw(x, w, z_top - HEAD, UP, HEAD + tb + thickness(model.members[q]["sec"]) + 0.3, bl["screw"], "strap blocking to the truss chord", 0.7, 4)
        straps.append((m, s, rule, c))
    step, key, z0, long_ = dict(edge=float(sh["edge_in"]), joint=float(sh["joint_in"]), field=float(sh["field_in"])), sh["screw_key"], z_top - t - HEAD, HEAD + t + tb + 0.35
    for i, (s0, s1) in enumerate(y["zones"], 1):
        pid = "P:%s:%d" % (y["id"], i)
        model.r.m.panel(pid, "horizontal_panel_strip", [[round(v, 6) for v in p] for p in ([x0, s0, z_top - t / 2.0], [x1, s0, z_top - t / 2.0], [x1, s1, z_top - t / 2.0], [x0, s1, z_top - t / 2.0])], t, sh["material"], level=level,
                        design_record_ids=model.r.link([record]), role="horizontal panel strip below the truss bottom chords", fastener_schedule=y["schedule"])
        host = y["chords"][0][0]
        c = Connection(model, "C:%s:%d" % (y["id"], i), f, f.at((s0 + s1) / 2.0, W(y["chords"][0][1]), z_top), host, [record], level, "horizontal panel strip", y["basis"], also=[q[0] for q in y["chords"][1:]] + [q[0] for q in straps if s0 - 0.1 < q[1] < s1 + 0.1] + ledgers)
        c.panel = pid
        model.passes(c.id, [m for m, q in model.members.items() if q["kind"] == "brace_strap" and abs(q["A"][2] - q["B"][2]) < 1e-6 and abs(q["A"][2] - z_top) < 0.1 and s0 < q["A"][1] < s1
                            and min(q["A"][0], q["B"][0]) < x1 and max(q["A"][0], q["B"][0]) > x0], "Sheathing screws that also pass through a brace strap below the bottom chords")
        for q, x, rule in y["chords"]:
            for dx in (-0.4, 0.4) if rule == "joint" else (0.0,):
                for s in spread(s0 + 0.8, s1 - 0.8, step[rule]):
                    c.screw(s, W(x + dx), z0, UP, long_ + thickness(model.members[q]["sec"]) - tb, key, "strip sheathing to the truss chord", 0.45, 1)
        for m, s, rule, _c in straps:
            if s0 - 0.1 < s < s1 + 0.1:
                for ds in (-0.45, 0.45) if rule == "joint" else ((0.45,) if s - s0 < s1 - s else (-0.45,)):
                    for x in spread(x0 + 0.8, x1 - 0.8, step[rule]):
                        c.screw(s + ds, W(x), z0, UP, long_ - 0.1, key, "strip sheathing to the strap blocking", 0.45, 1)
        x_led = float(y["ledger"]["x"]) + float(y["ledger"]["side"]) * 0.55 * float(le["horizontal_in"])
        for a, e in PL.cut([(s0 + 0.8, s1 - 0.8)], gaps(y["ledger"]["pieces"], s0, s1)):
            for s in spread(a, e, float(le["sheathing_spacing_in"])):
                c.screw(s, W(x_led), z0, UP, HEAD + t + tl + 0.35 + max(0.0, float(y["ledger"]["z"]) - z_top), le["sheathing_screw"], "strip sheathing to the ledger angle", 0.45, 1)


def gaps(pieces, s0, s1):
    """The parts of [s0, s1] without a ledger piece."""
    out, last = [], s0
    for a, e in sorted(pieces):
        if a > last:
            out.append((last, a + 0.6))
        last = max(last, e - 0.6)
    return out + ([(last, s1)] if last < s1 else [])


def strip_ledger(model, y, f, d, level, record):
    """Angle on the inner flange of the rake wall bottom track; the sheathing of the strip is screwed to its lower leg."""
    q, out, W = y["ledger"], [], lambda x: f.pos - x
    side, x, z, t, high = float(q["side"]), float(q["x"]), float(q["z"]), float(d["t_in"]), float(d["vertical_in"])
    for i, (a, e) in enumerate(q["pieces"], 1):
        ends = (a, e) if side < 0 else (e, a)                # local z up, local y towards the strip
        m = model.member("%s:LA%d" % (y["id"], i), "ledger", f.at(ends[0], W(x), z), f.at(ends[1], W(x), z), ("angle", high, float(d["horizontal_in"]), t), [side, 0.0, 0.0], level, [record], role="ledger angle of the panel strip", reference_line="outside corner")
        track = model.on_line("bottom_track", f.d, f.pos, a, e, z - 0.6, z + 0.6)
        if not track:
            raise PhysicalDesignError("physical_design: panel strip %s: no rake wall bottom track behind the ledger %.1f to %.1f in." % (y["id"], a, e))
        c = Connection(model, "C:" + m, f, f.at(ends[0], W(x), z), m, [record], level, "ledger to rake wall track", "%s screws at %g in. through the ledger angle into the flange of the rake wall bottom track" % (model.fastener(d["screw"])["size"], d["spacing_in"]), ends=[(m, "start")], also=track)
        model.held(m, c.id, "End of the ledger angle held by its screws", ("end",))
        t_track = max(thickness(model.members[v]["sec"]) for v in track)
        for s in PL.spread(a + 0.8, e - 0.8, float(d["spacing_in"])):
            c.screw(s, W(x + side * (t + HEAD)), z + float(q.get("screw_up_in", 0.63)), [0.0, side, 0.0], HEAD + t + t_track + 0.3, d["screw"], "ledger angle to the bottom track", 0.45, 2)
        model.passes(c.id, model.standing(f.d, f.pos, a - 3.0, e + 3.0, z + 1.0))          # the rake studs stand behind the track flange
        for v in track:
            model.passes("C:%s:base" % v, [m], "Stud-to-track screws of the rake wall that also pass through the ledger angle")
        out.append(m)
    return out


# ---- anchorage of the bottom chord bracing
def brace_set(model, y):
    """Two inclined straps from blocks between bottom chords up to one block between top chords.
    y: id, span, level, pos_in (brace line, Y), z_low (centre of the bottom chords), z_top (centre of the top chords at the line), chord (section), low [[[x, hand], [x, hand]], ...] (the chords beside each lower block),
    top [[x, hand], [x, hand]], strap {width_in, t_in, screw, per_end, pitch_in, block}, clip, chords [bottom chord ids, one pair per lower block], top_chords [ids], record, basis."""
    f, level, record = Frame("X", y["pos_in"]), int(y["level"]), y["record"]
    d, clip, t = model.detail("brace_set", dict(y.get("strap") or {}, record=record)), model.detail("truss_block_clip", y.get("clip")), thickness(y["chord"])
    w, ts, tb, n, pitch, key = float(d["width_in"]), float(d["t_in"]), thickness(d["block"]), int(d["per_end"]), float(d["pitch_in"]), d["screw"]
    middle = lambda pair: (web_faces(pair[0][0], pair[0][1], t)[1] + web_faces(pair[1][0], pair[1][1], t)[0]) / 2.0

    def block(tag, pair, z, chords, role):
        k = chord_block(model, "%s:%s" % (y["id"], tag), f, pair[0], pair[1], t, z, d["block"], level, record, role)
        c = Connection(model, "C:" + k, f, model.members[k]["A"], k, [record], level, "brace set block", "Block between two truss chords, clipped to the chord webs", ends=[(k, "start")], also=chords)
        model.held(k, c.id, "Block end clipped to the chord web", ("end",))
        end_clips(c, web_faces(pair[0][0], pair[0][1], t)[1], web_faces(pair[1][0], pair[1][1], t)[0], z, tb, t, t, clip, "chord web")
        return k
    upper = block("T", y["top"], float(y["z_top"]), y["top_chords"], "block between truss top chords")
    side = -tb / 2.0 - ts / 2.0
    for i, (pair, chords) in enumerate(zip(y["low"], y["chords"]), 1):
        lower = block("L%d" % i, pair, float(y["z_low"]), chords, "block between truss bottom chords")
        xa, xb = middle(pair), middle(y["top"])
        g = 1.0 if xb > xa else -1.0
        A, B = [xa, float(y["z_low"])], [xb - g * 3.0, float(y["z_top"])]
        L = math.hypot(B[0] - A[0], B[1] - A[1]); ax = [(B[0] - A[0]) / L, (B[1] - A[1]) / L]
        reach = pitch * (n - 1) / 2.0 + 0.6                  # the strap laps the block web with half its screws on each side of the centre
        P, Q = [[A[0] - ax[0] * reach, A[1] - ax[1] * reach], [B[0] + ax[0] * reach, B[1] + ax[1] * reach]]
        m = model.member("%s:S%d" % (y["id"], i), "brace_strap", f.at(P[0], side, P[1]), f.at(Q[0], side, Q[1]), ("flat", w, ts), [-ax[1], 0.0, ax[0]], level, [record], role="inclined strap of a brace set", line_in=y["pos_in"])
        for end, point, centre, host in (("start", P, A, lower), ("end", Q, B, upper)):
            c = Connection(model, "C:%s:%s" % (m, end[0].upper()), f, f.at(point[0], side, point[1]), m, [record], level, "brace set strap", y["basis"], ends=[(m, end)], also=[host])
            for u in screw_row(pitch * (n - 1), n):
                c.screw(centre[0] + ax[0] * u, side - ts / 2.0 - HEAD, centre[1] + ax[1] * u, [0.0, 1.0, 0.0], HEAD + ts + tb + 0.3, key, "inclined strap to block", 0.0, 0)


def brace_clip(model, y):
    """Bent clip that ties a brace strap to the face of a cross wall.  y: id, direction, pos_in (wall), level, s (station of the brace line along the wall), side (+1 / -1: wall face), face_in (distance of the
    steel or sheathing face from the wall centre), z (upper face of the strap), strap (member id), stud (rake stud id), track (member id), clip {t_in, width_in, height_in, leg_in, screw, heights_in, gauge_in,
    strap_screw, strap_screws}, record, basis."""
    f, side, s, face, z = Frame(y["direction"], y["pos_in"]), float(y["side"]), float(y["s"]), float(y["face_in"]), float(y["z"])
    d, m = model.detail("brace_clip", dict(y.get("clip") or {}, record=y["record"])), model.material("clip")
    for part in ("strap", "stud", "track"):
        if y[part] not in model.members:
            raise PhysicalDesignError("physical_design: brace clip %s names an unknown %s: %s" % (y["id"], part, y[part]))
    t, half, leg = float(d["t_in"]), float(d["width_in"]) / 2.0, float(d["leg_in"])
    c = Connection(model, "C:" + y["id"], f, f.at(s, side * face, z), y["track"], [y["record"]], int(y["level"]), "brace strap to cross wall", y["basis"], also=[y["stud"], y["strap"]])
    c.box("clip_angle", s - half, s + half, side * face, side * (face + leg), z, z + t, "bent clip, leg on the brace strap", m, leg=1)
    c.box("clip_angle", s - half, s + half, side * face, side * (face + t), z + t, z + float(d["height_in"]), "bent clip, leg on the wall", m, leg=2)
    grip = face - section(model.members[y["stud"]]["sec"])["depth"] / 2.0 + thickness(model.members[y["stud"]]["sec"])
    for h in d["heights_in"]:
        for u in screw_row(float(d["gauge_in"]), 2):
            c.screw(s + u, side * (face + t + HEAD), z + h, [0.0, -side, 0.0], HEAD + t + grip + 0.3, d["screw"], "bent clip to the wall", 0.7, 3)
    t_strap = float(model.members[y["strap"]]["sec"][2])
    for u in screw_row(float(d.get("strap_gauge_in", 1.2)), int(d["strap_screws"])):
        c.screw(s, side * (face + leg / 2.0 + u), z - t_strap - HEAD, UP, HEAD + t_strap + t + 0.3, d["strap_screw"], "brace strap to the bent clip", 0.7, 3)


# ---- flat strap on the roof deck as the chord of the roof diaphragm
def chord_strap(model, y):
    """y: id, level, pos_in (Y of the strap centre), z0, slope, deck_top_in (from the underside of the deck to its upper face, square to the deck), pieces [[x0, x1]] that overlap by the lap,
    strap {width_in, t_in, screw, rows, gauge_in, spacing_in, lap_in, lap_screws, end_screws, grip_in}, deck (panel id), receivers [member ids below: truss top chords, sloped tracks], record, basis."""
    level, record, f = int(y["level"]), y["record"], Frame("X", y["pos_in"])
    d, cs = model.detail("chord_strap", dict(y.get("strap") or {}, record=record)), math.cos(math.atan(float(y["slope"])))
    sn, w, t, rows, gauge, key = float(y["slope"]) * cs, float(d["width_in"]), float(d["t_in"]), int(d["rows"]), float(d["gauge_in"]), d["screw"]
    normal, along = [0.0, -sn, cs], [0.0, cs, sn]            # square to the deck and up the slope
    z_under = float(y["z0"]) + float(y["slope"]) * f.pos
    at = lambda x, u, h: [x, f.pos + along[1] * u + normal[1] * h, z_under + along[2] * u + normal[2] * h]
    top, made, lap, pieces = float(y["deck_top_in"]), [], float(d["lap_in"]), sorted(y["pieces"])
    receivers = [m for m in y["receivers"] if m in model.members]
    if len(receivers) != len(y["receivers"]):
        raise PhysicalDesignError("physical_design: chord strap %s names unknown members: %s" % (y["id"], ", ".join(sorted(set(y["receivers"]) - set(receivers)))))
    for (a, b), (p, q) in zip(pieces, pieces[1:]):
        if abs((b - p) - lap) > 0.05:
            raise PhysicalDesignError("physical_design: chord strap %s: the pieces overlap by %.2f in., the record has a lap of %g in." % (y["id"], b - p, lap))
    for i, (a, b) in enumerate(pieces, 1):
        h = top + t * (0.5 + (i + 1) % 2)                    # every second piece lies on its neighbours
        m = model.member("%s:%d" % (y["id"], i), "chord_strap", at(a, 0.0, h), at(b, 0.0, h), ("flat", w, t), along, level, [record], role="chord strap on the roof deck")
        c = Connection(model, "C:" + m, f, at(a, 0.0, h), m, [record], level, "roof chord strap", y["basis"], ends=[(m, "start")])
        c.panel = need(y, "deck", "chord strap " + y["id"])
        model.held(m, c.id, "End of the chord strap held by its screws", ("end",))
        made.append((m, a, b, h, c))
    for i, (m, a, b, h, c) in enumerate(made):
        near = [r for r in receivers if min(model.members[r]["A"][0], model.members[r]["B"][0]) < b + 2.0 and max(model.members[r]["A"][0], model.members[r]["B"][0]) > a - 2.0]
        c.hold(*near)
        screw = lambda x, u, h_, length, role: c.screw(x, along[1] * u + normal[1] * h_, at(x, u, h_)[2], [-v for v in normal], length, key, role, 0.4, 3)
        first, last = i == 0, i == len(made) - 1
        s0, s1 = a + (0.6 + 0.0 if first else lap + 0.8), b - (0.6 if last else lap + 0.8)
        for x in PL.spread(s0, s1, float(d["spacing_in"])):
            for u in screw_row(gauge, rows):
                screw(x, u, h + t / 2.0 + HEAD, HEAD + h + t / 2.0 + float(d["grip_in"]), "chord strap to the roof deck")
        if not last:                                         # the lap with the next piece
            nxt = made[i + 1]; c.hold(nxt[0]); per = int(d["lap_screws"]) // rows
            for x in [nxt[1] + 0.8 + (lap - 1.6) * j / max(1, per - 1) for j in range(per)]:
                for u in screw_row(gauge, rows):
                    screw(x, u, max(h, nxt[3]) + t / 2.0 + HEAD, HEAD + max(h, nxt[3]) + t / 2.0 + float(d["grip_in"]), "lap of two chord strap pieces")
        for end, sx, own in ((a, 1.0, first), (b, -1.0, last)):
            if own:                                          # further screws into the sloped track of the end wall
                for x, u in y["end_stations"][0 if sx > 0 else 1]:
                    screw(x, u, h + t / 2.0 + HEAD, HEAD + h + t / 2.0 + float(d["grip_in"]), "chord strap to the sloped top track")
                if len(y["end_stations"][0 if sx > 0 else 1]) != int(d["end_screws"]):
                    raise PhysicalDesignError("physical_design: chord strap %s: %d end screws are set out, the record has %d" % (y["id"], len(y["end_stations"][0 if sx > 0 else 1]), int(d["end_screws"])))


def build_roof(model, roof):
    for y in roof.get("trusses", []):
        trusses(model, y)
    for y in roof.get("transfer_panels", []):
        transfer_panel(model, y)
    for y in roof.get("rake_walls", []):
        rake_wall(model, y)
    for y in roof.get("slip_clips", []):
        slip_clips(model, y)
    for y in roof.get("panel_strips", []):
        panel_strip(model, y)
    for y in roof.get("brace_sets", []):
        brace_set(model, y)
    for y in roof.get("brace_clips", []):
        brace_clip(model, y)
    for y in roof.get("chord_straps", []):
        chord_strap(model, y)
