"""XFOIL solver running in its own process.

XFOIL is Fortran with global state; a pathological case can spin for a
long time or, in the worst case, crash. Running it in a child process
keeps the GUI responsive, lets the user cancel a sweep, and means a
crash costs one respawn rather than the whole session.

Protocol: the parent puts ``dict`` requests on ``requests``; the child
answers on ``responses`` with dicts that always carry ``job`` (the id of
the request) and ``type``:

    airfoil   geometry after loading / repaneling
    point     one solved operating point (+ surface distributions)
    failed    an operating point that did not converge
    progress  ``done`` / ``total`` for sweeps
    done      the job finished (``cancelled`` flag)
    error     the job raised; ``message`` holds the text
"""
from __future__ import annotations

import multiprocessing as mp
import queue
import traceback

import numpy as np

_CTX = mp.get_context("spawn")


# --------------------------------------------------------------------------- child
def _geometry_msg(core) -> dict:
    bx, by = core.buffer_coordinates()
    px, py = core.panel_coordinates()
    g = core.geometry()
    return {"type": "airfoil", "x": bx, "y": by, "px": px, "py": py, "info": g.__dict__}


def _apply_conditions(core, cond: dict) -> None:
    core.set_conditions(
        re=cond.get("re", 1e6) if cond.get("viscous", True) else 0.0,
        mach=cond.get("mach", 0.0),
        ncrit=cond.get("ncrit", 9.0),
        xtr=(cond.get("xtr_top", 1.0), cond.get("xtr_bot", 1.0)),
        max_iter=cond.get("max_iter", 100),
    )


def _solve(core, mode: str, value: float, retry: bool = True):
    fn = core.alpha if mode == "alpha" else core.cl
    p = fn(value)
    if retry and p.viscous and not p.converged:
        # Same recovery XFOIL's own ASEQ uses: restart the BL from scratch.
        core.reset_bl()
        p = fn(value)
    return p


def _sweep_order(values: list[float]) -> tuple[list[float], list[float]]:
    """Split a sweep into two legs that march away from the easiest point.

    Starting near zero lift/incidence and stepping outward gives the
    viscous Newton solver a good initial guess at every point.
    """
    if not values:
        return [], []
    pivot = min(range(len(values)), key=lambda i: abs(values[i]))
    # first leg starts at the pivot and runs to the end of the range,
    # second leg runs from next to the pivot back to the start
    return values[pivot:], values[:pivot][::-1]


def _serve(requests, responses, cancel) -> None:  # pragma: no cover - runs in child
    from .core import PanelSettings, XfoilCore

    try:
        core = XfoilCore()
    except Exception as exc:  # library missing, etc.
        responses.put({"job": 0, "type": "fatal", "message": str(exc)})
        return
    responses.put({"job": 0, "type": "ready"})

    while True:
        req = requests.get()
        cmd = req.get("cmd")
        job = req.get("job", 0)
        if cmd == "quit":
            break
        def cancelled() -> bool:
            return job <= cancel.value

        try:
            if cmd == "airfoil":
                af = req["airfoil"]
                if af.get("naca"):
                    core.set_naca(af["naca"])
                else:
                    core.set_coordinates(np.asarray(af["x"]), np.asarray(af["y"]))
                core.repanel(PanelSettings(**req.get("panels", {})))
                responses.put({"job": job, **_geometry_msg(core)})

            elif cancelled():
                pass
            elif cmd == "solve":
                _apply_conditions(core, req["cond"])
                p = _solve(core, req["mode"], req["value"])
                kind = "point" if p.converged else "failed"
                responses.put({"job": job, "type": kind, "point": p.__dict__,
                               "surface": core.surface().to_dict(), "value": req["value"]})
                if not p.converged:
                    core.reset_bl()

            elif cmd == "sweep":
                _apply_conditions(core, req["cond"])
                mode = req["mode"]
                legs = _sweep_order(list(req["values"]))
                total = sum(len(leg) for leg in legs)
                done = 0
                for li, leg in enumerate(legs):
                    if li == 1 and leg:
                        core.reset_bl()
                        if legs[0]:
                            _solve(core, mode, legs[0][0])  # re-seed BL at the pivot
                    for v in leg:
                        if cancelled():
                            break
                        p = _solve(core, mode, v)
                        done += 1
                        if p.converged:
                            responses.put({"job": job, "type": "point", "point": p.__dict__,
                                           "surface": core.surface().to_dict(), "value": v})
                        else:
                            responses.put({"job": job, "type": "failed", "value": v,
                                           "point": p.__dict__})
                            core.reset_bl()
                        responses.put({"job": job, "type": "progress", "done": done, "total": total})
                    if cancelled():
                        break
            else:
                raise ValueError(f"unknown command {cmd!r}")
            responses.put({"job": job, "type": "done", "cancelled": cancelled()})
        except Exception as exc:
            responses.put({"job": job, "type": "error", "message": str(exc),
                           "trace": traceback.format_exc()})
            responses.put({"job": job, "type": "done", "cancelled": False})


# -------------------------------------------------------------------------- parent
class SolverProcess:
    """Parent-side handle on the solver child process."""

    def __init__(self):
        self._job = 0
        self._proc = None
        self.start()

    def start(self) -> None:
        self.requests = _CTX.Queue()
        self.responses = _CTX.Queue()
        # Jobs with an id <= cancel_upto are skipped / stopped between points.
        self.cancel_upto = _CTX.Value("q", self._job)
        self._proc = _CTX.Process(target=_serve, args=(self.requests, self.responses, self.cancel_upto),
                                  daemon=True, name="xfoil-solver")
        self._proc.start()

    def restart(self) -> None:
        self.kill()
        self.start()

    def kill(self) -> None:
        if self._proc is not None and self._proc.is_alive():
            self._proc.kill()
            self._proc.join(2)
        self._proc = None

    def alive(self) -> bool:
        return self._proc is not None and self._proc.is_alive()

    def close(self) -> None:
        if self.alive():
            try:
                self.requests.put({"cmd": "quit"})
                self._proc.join(1.0)
            except Exception:
                pass
        self.kill()

    def submit(self, cmd: str, **kw) -> int:
        self._job += 1
        self.requests.put({"cmd": cmd, "job": self._job, **kw})
        return self._job

    def cancel(self) -> None:
        """Stop the running job and every job already submitted."""
        self.cancel_upto.value = self._job

    def get(self, timeout: float = 0.1):
        try:
            return self.responses.get(timeout=timeout)
        except queue.Empty:
            return None
