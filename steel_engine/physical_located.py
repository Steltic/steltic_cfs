"""Members and connections at their real place, for the detailed model of a wall-framed building (inches, Z up).

``LocatedModel`` collects members, located connections and the members that each connection holds, and writes them through
``cfs_physical.Recorder``.  Every member end must belong to a connection; ``finish`` stops when one does not.

Line coordinates: s runs along the line from the building origin, w across it from the line, z is the elevation.
An X line has u = +X and n = +Y, a Y line u = +Y and n = -X.
"""
import math

try:
    from . import cfs_sections
    from .physical_details import Details, PhysicalDesignError, need
except ImportError:
    import cfs_sections
    from physical_details import Details, PhysicalDesignError, need

UP, DOWN = [0.0, 0.0, 1.0], [0.0, 0.0, -1.0]
HEAD = 0.05                  # a screw starts this far outside the face it is driven through
TIP = 0.35                   # and ends this far behind the last ply


def section(name):
    return cfs_sections.parse_designator(name)


def thickness(name):
    return section(name)["t"]


def outside_depth(name):
    """Real depth: a track is deeper than its designation by two thicknesses, so that the studs seat inside."""
    p = section(name)
    return p["depth"] + (2.0 * p["t"] if p.get("style") == "T" else 0.0)


def spread(p, q, step):
    """Stations from p to q, both included, at not more than step apart."""
    n = max(1, int(math.ceil((q - p) / step - 1e-6)))
    return [p + (q - p) * j / n for j in range(n + 1)]


def cut(intervals, holes, least=1.5):
    """Intervals less the holes; pieces shorter than ``least`` are left out."""
    for p, q in holes:
        intervals = [r for u, v in intervals for r in ([(u, v)] if q <= u or p >= v else [(u, p), (q, v)]) if r[1] - r[0] > least]
    return intervals


def beside(s, steps, ok):
    """The station s, or the nearest one of s + steps that is free."""
    for d in steps:
        if ok(s + d):
            return s + d
    return s


def both_ways(step, n):
    return [0.0] + [sign * step * i for i in range(1, n + 1) for sign in (1.0, -1.0)]


class Frame(object):
    def __init__(self, direction, pos):
        if direction not in ("X", "Y"):
            raise PhysicalDesignError("physical_design: a line direction is 'X' or 'Y', not %r" % (direction,))
        self.d, self.pos = direction, float(pos)
        self.u, self.n = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0]) if direction == "X" else ([0.0, 1.0, 0.0], [-1.0, 0.0, 0.0])

    def at(self, s, w, z):
        return [s, self.pos + w, z] if self.d == "X" else [self.pos - w, s, z]

    def local(self, point):
        return (point[0], point[1] - self.pos, point[2]) if self.d == "X" else (point[1], self.pos - point[0], point[2])


class Connection(object):
    """One located connection: parts in line coordinates, one host member, and the other members it holds."""

    def __init__(self, model, cid, frame, point, host, records, level, family, basis, ends=(), also=()):
        if cid in model.connections:
            raise PhysicalDesignError("physical_design: connection %s is declared twice" % cid)
        self.model, self.id, self.frame, self.point = model, cid, frame, [round(float(v), 6) for v in point]
        self.host, self.records, self.level, self.family, self.basis = host, list(dict.fromkeys(r for r in records if r)), level, family, basis
        self.ends, self.also, self.parts, self.reach = list(ends), [], [], {}
        self.origin = frame.local(self.point)
        self.foundation, self.panel = False, None
        model.connections[cid] = self
        self.hold(*also)
        for end in self.ends:
            model.done.add(tuple(end))

    def hold(self, *members):
        for m in members:
            if m and m != self.host and m not in self.also:
                self.also.append(m)

    def box(self, kind, s0, s1, w0, w1, z0, z1, role, material, **parameters):
        o = self.origin
        self.parts.append(self.model.box("%s-%04d" % (kind[:4], len(self.parts) + 1), kind, material, [min(s0, s1) - o[0], min(w0, w1) - o[1], min(z0, z1) - o[2]],
                                         [abs(s1 - s0), abs(w1 - w0), abs(z1 - z0)], role=role, **parameters))

    def washer(self, s, w, z, a, b, t, role, material):
        """Plate washer a x b on a vertical rod at (s, w), lower face at z.  Its first local axis is the axis of the rod, as for a nut."""
        o = self.origin
        self.parts.append(self.model.box("wash-%04d" % (len(self.parts) + 1), "washer", material, [s - a / 2.0 - o[0], w - b / 2.0 - o[1], z - o[2]], [t, a, b],
                                         x_axis=UP, y_axis=(1.0, 0.0, 0.0), role=role, thickness_in=t))

    def cylinder(self, kind, s, w, z, axis, length, radius, role, material, **parameters):
        o = self.origin
        self.parts.append(self.model.cyl("%s-%04d" % (kind[:4], len(self.parts) + 1), kind, material, [s - o[0], w - o[1], z - o[2]], axis, length, radius, role=role, **parameters))

    def screw(self, s, w, z, axis, length, key, role, reach=0.0, rank=5):
        """reach: how far the clearance pass may move this screw in its own plane; rank: the higher one moves first."""
        spec = self.model.fastener(key)
        o = self.origin
        self.reach[len(self.parts)] = (rank, reach)
        self.parts.append(self.model.cyl("s-%05d" % (len(self.parts) + 1), "screw", spec["material"], [s - o[0], w - o[1], z - o[2]], axis, length, float(spec["d_in"]) / 2.0, size=spec["size"], role=role))


