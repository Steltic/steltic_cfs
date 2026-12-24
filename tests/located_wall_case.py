"""A small two-storey building with a set-out, for the tests of the detailed wall model (inches).

Plan 240 x 192 in., storeys of 120 in.  Line X:S (y = 0) has a strap-braced bay, a door in storey 1 and a window in storey 2;
line Y:W (x = 0) has a sheathed panel with an edge ply; line X:N (y = 192) is a plain bearing wall.  Joists and single-slope trusses
run from X:S to X:N; the roof has a transfer panel at X:S and a rake wall above Y:W.  All values are invented for the tests.
"""
import copy
import json

T54, T68, T97, T118 = .0566, .0713, .1017, .1242
DECK, RIM = .71875, 12.0 + 2 * T97
FLOOR = RIM + DECK
LEVEL = [0.0, 120.0, 240.0]
WALL_TOP = [None, LEVEL[1] - FLOOR, LEVEL[2]]            # upper face of the top track of storey 1 and 2
OVER = LEVEL[1] + T97                                    # underside of the storey 2 bottom track on the hat strips
BAY, PANEL = (12.0, 156.0), (24.0, 168.0)
PACK_X = [[0.0, "lo", "600S250-118"], [2.5, "hi", "600S250-118"], [9.5, "lo", "600S250-118"], [12.0, "hi", "600S250-118"]]
PACK_Y = [[0.0, "hi", "600S250-68"], [2.5, "lo", "600S250-118"], [5.0, "hi", "600S250-118"], [12.0, "lo", "600S250-118"], [14.5, "hi", "600S250-118"]]
ROD_X, ROD_Y = 7.25, 9.75
JOISTS = [30.0, 46.0, 62.0, 78.0, 94.0, 110.0, 126.0, 160.0, 178.0, 194.0, 216.0, 232.0]
TRUSSES = [[10.32, 1], [33.0, 1], [57.0, 1], [81.0, 1], [105.0, 1], [129.0, 1], [158.0, 1], [182.0, 1], [206.0, 1], [230.0, -1]]
B = 1.625                                                # flange of the 162 studs
SLOPE, Z0 = 1 / 6.0, 252.0                               # underside of the roof deck
RECORDS = dict(wall_lines=["wall-S", "wall-W"], studs=["stud", "chord-S", "chord-W", "jamb"], holddowns=["hd-S", "hd-W"], anchorage=["anch"], collectors=["coll-S", "coll-W"], framing=["J1", "H1", "T1"], diaphragms=["dia"],
               connections=["conn-stud-track", "conn-bridging", "conn-jamb", "conn-tie", "conn-stitch", "conn-strap", "conn-header", "conn-sill", "conn-rim", "conn-floor", "conn-bearing", "conn-brace", "conn-plate", "conn-block",
                            "conn-truss", "conn-truss-brace", "conn-roof-S", "conn-roof-W", "conn-strip", "conn-chord", "conn-floor-tie"])


def free(p, q, step, holes):
    """Stations from p to q at about the step, moved out of the holes."""
    n, out = max(1, round((q - p) / step)), []
    for j in range(n + 1):
        s = p + (q - p) * j / n
        for d in (0.0, .5, -.5, 1.0, -1.0, 1.5, -1.5, 2.0, -2.0, 2.5, -2.5, 3.0, -3.0):
            if p <= s + d <= q and not any(a < s + d < b for a, b in holes) and all(abs(s + d - o) > .8 for o in out):
                out.append(round(s + d, 3)); break
    return out


def packs(line):
    (a, e), w = (BAY, 14.5) if line == "S" else (PANEL, 17.0)
    return [(a, a + w), (e - w, e)]


