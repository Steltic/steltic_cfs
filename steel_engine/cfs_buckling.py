"""
cfs_buckling.py -- ELASTIC buckling stresses of lipped C- and Z-sections: local, distortional and
global (lateral-torsional, flexural-torsional), from the analytical method of AISI S100 Appendix 2.

Same doctrine as cfs_sections.py: PROPERTIES ONLY. The functions return elastic stresses and the
section terms behind them. They return no strength: the resistance factors, the strength curves of
Chapters E and F and the governing limit state remain the design agent's work, derived from the
standard and cited. An elastic stress is an INPUT of those curves.

The outline of the section comes from cfs_sections and nowhere else, so a zee is analysed with its
lips sloping outward. The direction matters most here: a lip that slopes outward stiffens the flange
less against rotation about the web corner, so the distortional stress of a zee in BENDING is lower
than for the same lip turned back toward the web (in compression about equal), while its flat widths,
area and moments of inertia are larger.

Zee in COMPRESSION: the analytical distortional stress is not conservative. For the zee of the S100
commentary examples (8ZS2.25x059) it gives 0.34 of the yield load, the finite strip value printed there is
0.29: the formula is about 17 % high. It is the standard's and is not adjusted here; where distortional
buckling in compression governs a zee, use a finite strip value (S100 App. 2, 2.2). In bending the same
section gives 0.73 against 0.77 by finite strip, on the safe side. The flange table also leaves out one
term of a sloped lip (see flange_lip_terms), which makes Fcrd 1 to 4 % higher than with it.

Edition: the formulas are those of the print with Supplement 3 (S100-16 (2020) w/S3-22). The increase of
the distortional stress for a moment gradient is not taken (factor 1.0, on the safe side).

Units: inch, ksi. Lengths in inches.
"""
import math

try:
    from . import cfs_sections as S
except ImportError:                                    # run with steel_engine itself on the path
    import cfs_sections as S

NU = 0.3
PLATE = math.pi ** 2 * S.E_KSI / (12.0 * (1.0 - NU ** 2))

EDITION_PRINT = "S100-16 (2020) w/S3-22 print"


# ---------------- section terms ----------------

def _lipped(name):
    p = S.gross_props(name)
    if p["style"] not in ("S", "Z") or not p["lip"] > 0:
        raise KeyError("elastic buckling is available for lipped C- and Z-sections (got %r)" % (name,))
    return p


def flange_lip_terms(b, d, t, theta_deg=90.0):
    """Properties of ONE flange with its simple lip about its own centroid, S100 App. 2 Table 2.3.3-1.
    b, d = mid-line lengths of flange and lip to their sharp corner, corner radius not included;
    theta_deg = turn from the extension of the flange to the lip (90 = C lip). x points away from the
    web, y downward; xh, yh = position of the web corner, xo, yo = shear centre of flange plus lip.
    Ixy is the value of the table, which leaves out the product of inertia of a sloped lip about its own
    centroid, t d^3 sin(theta) cos(theta)/12; for common zees Fcrd is 1 to 4 % higher than with it.
    The table allows more refined values."""
    c, s = math.cos(math.radians(theta_deg)), math.sin(math.radians(theta_deg))
    n = b + d
    return dict(
        A=n * t, J=n * t ** 3 / 3.0, Cw=0.0,
        Ix=t * (t * t * b * b + t * t * b * d + (4.0 * b * d ** 3 + d ** 4) * s * s) / (12.0 * n),
        Iy=t * (b ** 4 + 4.0 * d * b ** 3 + 6.0 * d * d * b * b * c + (4.0 * d ** 3 * b + d ** 4) * c * c) / (12.0 * n),
        Ixy=t * b * d * d * s * (b + d * c) / (4.0 * n),
        xo=(b * b - d * d * c) / (2.0 * n),
        xh=-(b * b + 2.0 * d * b + d * d * c) / (2.0 * n),
        yo=-d * d * s / (2.0 * n), yh=-d * d * s / (2.0 * n))


def flange_terms(name):
    """flange_lip_terms() for the flange of a designator, with b, d, t, theta and ho (out-to-out depth)."""
    p = _lipped(name)
    turn = S.lip_turn_deg(p)
    b, d = S._lipped_flange_midline(p["flange"], p["lip"], p["t"], turn)
    return dict(flange_lip_terms(b, d, p["t"], turn), b=b, d=d, t=p["t"], theta_deg=turn, ho=p["depth"])


