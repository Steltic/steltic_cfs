"""Clearance of screws across all located connections of a model (inches).

Every screw is tested against every flat strip of members, connection parts and sheathing panels:

* it joins at least two plies,
* edge distance 1.5 d and spacing 3 d in a common ply (AISI S100 J4.1, J4.2),
* shanks that would touch,
* entry into a member that its connection does not name.

A screw in conflict moves the shortest way in its own plane that keeps exactly the plies it was designed to join, and not
farther than the reach its detail allows.  Nothing else changes.  What cannot be solved is returned to the designer.
"""
import collections
import re

import numpy as np

try:
    from . import cfs_sections
except ImportError:
    import cfs_sections

EDGE, SPACING = 1.5, 3.0            # multiples of the screw diameter
PANEL_EDGE = 0.375                  # sheathing: least distance of a screw from the panel edge
NO_EDGE, ONE_EDGE, SIDES, ALL_EDGES, PANEL, SOLID = 0, 1, 2, 3, 4, 9


class ScrewField(object):
    """Flat strips and screws of a located model in global coordinates."""

    def __init__(self, model):
        self.model = model
        self.centre, self.axes, self.half, self.owner, self.free = [], [], [], [], []
        for m, q in model.members.items():
            self._member(m, q)
        self.screws = []
        for cid, c in model.connections.items():
            turn = np.array([c.frame.u, c.frame.n, [0.0, 0.0, 1.0]], float)
            origin = np.array(c.point, float)
            for i, part in enumerate(c.parts):
                g = part["geometry"]
                if part["kind"] == "screw":
                    self.screws.append((cid, i, origin + np.array(g["origin"]) @ turn, np.array(g["axis"], float) @ turn, g["length"], g["radius"], part["parameters"]["role"]))
                elif g["type"] == "box":
                    x, y = np.array(g["x_axis"], float), np.array(g["y_axis"], float)
                    ax = np.array([x, y, np.cross(x, y)]); h = np.array(g["size"], float) / 2.0
                    self._strip((cid, part["id"]), origin + (np.array(g["origin"], float) + h @ ax) @ turn, ax @ turn, h, ALL_EDGES)
        self.uneven = {p["id"] for p in model.r.decl["panels"] if not self._panel(p)}      # panels that are no rectangle: counted as a ply, not tested
        self.centre = np.array(self.centre); self.axes = np.array([np.array(a) for a in self.axes]); self.half = np.array([list(h) for h in self.half]); self.free = np.array(self.free)
        extent = np.einsum("nk,nki->ni", self.half, np.abs(self.axes))
        self.low, self.high = self.centre - extent, self.centre + extent
        self.thin = np.argmin(self.half, axis=1)
        self.P = np.array([s[2] for s in self.screws]).reshape(-1, 3); self.a = np.array([s[3] for s in self.screws]).reshape(-1, 3)
        self.L = np.array([s[4] for s in self.screws]); self.r = np.array([s[5] for s in self.screws])
        self.named = {cid: {c.host, c.panel}.union(c.also) for cid, c in model.connections.items()}
        for cid, m in model.passing:
            self.named[cid].add(m)
        for (m, _end), (cid, _why) in model.shared.items():
            for q in [cid] if isinstance(cid, str) else cid:
                self.named.get(q, set()).add(m)
        self.cell = 30.0
        cells = collections.defaultdict(list)
        a0, a1 = np.floor(self.low / self.cell).astype(int), np.floor(self.high / self.cell).astype(int)
        for j in range(len(self.centre)):
            for x in range(a0[j, 0], a1[j, 0] + 1):
                for y in range(a0[j, 1], a1[j, 1] + 1):
                    for z in range(a0[j, 2], a1[j, 2] + 1):
                        cells[(x, y, z)].append(j)
        self.cells = {k: np.array(v, np.int32) for k, v in cells.items()}

    # ---- strips
    def _strip(self, owner, centre, axes, half, free):
        self.centre.append(centre); self.axes.append(axes); self.half.append(half); self.owner.append(owner); self.free.append(free)

    def _member(self, m, q):
        a, e = np.array(q["A"], float), np.array(q["B"], float)
        length = np.linalg.norm(e - a); x = (e - a) / length
        y = np.array(q["y"], float); y /= np.linalg.norm(y); z = np.cross(x, y); mid = (a + e) / 2.0; sec = q["sec"]
        if not isinstance(sec, str):
            if sec[0] == "flat":
                self._strip(m, mid, (x, y, z), (length / 2.0, sec[1] / 2.0, sec[2] / 2.0), SIDES)
            elif sec[0] == "angle":                 # reference point is the outside corner; legs along +z and +y
                h, b, t = sec[1:]
                self._strip(m, mid + y * t / 2.0 + z * h / 2.0, (x, y, z), (length / 2.0, t / 2.0, h / 2.0), SIDES)
                self._strip(m, mid + y * (b + t) / 2.0 + z * t / 2.0, (x, y, z), (length / 2.0, (b - t) / 2.0, t / 2.0), SIDES)
            else:
                self._strip(m, mid, (x, y, z), (length / 2.0, sec[1] / 2.0, sec[1] / 2.0), SOLID)
            return
        p = cfs_sections.parse_designator(sec)
        t, b, style = p["t"], p["flange"], p.get("style")
        lip = (p.get("lip") or 0.0) if style == "S" else 0.0
        h = p["depth"] + (2.0 * t if style == "T" else 0.0)
        self._strip(m, mid, (x, y, z), (length / 2.0, t / 2.0, h / 2.0 - t), NO_EDGE)
        for g in (-1.0, 1.0):
            self._strip(m, mid + y * (b - t) / 2.0 + z * g * (h / 2.0 - t / 2.0), (x, y, z), (length / 2.0, b / 2.0, t / 2.0), NO_EDGE if lip else ONE_EDGE)
            if lip:
                self._strip(m, mid + y * (b - t) + z * g * (h / 2.0 - lip / 2.0), (x, y, z), (length / 2.0, t / 2.0, lip / 2.0), NO_EDGE)

    def _panel(self, p):
        v = np.array(p["vertices"], float)
        if len(v) != 4:
            return False
        u, w = v[1] - v[0], v[3] - v[0]; lu, lw = np.linalg.norm(u), np.linalg.norm(w)
        if abs(u @ w) > 1e-3 * lu * lw or np.abs(v[0] + v[2] - v[1] - v[3]).max() > 1e-3:
            return False
        self._strip(p["id"], v.mean(axis=0), (u / lu, w / lw, np.cross(u / lu, w / lw)), (lu / 2.0, lw / 2.0, float(p["thickness"]) / 2.0), PANEL)
        return True

    def near(self, low, high):
        a, b = np.floor(low / self.cell).astype(int), np.floor(high / self.cell).astype(int)
        q = [self.cells[k] for k in ((x, y, z) for x in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1) for z in range(a[2], b[2] + 1)) if k in self.cells]
        if not q:
            return np.zeros(0, int)
        q = q[0] if len(q) == 1 else np.unique(np.concatenate(q))
        return q[np.all((self.low[q] <= high) & (self.high[q] >= low), axis=1)]

    # ---- one screw axis against strips
    def cross(self, P, a, L, r, idx, foreign):
        """Points P (m, 3) with one axis against the strips idx: passes through, enters, distance to the nearest free edge.
        Strips of members that the connection does not name are widened by the shank radius."""
        H = self.half[idx] + np.where(foreign[:, None], np.where(np.arange(3)[None] == self.thin[idx][:, None], 0.01, r + 0.02), 0.0)
        A = self.axes[idx]
        c = np.einsum("kij,mkj->mki", A, P[:, None, :] - self.centre[idx][None]); d = np.einsum("kij,j->ki", A, a)
        flat = np.abs(d) < 1e-9; sd = np.where(flat, 1e-9, d)
        t1, t2 = (-H - c) / sd, (H - c) / sd
        low, high = np.minimum(t1, t2), np.maximum(t1, t2)
        outside = flat[None] & (np.abs(c) > H - 1e-3)
        low = np.where(flat[None], np.where(outside, 1e6, -1e6), low); high = np.where(flat[None], np.where(outside, -1e6, 1e6), high)
        enter, leave = low.max(axis=2), high.min(axis=2)
        k = np.arange(len(idx)); th = self.thin[idx]
        hit = (enter < leave) & (leave > 1e-3) & (enter < L - 1e-3)
        through = hit & (np.abs(low[:, k, th] - enter) < 1e-3) & (np.abs(high[:, k, th] - leave) < 1e-3) & (enter >= -1e-3) & (leave <= L + 1e-3)
        tm = -c[:, k, th] / sd[k, th]; p = c + tm[..., None] * d[None]
        e = np.where(np.arange(3)[None, None] == th[None, :, None], 1e9, self.half[idx][None] - np.abs(p))
        free = self.free[idx]; w = np.where(th == 1, 2, 1)
        side = np.where(free == ONE_EDGE, self.half[idx][k, w] - p[:, k, w], np.where(free == NO_EDGE, 1e9, e[:, k, w]))
        return through, hit, np.where(np.isin(free, (ALL_EDGES, PANEL)), e.min(axis=2), np.minimum(e[..., 0], side))

    def state(self, i, P=None):
        """Strips near screw i, which of them its connection does not name, which it passes, which it enters, and the smallest edge margin."""
        a, L, r = self.a[i], self.L[i], self.r[i]
        Q = self.P[i][None] if P is None else P
        e = Q + a * L
        idx = self.near(np.minimum(Q, e).min(axis=0) - r - 0.03, np.maximum(Q, e).max(axis=0) + r + 0.03)
        cid = self.screws[i][0]; named = self.named[cid]
        idx = np.array([j for j in idx if self.free[j] != PANEL or self.owner[j] in named], int)
        foreign = np.array([not (self.owner[j] in named or isinstance(self.owner[j], tuple) and self.owner[j][0] == cid) for j in idx], bool)
        if not len(idx):
            none = np.zeros((len(Q), 0), bool)
            return idx, foreign, none, none, np.full(len(Q), 1e9)
        through, hit, edge = self.cross(Q, a, L, r, idx, foreign)
        least = np.where(self.free[idx] == PANEL, PANEL_EDGE, EDGE * 2.0 * r)
        return idx, foreign, through, hit, np.where(through & ~foreign[None], edge - least[None], 1e9).min(axis=1)