def storey(line, k):
    """Selections and set-out of one wall storey."""
    x = line in "SN"
    track = dict(section="600T250-118" if line == "S" else "600T200-68", material="STEEL", record="connections/conn-stud-track")
    st = dict(track=track, top_track=dict(track, record="collectors/coll-%s" % line) if line != "N" else dict(track), frame_record="connections/conn-stud-track",
              stud=dict(section="600S162-54", material="STEEL", spacing_in=24.0, record="studs/stud"), jamb_tie_record="connections/conn-jamb",
              bridging=dict(section="150U050-54", record="connections/conn-bridging", block="362S162-54", block_every_in=96.0, basis="Channel through the studs with a clip angle at every stud"))
    if x:
        if k == 1:
            studs = [[s, "lo"] for s in JOISTS]
        else:
            studs = [[s - .03, "lo"] if g > 0 else [s + .03 - B, "hi"] for s, g in TRUSSES]
        run = (-3.07, 243.07)
        gone = [(a - .1, e + .1) for a, e in packs("S")] + [(170.7, 213.3)] if line == "S" else []
        studs = [s for s in studs if not any(s[0] < e and s[0] + B > a for a, e in gone)]
        studs += [[run[0] + .02, "lo"], [run[1] - .02 - B, "hi"]]
    else:
        run = (3.2, 188.8)
        studs = [[3.22, "hi"], [48.0, "lo"], [71.19, "lo"], [96.0, "lo"], [119.19, "lo"], [144.0, "lo"], [187.155, "lo"]]
    door = line == "S" and k == 1
    so = dict(z_bottom=0.0 if k == 1 else OVER if line != "N" else LEVEL[1], z_top=WALL_TOP[k], bottom_pieces=[[run[0], 174.0], [210.0, run[1]]] if door else [list(run)], top_pieces=[list(run)], studs=sorted(studs))
    if line == "S":
        st.update(segments_ft=[[1.0, 13.0]], chord=dict(section="600S250-118", material="STEEL", n=4, plies=PACK_X, record="studs/chord-S",
                                                        tie=dict(record="connections/conn-tie", basis="Tie plates on both faces across the plies", plies=[0, 1, 2, 3], clear_ends_in=30.0, spacing_in=24.0, t_in=T97, height_in=6.5, per_ply=3, pitch_in=2.5, screw="q")),
                  rod=dict(offset_in=ROD_X, d_in=1.5, material="ROD", record="holddowns/hd-S"),
                  strap=dict(width_in=5.5, t_in=T97, gusset_t_in=T97, filler_t_in=T118, cut_in=8.0, rows=9, per_row=3, pitch_in=1.0, gauge_in=1.75, n_chord=20, chord_pitch_in=1.0, n_track=24, track_rows=2, track_len_in=22.0, screw_key="q",
                             screw="1/4 in.", faces=2, material="STEEL", record="wall_lines/wall-S", connection_record="connections/conn-strap", basis="Strap end with 27 screws to a gusset plate"))
    if line == "W":
        st.update(segments_ft=[[2.0, 14.0]], chord=dict(section="600S250-118", material="STEEL", n=5, plies=PACK_Y, record="studs/chord-W",
                                                        tie=dict(record="connections/conn-stitch", basis="Tie plates on both faces across the inner plies", plies=[1, 2, 3, 4], clear_ends_in=10.0, spacing_in=12.0, t_in=T97, height_in=6.5, per_ply=3, pitch_in=2.5, screw="q"),
                                                        edge_ply=dict(record="connections/conn-stitch", screw="q", rows=2, gauge_in=3.0, spacing_in=6.0, end_in=2.5)),
                  rod=dict(offset_in=ROD_Y, d_in=1.5, material="ROD", record="holddowns/hd-W"),
                  sheathing=dict(thickness_in=.4375, edge_in=6.0, field_in=12.0, sheet_width_in=48.0, faces=2, material="OSB", screw="No. 10 screws", screw_key="10", record="wall_lines/wall-W", schedule="No. 10 at 6 in.", sheets="4 ft wide sheets",
                                 basis="Sheathing on this face, No. 10 screws at 6 in. on panel edges and 12 in. in the field"))
        if k == 2:
            st.update(tie_spots=[[24.0, 26.5], [165.5, 168.0]], tie_depth_in=2.9)
    if k == 1:
        webs = [(s if d == "lo" else s + B) for s, d in studs]
        holes = [(w - 1.3, w + 1.3) for w in webs] + [(a - 1.2, e + 1.2) for a, e in (packs(line) if line != "N" else [])] + ([(169.0, 215.0)] if line == "S" else [])
        st["anchor"] = dict(stations=free(run[0] + 6.0, run[1] - 6.0, 32.0, holes), d_in=.625, embed_in=8.0, washer_in=[2.0, 2.5, .25], material="ANCHOR", record="anchorage/anch", basis="Anchor rods through the bottom track")
    return st, so


