"""
secondary_lines.py -- reactions of continuous purlin and girt lines on the frames of a portal building.

A frame does not receive "load x frame spacing" from purlins and girts that run continuously over it. The
reaction follows from the analysis of the line (AISI S100 B3.1: required strengths by structural analysis;
ASCE 7-22 1.3.5: equilibrium and geometric compatibility): the first interior frame takes more than its
tributary width, the end frame less. No standard prints a factor for it.

Every result is a FACTOR = reaction / (uniform line load x cfg['spacing_ft']), so the frame module goes on
working with pressure x spacing and multiplies the parts that reach the frame through the lines:
  roof     roof dead load, collateral, minimum and unbalanced snow, wind on the roof     all bays loaded
  walls    wind on the side walls (girt lines)                                           all bays loaded
  Lr       roof live load; where it is reduced below 20 psf (ASCE 7-22 4.8.2) also on two adjacent bays only
           and on alternate bays (4.3.3.1)
  snow     balanced snow with the partial loading of 7.5.1 along the line (purlins parallel to the ridge are
           not exempt): full on an end bay and half elsewhere, the reverse, full on two adjacent bays and half
           elsewhere
Not multiplied: self-weight of the frame, point loads, cranes, seismic weight and seismic forces.
Where dead load RESISTS uplift or overturning (minimum-dead combinations) only the smallest roof reaction of the
frames covered is counted on (min_dead), not the largest.

Stiffness in the laps: S100 does not say whether a lapped line is analysed with constant stiffness or with the
sum of both sections over the lap. Both cases are solved and the larger reaction is used for every frame.

Input (portal cfg), one entry for the roof and one for the walls:
  purlin_line = dict(section="800Z250-54",   # one designator, one per bay, or dict(end=..., interior=...)
                     lap_ft=1.5,             # lap beyond the frame on EACH side; one value or one per frame
                     overhang_ft=0.0)        # cantilever beyond the end frames; one value or (start, end)
  girt_line   = dict(section="800Z250-54", lap_ft=1.0)
  purlin_line = "simple"                     # members that end at every frame (or dict(support="simple"))
  A list of dicts gives several kinds of line (field and eave purlins); the largest reaction counts.
  n_frames = 6   or   bays_ft = [25, 25, 20]   (or length_ft, an exact multiple of spacing_ft)
  frame_position = "first_interior" | "interior" | "end" | frame number (from 1); default: the largest
                   reaction of all frames, never less than the tributary width.

Missing input never counts as "simple". Without it the upper bound of a continuous line over the known bays is used
(any lap up to a quarter of the bay, end bays up to twice as stiff), and that of two equal bays where the number is
not known, with a notice that reaches the package and the report.
"""
import functools
import json
import math

import cfs_sections as SEC

LR_FULL_PSF = 20.0                                     # ASCE 7-22 4.8.2: Lr below this is a reduced load
BOUND_LAPS = (0.0, 0.05, 0.10, 0.15, 0.20, 0.25)       # lap each side of the frame / bay
BOUND_END_STIFFNESS = (1.0, 1.5, 2.0)                  # end bay / interior bay
KINDS = ("roof", "walls", "Lr", "snow")


class LineInputError(ValueError):
    """The declared purlin or girt line cannot be analysed as written."""


# ---------------- continuous line ----------------

def _solve(A, b):
    """Dense Gaussian elimination with pivoting (small systems)."""
    n = len(b)
    M = [list(A[i]) + [b[i]] for i in range(n)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(M[r][i]))
        M[i], M[p] = M[p], M[i]
        for r in range(i + 1, n):
            f = M[r][i] / M[i][i]
            if f:
                for c in range(i, n + 1):
                    M[r][c] -= f * M[i][c]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        x[i] = (M[i][n] - sum(M[i][c] * x[c] for c in range(i + 1, n))) / M[i][i]
    return x


_GAUSS = ((-math.sqrt(0.6), 5.0 / 9.0), (0.0, 8.0 / 9.0), (math.sqrt(0.6), 5.0 / 9.0))


