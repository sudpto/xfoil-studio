"""Low-level ctypes binding to the compiled XFOIL core (``libxfoil``).

XFOIL keeps all of its state in Fortran module variables, so one loaded
library is one XFOIL session. :class:`XfoilCore` is therefore meant to be
used from a single thread; the GUI runs it inside a dedicated worker
process (see :mod:`xfoil_studio.worker`) so that a hard failure in the
Fortran code can never take the interface down with it.
"""
from __future__ import annotations

import ctypes
import glob
import os
import sys
from ctypes import POINTER, byref, c_bool, c_double, c_float, c_int
from dataclasses import dataclass, field

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))

_f32p = POINTER(c_float)
_f64p = POINTER(c_double)
_ip = POINTER(c_int)


def find_library() -> str:
    """Locate the compiled XFOIL core.

    ``XFOIL_STUDIO_LIB`` overrides the search; otherwise the library is
    looked for in ``xfoil_studio/lib`` (where the CMake build puts it).
    """
    env = os.environ.get("XFOIL_STUDIO_LIB")
    if env:
        return env
    names = {"win32": "*xfoil*.dll", "darwin": "libxfoil*.dylib"}.get(sys.platform, "libxfoil*.so*")
    hits = sorted(glob.glob(os.path.join(_HERE, "lib", names)))
    if not hits:
        raise FileNotFoundError(
            "XFOIL core library not found. Build it first:\n"
            "    cmake -S core -B core/build && cmake --build core/build\n"
            "or run  python build_core.py"
        )
    return hits[0]


@dataclass
class OperatingPoint:
    """Integrated result of one analysis point."""

    alpha: float
    cl: float
    cd: float
    cdp: float
    cdf: float
    cm: float
    xtr_top: float
    xtr_bot: float
    cpmin: float
    converged: bool
    viscous: bool

    @property
    def ld(self) -> float:
        return self.cl / self.cd if self.cd > 0 else float("nan")


@dataclass
class SurfaceData:
    """Distributions on the panel nodes (TE -> top -> LE -> bottom -> TE)."""

    x: np.ndarray
    y: np.ndarray
    cp_inv: np.ndarray
    cp_vis: np.ndarray
    ue: np.ndarray
    dstar: np.ndarray
    theta: np.ndarray
    cf: np.ndarray
    h: np.ndarray
    side: np.ndarray  # 1 = top, 2 = bottom

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


@dataclass
class GeometryInfo:
    thickness: float
    camber: float
    chord: float
    area: float
    le_radius: float
    te_angle: float


@dataclass
class PanelSettings:
    n_panels: int = 160
    bunching: float = 1.0      # CVPAR, panel bunching parameter
    te_le_ratio: float = 0.15  # CTERAT
    refine_ratio: float = 0.2  # CTRRAT
    top_refine: tuple = field(default=(1.0, 1.0))
    bot_refine: tuple = field(default=(1.0, 1.0))


