# XFOIL Studio

XFOIL 6.99 rebuilt as a shared library, with a modern desktop interface.

![Polars](docs/polars.png)

XFOIL Studio runs **Mark Drela's XFOIL 6.99 numerical core**: the linear-vorticity panel
method coupled to an integral boundary layer with eⁿ transition prediction. The Fortran is
compiled as a shared library and driven directly from Python, so there is no text menu and
no file juggling, and the original X11 plotting is gone. The results are those of XFOIL itself.

| Pressure distribution | Boundary layer | Light theme |
|---|---|---|
| ![](docs/pressure.png) | ![](docs/boundary-layer.png) | ![](docs/light-theme.png) |

## Features

- **Airfoils**: NACA 4- and 5-digit generator, Selig and Lednicer `.dat` files (open them or drag and drop them in), 7 bundled sections, and repaneling (panel count, LE bunching, TE/LE density). Shows thickness, camber, LE radius and TE angle.
- **Analysis**: a single point at a given α or CL, or α / CL sweeps. Viscous or inviscid, with Mach (Kármán–Tsien), Ncrit, forced transition and an iteration limit.
- **Several Reynolds numbers in one run**: type `100k, 200k, 500k` and get one polar per Re.
- **Robust sweeps**: each sweep marches outward from the point nearest zero, and the boundary layer is re-initialised after a point fails to converge, which is the same recovery XFOIL's ASEQ uses.
- **Live plots**:
  - Cp(x) with viscous and inviscid curves and a hover readout
  - airfoil with panel nodes, δ* envelope and transition markers
  - a 2×2 polar dashboard (CL–α, drag polar, CM–α, CL/CD–α)
  - boundary-layer plots (Cf, H, δ*, θ, Ue, Cp) with transition lines
  - a data table
- **Click any polar point** to bring back its Cp and boundary-layer solution.
- **Polar manager**: toggle visibility, export in the classic XFOIL polar format or as CSV, delete and clear. Points solved one at a time at the same conditions are added to the same polar.
- **Export**: save plots as PNG or SVG, and save the paneled airfoil as a `.dat` file.
- **Crash-proof**: XFOIL runs in a separate solver process. Stop cancels a running sweep and any queued ones. If the solver hangs or crashes, it is restarted and the airfoil is reloaded.
- **Dark and light themes** with colorblind-validated series colors.

## Build & run

Requirements: Python ≥ 3.9, CMake ≥ 3.15 and gfortran.

```bash
# Debian/Ubuntu:  sudo apt install gfortran cmake
# macOS:          brew install gcc cmake
# Windows:        MSYS2 → pacman -S mingw-w64-x86_64-gcc-fortran mingw-w64-x86_64-cmake
python build_core.py            # compiles core/ → xfoil_studio/lib/libxfoil.*
pip install -e .                # numpy, PySide6, pyqtgraph
xfoil-studio                    # or: python -m xfoil_studio [airfoil.dat]
```

Run the tests with `pip install pytest && pytest` (the GUI test runs headless).

### Keyboard shortcuts
`Ctrl+O` open airfoil · `Ctrl+S` save airfoil · `Ctrl+R` run sweep · `Ctrl+E` export polar ·
`Ctrl+Shift+S` save plot · `Ctrl+L` solver log · `Ctrl+T` toggle theme · `Enter` in the α/CL box solves.

## Scripting

The same core can be used without the GUI:

```python
from xfoil_studio.core import XfoilCore

xf = XfoilCore()
xf.set_naca("0012")            # or xf.set_coordinates(x, y)
xf.repanel()
xf.set_conditions(re=1e6, mach=0.0, ncrit=9)
p = xf.alpha(5.0)              # or xf.cl(0.5)
print(p.cl, p.cd, p.cm, p.xtr_top, p.converged)   # 0.558 0.00848 0.0017 0.149 True
s = xf.surface()               # Cp (viscous/inviscid), Ue, δ*, θ, Cf, H per panel node
```

Each loaded library holds one XFOIL session (its state is global Fortran data). For
parallel work, use separate processes; `xfoil_studio.worker.SolverProcess` does this.

## Layout

```
core/                  XFOIL 6.99 Fortran 90 sources + CMake
  src/api.f90          C API from the xfoil-python port
  src/api_ext.f90      extended C API: viscous Cp, BL data, transition, CDf/CDp, geometry
xfoil_studio/
  core.py              ctypes binding
  worker.py            solver child process (sweeps, cancel, restart)
  airfoils.py polar.py airfoil I/O, polar model and export
  gui/                 PySide6 + pyqtgraph interface
tests/                 numerical, I/O, worker and GUI tests
```

## Credits & license

- XFOIL © Mark Drela and Harold Youngren, MIT: <https://web.mit.edu/drela/Public/web/xfoil/>
- The Fortran 90 port and the base C API are from D. de Vries' [xfoil-python](https://github.com/DARcorporation/xfoil-python).

XFOIL is GPL-licensed, so XFOIL Studio is distributed under the **GNU General Public License
v3 or later** (see `LICENSE`).

Compared with the port, this build drops `-ffpe-trap` (a diverging case now returns
"not converged" instead of killing the host process) and adds `api_ext.f90`.