def openings():
    jamb = dict(n_jack=1, n_king=1, section="600S162-54", material="STEEL", record="studs/jamb")
    header = dict(section="1200S200-68", material="STEEL", n=2, record="framing/H1", clip_record="connections/conn-header", n_clip=12)
    common = dict(line="X:S", start_ft=14.5, width_ft=3.0, header=header, jamb=jamb, cap_track="600T200-68", sill_track="600T200-54", sill_record="connections/conn-sill", cripple="600S162-54")
    return [dict(common, id="X:S:S1:O1", story=1, kind="door", above_in=T97, keep_clear=[[x + 1.2, x + 1.95] for x in JOISTS]),
            dict(common, id="X:S:S2:O1", story=2, kind="window", sill_in=35.0, above_in=0.0, keep_clear=[[x - 1.75, x + 1.75] for x, _g in TRUSSES])]


def floor_line(line):
    x = line in "SN"
    f = dict(id=line, wall_line=("X:" if x else "Y:") + line, direction="X" if x else "Y", pos_in=192.0 if line == "N" else 0.0, level=1, z_track=WALL_TOP[1], z_above=OVER if line != "N" else LEVEL[1],
             section="1200T300-97" if x else "1200S300-97", record="connections/conn-rim")
    cuts = {"S": [3.12, 11.9, 26.6, 141.4, 156.1, 170.65, 174.1, 209.9, 213.35, 243.07], "N": [3.12, 243.07], "W": [-3.0, 23.9, 41.1, 150.9, 168.1, 195.0]}[line]
    f["pieces"] = [[a, e] for a, e in zip(cuts[::2], cuts[1::2])]
    webs = [s if d == "lo" else s + B for k in (1, 2) for s, d in storey(line, k)[1]["studs"]]
    holes = [(w - .45, w + .45) for w in webs] + ([(j - .3, j + 3.3) for j in JOISTS] if x else [])
    f["groups"] = []
    for a, e in f["pieces"]:
        p, q = (a + 1.2, e - 1.2) if x else (max(a + 1.2, 3.8), min(e - 1.2, 188.2))         # only where the track below runs
        f["groups"].append(dict(s0=a, s1=e, xs=free(p, q, 6.0, holes), screw="q" if line != "N" else "10", gauge_in=1.0, record="connections/conn-floor", basis="Two rows of screws through the floor member", hats=[[max(a, -3.07), min(e, 243.07)] if x else [max(a, 3.2), min(e, 188.8)]]))
    if x:
        f["avoid"] = [[j - .35, j + 2.0] for j in JOISTS]
    if line == "N":
        for g in f["groups"]:
            g["gauge_above_in"] = 1.9
    else:
        f["hat"] = dict(t_in=T97, half_in=1.7, out_in=2.9)
    if line == "W":
        f["strap"] = dict(plies=1, width_in=6.0, t_in=T118, record="collectors/coll-W", ends=[-3.0, 195.0])
    return f


def rods():
    out = []
    for line, pos, plies, off, (a, e), d in (("S", 0.0, PACK_X, ROD_X, BAY, "X"), ("W", 0.0, PACK_Y, ROD_Y, PANEL, "Y")):
        strap = T118 if line == "W" else 0.0
        for end, s in (("A", a + off), ("B", e - off)):
            zp, blocks = WALL_TOP[1] + strap, []
            for o, side, sec in plies:
                lo = a + o if end == "A" else e - o - 2.5
                on = lo < s + 7.25 - .01 and lo + 2.5 > s - 7.25 + .01
                blocks.append([lo, side if end == "A" else ("hi" if side == "lo" else "lo"), sec, zp + (1.75 if on else 0.0), OVER])
            out.append(dict(key="%s:%s:G1%s" % (d, line, end), wall_line="%s:%s" % (d, line), direction=d, pos_in=pos, s=s, d_in=1.5, material="ROD", nut_material="NUT", record="holddowns/hd-" + line, anchor_record="anchorage/anch", block_record="connections/conn-block",
                            embedment_text="The rod is embedded in the concrete below; anchorage by the foundation designer", plate=dict(length_in=14.5, width_in=6.0, t_in=1.75, record="connections/conn-plate"),
                            stories=[dict(k=1, z0=0.0, z_plate=zp, z_joint=LEVEL[1] + 8.0, blocks=blocks), dict(k=2, z0=LEVEL[1], z_plate=LEVEL[2] + strap, z_joint=None)]))
    return out


