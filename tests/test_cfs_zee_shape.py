"""Zee sections: lips sloping outward, and every property and elastic buckling stress that follows from it.
The expected values come from an independent integration in this file (straight parts and circular arcs), from
closed formulas or from equilibrium of the outline, not from the functions under test."""
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ENG = os.path.join(os.path.dirname(HERE), "steel_engine")
if ENG not in sys.path:
    sys.path.insert(0, ENG)

import cfs_sections as S        # noqa: E402

# Values computed before the zee outline changed: name, A, Ix, Iy, Cw, Se and Ae at 50 ksi.
C_SECTION_PINS = [
    ("362S162-33", 0.26191470587463955, 0.5493189260408261, 0.09924582365339611, 0.2833980972840548, 0.2650476514333206, 0.16619109365291845),
    ("362S162-54", 0.4215632851294933, 0.8697363072561843, 0.15405543689944992, 0.43114632695953137, 0.463787697951164, 0.34078800968306133),
    ("600S162-43", 0.446837398173179, 2.315408314320923, 0.14835764807207413, 1.0503140256168204, 0.7021653116500884, 0.24106498232269255),
    ("600S200-68", 0.7642383171928765, 4.099683776674535, 0.3998323783982249, 2.8848962431751133, 1.3316875213622423, 0.5491006239379491),
    ("800S250-97", 1.372139885371381, 12.786392670809159, 1.0087236999420293, 12.17569796151663, 3.0642212575379797, 0.9743292630690013),
    ("1000S250-97", 1.5755398853713813, 21.822212771802594, 1.0723291015370124, 20.172661346378803, 4.197663059475548, 0.9882090260510149),
    ("1200S350-118", 2.4932202714308205, 51.98160220701546, 3.7404402676083723, 104.25670737616242, 8.304345349369674, 1.6260848415376996),
    ("600T125-54", 0.48037310256474663, 2.3438468963239787, 0.05391503886855575, 0.3761230607715642, 0.592304457180207, 0.2341599894311296),
    ("800T150-68", 0.7831460085964382, 6.5930859421179795, 0.11933538185869011, 1.4965940627214531, 1.2551567497979512, 0.37137404290727327),
    ("600U150-54", 0.49746064256474665, 2.4119709637849973, 0.09001869889639358, 0.5738455546404718, 0.644284274791832, 0.2366979080038688),
]

ZEES = ["600Z200-54", "800Z250-54", "800Z250-68", "800Z250-97", "1000Z300-68"]


def outline(name, turn_deg):
    """Fine centreline of the upper half from mid-depth to the lip tip, built from flats and arcs. Nominal sizes
    run to the sharp outside corner; the flat ends at the tangent point of the bend."""
    p = S.parse_designator(name)
    t, D, B, C, ro = p["t"], p["depth"], p["flange"], p["lip"], S.RADIUS_BY_MIL[p["mil"]] + p["t"]
    r, a = ro - t / 2.0, math.radians(turn_deg)
    tan = ro * math.tan(a / 2.0)
    flat, lip = B - ro - tan, C - tan
    pts, x, y, head = [(0.0, 0.0)], 0.0, 0.0, math.pi / 2.0            # heading: up the web

    def straight(L):
        nonlocal x, y
        n = max(2, int(L / 0.005))
        for _ in range(n):
            x += L / n * math.cos(head)
            y += L / n * math.sin(head)
            pts.append((x, y))

    def bend(ang):                                                      # clockwise turn
        nonlocal x, y, head
        n = 200
        for _ in range(n):
            head -= ang / n / 2.0
            x += r * ang / n * math.cos(head)
            y += r * ang / n * math.sin(head)
            pts.append((x, y))
            head -= ang / n / 2.0

    straight(D / 2.0 - ro)
    bend(math.pi / 2.0)
    straight(flat)
    bend(a)
    straight(lip)
    return pts, t


