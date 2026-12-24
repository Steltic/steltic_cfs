"""Elastic buckling stresses of lipped C- and Z-sections (cfs_buckling). Expected values: direct integration of the
flange, plate and member formulas evaluated here, and limiting cases."""
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.join(os.path.dirname(HERE), "steel_engine")
if ENG not in sys.path:
    sys.path.insert(0, ENG)

import cfs_buckling as B        # noqa: E402
import cfs_sections as S        # noqa: E402

E, G = 29500.0, 11300.0


def integrate_flange(b, d, t, turn_deg, n=4000):
    """Flange along +x, lip turned down (y positive downward); thickness of the flange itself about its own line."""
    c, s = math.cos(math.radians(turn_deg)), math.sin(math.radians(turn_deg))
    P = [((i + 0.5) * b / n, 0.0, b / n) for i in range(n)]
    P += [(b + (i + 0.5) * d / n * c, (i + 0.5) * d / n * s, d / n) for i in range(n)]
    A = sum(q[2] for q in P) * t
    x, y = (sum(q[i] * q[2] for q in P) * t / A for i in (0, 1))
    return dict(A=A, Ix=sum((q[1] - y) ** 2 * q[2] for q in P) * t, Iy=sum((q[0] - x) ** 2 * q[2] for q in P) * t,
                Ixy=sum((q[0] - x) * (q[1] - y) * q[2] for q in P) * t, xh=-x, yh=-y, xo=b - x, yo=-y)


@pytest.mark.parametrize("turn", [50.0, 90.0, 130.0])
def test_flange_terms_by_integration(turn):
    b, d, t = 2.5, 0.9, 0.07
    q, p = integrate_flange(b, d, t, turn), B.flange_lip_terms(b, d, t, turn)
    own = b * t ** 3 / 12.0                                   # bending of the flange about its own line
    assert p["Ix"] == pytest.approx(q["Ix"] + own, rel=1e-4)
    for k in ("A", "Iy", "xh", "yh", "xo", "yo"):
        assert p[k] == pytest.approx(q[k], rel=1e-4), k       # the shear centre lies at the flange-lip corner
    a = math.radians(turn)                                    # the table leaves out the lip's own product of inertia
    assert p["Ixy"] == pytest.approx(q["Ixy"] - t * d ** 3 * math.sin(a) * math.cos(a) / 12.0, rel=1e-4)
    assert p["J"] == pytest.approx((b + d) * t ** 3 / 3.0)


def test_direction_of_the_lip_enters_the_flange_terms():
    out, back = B.flange_terms("800Z250-54"), B.flange_lip_terms(2.5, 0.6, 0.0566, 130.0)
    assert out["theta_deg"] == 50.0
    assert out["Iy"] > back["Iy"] and out["ho"] == 8.0
    assert out["b"] == pytest.approx(2.5 - 0.0283 * (1.0 + math.tan(math.radians(25.0))))
    assert out["d"] == pytest.approx(0.625 - 0.0283 * math.tan(math.radians(25.0)))


@pytest.mark.parametrize("name", ["600Z200-54", "800Z250-54", "800Z250-68", "800Z250-97", "1000Z300-68"])
def test_outward_lip_lower_distortional_stress_higher_local_strength(name):
    """The trap: with the true shape the section is larger and the effective section stronger, but the flange buckles
    distortionally at a lower stress in bending. Both must come from the same outline. (In compression the two shapes
    are within 1 % for the stiffest lips, so nothing is asserted there.)"""
    back = dict(S.parse_designator(name), lip_direction="inward")
    assert B.distortional_buckling(name)["Fcrd"] < 0.95 * B.distortional_buckling(back)["Fcrd"]
    assert S.effective_Ix(name, 50.0)["Se"] > 1.05 * S.effective_Ix(back, 50.0)["Se"]
    assert S.gross_props(name)["flats"]["flange"] > S.gross_props(back)["flats"]["flange"]


def test_distortional_formula_term_by_term():
    r = B.distortional_buckling("800Z250-54")
    g, t, h = r["flange"], 0.0566, 8.0
    e = g["xo"] - g["xh"]
    core = g["Ix"] * e * e - g["Ixy"] ** 2 / g["Iy"] * e * e
    L4 = math.pi ** 4 * h ** 4 * (4.0 * 0.91 / (t ** 3 * h ** 3) * core + 1.0 / 720.0)
    assert r["Lcrd"] ** 4 == pytest.approx(L4)
    # the critical length is the minimum of the curve
    F = lambda L: B.distortional_buckling("800Z250-54", Lm=L)["Fcrd"]
    assert F(r["Lcrd"] * 0.7) > r["Fcrd"] and F(r["Lcrd"] * 5.0) == pytest.approx(r["Fcrd"])
    # rotational restraint raises it
    k = B.distortional_buckling("800Z250-54", k_phi=0.1)
    assert k["Fcrd"] == pytest.approx(r["Fcrd"] + 0.1 / (r["k_fg"] + r["k_wg"]))