def roof():
    st, y0, y1 = TRUSSES, -1.3117, 193.3117
    truss = dict(level=2, z_b=LEVEL[2], z0=Z0, slope=SLOPE, chord="362S162-54", vertical="362S162-54", stations=st, heel_record="connections/conn-truss", heel=dict(basis="Clip angle on each side of the truss heel"), supplier="truss supplier",
                 detail_ref=dict(id="TRUSS-WEBS", revision="1"), interface_id="IF:truss-webs", web_text="Truss webs by the truss supplier",
                 brace=dict(width_in=1.5, t_in=T54, block="250S162-54", block_every_in=96.0, record="connections/conn-truss-brace", basis="Flat strap below the bottom chords", zones=[[st[0][0] - .15, st[-1][0] + .15]]),
                 spans=[dict(id="T1", y0=y0, y1=y1, pos=[0.0, 192.0], record="framing/T1", heel_u=[[-1.1, 1.1], [-1.1, 1.1]], n_joint=8, brace_lines=[60.0, 126.0])])
    studs = storey("S", 2)[1]["studs"]
    webs = [s if d == "lo" else s + B for s, d in studs] + [170.75, 172.375, 174.0, 210.0, 211.625, 213.25]
    transfer = dict(id="RP:S", level=2, pos_wall=0.0, y_v=y0, face=-1, z_w=LEVEL[2], z_top=Z0 + SLOPE * (y0 - 1.8125) - .02, span="T1", tag="A", stations=st, vertical="362S162-54", chord="362S162-54", section="362T200-54",
                    sheathing=dict(thickness_in=.4375, material="OSB", screw_key="8", edge_in=4.0, sheet_height_in=48.0), holes=[[a - .08, e + .08] for a, e in packs("S")] + [[-3.1, 3.1]], post="362S162-54", avoid=[[w - .3, w + .3] for w in webs],
                    record="connections/conn-roof-S", schedule="No. 8 at 4 in. on all edges", basis="Sheathing on the outer face, No. 8 screws at 4 in.",
                    tie=dict(width_in=3.15, t_in=T97, cols=[-1.2, -.4, .4, 1.2], rows=2, pitch_in=.8, up_from_in=4.2, down_from_in=.7, screw="q", basis="Tie strap from the end post to the wall top track"))
    zw, (a, e) = LEVEL[2] + T118, PANEL
    rake_studs = sorted([[-3.05, "lo", "600S162-54"], [a - B, "hi", "600S162-54"], [a, "lo", "600S250-97"], [e - 2.5, "hi", "600S250-97"], [e, "lo", "600S162-54"], [195.05 - B, "hi", "600S162-54"]] + [[s, "lo", "600S162-54"] for s in (45.0, 66.0, 87.0, 108.0, 129.0, 145.0)])
    number = {round(s[0], 3): i for i, s in enumerate(rake_studs)}
    below = [s if d == "lo" else s + B for s, d in storey("W", 2)[1]["studs"]] + [p + o + (0.0 if d == "lo" else 2.5) for p in [a] for o, d, _s in PACK_Y] + [e - o - (0.0 if d == "lo" else 2.5) for o, d, _s in PACK_Y]
    rake = dict(id="RW:W", wall_line="Y:W", direction="Y", pos_in=0.0, level=2, z_w=zw, z0=Z0, slope=SLOPE, ends=[-3.05, 195.05], pieces=[[-3.05, 33.75 - 7.27], [33.75 + 7.27, 158.25 - 7.27], [158.25 + 7.27, 195.05]], track_runs=[[3.2, 188.8]], studs=rake_studs,
                track="600T200-54", top_track="600T200-68", wall_track="600T200-68", block="600T200-54", under_in=T118 + T68, avoid=[[w - .3, w + .3] for w in below], zones=[[a - B, e + B]], faces=[1],
                sheathing=dict(thickness_in=.4375, material="OSB", screw_key="8", edge_in=4.0, sheet_height_in=48.0), record="connections/conn-roof-W", schedule="No. 8 at 4 in. on all edges", basis="Sheathing on the outer face, No. 8 screws at 4 in.",
                ends_of_panels=[dict(s=a + 1.25, edge=number[round(a - B, 3)], post=number[a], below="W:Y:W:S2:P1A:C1"), dict(s=e - 1.25, edge=number[e], post=number[e - 2.5], below="W:Y:W:S2:P1B:C1")],
                tie=dict(width_in=3.0, t_in=T97, cols=[-.45, .45], rows=2, pitch_in=.75, up_from_in=.85, down_from_in=.95, screw="q", basis="Tie strap on each face from the end post to the chord pack below"))
    return dict(trusses=[truss], transfer_panels=[transfer], rake_walls=[rake])