# ---------------- local ----------------

def web_k(psi):
    """Plate coefficient of a stiffened element, psi = f2/f1 with f1 the larger compression and tension
    negative (S100 App. 1, 1.1.2): 4 in uniform compression, 24 in pure bending."""
    return 4.0 + 2.0 * (1.0 - psi) ** 3 + 2.0 * (1.0 - psi)


def local_buckling(name, mode="flexure", f=None):
    """Smallest elastic local buckling stress of the flat elements (S100 App. 2, 2.3.2), referenced to
    the extreme compression fibre. mode 'flexure' = bending about the axis perpendicular to the web,
    'compression' = uniform. The plate coefficient of the edge-stiffened flange depends on the stress f
    (S100 App. 1, 1.3); the standard does not name the stress for an elastic value, Fy is used here
    unless f is given. Element by element, so conservative where one element is much more slender."""
    p = _lipped(name)
    if mode not in ("flexure", "compression"):
        raise ValueError("mode must be 'flexure' or 'compression' (got %r)" % (mode,))
    t, fl, c = p["t"], p["flats"], p["depth"] / 2.0
    f = float(f or p["Fy"])
    kf = S.edge_stiffened_flange(fl["flange"], t, fl["lip"], f, D_out=p["lip"], theta_deg=S.lip_turn_deg(p))[2]
    bend = mode == "flexure"
    a, ro = math.radians(S.lip_turn_deg(p)), p["r_in"] + t
    y1 = c - ro * (1.0 - math.cos(a)) - t / 2.0 * math.cos(a)            # start and tip of the lip flat
    y2 = y1 - fl["lip"] * math.sin(a)
    psi_lip = max(y2 / y1, 0.0) if bend else 1.0
    el = dict(flange=(kf, fl["flange"], (c - t / 2.0) / c if bend else 1.0),
              lip=(0.578 / (psi_lip + 0.34) if bend else 0.43, fl["lip"], y1 / c if bend else 1.0),
              web=(web_k(-1.0) if bend else 4.0, fl["web"], fl["web"] / 2.0 / c if bend else 1.0))
    out = {}
    for k, (kp, w, share) in el.items():
        F = kp * PLATE * (t / w) ** 2 / share if w > 0 else float("inf")
        out[k] = dict(k=kp, w=w, Fcr=F)
    gov = min(out, key=lambda k: out[k]["Fcr"])
    return dict(Fcrl=out[gov]["Fcr"], element=gov, elements=out, f=f, mode=mode,
                basis="S100 App. 2, 2.3.2 (element method), k from App. 1")


# ---------------- distortional ----------------

def beam_terms(g, L, xi):
    """The three terms of beam distortional buckling that differ between the prints, as in the print
    with Supplement 3 (Eqs. 2.3.3.2-5 to -7): elastic stiffness of the web, geometric stiffness of the
    flange and of the web. g = flange_terms(), L = half-wave length, xi = stress gradient of the web."""
    t, h, q = g["t"], g["ho"], math.pi * g["ho"] / L
    e = g["xo"] - g["xh"]
    kwe = S.E_KSI * t ** 3 / (12.0 * (1.0 - NU ** 2)) * 3.0 / h * (1.0 + 2.0 / 15.0 * q ** 2 + q ** 4 / 720.0)
    kfg = (math.pi / L) ** 2 * (g["Ix"] + g["Iy"] + g["A"] * (
        g["xh"] ** 2 + g["yo"] ** 2 - 2.0 * g["yo"] * e * g["Ixy"] / g["Iy"]))
    kwg = (math.pi / L) ** 2 * t * h ** 3 / 240.0 * (1110.0 + 810.0 * (1.0 - xi) + 8.0 * q ** 2 + q ** 4) / (
        420.0 + 28.0 * q ** 2 + q ** 4)
    return kwe, kfg, kwg


def column_flange_kg(g, L):
    """Geometric stiffness demanded by the flange in uniform compression (Eq. 2.3.3.1-5)."""
    e, r = g["xo"] - g["xh"], g["Ixy"] / g["Iy"]
    return (math.pi / L) ** 2 * (g["Ix"] + g["Iy"] + g["A"] * (
        g["xh"] ** 2 + g["yo"] ** 2 - 2.0 * g["yo"] * e * r + (e * r) ** 2))