class LocatedModel(object):
    def __init__(self, pd, pkg, recorder, cyl, box):
        self.pd, self.r, self.cyl, self.box = pd, recorder, cyl, box
        self.details = Details(pd, pkg)
        self.members, self.connections, self.done, self.shared, self.passing = {}, {}, set(), {}, set()
        self.floor_pieces, self.floor_screws, self.drag_straps = {}, {}, {}
        for mid, spec in need(pd, "materials", "root").items():
            recorder.material(mid, spec)
        self.fasteners = need(pd, "fasteners", "root")
        f = need(pd, "foundation", "root")
        self.foundation = "IF:foundation"
        recorder.m.record("interfaces", dict(id=self.foundation, scope="delegated", responsible_party=need(f, "responsible_party", "foundation"), detail_ref=need(f, "detail_ref", "foundation"),
                                             representation=f.get("representation") or "Foundation and concrete anchorage outside the cold-formed steel design; demands are tabulated in the anchorage schedule"))

    # ---- selections
    def material(self, role):
        return need(need(self.pd, "part_materials", "root"), role, "part_materials")

    def fastener(self, key):
        spec = need(self.fasteners, key, "fasteners")
        for field in ("size", "d_in", "material"):
            need(spec, field, "fasteners." + str(key))
        return spec

    def detail(self, name, local=None):
        return self.details.get(name, local)

    # ---- members and joints
    def member(self, mid, kind, start, end, sec, local_y, level, records, material=None, **properties):
        """sec: a section designation, ("flat", width, t), ("round", d) or ("angle", h, b, t)."""
        if mid in self.members:
            raise PhysicalDesignError("physical_design: member %s is declared twice" % mid)
        r = self.r
        profile = r.channel(sec) if isinstance(sec, str) else getattr(r, sec[0])(*sec[1:])
        r.member(mid, kind, [start, end], profile, material or self.material("member"), local_y, level, records, **properties)
        self.members[mid] = dict(A=[round(float(v), 6) for v in start], B=[round(float(v), 6) for v in end], kind=kind, sec=sec, level=level, y=list(local_y))
        return mid

    def held(self, mid, cid, why, ends=("start", "end")):
        """These ends of a member are held by the parts of a connection that has another host."""
        for e in ends:
            self.shared[(mid, e)] = (cid, why)

    def place_on(self, mid, point):
        """(member, station 0..1, offset) of a point beside a member."""
        a, b = self.members[mid]["A"], self.members[mid]["B"]
        d = [b[i] - a[i] for i in range(3)]
        t = sum((point[i] - a[i]) * d[i] for i in range(3)) / sum(v * v for v in d)
        t = round(min(1.0, max(0.0, t)), 12)
        return mid, t, [point[i] - (a[i] + d[i] * t) for i in range(3)]

    def passes(self, cid, members, why="The screws of this connection also pass through this member"):
        """Name members that the screws of a connection go through although it does not support them."""
        c = self.connections[cid]
        for m in members:
            if m == c.host or m in c.also or (cid, m) in self.passing:
                continue
            self.passing.add((cid, m))
            jid = self.r.joint("J:%s:E%d" % (cid, len(self.passing)), c.point, c.level, attachments=[self.place_on(m, c.point)])
            self.r.shared(jid, [cid], why)

    # ---- what lies where
    def on_line(self, kind, direction, pos, s0, s1, z0, z1):
        """Members of one kind along a line that overlap [s0, s1] between two elevations."""
        i, j = (0, 1) if direction == "X" else (1, 0)
        out = []
        for m, q in self.members.items():
            a, b = q["A"], q["B"]
            if q["kind"] == kind and abs(a[i] - b[i]) > 0.5 and abs(a[j] - pos) < 3.2 and abs(b[j] - pos) < 3.2 and min(a[i], b[i]) < s1 and s0 < max(a[i], b[i]) and z0 <= a[2] <= z1:
                out.append(m)
        return out

    def standing(self, direction, pos, s0, s1, z):
        """Upright members on a line that cross the elevation z between two stations."""
        i, j = (0, 1) if direction == "X" else (1, 0)
        return [m for m, q in self.members.items() if abs(q["A"][i] - q["B"][i]) < 1e-6 and abs(q["A"][j] - q["B"][j]) < 1e-6 and abs(q["A"][j] - pos) < 3.2 and s0 < q["A"][i] < s1
                and min(q["A"][2], q["B"][2]) - 1e-6 <= z <= max(q["A"][2], q["B"][2])]

    def under_track(self, direction, pos, s0, s1, z_top):
        """Headers and splice plates directly below the web of a top track whose upper face is at z_top."""
        out = []
        for kind in ("header", "track_splice"):
            for m in self.on_line(kind, direction, pos, s0, s1, z_top - 14.0, z_top):
                q = self.members[m]
                half = section(q["sec"])["depth"] / 2.0 if kind == "header" else 0.0
                if z_top - (q["A"][2] + half) < 0.5:
                    out.append(m)
        return out

    def screws_from_below(self, direction, pos, s0, s1, z_top, members):
        """The upward screws of headers and splice plates also enter the members that lie on the track."""
        for m in self.under_track(direction, pos, s0, s1, z_top):
            own = "C:" + m
            for cid in [own] if own in self.connections else ["C:" + m[:m.rindex(":")] + ":" + x for x in ("HL", "HR")]:
                self.passes(cid, members)

    def straps_at(self, level, direction, pos):
        return self.drag_straps.get((level, direction, round(pos, 2)), [])

    # ---- write
    def finish(self):
        r = self.r
        for cid, c in self.connections.items():
            if not c.parts:
                raise PhysicalDesignError("physical_design: connection %s has no parts" % cid)
            a, b = self.members[c.host]["A"], self.members[c.host]["B"]
            length = math.dist(a, b)
            t0 = self.place_on(c.host, c.point)[1] * length
            t1 = t0 + min(6.0, length / 2.0) if t0 < length / 2.0 else t0 - min(6.0, length / 2.0)
            axis = [[round(x - y, 6) for x, y in zip(c.frame.local([round(a[i] + (b[i] - a[i]) * t / length, 9) for i in range(3)]), c.origin)] for t in (t0, t1)]
            receivers, bindings = [dict(id="host", kind="member", axis=axis)], dict(host=c.host)
            if c.foundation:
                receivers.append(dict(id="foundation", kind="interface")); bindings["foundation"] = self.foundation
            if c.panel:
                receivers.append(dict(id="panel", kind="panel")); bindings["panel"] = c.panel
            at_end = {m for m, _e in c.ends}
            attachments = [self.place_on(m, c.point) for m in [c.host] + c.also if m not in at_end]
            template = r.template(c.family.upper().replace(" ", "-")[:28], c.parts, receivers, c.records, c.basis)
            jid = r.joint("J:" + cid, c.point, c.level, ends=c.ends, attachments=attachments)
            r.instance(cid, jid, template, c.point, c.frame.u, c.frame.n, bindings, c.records, c.level, family=c.family)
        loose = [(m, e) for m in self.members for e in ("start", "end") if (m, e) not in self.done and (m, e) not in self.shared]
        if loose:
            raise PhysicalDesignError("physical_design: %d member ends have no connection: %s" % (len(loose), ", ".join("%s (%s)" % q for q in loose[:8])))
        for m, q in self.members.items():
            for e, point in (("start", q["A"]), ("end", q["B"])):
                if (m, e) not in self.done:
                    cid, why = self.shared[(m, e)]
                    jid = r.joint("J:%s:%s" % (m, "A" if e == "start" else "B"), point, q["level"], ends=[(m, e)])
                    r.shared(jid, [cid] if isinstance(cid, str) else list(cid), why)


