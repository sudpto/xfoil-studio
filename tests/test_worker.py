import time

import numpy as np
import pytest

from xfoil_studio.worker import SolverProcess, _sweep_order


def test_sweep_order():
    up, down = _sweep_order([-2, -1, 0, 1, 2])
    assert up == [0, 1, 2] and down == [-1, -2]
    up, down = _sweep_order([3, 2, 1])
    assert up == [1] and down == [2, 3]
    assert _sweep_order([]) == ([], [])


def _collect(s, job, timeout=30):
    out = []
    end = time.time() + timeout
    while time.time() < end:
        m = s.get(0.2)
        if m is None:
            continue
        if m.get("job") == job:
            out.append(m)
            if m["type"] == "done":
                return out
    raise TimeoutError


@pytest.fixture(scope="module")
def solver():
    s = SolverProcess()
    assert s.get(20)["type"] == "ready"
    yield s
    s.close()


def test_sweep_roundtrip(solver):
    j = solver.submit("airfoil", airfoil={"naca": "2412"}, panels={"n_panels": 140})
    msgs = _collect(solver, j)
    assert msgs[0]["type"] == "airfoil" and len(msgs[0]["px"]) == 140
    j = solver.submit("sweep", mode="alpha", values=list(np.arange(-2, 8.1, 1.0)), cond={"re": 5e5})
    msgs = _collect(solver, j)
    pts = [m["point"] for m in msgs if m["type"] == "point"]
    assert len(pts) == 11
    assert all(p["converged"] for p in pts)
    assert "cp_vis" in msgs[0]["surface"]


def test_cancel(solver):
    j = solver.submit("sweep", mode="alpha", values=list(np.arange(0, 15, 0.05)), cond={"re": 5e5})
    j2 = solver.submit("sweep", mode="alpha", values=[1, 2, 3], cond={"re": 1e6})
    time.sleep(0.15)
    solver.cancel()
    first = _collect(solver, j)
    second = _collect(solver, j2)
    assert first[-1]["cancelled"] and len(first) < 2 * 300
    assert second[-1]["cancelled"] and not any(m["type"] == "point" for m in second)


def test_restart(solver):
    solver.restart()
    assert solver.get(20)["type"] == "ready"
    j = solver.submit("airfoil", airfoil={"naca": "0012"})
    assert _collect(solver, j)[0]["type"] == "airfoil"