DETAILS = dict(
    stud_track=dict(screw="10", per_flange=1), bridging=dict(levels=[1 / 3.0, 2 / 3.0]),
    bridging_clip=dict(t_in=T54, leg_in=1.5, leg_short_in=1.2, per_leg=2, gauge_in=.8, gauge_web_in=3.2, width_in=4.4, screw="10"),
    bridging_block_clip=dict(t_in=T54, leg_in=1.5, per_leg=2, gauge_in=1.8, gauge_web_in=1.8, width_in=3.0, screw="10"),
    jamb_tie=dict(t_in=T54, height_in=3.0, spacing_in=24.0, end_in=8.0, per_ply=1, screw="10"), header_clip=dict(t_in=T68, leg_in=2.0, height_in=10.0, screw="10"),
    cap_track=dict(screw="10", per_flange=1, spacing_in=12.0, end_in=3.0), header_track=dict(screw="10", spacing_in=12.0, end_in=3.0),
    sill=dict(t_in=T54, leg_in=1.5, width_in=4.0, per_leg=2, gauge_in=2.4, gauge_web_in=2.4, cripple_spacing_in=24.0, per_flange=1, screw="10"),
    floor_member_stitch=dict(screw="10", rows=2, gauge_in=6.0, spacing_in=12.0, end_in=2.0), joist_stiffener=dict(screw="10", heights_in=[2.0, 6.0, 10.0], gauge_in=2.0), joist_bearing=dict(screw="10", stations_in=[.85, 2.35]),
    joist_brace=dict(screw="10"), joist_block_clip=dict(t_in=T54, leg_in=1.5, height_in=8.0, per_leg=2, pitch_in=5.0, screw="10"), rod_plate=dict(take_up_in=2.0),
    chord_block_tie=dict(t_in=T97, height_in=6.5, per_ply=3, pitch_in=2.5, screw="q"), jamb_block_tie=dict(t_in=T54, height_in=3.0, per_ply=1, screw="10"),
    truss_heel=dict(t_in=T54, width_in=3.2, height_in=3.2, leg_in=1.5, web_heights_in=[1.3, 2.6], flange_stations_in=[.55, 1.15], screw="10"), truss_joint=dict(rows=2, gauge_in=1.4, length_in=2.4, screw="10"),
    truss_brace=dict(screw="10"), truss_block_clip=dict(t_in=T54, leg_in=1.5, height_in=1.9, per_leg=2, pitch_in=1.0, screw="10"), transfer_base=dict(screw="10", spacing_in=5.0), transfer_post=dict(screw="10", spacing_in=12.0),
    rake_base=dict(screw="10", rows=2, gauge_in=3.0, spacing_in=5.0), rake_stud=dict(screw="10"), rake_post=dict(screw="10", rows=2, gauge_in=3.0, spacing_in=6.0))