def axis_distance(P, a, L, Q, c, M):
    """Smallest distance between the segment P + a t (0..L) and the segments Q + c u (0..M)."""
    w = P - Q; b = c @ a; d = w @ a; e = np.einsum("ij,ij->i", w, c); D = 1.0 - b * b
    t0 = np.where(D < 1e-6, 0.0, (b * e - d) / np.where(D < 1e-6, 1.0, D)); best = None
    for t in (np.clip(t0, 0, L), np.zeros(len(Q)), np.full(len(Q), L), np.clip(-d, 0, L), np.clip(b * M - d, 0, L)):
        u = np.clip(e + b * t, 0, M)
        v = np.linalg.norm(w + t[:, None] * a - u[:, None] * c, axis=1)
        best = v if best is None else np.minimum(best, v)
    return best


def conflicts(f, passed):
    """Pairs of screws that stand closer than 3 d in a common ply, or whose shanks touch."""
    from scipy.spatial import cKDTree
    if len(f.P) < 2:
        return []
    q = cKDTree(f.P + f.a * f.L[:, None] / 2.0).query_pairs(1.45, output_type="ndarray")
    if not len(q):
        return []
    i, j = q[:, 0], q[:, 1]
    d = 2.0 * np.maximum(f.r[i], f.r[j]); v = f.P[j] - f.P[i]; ca = np.einsum("ij,ij->i", f.a[i], f.a[j])
    apart = np.linalg.norm(v - np.einsum("ij,ij->i", v, f.a[i])[:, None] * f.a[i], axis=1)
    out = [(int(i[k]), int(j[k]), "spacing") for k in np.nonzero((np.abs(ca) > 0.999) & (apart < SPACING * d - 0.003))[0] if passed[i[k]] & passed[j[k]]]
    for k in np.nonzero(~((np.abs(ca) > 0.999) & (apart >= f.r[i] + f.r[j] + 0.02)))[0]:
        if axis_distance(f.P[i[k]], f.a[i[k]], f.L[i[k]], f.P[j[k]][None], f.a[j[k]][None], f.L[j[k]])[0] < f.r[i[k]] + f.r[j[k]] + 0.015:
            out.append((int(i[k]), int(j[k]), "clash"))
    return out


