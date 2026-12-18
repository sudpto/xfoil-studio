"""Numerical checks of the XFOIL core against well-known XFOIL 6.99 results."""
import numpy as np
import pytest

from xfoil_studio.core import XfoilCore


@pytest.fixture(scope="module")
def xf():
    x = XfoilCore()
    x.set_naca("0012")
    x.repanel()
    return x


def test_geometry(xf):
    g = xf.geometry()
    assert g.thickness == pytest.approx(0.12, abs=1e-3)
    assert abs(g.camber) < 1e-6
    assert g.chord == pytest.approx(1.0, abs=1e-6)


def test_inviscid_lift_slope(xf):
    xf.set_conditions(re=0)
    p = xf.alpha(5.0)
    assert p.converged and not p.viscous
    # 12 % thick symmetric section: slightly above thin-airfoil 2*pi
    assert p.cl == pytest.approx(0.603, abs=0.01)
    assert xf.alpha(0.0).cl == pytest.approx(0.0, abs=1e-4)


def test_viscous_naca0012_re1e6(xf):
    xf.set_conditions(re=1e6, ncrit=9)
    xf.reset_bl()
    for a in (0, 2, 4):
        xf.alpha(a)
    p = xf.alpha(5.0)
    assert p.converged and p.viscous
    assert p.cl == pytest.approx(0.558, abs=0.01)
    assert p.cd == pytest.approx(0.0085, abs=0.0006)
    assert p.cdf + p.cdp == pytest.approx(p.cd, rel=1e-6)
    assert 0.0 < p.xtr_top < p.xtr_bot <= 1.0


def test_prescribed_cl(xf):
    xf.set_conditions(re=1e6)
    xf.reset_bl()
    xf.alpha(2.0)
    p = xf.cl(0.5)
    assert p.converged
    assert p.cl == pytest.approx(0.5, abs=1e-3)
    assert 4.0 < p.alpha < 5.0


def test_surface_data(xf):
    xf.set_conditions(re=1e6)
    xf.reset_bl()
    xf.alpha(3.0)
    s = xf.surface()
    n = len(s.x)
    assert n == 160
    assert set(np.unique(s.side)) == {1, 2}
    assert np.all(s.theta > 0) and np.all(s.h > 1.0)
    assert np.max(np.abs(s.cp_inv - s.cp_vis)) > 0.01  # viscous effects are visible
    # upper surface nodes have y >= lower surface on a symmetric foil at alpha > 0
    assert s.cp_vis[s.side == 1].min() < s.cp_vis[s.side == 2].min()


def test_coordinates_roundtrip():
    x = XfoilCore()
    x.set_naca("4412")
    bx, by = x.buffer_coordinates()
    x2 = XfoilCore()  # same process, same library: state is shared, so reuse is fine
    x2.set_coordinates(bx, by)
    x2.repanel()
    assert x2.geometry().camber == pytest.approx(0.04, abs=2e-3)


def test_bad_naca():
    with pytest.raises(ValueError):
        XfoilCore().set_naca("12")