def case(with_roof=True):
    """(calculation package with physical_design, set-out)."""
    pkg = {table: [dict(id=i) for i in ids] for table, ids in RECORDS.items()}
    lines, walls = {}, {}
    for line, key, d, pos, end in (("S", "X:S", "X", 0.0, 20.0), ("N", "X:N", "X", 16.0, 20.0), ("W", "Y:W", "Y", 0.0, 16.0)):
        placed = {str(k): storey(line, k) for k in (1, 2)}
        lines[key] = dict(direction=d, pos_ft=pos, start_ft=0.0, end_ft=end, analysis_line=key, stories={k: v[0] for k, v in placed.items()})
        walls[key] = {k: v[1] for k, v in placed.items()}
    pkg["physical_design"] = dict(
        schema="steltic.cfs_physical_design", version=1, kind="wall", wall_lines=lines, details=copy.deepcopy(DETAILS),
        materials={m: dict(specification=m.lower()) for m in ("STEEL", "SCREW", "ROD", "NUT", "PLATE", "ANCHOR", "OSB", "DECK")},
        fasteners={k: dict(size=s, d_in=d, material="SCREW") for k, s, d in (("8", "No. 8", .164), ("10", "No. 10", .19), ("q", "1/4 in.", .25))},
        part_materials=dict(member="STEEL", clip="STEEL", plate_strap="STEEL", plate="PLATE", nut="NUT"), foundation=dict(responsible_party="foundation designer", detail_ref=dict(id="FOUNDATION", revision="1")),
        coverage={k: "modelled at their set-out" for k in ("primary_members", "secondary_members", "openings", "connections")})
    joists = dict(id="S-N", level=1, pos=[0.0, 192.0], z_bottom=WALL_TOP[1] + T97, seat_in=T97, end_gap=T97 + .125, joists=[[x, "1200S200-68", "framing/J1", "L1-S-N"] for x in JOISTS], bearing_record="connections/conn-bearing",
                  stiffener=dict(section="362S162-68", record="connections/conn-bearing"),
                  brace=dict(width_in=1.5, t_in=T54, block="1000S162-54", block_every_in=144.0, record="connections/conn-brace", basis="Flat strap below the bottom flanges", lines=[64.0, 128.0], zones=[[3.3, 236.7]]))
    jambs = [dict(key="JB:X:S:S2:%d" % i, direction="X", pos_in=0.0, level=1, wall_line="X:S", records=["studs/jamb"], plies=[[lo, side, "600S162-54", WALL_TOP[1], OVER] for lo in los])
             for i, (side, los) in enumerate((("hi", (174.0 - B, 174.0 - 2 * B)), ("lo", (210.0, 210.0 + B))), 1)]
    rect = [[-3.0, -3.0], [243.0, -3.0], [243.0, 195.0], [-3.0, 195.0]]
    so = dict(walls=walls, openings=openings(), floor_lines=[floor_line(n) for n in "SNW"], joist_bays=[joists], rods=rods(), jamb_blocks=jambs,
              interfaces=[dict(id="IF:truss-webs", scope="delegated", responsible_party="truss supplier", representation="Truss webs", detail_ref=dict(id="TRUSS-WEBS", revision="1"))],
              decks=[dict(id="D:L1", kind="floor", vertices=[[x, y, LEVEL[1] - DECK / 2] for x, y in rect], thickness_in=DECK, material="DECK", level=1, role="floor deck", records=["diaphragms/dia"])],
              reference_system=dict(basis="grid", levels=[dict(level=i, name="Level %d" % i, elevation_in=z) for i, z in enumerate(LEVEL)], grids=[]))
    if with_roof:
        so["roof"] = roof()
        so["wall_top_straps"] = [dict(id="L2:W:DS1", wall_line="Y:W", direction="Y", pos_in=0.0, level=2, z=LEVEL[2] + T118 / 2, width_in=6.0, t_in=T118, ends=[-3.0, 195.0], record="collectors/coll-W", held_by=["C:RW:W:BT1:base", "C:RW:W:BT3:base"])]
        so["decks"].append(dict(id="D:R", kind="roof", vertices=[[x, y, Z0 + SLOPE * y + .234] for x, y in rect], thickness_in=.46875, material="DECK", level=2, role="sloped roof deck", records=["diaphragms/dia"]))
    else:                                                # without a roof the rods end on the bare wall top and nothing holds a strap there
        for q in so["rods"]:
            q["stories"][1]["z_plate"] = LEVEL[2]
        for storey_ in lines["Y:W"]["stories"].values():
            storey_.pop("tie_spots", None)
    return copy.deepcopy((pkg, so))                      # a test may change its case without touching the lists above


