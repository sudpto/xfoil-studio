"""Airfoil definitions and coordinate-file I/O."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

import numpy as np

SAMPLE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "airfoils")


@dataclass
class AirfoilSpec:
    """How an airfoil was defined, so the solver can be re-seeded after a restart."""

    name: str
    naca: str | None = None
    x: np.ndarray | None = None
    y: np.ndarray | None = None

    @classmethod
    def from_naca(cls, code: str) -> "AirfoilSpec":
        code = code.strip().upper().removeprefix("NACA").strip()
        if not re.fullmatch(r"\d{4,5}", code):
            raise ValueError(f"'{code}' is not a NACA 4- or 5-digit designation")
        return cls(name=f"NACA {code}", naca=code)

    @classmethod
    def from_file(cls, path: str) -> "AirfoilSpec":
        name, x, y = read_dat(path)
        return cls(name=name or os.path.splitext(os.path.basename(path))[0], x=x, y=y)

    def to_message(self) -> dict:
        if self.naca:
            return {"naca": self.naca, "name": self.name}
        return {"x": np.asarray(self.x).tolist(), "y": np.asarray(self.y).tolist(), "name": self.name}


def _floats(line: str) -> list[float] | None:
    parts = line.replace(",", " ").split()
    try:
        return [float(p) for p in parts]
    except ValueError:
        return None


def read_dat(path: str) -> tuple[str, np.ndarray, np.ndarray]:
    """Read a Selig- or Lednicer-format airfoil coordinate file.

    Returns ``(name, x, y)`` ordered the XFOIL way: from the trailing
    edge over the upper surface to the leading edge and back along the
    lower surface.
    """
    with open(path, "r", errors="replace") as fh:
        lines = [ln.strip() for ln in fh if ln.strip()]
    if not lines:
        raise ValueError("Empty airfoil file")

    name = ""
    first = _floats(lines[0])
    if first is None or len(first) < 2:
        name = lines[0]
        lines = lines[1:]

    rows = []
    for ln in lines:
        v = _floats(ln)
        if v is None or len(v) < 2:
            continue
        rows.append(v[:2])
    if len(rows) < 10:
        raise ValueError("Airfoil file has fewer than 10 coordinate points")
    pts = np.array(rows, dtype=float)

    # Lednicer: first row holds the point counts of the upper/lower surfaces.
    if pts[0, 0] > 1.5 and pts[0, 1] > 1.5:
        nu, nl = int(pts[0, 0]), int(pts[0, 1])
        body = pts[1:]
        if len(body) < nu + nl:
            raise ValueError("Lednicer file is shorter than its header says")
        upper, lower = body[:nu], body[nu:nu + nl]
        # upper runs LE->TE in Lednicer files; reverse to TE->LE and join.
        pts = np.vstack([upper[::-1], lower[1:] if np.allclose(lower[0], upper[0]) else lower])

    return name, pts[:, 0].copy(), pts[:, 1].copy()


def write_dat(path: str, name: str, x, y) -> None:
    with open(path, "w") as fh:
        fh.write(f"{name}\n")
        for xi, yi in zip(x, y):
            fh.write(f"{xi: .6f} {yi: .6f}\n")


def sample_airfoils() -> dict[str, str]:
    """Bundled airfoil files: display name -> path."""
    out = {}
    if os.path.isdir(SAMPLE_DIR):
        for f in sorted(os.listdir(SAMPLE_DIR)):
            if f.lower().endswith(".dat"):
                out[os.path.splitext(f)[0].upper()] = os.path.join(SAMPLE_DIR, f)
    return out


def parse_number_list(text: str) -> list[float]:
    """Parse '1e6, 2e6 3e6' or '500k, 1M' into floats."""
    mult = {"k": 1e3, "m": 1e6}
    out = []
    for tok in re.split(r"[,\s;]+", text.strip()):
        if not tok:
            continue
        t = tok.lower()
        f = 1.0
        if t[-1] in mult:
            f, t = mult[t[-1]], t[:-1]
        out.append(float(t) * f)
    if not out:
        raise ValueError("Enter at least one value")
    return out