def integrate(name, turn_deg):
    up, t = outline(name, turn_deg)
    P = [(-x, -y) for x, y in reversed(up[1:])] + up
    A = Ix = Iy = Ixy = 0.0
    w, om = 0.0, []
    for (x1, y1), (x2, y2) in zip(P, P[1:]):
        L, xm, ym = math.hypot(x2 - x1, y2 - y1), (x1 + x2) / 2.0, (y1 + y2) / 2.0
        A += L * t
        Ix += L * t * ym * ym
        Iy += L * t * xm * xm
        Ixy += L * t * xm * ym
        dw = x1 * y2 - y1 * x2
        om.append((L * t, w + dw / 2.0))
        w += dw
    mean = sum(q * v for q, v in om) / A
    return dict(A=A, Ix=Ix, Iy=Iy, Ixy=Ixy, J=A * t * t / 3.0, Cw=sum(q * (v - mean) ** 2 for q, v in om))


@pytest.mark.parametrize("name", ZEES)
def test_gross_properties_of_the_outward_shape(name):
    p, q = S.gross_props(name), integrate(name, 50.0)
    for k in q:
        assert p[k] == pytest.approx(q[k], rel=2e-3), k
    c, r = (q["Ix"] + q["Iy"]) / 2.0, math.hypot((q["Ix"] - q["Iy"]) / 2.0, q["Ixy"])
    assert p["I1"] == pytest.approx(c + r, rel=2e-3) and p["I2"] == pytest.approx(c - r, rel=4e-3)


def test_lip_points_away_from_the_web():
    p = S.parse_designator("800Z250-68")
    pts = S.lipped_z_midline(p["depth"], p["flange"], p["lip"], p["t"], 0.1069)
    tip = pts[-1]
    assert tip[0] == max(x for x, _ in pts) and tip[0] > p["flange"]
    assert tip[1] < p["depth"] / 2.0 - p["t"]                 # and down, toward mid-depth
    assert pts[0] == pytest.approx((-tip[0], -tip[1]))        # point-symmetric
    back = S.lipped_z_midline(p["depth"], p["flange"], p["lip"], p["t"], 0.1069, lip_direction="inward")
    assert back[-1][0] < p["flange"] - p["lip"] * math.cos(math.radians(50.0))
    with pytest.raises(ValueError):
        S.lipped_z_midline(8.0, 2.5, 0.625, 0.07, 0.1, lip_direction="sideways")


def test_square_lip_is_the_c_lip():
    """At 90 degrees both directions coincide, and area, Ix and J are those of the C-section."""
    c = S.gross_props("800S250-68")
    g = dict(S.parse_designator("800Z250-68"), lip_angle_deg=90.0)
    for d in ("outward", "inward"):
        z = S.gross_props(dict(g, lip_direction=d))
        for k in ("A", "Ix", "J"):
            assert z[k] == pytest.approx(c[k], rel=1e-9), k
        assert z["flats"] == pytest.approx(c["flats"])


@pytest.mark.parametrize("name", ZEES)
def test_flat_widths_end_at_the_tangent_points(name):
    p = S.gross_props(name)
    ro = p["r_in"] + p["t"]
    k = ro * math.tan(math.radians(25.0))
    assert p["flats"]["flange"] == pytest.approx(p["flange"] - ro - k)
    assert p["flats"]["lip"] == pytest.approx(p["lip"] - k)
    assert p["flats"]["web"] == pytest.approx(p["depth"] - 2.0 * ro)
    # flats and arcs add up to the outline
    r = ro - p["t"] / 2.0
    dev = p["flats"]["web"] + 2.0 * (p["flats"]["flange"] + p["flats"]["lip"]) + 2.0 * r * (math.pi / 2.0 + math.radians(50.0))
    assert p["A"] == pytest.approx(dev * p["t"], rel=1e-3)