def test_local_stress_of_the_web_in_bending():
    p = S.gross_props("800S250-97")
    r = B.local_buckling("800S250-97")
    h = 8.0 - 2.0 * (0.1525 + 0.1017)
    F = 24.0 * math.pi ** 2 * E / (12.0 * 0.91) * (0.1017 / h) ** 2 * 8.0 / h
    assert r["element"] == "web" and r["Fcrl"] == pytest.approx(F)
    c = B.local_buckling("800S250-97", "compression")
    assert c["Fcrl"] == pytest.approx(4.0 * math.pi ** 2 * E / (12.0 * 0.91) * (0.1017 / h) ** 2)
    assert p["flats"]["web"] == pytest.approx(h)


def test_lateral_torsional_zee_is_half_the_c_formula():
    p, L = S.gross_props("800Z250-68"), 60.0
    ro = math.sqrt((p["Ix"] + p["Iy"]) / p["A"])
    Pey, Pt = math.pi ** 2 * E * p["Iy"] / L ** 2, (G * p["J"] + math.pi ** 2 * E * p["Cw"] / L ** 2) / ro ** 2
    r = B.lateral_torsional("800Z250-68", L)
    assert r["Fcre"] == pytest.approx(ro / 2.0 * math.sqrt(Pey * Pt) / (p["Ix"] / 4.0))
    assert r["Fcre_alternative"] == pytest.approx(math.pi ** 2 * E * 8.0 * p["Iy"] / (4.0 * L * L) / (p["Ix"] / 4.0))
    c = S.gross_props("800S250-68")
    rc = B.lateral_torsional("800S250-68", L, Cb=1.14)
    assert rc["Mcre"] == pytest.approx(1.14 * rc["ro"] * math.sqrt(rc["Pey"] * rc["Pt"]))
    assert rc["ro"] == pytest.approx(math.sqrt((c["Ix"] + c["Iy"]) / c["A"] + c["x0"] ** 2))


def test_global_compression():
    z = B.global_compression("800Z250-68", 150.0, 50.0, 50.0)
    p = S.gross_props("800Z250-68")
    assert z["modes"]["flexure minor principal"] == pytest.approx(math.pi ** 2 * E * p["I2"] / 150.0 ** 2)
    assert z["governing"] == "flexure minor principal" and z["beta"] == 1.0
    c = B.global_compression("800S250-68", 150.0, 150.0, 150.0)
    q, x = c["modes"]["flexural-torsional x"], c
    # root of the characteristic equation of the singly symmetric section
    assert (x["Pex"] - q) * (x["Pt"] - q) - (1.0 - x["beta"]) * q * q == pytest.approx(0.0, abs=1e-6 * x["Pex"] * x["Pt"])
    s = B.global_compression("800S250-68", 150.0, 50.0, 50.0)
    assert s["beta"] == pytest.approx(1.0 - (S.gross_props("800S250-68")["x0"] / s["ro"]) ** 2 / 9.0)


def test_only_lipped_open_sections():
    for n in ("600T125-54", "HSS6X6X1/4"):
        with pytest.raises(KeyError):
            B.distortional_buckling(n)
    with pytest.raises(ValueError):
        B.distortional_buckling("800S250-97", "torsion")


def test_summary_names_the_edition():
    r = B.elastic_buckling("800Z250-54", 60.0, Lm=60.0)
    assert "S100-16" in r["edition"] and r["distortional"]["flexure"]["Fcrd"] > 0 and r["compression"]["Fcre"] > 0


def test_published_zee_8zs225x059():
    """Zee of the finite strip examples in the S100 commentary (Figure C-F4-1). Printed there: yield load 45.23 kip,
    yield moment 107.53 kip-in, distortional moment 0.77 of the yield moment, distortional load 0.29 of the yield load
    (both by finite strip). NOT printed there and ASSUMED here: lip
    length 0.91 in, inside bend radius 3/16 in, lip angle 50 degrees, Fy 55 ksi; the first two values support them.
    The yield moment is taken at the mid-line of the flange, as a finite strip model does."""
    g = dict(style="Z", depth=8.0, flange=2.25, lip=0.91, t=0.059, r_in=3.0 / 16.0)
    p = S.gross_props(g)
    My = p["Ix"] / (4.0 - 0.0295) * 55.0
    assert p["r_in"] == 3.0 / 16.0
    assert p["A"] * 55.0 == pytest.approx(45.23, rel=2e-3) and My == pytest.approx(107.53, rel=2e-3)
    out, back = (B.distortional_buckling(dict(g, lip_direction=d))["Fcrd"] / 55.0 for d in ("outward", "inward"))
    assert out == pytest.approx(0.77, abs=0.05)               # analytical formula against finite strip
    assert back > 0.95                                        # the lip turned back would miss it by far
    c = B.distortional_buckling(dict(g, lip_direction="outward"), "compression")
    # the analytical value in compression is about 17 % ABOVE the printed one: known, not adjusted, and flagged. An
    # independent finite strip calculation of this section gives 0.772 in bending and 0.287 in compression.
    assert c["Fcrd"] / 55.0 == pytest.approx(0.34, abs=0.01) and c["Fcrd"] / 55.0 > 0.29
    assert c["status"] == "not to be used alone" and "finite strip" in c["caution"]
    for r in (B.distortional_buckling(g), B.distortional_buckling("800S250-97", "compression")):
        assert r["status"] == "ok" and r["caution"] is None