def distortional_buckling(name, mode="flexure", Lm=None, k_phi=0.0, xi=2.0):
    """Elastic distortional buckling stress Fcrd (S100 App. 2, 2.3.3.1 compression, 2.3.3.2(a) bending
    about the axis perpendicular to the web).
    Lm = distance between discrete restraints of the flange against rotation (None: no restraint
    shorter than the critical length). k_phi = continuous rotational stiffness from sheathing, kip-in/in
    per rad (0 is conservative). xi = 2 in symmetric bending. The increase for a moment gradient is not taken.
    The result carries status "ok", or "not to be used alone" with the reason in caution (zee in compression)."""
    if mode not in ("flexure", "compression"):
        raise ValueError("mode must be 'flexure' or 'compression' (got %r)" % (mode,))
    g = flange_terms(name)
    t, h, E = g["t"], g["ho"], S.E_KSI
    core = g["Cw"] + g["Ix"] * (g["xo"] - g["xh"]) ** 2 * (1.0 - g["Ixy"] ** 2 / (g["Ix"] * g["Iy"]))
    m = 1.0 - NU ** 2
    if mode == "compression":
        Lcr = math.pi * h * (6.0 * m / (t ** 3 * h ** 3) * core) ** 0.25
    else:
        Lcr = math.pi * h * (4.0 * m / (t ** 3 * h ** 3) * core + 1.0 / 720.0) ** 0.25
    L = min(Lcr, float(Lm)) if Lm else Lcr
    kfe = (math.pi / L) ** 4 * E * core + (math.pi / L) ** 2 * S.G_KSI * g["J"]
    if mode == "compression":
        kwe = E * t ** 3 / (12.0 * m) * 2.0 / h
        kfg, kwg = column_flange_kg(g, L), (math.pi / L) ** 2 * t * h ** 3 / 60.0
    else:
        kwe, kfg, kwg = beam_terms(g, L, xi)
    F = (kfe + kwe + float(k_phi)) / (kfg + kwg)
    caution, status = None, "ok"
    if mode == "compression" and abs(g["theta_deg"] - 90.0) > 1e-9:
        caution = ("analytical distortional stress of a zee in compression: not conservative against finite strip "
                   "(0.34 against 0.29 of the yield load for the zee of the S100 commentary); where this limit "
                   "state governs, use a finite strip value")
        status = "not to be used alone"
    return dict(Fcrd=F, Lcrd=Lcr, L=L, k_fe=kfe, k_we=kwe, k_phi=float(k_phi), k_fg=kfg, k_wg=kwg,
                flange=g, mode=mode, status=status, caution=caution,
                basis="S100 App. 2, 2.3.3.%s with Table 2.3.3-1" % ("1" if mode == "compression" else "2(a)"))


# ---------------- global ----------------

def _torsional(p, KtLt):
    xo = p["x0"]
    ro2 = (p["Ix"] + p["Iy"]) / p["A"] + xo ** 2
    return (S.G_KSI * p["J"] + math.pi ** 2 * S.E_KSI * p["Cw"] / float(KtLt) ** 2) / ro2, math.sqrt(ro2)


def lateral_torsional(name, KyLy, KtLt=None, Cb=1.0):
    """Elastic lateral-torsional buckling stress Fcre at the extreme compression fibre for bending about
    the axis perpendicular to the web, gross section (S100 App. 2, 2.3.1.2). Zee: Eq. 2.3.1.2.3-1, half
    the value of the C formula; the alternative of Eq. -2 is returned for information. Iy is the
    moment of inertia about the centroidal axis parallel to the web, not the smallest one."""
    p = _lipped(name)
    KtLt = KtLt or KyLy
    Pt, ro = _torsional(p, KtLt)
    Pey = math.pi ** 2 * S.E_KSI * p["Iy"] / float(KyLy) ** 2
    zee = p["style"] == "Z"
    M = Cb * ro * math.sqrt(Pey * Pt) * (0.5 if zee else 1.0)
    Sf = p["Ix"] / (p["depth"] / 2.0)
    out = dict(Fcre=M / Sf, Mcre=M, Sf=Sf, ro=ro, Pey=Pey, Pt=Pt, Cb=Cb,
               basis="S100 App. 2, 2.3.1.2.%d" % (3 if zee else 1))
    if zee:
        out["Fcre_alternative"] = Cb * math.pi ** 2 * S.E_KSI * p["depth"] * p["Iy"] / (4.0 * float(KyLy) ** 2) / Sf
    return out


