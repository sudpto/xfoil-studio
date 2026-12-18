"""Polar data model and export."""
from __future__ import annotations

import csv
import itertools
from dataclasses import dataclass, field

import numpy as np

from . import __version__

COLUMNS = ["alpha", "cl", "cd", "cdp", "cdf", "cm", "xtr_top", "xtr_bot", "cpmin"]

_ids = itertools.count(1)


@dataclass
class Polar:
    airfoil: str
    re: float
    mach: float
    ncrit: float
    xtr: tuple
    mode: str = "alpha"
    points: list = field(default_factory=list)       # dicts with COLUMNS
    surfaces: dict = field(default_factory=dict)      # alpha -> surface dict
    failed: list = field(default_factory=list)        # values that did not converge
    visible: bool = True
    slot: int = 0                                      # fixed color slot
    key: tuple | None = None                            # identity of the conditions
    id: int = field(default_factory=lambda: next(_ids))

    @property
    def label(self) -> str:
        re = "inviscid" if self.re <= 0 else f"Re {self.re:,.0f}"
        m = f"  M {self.mach:g}" if self.mach else ""
        return f"{self.airfoil}  ·  {re}{m}"

    def add(self, point: dict, surface: dict | None = None) -> None:
        key = round(point["alpha"], 6)
        self.points = [p for p in self.points if round(p["alpha"], 6) != key]
        self.points.append({k: float(point[k]) for k in COLUMNS})
        self.points.sort(key=lambda p: p["alpha"])
        if surface is not None:
            self.surfaces[key] = surface

    def array(self, col: str) -> np.ndarray:
        return np.array([p[col] for p in self.points], dtype=float)

    def ld(self) -> np.ndarray:
        cd = self.array("cd")
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(cd > 0, self.array("cl") / cd, np.nan)

    def nearest_surface(self, alpha: float):
        if not self.surfaces:
            return None, None
        k = min(self.surfaces, key=lambda a: abs(a - alpha))
        return k, self.surfaces[k]

    # ------------------------------------------------------------------ export
    def to_csv(self, path: str) -> None:
        with open(path, "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow([f"# {self.airfoil}", f"Re={self.re:g}", f"M={self.mach:g}",
                        f"Ncrit={self.ncrit:g}", f"xtr={self.xtr[0]:g}/{self.xtr[1]:g}"])
            w.writerow(COLUMNS + ["cl_cd"])
            for p, ld in zip(self.points, self.ld()):
                w.writerow([f"{p[c]:.6g}" for c in COLUMNS] + [f"{ld:.6g}"])

    def to_xfoil(self, path: str) -> None:
        """Write the classic XFOIL polar save format (readable by most tools)."""
        lines = [
            "",
            f"       XFOIL Studio {__version__} (XFOIL 6.99 core)",
            "",
            f" Calculated polar for: {self.airfoil}",
            "",
            " 1 1 Reynolds number fixed          Mach number fixed",
            "",
            f" xtrf =   {self.xtr[0]:.3f} (top)        {self.xtr[1]:.3f} (bottom)",
            f" Mach =   {self.mach:.3f}     Re =    {self.re / 1e6:.3f} e 6     Ncrit =   {self.ncrit:.3f}",
            "",
            "  alpha    CL        CD       CDp       CM     Top_Xtr  Bot_Xtr",
            " ------ -------- --------- --------- -------- -------- --------",
        ]
        for p in self.points:
            lines.append(f"{p['alpha']:7.3f} {p['cl']:8.4f} {p['cd']:9.5f} {p['cdp']:9.5f} "
                         f"{p['cm']:8.4f} {p['xtr_top']:8.4f} {p['xtr_bot']:8.4f}")
        with open(path, "w") as fh:
            fh.write("\n".join(lines) + "\n")