def solve_line(bays, loads, inertia, laps=None, overhang=(0.0, 0.0), overhang_load=(0.0, 0.0)):
    """Continuous line on len(bays) + 1 unyielding supports by the force method.
    bays, overhang and laps in one length unit; loads = uniform load per bay; inertia = relative stiffness
    per bay; laps = lap beyond each support (one value per support) over which the stiffness of BOTH
    neighbouring members counts, None = constant stiffness in every bay.
    Returns dict(reactions, support_moments, span_moments), moments positive in sagging."""
    n = len(bays)
    laps = list(laps) if laps is not None else [0.0] * (n + 1)

    def pieces(i):
        L, a, b = bays[i], (laps[i] if i > 0 else 0.0), (laps[i + 1] if i < n - 1 else 0.0)
        I = inertia[i]
        out = [(a, L - b, I)]
        if a > 0.0:
            out.append((0.0, a, I + inertia[i - 1]))
        if b > 0.0:
            out.append((L - b, L, I + inertia[i + 1]))
        return out

    def integral(i, f):
        """Integral of f(x) / I(x) over bay i; exact for polynomials up to the fifth degree."""
        s = 0.0
        for x0, x1, I in pieces(i):
            h, m = (x1 - x0) / 2.0, (x1 + x0) / 2.0
            s += h * sum(w * f(m + h * g) for g, w in _GAUSS) / I
        return s

    K = [[0.0] * (n + 1) for _ in range(n + 1)]
    F = [0.0] * (n + 1)
    for i, L in enumerate(bays):
        q = loads[i]
        ll = integral(i, lambda x: (1.0 - x / L) ** 2)
        lr = integral(i, lambda x: (1.0 - x / L) * x / L)
        rr = integral(i, lambda x: (x / L) ** 2)
        K[i][i] += ll
        K[i][i + 1] += lr
        K[i + 1][i] += lr
        K[i + 1][i + 1] += rr
        F[i] -= integral(i, lambda x: q * x * (L - x) / 2.0 * (1.0 - x / L))
        F[i + 1] -= integral(i, lambda x: q * x * (L - x) / 2.0 * x / L)
    for e, c, q in ((0, overhang[0], overhang_load[0]), (n, overhang[1], overhang_load[1])):
        K[e] = [1.0 if k == e else 0.0 for k in range(n + 1)]
        F[e] = -q * c * c / 2.0
    M = _solve(K, F)
    R = [0.0] * (n + 1)
    R[0] += overhang[0] * overhang_load[0]
    R[n] += overhang[1] * overhang_load[1]
    span = []
    for i, L in enumerate(bays):
        v = loads[i] * L / 2.0 + (M[i + 1] - M[i]) / L          # shear at the left end of the bay
        R[i] += v
        R[i + 1] += loads[i] * L - v
        span.append(M[i] + v * v / (2.0 * loads[i]) if loads[i] and 0.0 < v < loads[i] * L else max(M[i], M[i + 1]))
    return dict(reactions=R, support_moments=M, span_moments=span)


def _influence(bays, inertia, laps, overhang):
    """Reactions of every frame for a unit load on each loaded length alone: [cantilever, bays..., cantilever]."""
    n, out = len(bays), []
    for k in range(n + 2):
        q = [1.0 if k == i + 1 else 0.0 for i in range(n)]
        oq = (1.0 if k == 0 else 0.0, 1.0 if k == n + 1 else 0.0)
        out.append(solve_line(bays, q, inertia, laps, overhang, oq)["reactions"])
    return out


def _influence_simple(bays, overhang):
    """The same for members that end at every frame; the cantilevers belong to the end members."""
    n, out = len(bays), []
    for k in range(n + 2):
        R = [0.0] * (n + 1)
        if k == 0:
            c = overhang[0]
            R[0], R[1] = c * (1.0 + c / (2.0 * bays[0])), -c * c / (2.0 * bays[0])
        elif k == n + 1:
            c = overhang[1]
            R[n], R[n - 1] = c * (1.0 + c / (2.0 * bays[-1])), -c * c / (2.0 * bays[-1])
        else:
            R[k - 1] = R[k] = bays[k - 1] / 2.0
        out.append(R)
    return out


# ---------------- load arrangements ----------------