# ---- details used by several parts of the model

def screw_row(gauge, n):
    """n stations centred on zero, the outer ones gauge apart."""
    return [0.0] if n == 1 else [gauge * (j / float(n - 1) - 0.5) for j in range(n)]


def clip_angle(c, x, sx, z, half, detail, t_flat, t_web, flat, web, leg=None, more=0.0):
    """Clip angle on a horizontal piece whose upper face is at z, with its other leg on a web face at x (steel to the side sx).
    detail: t_in, leg_in, per_leg, gauge_in (leg on the piece), gauge_web_in, screw."""
    t, up = float(detail["t_in"]), float(detail["leg_in"])
    leg = float(leg or up)
    m, n = c.model.material("clip"), int(detail["per_leg"])
    c.box("clip_angle", x, x + sx * leg, -half, half, z, z + t, "clip angle, leg on the " + flat, m, leg=1)
    c.box("clip_angle", x, x + sx * t, -half, half, z + t, z + up, "clip angle, leg on the stud", m, leg=2)
    for w in screw_row(float(detail["gauge_in"]), n):
        c.screw(x + sx * (leg - 0.5), w, z + t + HEAD, DOWN, HEAD + t + t_flat + 0.3, detail["screw"], "clip angle to " + flat, 0.7, 3)
    for w in screw_row(float(detail["gauge_web_in"]), n):
        c.screw(x + sx * (t + HEAD), w, z + 0.85, [-sx, 0.0, 0.0], HEAD + t + t_web + 0.2 + more, detail["screw"], "clip angle to " + web, 0.7, 3)