def move(f, i, passed, reach, step):
    """Nearest free place of screw i in its own plane that passes the same plies.  True when it was moved."""
    a, L, r = f.a[i], f.L[i], f.r[i]
    c = f.model.connections[f.screws[i][0]]
    ax = [v for v in (np.array(c.frame.u, float), np.array(c.frame.n, float), np.array([0.0, 0.0, 1.0])) if abs(v @ a) < 0.5][:2]
    n = int(reach / step + 1e-6); g = np.arange(-n, n + 1) * step
    X, Y = np.meshgrid(g, g); X, Y = X.ravel(), Y.ravel()
    order = np.argsort(np.hypot(X, Y) + 0.15 * (Y != 0) * (X != 0), kind="stable")[1:]
    X, Y = X[order], Y[order]; k = np.hypot(X, Y) <= reach + 1e-6; X, Y = X[k], Y[k]
    Q = f.P[i] + X[:, None] * ax[0] + Y[:, None] * ax[1]
    idx, foreign, through, hit, margin = f.state(i, Q)
    place = {int(q): z for z, q in enumerate(idx)}; want = np.zeros(len(idx), bool)
    for q in passed[i]:
        if int(q) in place and not foreign[place[int(q)]]:
            want[place[int(q)]] = True
    own = ~foreign
    ok = (margin >= 0.0) & ~(hit & foreign[None]).any(axis=1) & (through[:, own] == want[own][None]).all(axis=1)
    if not ok.any():
        return False
    nb = np.nonzero(np.linalg.norm(f.P + f.a * f.L[:, None] / 2.0 - f.P[i] - a * L / 2.0, axis=1) < reach + 1.5)[0]; nb = nb[nb != i]
    for q in np.nonzero(ok)[0]:
        if len(nb):
            v = f.P[nb] - Q[q]; ca = np.abs(f.a[nb] @ a); apart = np.linalg.norm(v - (v @ a)[:, None] * a, axis=1)
            z0 = v @ a; z1 = z0 + (f.a[nb] @ a) * f.L[nb]; beside = (np.minimum(z0, z1) < L) & (np.maximum(z0, z1) > 0)
            d = 2.0 * np.maximum(r, f.r[nb]); common = np.array([bool(passed[z] & passed[i]) for z in nb])
            if ((ca > 0.999) & common & (apart < SPACING * d + 0.002)).any() or ((ca > 0.999) & beside & (apart < r + f.r[nb] + 0.03)).any():
                continue
            skew = ca <= 0.999
            if skew.any() and (axis_distance(Q[q], a, L, f.P[nb][skew], f.a[nb][skew], f.L[nb][skew]) < r + f.r[nb][skew] + 0.025).any():
                continue
        f.P[i] = Q[q]
        return True
    return False