def add_edge_parts(pkg, so):
    """Panel strip beside the rake wall, brace set, bent clip, chord strap, tie straps at a jamb and further heel screws."""
    roof, top = so["roof"], LEVEL[2]
    truss, span, rake = roof["trusses"][0], roof["trusses"][0]["spans"][0], roof["rake_walls"][0]
    chord = lambda i: "F:L2:T1:T%03d" % i
    line = 66.8                                          # brace line at the rake stud 66.0 to 67.6
    span["brace_lines"], truss["brace"]["zones"], truss["brace"]["block_every_in"] = [line, 126.0], [[3.6, 230.15]], 150.0      # the blocks leave the bays of the brace set free
    span["chord_screws"] = [dict(end="A", trusses=[1, 2, 3], at=[[.5, 2.3], [1.1, 2.3], [.5, 3.2], [1.1, 3.2]], screw="10")]
    ledger = [[4.5, 23.5], [41.5, 64.0], [69.6, 150.5], [168.5, 187.5]]      # open at the tie straps, rod plates and the bent clip
    rake["screws_replaced"] = [dict(face=-1, s0=64.8, s1=68.8)]
    rake["covers"] = [dict(face=-1, s0=a, s1=e, t_in=T97) for a, e in ledger]
    roof["panel_strips"] = [dict(id="ES:W", wall_line="Y:W", pos_in=0.0, level=2, z_top=top - T54, across=[3.6, 58.8], zones=[[4.5, 187.5]], chords=[[chord(1), 11.1, "field"], [chord(2), 33.8, "joint"], [chord(3), 57.8, "edge"]],
                                 lines=[[5.8, "edge"], [96.0, "joint"], [186.2, "edge"]], sheathing=dict(thickness_in=.4375, material="OSB", screw_key="8", edge_in=4.0, joint_in=6.0, field_in=12.0),
                                 blocking=dict(width_in=2.5, t_in=T54, per_chord=2, gauge_in=1.6, screw="10"), record="connections/conn-strip", schedule="No. 8 at 4 in. on outer edges", basis="Sheathing below the bottom chords, No. 8 screws at 4 in. on outer edges",
                                 ledger=dict(side=1, x=3.0716, z=top, pieces=ledger, vertical_in=2.0, horizontal_in=2.0, t_in=T97, screw="10", spacing_in=3.0, sheathing_screw="10", sheathing_spacing_in=4.0))]
    roof["brace_sets"] = [dict(id="BS:1", span="T1", level=2, pos_in=line, z_low=top + 1.8125, z_top=Z0 + SLOPE * line - 1.8375, chord="362S162-54", low=[[TRUSSES[2], TRUSSES[3]], [TRUSSES[4], TRUSSES[5]]], top=[TRUSSES[3], TRUSSES[4]],
                               chords=[[chord(3), chord(4)], [chord(5), chord(6)]], top_chords=[chord(4) + ":TC", chord(5) + ":TC"], strap=dict(width_in=2.0, t_in=T54, screw="10", per_end=2, pitch_in=1.5, block="250S162-54"), record="connections/conn-truss-brace", basis="Two inclined straps from blocks between bottom chords to a block between top chords")]
    roof["brace_clips"] = [dict(id="BC:1", direction="Y", pos_in=0.0, level=2, s=line, side=-1, face_in=3.0566, z=top, strap="F:L2:T1:BS1-1", stud="RW:W:ST05", track="RW:W:BT2", record="connections/conn-truss-brace", basis="Bent clip on the wall face",
                                clip=dict(t_in=T118, width_in=4.0, height_in=4.0, leg_in=4.0, screw="q", heights_in=[1.7, 3.2], gauge_in=.8, strap_screw="10", strap_screws=2))]
    roof["chord_straps"] = [dict(id="CS:S", level=2, pos_in=4.0, z0=Z0, slope=SLOPE, deck="D:R", deck_top_in=.46875, pieces=[[-2.6, 130.0], [118.0, 242.6]], receivers=[chord(i) + ":TC" for i in range(1, 11)] + ["RW:W:TT"],
                                 end_stations=[[[0.0, 1.0], [0.0, -1.0], [-1.0, 0.0], [1.0, 0.0]], [[240.0, 1.0], [240.0, -1.0], [239.0, 0.0], [241.0, 0.0]]], strap=dict(width_in=4.0, t_in=T68, screw="10", rows=2, gauge_in=2.0, spacing_in=4.0, lap_in=12.0, lap_screws=8, end_screws=4, grip_in=.35),
                                 record="connections/conn-chord", basis="Flat strap on the roof deck with two rows of No. 10 screws at 4 in.")]
    so["floor_ties"] = [dict(id="X:S:O1L", direction="X", pos_in=0.0, level=1, s=172.375, above=["W:X:S:S2:O1L:J1", "W:X:S:S2:O1L:K2"], below=["W:X:S:S1:O1L:K2"], z_above=OVER + T118, z_below=WALL_TOP[1], record="connections/conn-floor-tie", basis="Tie strap on each wall face from the jamb studs to the wall below",
                             tie=dict(width_in=3.15, t_in=T54, cols=[-.8125, .8125], rows=2, pitch_in=.8, up_from_in=.7, down_from_in=.7, screw="q", faces=2))]
    stories = pkg["physical_design"]["wall_lines"]["X:S"]["stories"]
    stories["1"]["tie_spots"], stories["2"]["tie_spots_bottom"] = [[170.5, 174.2]], [[170.5, 174.2]]
    stories["2"]["stud_track"] = dict(per_flange_jamb=2, gauge_in=.8)
    return pkg, so