class XfoilCore:
    """Thin, typed wrapper around the XFOIL shared library."""

    def __init__(self, lib_path: str | None = None, verbose: bool = False):
        self._lib = ctypes.CDLL(lib_path or find_library())
        L = self._lib
        L.get_n_coords.restype = c_int
        L.xs_n_nodes.restype = c_int
        L.get_reynolds.restype = c_float
        L.get_mach.restype = c_float
        L.get_n_crit.restype = c_float
        L.get_max_iter.restype = c_int
        L.init()
        self.verbose = verbose
        self.has_airfoil = False

    # ------------------------------------------------------------------ config
    @property
    def verbose(self) -> bool:
        return self._verbose

    @verbose.setter
    def verbose(self, v: bool) -> None:
        self._verbose = bool(v)
        self._lib.set_print(byref(c_bool(self._verbose)))

    def set_conditions(self, re: float, mach: float = 0.0, ncrit: float = 9.0,
                       xtr: tuple = (1.0, 1.0), max_iter: int = 100) -> None:
        """Set flow conditions. ``re <= 0`` gives an inviscid analysis."""
        self._lib.set_reynolds(byref(c_float(max(re, 0.0))))
        self._lib.set_mach(byref(c_float(mach)))
        self._lib.set_n_crit(byref(c_float(ncrit)))
        self._lib.set_xtr(byref(c_float(xtr[0])), byref(c_float(xtr[1])))
        self._lib.set_max_iter(byref(c_int(int(max_iter))))

    # ---------------------------------------------------------------- geometry
    def set_naca(self, code: str) -> None:
        code = str(code).strip()
        if not code.isdigit() or len(code) not in (4, 5):
            raise ValueError(f"'{code}' is not a NACA 4- or 5-digit designation")
        self._lib.set_naca(byref(c_int(int(code))))
        self.has_airfoil = True

    def set_coordinates(self, x, y) -> None:
        x = np.ascontiguousarray(x, dtype=np.float32)
        y = np.ascontiguousarray(y, dtype=np.float32)
        if x.size != y.size or x.size < 10:
            raise ValueError("Airfoil needs at least 10 coordinate pairs")
        self._lib.set_airfoil(x.ctypes.data_as(_f32p), y.ctypes.data_as(_f32p), byref(c_int(x.size)))
        self.has_airfoil = True

    def repanel(self, p: PanelSettings | None = None) -> None:
        p = p or PanelSettings()
        f = lambda v: byref(c_float(v))  # noqa: E731
        self._lib.repanel(byref(c_int(int(p.n_panels))), f(p.bunching), f(p.te_le_ratio),
                          f(p.refine_ratio), f(p.top_refine[0]), f(p.top_refine[1]),
                          f(p.bot_refine[0]), f(p.bot_refine[1]))

    def buffer_coordinates(self) -> tuple[np.ndarray, np.ndarray]:
        n = self._lib.get_n_coords()
        x = np.zeros(n, np.float32)
        y = np.zeros(n, np.float32)
        self._lib.get_airfoil(x.ctypes.data_as(_f32p), y.ctypes.data_as(_f32p), byref(c_int(n)))
        return x.astype(float), y.astype(float)

    def panel_coordinates(self) -> tuple[np.ndarray, np.ndarray]:
        n = self._lib.xs_n_nodes()
        x = np.zeros(n)
        y = np.zeros(n)
        self._lib.xs_get_panels(x.ctypes.data_as(_f64p), y.ctypes.data_as(_f64p), byref(c_int(n)))
        return x, y

    def geometry(self) -> GeometryInfo:
        v = [c_double() for _ in range(6)]
        self._lib.xs_get_geometry(*[byref(a) for a in v])
        t, c, chord, area, rle, te = (a.value for a in v)
        return GeometryInfo(t, c, chord, area, rle, te)

    # ---------------------------------------------------------------- analysis
    def reset_bl(self) -> None:
        self._lib.reset_bls()

    def _run(self, fn, value: float) -> OperatingPoint:
        out = [c_float() for _ in range(4)]
        conv = c_bool()
        fn(byref(c_float(value)), *[byref(o) for o in out], byref(conv))
        return self.results()

    def alpha(self, alpha_deg: float) -> OperatingPoint:
        """Solve at a prescribed angle of attack (degrees)."""
        self._require_airfoil()
        return self._run(self._lib.alfa, alpha_deg)

    def cl(self, cl: float) -> OperatingPoint:
        """Solve at a prescribed lift coefficient."""
        self._require_airfoil()
        return self._run(self._lib.cl, cl)

    def results(self) -> OperatingPoint:
        d = [c_double() for _ in range(9)]
        conv, visc = c_bool(), c_bool()
        self._lib.xs_get_results(*[byref(a) for a in d], byref(conv), byref(visc))
        return OperatingPoint(*(a.value for a in d), bool(conv.value), bool(visc.value))

    def surface(self) -> SurfaceData:
        n = self._lib.xs_n_nodes()
        arrs = [np.zeros(n) for _ in range(7)]
        side = np.zeros(n, dtype=np.int32)
        self._lib.xs_get_surface(*[a.ctypes.data_as(_f64p) for a in arrs],
                                 side.ctypes.data_as(_ip), byref(c_int(n)))
        x, y = self.panel_coordinates()
        return SurfaceData(x, y, *arrs, side)

    def _require_airfoil(self):
        if not self.has_airfoil:
            raise RuntimeError("No airfoil loaded")