def tie_plates(c, s0, s1, z, plies, detail, half, what, reach=0.0, rank=0):
    """Flat plate on both wall faces across the flanges of several studs.  detail: t_in, height_in, screw, per_ply, pitch_in."""
    t, h, n = float(detail["t_in"]), float(detail["height_in"]), int(detail["per_ply"])
    heights = [0.0] if n == 1 else screw_row(float(detail["pitch_in"]) * (n - 1), n)
    for face in (1.0, -1.0):
        c.box("tie_plate", s0, s1, face * half, face * (half + t), z - h / 2.0, z + h / 2.0, "tie plate across the %s" % what, c.model.material("clip"), thickness_in=t)
        for v in plies:
            for dz in heights:
                c.screw((v["lo"] + v["hi"]) / 2.0, face * (half + t + HEAD), z + dz, [0.0, -face, 0.0], HEAD + t + 0.45, detail["screw"], "tie plate to the %s" % what, reach, rank)


def tie_strap(c, s, face, side, z_up, z_down, detail, above=0.0, below=0.0):
    """Flat strap on one wall face across a joint, with screws above z_up and below z_down.
    detail: width_in, t_in, cols (stations from the centre), rows, pitch_in, up_from_in, down_from_in, screw."""
    w, t, pitch, rows = float(detail["width_in"]), float(detail["t_in"]), float(detail["pitch_in"]), int(detail["rows"])
    up, down = float(detail["up_from_in"]), float(detail["down_from_in"])
    c.box("tie_strap", s - w / 2.0, s + w / 2.0, side * face, side * (face + t), z_down - down - pitch * (rows - 1) - 0.5, z_up + up + pitch * (rows - 1) + 0.5, "tie strap", c.model.material("clip"), thickness_in=t)
    for j in range(rows):
        for u in detail["cols"]:
            c.screw(s + u, side * (face + t + HEAD), z_up + up + pitch * j, [0.0, -side, 0.0], HEAD + t + above + 0.4, detail["screw"], "tie strap to the stud above", 0.0, 0)
            c.screw(s + u, side * (face + t + HEAD), z_down - down - pitch * j, [0.0, -side, 0.0], HEAD + t + below + 0.4, detail["screw"], "tie strap to the wall below", 0.0, 0)