def add_inner_wall(pkg, so):
    """Partition X:M below the trusses with slotted clips, a spliced top track on X:N and a horizontal sheet joint in the rake wall."""
    lines, walls = pkg["physical_design"]["wall_lines"], so["walls"]
    st = copy.deepcopy(lines["X:N"]["stories"]["2"])
    lines["X:M"] = dict(direction="X", pos_ft=8.0, start_ft=0.0, end_ft=20.0, analysis_line="X:M", stories={"2": st})
    walls["X:M"] = {"2": dict(z_bottom=LEVEL[1], z_top=LEVEL[2] - 1.0, bottom_pieces=[[4.2, 243.07]], top_pieces=[[4.2, 243.07]], studs=[[4.22, "lo"]] + [[x + 5.0, "lo"] for x, _g in TRUSSES[:-1]] + [[243.05 - B, "hi"]])}
    so["roof"]["slip_clips"] = [dict(id="SL:M", pos_in=96.0, level=2, track_top=LEVEL[2] - 1.0, z_chord=LEVEL[2], span="T1", stations=[[i, x] for i, (x, g) in enumerate(TRUSSES, 1) if g > 0], record="connections/conn-truss",
                                     basis="Slotted clip angle at each truss", clip=dict(t_in=T54, leg_in=1.5, width_in=4.0, height_in=2.8, per_leg=2, gauge_in=2.4, screw="10"))]
    walls["X:N"]["2"].update(top_pieces=[[-3.07, 118.0], [118.0, 243.07]], splices=[dict(s0=112.5, s1=123.5, at=118.0, section=[5.0, T97], screws=[114.0, 116.0, 120.0, 122.0], rows=2, gauge_in=2.0, screw="10", n=4, record="connections/conn-stud-track")])
    so["roof"]["rake_walls"][0]["sheathing"]["sheet_height_in"] = 18.0
    return pkg, so


def write(root, pkg, so):
    """Job folder of the case: cfg.py, calculation package and set-out file."""
    (root / "design").mkdir(parents=True, exist_ok=True)
    (root / "cfg.py").write_text("cfg = dict(heights_ft=[10.0, 10.0], plan_ft=(20.0, 16.0))\n", encoding="utf-8")
    pkg = copy.deepcopy(pkg); pkg["physical_design"]["set_out_file"] = "design/set_out.json"
    (root / "design" / "calc_package_cfs.json").write_text(json.dumps(pkg), encoding="utf-8")
    (root / "design" / "set_out.json").write_text(json.dumps(so), encoding="utf-8")
    return root