def _arrangements(n, overhang, kind):
    """Load factors on [cantilever, bays..., cantilever]. A cantilever counts as a span."""
    idx = ([0] if overhang[0] > 0 else []) + list(range(1, n + 1)) + ([n + 1] if overhang[1] > 0 else [])
    out = [{i: 1.0 for i in idx}]
    if kind == "Lr":
        out += [{i: 1.0 for i in idx[a::2]} for a in (0, 1)]
        out += [{a: 1.0, b: 1.0} for a, b in zip(idx, idx[1:])]
    elif kind == "snow" and len(idx) > 1:
        for e in (idx[0], idx[-1]):
            out.append({i: (1.0 if i == e else 0.5) for i in idx})
            out.append({i: (0.5 if i == e else 1.0) for i in idx})
        out += [{i: (1.0 if i in (a, b) else 0.5) for i in idx} for a, b in zip(idx, idx[1:])]
    return out


PATTERNS = ("full", "Lr", "snow")


def _factors(I, n, overhang, ref):
    """{pattern: [largest factor per frame]} from the influence table I."""
    return {kind: [max(sum(f * I[k][j] for k, f in a.items()) for a in _arrangements(n, overhang, kind)) / ref
                   for j in range(n + 1)] for kind in PATTERNS}


def frame_class(j, n_frames):
    """'end', 'first_interior' or 'interior' for frame j (from 1)."""
    if j in (1, n_frames):
        return "end"
    return "first_interior" if j in (2, n_frames - 1) else "interior"


@functools.lru_cache(maxsize=None)
def bound(bays):
    """Upper bound {pattern: [factor per frame]} for a continuous line over these bays (lengths / reference width)
    whose sections and laps are not known: largest reaction over all combinations of lap and end-bay stiffness,
    and never less than that of members that end at every frame. "least" = smallest reaction, all bays loaded."""
    bays, n, out = list(bays), len(bays), {}
    cases = [_influence_simple(bays, (0.0, 0.0))]
    for ratio in BOUND_END_STIFFNESS if n > 2 else (1.0,):
        I = [ratio if i in (0, n - 1) else 1.0 for i in range(n)]
        for lap in BOUND_LAPS:
            laps = [0.0] + [lap * min(a, b) for a, b in zip(bays, bays[1:])] + [0.0]
            cases.append(_influence(bays, I, laps, (0.0, 0.0)))
    for c in cases:
        f = _factors(c, n, (0.0, 0.0), 1.0)
        for kind, row in f.items():
            out[kind] = [max(a, b) for a, b in zip(out.get(kind, row), row)]
        out["least"] = [min(a, b) for a, b in zip(out.get("least", f["full"]), f["full"])]
    return out


# ---------------- input ----------------

def _bays(cfg):
    """(bays in ft, source text) or (None, reason)."""
    sp = float(cfg["spacing_ft"])
    if cfg.get("bays_ft"):
        b = [float(v) for v in cfg["bays_ft"]]
        if min(b) <= 0:
            raise LineInputError("bays_ft must be positive lengths in feet")
        if cfg.get("n_frames") and int(cfg["n_frames"]) != len(b) + 1:
            raise LineInputError("bays_ft has %d bays but n_frames = %s" % (len(b), cfg["n_frames"]))
        return b, "bays_ft"
    if cfg.get("n_frames"):
        return [sp] * max(int(cfg["n_frames"]) - 1, 1), "n_frames"
    L = cfg.get("length_ft") or (cfg.get("wind") or {}).get("length_ft")
    if L:
        q = float(L) / sp
        if abs(q - round(q)) < 0.02 and round(q) >= 1:
            return [sp] * int(round(q)), "building length / spacing"
        return None, "the building length %.1f ft is not a multiple of the frame spacing %.1f ft" % (float(L), sp)
    return None, "the number of frames is not stated"


def _per(value, n, what):
    v = [float(x) for x in value] if isinstance(value, (list, tuple)) else [float(value)] * n
    if len(v) != n:
        raise LineInputError("%s: %d values given, %d needed" % (what, len(v), n))
    if min(v) < 0:
        raise LineInputError("%s: negative length" % what)
    return v


def _is_simple(row):
    s = str(row.get("support", "continuous")).strip().lower()
    if s not in ("simple", "continuous"):
        raise LineInputError("support = %r: use 'simple' or 'continuous'" % (row.get("support"),))
    return s == "simple"


