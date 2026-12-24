"""Geometry shared by the portal builders: vectors, plates with their true outline, and the view a secondary member has of its host.

Lengths are inches. A plate is written as a closed triangulated solid; everything else uses the boxes and cylinders of ``cfs_physical``.
"""
import math

try:
    from .cfs_physical import need, r6, cyl, PhysicalDesignError
except ImportError:                                   # engine modules are also imported flat
    from cfs_physical import need, r6, cyl, PhysicalDesignError

X, Y = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]


def unit(v):
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def dot(a, b):
    return sum(p * q for p, q in zip(a, b))


def lerp(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)]


def comb(origin, *terms):
    """origin + sum of factor * vector for each (factor, vector)."""
    return [origin[i] + sum(f * v[i] for f, v in terms) for i in range(3)]


def local(v, x_axis, y_axis):
    """Components of a global vector in the right-handed frame (x_axis, y_axis)."""
    return [dot(v, x_axis), dot(v, y_axis), dot(v, cross(x_axis, y_axis))]


def as_list(value):
    return list(value) if isinstance(value, (list, tuple)) else ([] if value is None else [value])


def floats(value, n=None, where="selection"):
    """A list of numbers; n fixes its length."""
    if not isinstance(value, (list, tuple)) or not value or (n is not None and len(value) != n):
        raise PhysicalDesignError("physical_design: %s must be a list of %s number(s)" % (where, "one or more" if n is None else n))
    return [float(v) for v in value]


def replaced(d, where, fields):
    """Stop on a field of the earlier selections. fields: {old name: what to give instead}."""
    for old, new in fields.items():
        if isinstance(d, dict) and d.get(old) is not None:
            raise PhysicalDesignError("physical_design: %s.%s is no longer read, because the builder set the positions itself; give %s" % (where, old, new))


def triangles(points):
    """Ear clipping of a simple counter-clockwise polygon; index triples."""
    index, out = list(range(len(points))), []

    def area(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    while len(index) > 3:
        for k in range(len(index)):
            i, j, m = index[k - 1], index[k], index[(k + 1) % len(index)]
            a, b, c = points[i], points[j], points[m]
            if area(a, b, c) <= 1e-9:
                continue
            others = (points[q] for q in index if q not in (i, j, m))
            if any(area(a, b, p) >= -1e-9 and area(b, c, p) >= -1e-9 and area(c, a, p) >= -1e-9 for p in others):
                continue
            out.append((i, j, m))
            index.pop(k)
            break
        else:
            raise PhysicalDesignError("a plate outline is not a simple polygon: %s" % [r6(p) for p in points])
    return out + [tuple(index)]


def plate(pid, kind, material, outline, t, role, origin=(0.0, 0.0, 0.0), eu=X, ev=(0.0, 0.0, 1.0), **parameters):
    """Flat plate of thickness t with the outline [[u, v], ..] in the plane (eu, ev), centred on that plane."""
    twice = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, outline[1:] + outline[:1]))
    pts = [[float(p[0]), float(p[1])] for p in (outline if twice > 0 else outline[::-1])]
    n = cross(eu, ev)
    top = [r6(comb(origin, (u, eu), (v, ev), (t / 2.0, n))) for u, v in pts]
    low = [r6(comb(origin, (u, eu), (v, ev), (-t / 2.0, n))) for u, v in pts]
    tri, m = triangles(pts), len(pts)
    faces = [[top[i], top[j], top[k]] for i, j, k in tri] + [[low[k], low[j], low[i]] for i, j, k in tri]
    faces += [[low[i], low[(i + 1) % m], top[(i + 1) % m], top[i]] for i in range(m)]
    return dict(id=pid, kind=kind, material_id=material, parameters=dict(role=role, thickness_in=float(t), outline_in=[r6(p) for p in pts], **parameters),
                geometry=dict(type="mesh", faces=faces))


def hull(points):
    """Convex outline of points in a plane, counter-clockwise."""
    pts = sorted({(round(p[0], 6), round(p[1], 6)) for p in points})
    turn = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    out = []
    for run in (pts, pts[::-1]):
        part = []
        for p in run:
            while len(part) > 1 and turn(part[-2], part[-1], p) <= 1e-9:
                part.pop()
            part.append(p)
        out += part[:-1]
    return out


def stations_of(sel, length, where, clear=0.0):
    """Stations of repeated parts along a member: the listed ones (at_in) or equal steps of at most spacing_in from first_in to last_in.
    A negative number is measured from the far end; clear is the distance every station keeps from both ends."""
    full = lambda v: length + v if v < 0 else v
    if sel.get("at_in") is not None:
        out = sorted(full(v) for v in floats(sel["at_in"], None, where + ".at_in"))
    else:
        first, last, step = [float(need(sel, k, where)) for k in ("first_in", "last_in", "spacing_in")]
        first, last = full(first), full(last)
        if step <= 0 or last <= first:
            raise PhysicalDesignError("physical_design: %s: first_in, last_in and spacing_in give no stations on a member of %.2f in." % (where, length))
        m = max(1, int(math.ceil((last - first) / step - 1e-9)))
        out = [first + (last - first) * i / m for i in range(m + 1)]
    if not out or out[0] < clear - 1e-9 or out[-1] > length - clear + 1e-9:
        raise PhysicalDesignError("physical_design: %s: a station does not lie on the member (length %.2f in.)" % (where, length))
    return out


SCREW_SIZE = {0.138: "No. 6", 0.151: "No. 7", 0.164: "No. 8", 0.19: "No. 10", 0.216: "No. 12", 0.25: "1/4 in."}          # nominal diameters


def screw_size(d):
    return SCREW_SIZE.get(round(float(d), 3)) or "%.3f in." % float(d)


def screw(pid, material, origin, axis, length, d, role):
    """Screw with its nominal size as the drawings print it."""
    return cyl(pid, "screw", material, origin, axis, length, d / 2.0, diameter_in=d, size=screw_size(d), role=role)


def moved(parts, d):
    """The same parts shifted by d (an assembly set out from another origin)."""
    for p in parts:
        g = p["geometry"]
        if "faces" in g:
            g["faces"] = [[r6([v[i] + d[i] for i in range(3)]) for v in face] for face in g["faces"]]
        else:
            g["origin"] = r6([g["origin"][i] + d[i] for i in range(3)])
    return parts


def meet(p, d, q, e):
    """Intersection of the plane lines p + s d and q + r e; None when they are parallel."""
    det = d[0] * e[1] - d[1] * e[0]
    if abs(det) < 1e-9:
        return None
    s = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / det
    return (p[0] + s * d[0], p[1] + s * d[1])


class Host(object):
    """Outer or inner face of a frame member as a purlin, girt or strap meets it.

    flanges: centres of the flanges across the member (one entry 0.0 for a hollow section or a single wide face);
    flange_width: width of each of them; half_width: half the width over all; t: thickness of the flange or wall a screw has to pass;
    screwed: False for an existing member that takes bolts.
    """

    def __init__(self, depth, flanges, flange_width, half_width, t, screwed=True):
        self.depth, self.flanges, self.flange_width, self.half_width, self.screwed = float(depth), list(flanges), float(flange_width), float(half_width), screwed
        self.t = float(t)

    def nearest(self, n, side):
        """The n flanges nearest to one side of the member (side: +1 or -1 along the building)."""
        return sorted(self.flanges, key=lambda v: -v * side)[:n]

    def carries(self, offset):
        """True when a fastener at this offset from a flange centre still meets that flange."""
        return abs(offset) <= self.flange_width / 2.0 + 1e-9