def test_effective_section_of_a_zee():
    p = S.gross_props("800Z250-54")
    lo, hi = S.effective_Ix("800Z250-54", 0.5), S.effective_Ix("800Z250-54", 50.0, n_iter=60)
    assert lo["Ixe"] == pytest.approx(p["Ix"], rel=1e-9)            # nothing lost at low stress
    assert hi["Ixe"] < p["Ix"] and hi["ycg_shift"] < 0.0            # loss on the compression side
    # the same section, effective parts assembled one by one about the shifted axis
    t, fl, ro, a = p["t"], p["flats"], p["r_in"] + p["t"], math.radians(50.0)
    bf, ds, _ = S.edge_stiffened_flange(fl["flange"], t, fl["lip"], 50.0, D_out=p["lip"], theta_deg=50.0)
    yc, c = hi["ycg_shift"], 4.0 - hi["ycg_shift"]
    h2 = fl["web"] / 2.0
    b1, b2, comp = S.web_gradient_eff(fl["web"], t, 50.0 * (h2 - yc) / c, 50.0 * (-h2 - yc) / c, ho_over_bo=3.2)
    loss = [(fl["flange"] - bf, 4.0 - t / 2.0, 0.0)]
    y0 = 4.0 - ro * (1.0 - math.cos(a)) - t / 2.0 * math.cos(a)
    dl = fl["lip"] - ds
    loss.append((dl, y0 - (ds + dl / 2.0) * math.sin(a), (dl * math.sin(a)) ** 2 / 12.0))
    dw = comp - b1 - b2
    loss.append((dw, h2 - b1 - dw / 2.0, dw ** 2 / 12.0))
    A = p["A"] - t * sum(v[0] for v in loss)
    y = -t * sum(v[0] * v[1] for v in loss) / A
    I = p["Ix"] - t * sum(v[0] * (v[1] ** 2 + v[2]) for v in loss) - A * y * y
    assert y == pytest.approx(yc, abs=2e-4) and hi["Ixe"] == pytest.approx(I, rel=1e-3)
    assert hi["Se"] == pytest.approx(I / (4.0 - y), rel=1e-3)


def test_geometry_without_the_lip_fields_is_a_standard_zee():
    p, q = S.gross_props("800Z250-54"), S.gross_props(dict(style="Z", depth=8.0, flange=2.5, lip=0.625, t=0.0566, mil=54))
    for k in ("A", "Ix", "Iy", "Ixy", "Cw", "lip_angle_deg", "lip_direction", "flats"):
        assert q[k] == p[k], k


def test_lip_angle_limits_are_reported():
    g = S.parse_designator("800Z250-68")
    assert not [w for w in S.gross_props(g)["warnings"] if "lip angle" in w]
    assert [w for w in S.gross_props(dict(g, lip_angle_deg=30.0))["warnings"] if "lip angle" in w]


def test_bim_profile_fields():
    """The physical profile measures the angle on the web side: 130 degrees, not inside."""
    z = S.lip_profile_fields("800Z250-54")
    assert z == dict(lip_angle_deg=pytest.approx(130.0), lip_inside=False)
    assert S.lip_profile_fields(S.gross_props("800Z250-54")) == z
    assert S.lip_profile_fields("800S250-54") == dict(lip_angle_deg=90.0, lip_inside=True)
    assert S.gross_props("800S250-54")["lip_direction"] == "inward"
    assert "lip_direction" not in S.gross_props("600T125-54")


@pytest.mark.parametrize("name, A, Ix, Iy, Cw, Se50, Ae50", C_SECTION_PINS)
def test_c_sections_and_tracks_are_unchanged(name, A, Ix, Iy, Cw, Se50, Ae50):
    p = S.gross_props(name)
    assert (p["A"], p["Ix"], p["Iy"], p["Cw"]) == pytest.approx((A, Ix, Iy, Cw), rel=1e-12)
    assert S.effective_Ix(name, 50.0)["Se"] == pytest.approx(Se50, rel=1e-12)
    assert S.effective_area(name, 50.0) == pytest.approx(Ae50, rel=1e-12)
