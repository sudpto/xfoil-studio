import os

import numpy as np
import pytest

from xfoil_studio.airfoils import AirfoilSpec, parse_number_list, read_dat, sample_airfoils, write_dat
from xfoil_studio.polar import Polar


def test_read_selig_sample():
    path = sample_airfoils()["E387"]
    name, x, y = read_dat(path)
    assert name == "E387"
    assert x[0] == pytest.approx(1.0) and x.min() == pytest.approx(0.0, abs=1e-3)


def test_read_lednicer(tmp_path):
    xu = np.linspace(0, 1, 12)
    yu = 0.06 * np.sin(np.pi * xu)
    p = tmp_path / "led.dat"
    with open(p, "w") as fh:
        fh.write("LEDNICER TEST\n12. 12.\n\n")
        for a, b in zip(xu, yu):
            fh.write(f"{a} {b}\n")
        fh.write("\n")
        for a, b in zip(xu, -yu):
            fh.write(f"{a} {b}\n")
    name, x, y = read_dat(str(p))
    assert name == "LEDNICER TEST"
    assert len(x) == 23  # shared LE point removed
    assert x[0] == 1.0 and x[-1] == 1.0 and y[5] > 0 > y[-5]


def test_write_read_roundtrip(tmp_path):
    p = tmp_path / "a.dat"
    write_dat(str(p), "FOO", [1, 0.5, 0, 0.5, 1] * 3, [0, 0.1, 0, -0.1, 0] * 3)
    name, x, y = read_dat(str(p))
    assert name == "FOO" and len(x) == 15


def test_naca_spec():
    assert AirfoilSpec.from_naca("naca 2412").naca == "2412"
    with pytest.raises(ValueError):
        AirfoilSpec.from_naca("24x2")


def test_parse_numbers():
    assert parse_number_list("200k, 1M 3e6") == [2e5, 1e6, 3e6]
    with pytest.raises(ValueError):
        parse_number_list("   ")


def _pt(a):
    return dict(alpha=a, cl=0.1 * a, cd=0.01, cdp=0.004, cdf=0.006, cm=-0.05, xtr_top=0.5, xtr_bot=0.9, cpmin=-1)


def test_polar_sort_and_dedupe(tmp_path):
    pol = Polar("NACA 0012", 1e6, 0.0, 9, (1, 1))
    for a in (4, -2, 0, 4):
        pol.add(_pt(a), {"a": a})
    assert list(pol.array("alpha")) == [-2, 0, 4]
    assert pol.ld()[2] == pytest.approx(40)
    assert pol.nearest_surface(3.9)[0] == 4
    pol.to_csv(str(tmp_path / "p.csv"))
    pol.to_xfoil(str(tmp_path / "p.pol"))
    lines = open(tmp_path / "p.pol").read().splitlines()
    assert lines[-1].split()[0] == "4.000"
    assert "Re =    1.000 e 6" in open(tmp_path / "p.pol").read()
    assert len(open(tmp_path / "p.csv").read().splitlines()) == 5