def _declared(entry, name):
    """None (not stated) or a list of line dicts; the word "simple" stands for dict(support="simple")."""
    if entry in (None, {}, []):
        return None
    out = []
    for r in entry if isinstance(entry, (list, tuple)) else [entry]:
        if isinstance(r, str) and r.strip().lower() == "simple":
            r = dict(support="simple")
        if not isinstance(r, dict):
            raise LineInputError("%s = %r: give a dict with section and lap_ft, or \"simple\"" % (name, r))
        out.append(dict(r))
    return out


def _line(row, bays, ref, name):
    """(factors per pattern and frame, record) of one declared line: the larger of the two stiffness cases."""
    n = len(bays)
    ov = _per(row.get("overhang_ft") or 0.0, 2, "%s overhang_ft" % name)
    if _is_simple(row):
        f = _factors(_influence_simple(bays, ov), n, ov, ref)
        return dict(f, least=f["full"]), dict(support="simple", overhang_ft=ov)
    if row.get("section") is None:
        raise LineInputError("%s: 'section' is missing (one designator, one per bay, or dict(end, interior))" % name)
    if row.get("lap_ft") is None:
        raise LineInputError("%s: 'lap_ft' is missing (lap beyond the frame on each side; 0 for a line that is "
                             "continuous without laps)" % name)
    s = row["section"]
    if isinstance(s, dict):
        if "interior" not in s:
            raise LineInputError("%s: the section dict needs 'interior' (and 'end')" % name)
        s = [s.get("end", s["interior"]) if i in (0, n - 1) else s["interior"] for i in range(n)]
    elif not isinstance(s, (list, tuple)):
        s = [s] * n
    if len(s) != n:
        raise LineInputError("%s: %d sections given for %d bays" % (name, len(s), n))
    I = []
    for d in s:
        try:
            I.append(float(SEC.gross_props(d)["Ix"]))
        except KeyError as e:
            raise LineInputError("%s: %s" % (name, e))
    laps = _per(row["lap_ft"], n + 1, "%s lap_ft" % name)
    laps[0] = laps[-1] = 0.0
    for i, L in enumerate(bays):
        if laps[i] + laps[i + 1] > L + 1e-9:
            raise LineInputError("%s: the laps in bay %d are longer than the bay" % (name, i + 1))
    con = _factors(_influence(bays, I, None, ov), n, ov, ref)
    dbl = _factors(_influence(bays, I, laps, ov), n, ov, ref)
    return (dict({k: [max(a, b) for a, b in zip(con[k], dbl[k])] for k in con},
                 least=[min(a, b) for a, b in zip(con["full"], dbl["full"])]),
            dict(support="continuous", section=list(s) if len(set(s)) > 1 else s[0],
                 lap_ft=laps[1] if n > 1 else 0.0, overhang_ft=ov,
                 constant_stiffness=[round(v, 4) for v in con["full"]],
                 both_sections_in_laps=[round(v, 4) for v in dbl["full"]]))


def _side(cfg, key, label, bays, why):
    """Factors of one side (purlins or girts) per pattern and frame, status and notice."""
    ref, dec = float(cfg["spacing_ft"]), _declared(cfg.get(key), key)
    simple = dec is not None and all(_is_simple(r) for r in dec)
    if dec is not None and (bays or simple):
        b = bays or [ref, ref]                          # members that end at every frame: any two bays show it
        rows = [_line(r, b, ref, key) for r in dec]
        F = {k: [f(r[0][k][j] for r in rows) for j in range(len(b) + 1)]
             for k, f in [(k, max) for k in PATTERNS] + [("least", min)]}
        return dict(status="simple" if simple else "declared", factors=F, lines=[r[1] for r in rows],
                    n_bays=len(bays) if bays else None, notice=None,
                    basis="%s end at every frame (declared): tributary width" % label if simple else
                          "reactions of the continuous %s over %d bays, the larger of constant stiffness and of both "
                          "sections acting over the laps" % (label, len(bays)))
    missing = ([] if dec is not None else [key]) + ([] if bays else ["n_frames or bays_ft"])
    F = bound(tuple(round(b / ref, 6) for b in bays) if bays else (1.0, 1.0))
    if not bays:                                        # smallest reaction of a frame between bays, any number of them
        F = dict(F, least=[min(min(bound((1.0,) * n)["least"][1:-1]) for n in range(2, 7))] * 3)
    txt = ("upper bound for a continuous line over the %d bays" % len(bays) if bays else
           "upper bound for a continuous line of equal bays (two bays govern)")
    one = label[:-1]
    note = ("%s line not fully stated (missing: %s%s). The frame is loaded with the %s, up to %.2f times the tributary "
            "width. State %s (section and lap), or \"simple\" for members that end at every frame."
            % (one.capitalize(), ", ".join(missing), "" if bays else "; " + why, txt, max(max(F[k]) for k in PATTERNS),
               " and ".join(missing)))
    return dict(status="assumed", factors=F, n_bays=len(bays) if bays else None, basis=txt, notice=note)