def beta_ft(x0, ro, KtLt, KxLx):
    """Coefficient of flexural-torsional buckling in the print with Supplement 3 (Eq. 2.3.1-4)."""
    return 1.0 - (x0 / ro) ** 2 * (float(KtLt) / float(KxLx)) ** 2


def global_compression(name, KxLx, KyLy, KtLt, L_minor=None):
    """Elastic global buckling stress in compression, gross section (S100 App. 2, 2.3.1.1).
    C: the smaller of flexure about y and flexural-torsional buckling about x with coefficient beta
    (beta_ft). Zee (point-symmetric): the smallest of torsion,
    flexure about x and y, and flexure about the MINOR PRINCIPAL axis over L_minor, the largest
    distance between braces (default: the larger of KxLx and KyLy)."""
    p = _lipped(name)
    Pt, ro = _torsional(p, KtLt)
    e = lambda I, L: math.pi ** 2 * S.E_KSI * I / float(L) ** 2
    Pex, Pey = e(p["Ix"], KxLx), e(p["Iy"], KyLy)
    if p["style"] == "Z":
        modes = {"torsion": Pt, "flexure x": Pex, "flexure y": Pey,
                 "flexure minor principal": e(p["I2"], L_minor or max(KxLx, KyLy))}
        b = 1.0
    else:
        b = beta_ft(p["x0"], ro, KtLt, KxLx)
        q = (Pex + Pt) ** 2 - 4.0 * b * Pex * Pt
        if b == 0.0:
            ft = Pex * Pt / (Pex + Pt)
        else:
            ft = ((Pex + Pt) - math.sqrt(max(q, 0.0))) / (2.0 * b)
        modes = {"flexure y": Pey, "flexural-torsional x": ft}
    gov = min(modes, key=modes.get)
    return dict(Fcre=modes[gov] / p["A"], Pcre=modes[gov], governing=gov, modes=modes, beta=b, ro=ro,
                Pex=Pex, Pey=Pey, Pt=Pt, basis="S100 App. 2, 2.3.1.1.%d" % (3 if p["style"] == "Z" else 2))


def elastic_buckling(name, Lb, Lm=None, Cb=1.0, f=None):
    """All elastic buckling stresses of a section for one unbraced length Lb (inches) in one dict, with
    the edition named. Values only: strengths are the design agent's."""
    return dict(section=name if isinstance(name, str) else None, Lb=Lb, Lm=Lm,
                local=dict(flexure=local_buckling(name, "flexure", f), compression=local_buckling(name, "compression", f)),
                distortional=dict(flexure=distortional_buckling(name, "flexure", Lm),
                                  compression=distortional_buckling(name, "compression", Lm)),
                lateral_torsional=lateral_torsional(name, Lb, Cb=Cb),
                compression=global_compression(name, Lb, Lb, Lb), edition=EDITION_PRINT)


if __name__ == "__main__":
    import sys
    for nm in sys.argv[1:] or ["800Z250-54", "800Z250-68", "800Z250-97", "800S250-97"]:
        r = elastic_buckling(nm, 60.0)
        if r["distortional"]["compression"]["caution"]:
            print("%-12s note: %s" % (nm, r["distortional"]["compression"]["caution"]))
        print("%-12s bending: local %.1f (%s), distortional %.1f (Lcrd %.1f in), lateral-torsional at 60 in %.1f ksi | "
              "compression: local %.1f, distortional %.1f, global at 60 in %.1f ksi" % (
                  nm, r["local"]["flexure"]["Fcrl"], r["local"]["flexure"]["element"],
                  r["distortional"]["flexure"]["Fcrd"], r["distortional"]["flexure"]["Lcrd"],
                  r["lateral_torsional"]["Fcre"], r["local"]["compression"]["Fcrl"],
                  r["distortional"]["compression"]["Fcrd"], r["compression"]["Fcre"]))