def settle(model, passes=4, step=0.1):
    """Move the screws in conflict and return what is left: {screws, moved, open, groups, examples}."""
    f = ScrewField(model); n = len(f.screws); passed = [None] * n; bad, why, moved = set(), {}, set()
    allowed = lambda i: model.connections[f.screws[i][0]].reach.get(f.screws[i][1], (0, 0.0))
    for i in range(n):
        idx, foreign, through, hit, margin = f.state(i)
        passed[i] = frozenset(int(q) for q in idx[through[0]])
        least = 1 if model.connections[f.screws[i][0]].panel in f.uneven else 2
        reasons = (["edge"] if margin[0] < -0.005 else []) + (["foreign"] if (hit[0] & foreign).any() else []) + (["fewer than two plies"] if len(passed[i]) < least else [])
        if reasons:
            bad.add(i); why[i] = reasons
    pairs = []
    for turn in range(passes):
        done = set()
        for i in sorted(bad):
            reach = allowed(i)[1]
            if reach and "fewer than two plies" not in why[i] and move(f, i, passed, reach, step):
                moved.add(i); bad.discard(i)
        pairs = conflicts(f, passed)
        for i, j, _what in pairs:
            if turn and (i in done or j in done):
                continue
            for q in sorted((i, j), key=lambda q: -allowed(q)[0]):
                reach = allowed(q)[1]
                if reach and move(f, q, passed, reach, step):
                    moved.add(q); done.add(q); break
        if not pairs:
            break
    for i in moved:
        cid, k = f.screws[i][0], f.screws[i][1]; c = model.connections[cid]
        g = c.parts[k]["geometry"]; dv = f.P[i] - f.screws[i][2]
        g["origin"] = [round(g["origin"][z] + float(np.dot(dv, v)), 6) for z, v in enumerate((np.array(c.frame.u), np.array(c.frame.n), np.array([0.0, 0.0, 1.0])))]
    groups = collections.defaultdict(list)
    at = lambda i: "%s screw %d at %s" % (f.screws[i][0], f.screws[i][1] + 1, [round(float(z), 2) for z in f.P[i]])
    for i, j, what in conflicts(f, passed) if moved or pairs else []:
        groups[(what,) + tuple(sorted((f.screws[i][6], f.screws[j][6])))].append(at(i) + " / " + at(j))
    for i in sorted(bad):
        idx, foreign, through, hit, margin = f.state(i)
        other = [f.owner[z] for z in idx[hit[0] & foreign]]
        name = re.sub(r"\d+", "#", str(other[0] if isinstance(other[0], str) else other[0][1])) if other else "edge margin %.2f in." % margin[0] if "edge" in why[i] else "%d" % len(passed[i])
        groups[("/".join(why[i]), f.screws[i][6], name)].append(at(i))
    return dict(screws=n, moved=len(moved), open=sum(len(v) for v in groups.values()), groups={" | ".join(k): len(v) for k, v in groups.items()}, examples={" | ".join(k): v[0] for k, v in groups.items()})