def _frames(position, n):
    """Frame numbers (from 1) of a stated position; None = all."""
    if position in (None, "", "governing"):
        return None
    if isinstance(position, (int, float)) and not isinstance(position, bool):
        j = int(position)
        if j != position or not 1 <= j <= n:
            raise LineInputError("frame_position %r: the building has frames 1 to %d" % (position, n))
        return [j]
    p = str(position).strip().lower().replace(" ", "_").replace("-", "_")
    if p not in ("end", "first_interior", "interior"):
        raise LineInputError("frame_position %r: use 'end', 'first_interior', 'interior' or a frame number" % (position,))
    out = [j for j in range(1, n + 1) if frame_class(j, n) == p]
    if not out:
        raise LineInputError("frame_position %r does not exist in a building of %d frames" % (position, n))
    return out


_INPUTS = ("spacing_ft", "bays_ft", "n_frames", "length_ft", "purlin_line", "girt_line", "frame_position", "Lr")


@functools.lru_cache(maxsize=256)
def _cached(key):
    cfg = json.loads(key)
    bays, src = _bays(cfg)
    P, G = _side(cfg, "purlin_line", "purlins", bays, src), _side(cfg, "girt_line", "girts", bays, src)
    if not bays and cfg.get("frame_position") not in (None, "", "governing"):
        raise LineInputError("frame_position needs the number of frames (n_frames or bays_ft)")
    nf = len(P["factors"]["full"])
    Lr = float(cfg.get("Lr") or 0.0)
    reduced = 0.0 < Lr < LR_FULL_PSF - 1e-9
    col = dict(roof=P["factors"]["full"], walls=G["factors"]["full"], Lr=P["factors"]["Lr" if reduced else "full"],
               snow=P["factors"]["snow"])
    pick = _frames(cfg.get("frame_position"), nf)
    # without a stated position: the largest reaction of all frames, never below the tributary width
    use = {k: max(v[j - 1] for j in pick) if pick else max(max(v), 1.0) for k, v in col.items()}
    least = P["factors"]["least"]
    cover = pick or [j for j in range(1, nf + 1) if frame_class(j, nf) != "end"]
    low = min(least[j - 1] for j in cover) if cover else use["roof"]        # one bay: both frames alike
    strip = lambda s: {k: v for k, v in s.items() if k != "factors"}
    out = dict(factors=use, min_dead=min(low, use["roof"]), frame_position=cfg.get("frame_position") or "governing",
               reference_width_ft=float(cfg["spacing_ft"]), bays_ft=bays, bays_from=src if bays else None,
               Lr_partial=reduced, purlins=strip(P), girts=strip(G))
    if bays:
        out["by_frame"] = [dict(frame=j, position=frame_class(j, nf), **{k: round(col[k][j - 1], 4) for k in KINDS})
                           for j in range(1, nf + 1)]
    return json.dumps(out)


def frame_factors(cfg):
    """Reaction factors of a portal cfg: dict(factors=dict(roof, walls, Lr, snow), min_dead, by_frame, purlins,
    girts, ...). min_dead = roof factor for dead load that resists uplift, over the frames covered (end frames only
    when stated).
    purlins and girts carry status 'declared', 'simple' or 'assumed' and, when assumed, a notice."""
    w = cfg.get("wind") or {}
    k = {q: cfg.get(q) for q in _INPUTS}
    return json.loads(_cached(json.dumps(dict(k, wind=dict(length_ft=w.get("length_ft"))), sort_keys=True)))
