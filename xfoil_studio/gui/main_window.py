"""XFOIL Studio main window."""
from __future__ import annotations

import os
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from .. import __version__
from ..airfoils import AirfoilSpec, parse_number_list, sample_airfoils, write_dat
from ..polar import Polar
from ..worker import SolverProcess
from . import theme as th
from .plots import BoundaryLayerView, PolarView, PressureView

WATCHDOG_S = 60.0  # a single point taking longer than this means the solver is stuck


# ----------------------------------------------------------------------- helpers
class Card(QtWidgets.QFrame):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QtWidgets.QVBoxLayout(self)
        self.body.setContentsMargins(14, 12, 14, 14)
        self.body.setSpacing(8)
        t = QtWidgets.QLabel(title.upper())
        t.setObjectName("CardTitle")
        self.body.addWidget(t)


def spin(value, lo, hi, decimals=3, step=0.1, suffix="") -> QtWidgets.QDoubleSpinBox:
    s = QtWidgets.QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setValue(value)
    s.setKeyboardTracking(False)
    s.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
    if suffix:
        s.setSuffix(suffix)
    return s


def muted(text: str) -> QtWidgets.QLabel:
    lbl = QtWidgets.QLabel(text)
    lbl.setObjectName("Muted")
    return lbl


def grid(rows) -> QtWidgets.QGridLayout:
    g = QtWidgets.QGridLayout()
    g.setHorizontalSpacing(8)
    g.setVerticalSpacing(8)
    g.setColumnStretch(1, 1)
    for r, row in enumerate(rows):
        for c, w in enumerate(row):
            if w is None:
                continue
            if isinstance(w, str):
                w = muted(w)
            g.addWidget(w, r, c)
    return g


class Segmented(QtWidgets.QWidget):
    changed = QtCore.Signal(str)

    def __init__(self, options: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.group = QtWidgets.QButtonGroup(self)
        self.buttons = {}
        for i, (key, text) in enumerate(options):
            b = QtWidgets.QPushButton(text)
            b.setCheckable(True)
            b.setObjectName("SegL" if i == 0 else "SegR" if i == len(options) - 1 else "Seg")
            b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b, 1)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
        self.buttons[options[0][0]].setChecked(True)

    def value(self) -> str:
        return next(k for k, b in self.buttons.items() if b.isChecked())


class Stat(QtWidgets.QWidget):
    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.value = QtWidgets.QLabel("—")
        self.value.setObjectName("Stat")
        self.value.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        cap = QtWidgets.QLabel(label)
        cap.setObjectName("StatLabel")
        lay.addWidget(self.value)
        lay.addWidget(cap)

    def set(self, text: str):
        self.value.setText(text)


# ------------------------------------------------------------------- main window
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, solver: SolverProcess | None = None):
        super().__init__()
        self.settings = QtCore.QSettings("XFOIL Studio", "XFOIL Studio")
        self.theme = th.DARK if self.settings.value("theme", "dark") == "dark" else th.LIGHT
        th.apply(QtWidgets.QApplication.instance(), self.theme)

        self.solver = solver or SolverProcess()
        self.solver_ready = False
        self.pending: list[tuple[str, dict]] = []
        self.jobs: dict[int, dict] = {}
        self.last_msg = time.monotonic()
        self.polars: list[Polar] = []
        self._slot = 0
        self.airfoil: AirfoilSpec | None = None
        self.geometry = None
        self.shown = None  # (polar_id, alpha) currently displayed in Cp view
        self.sweep_total = 0
        self.sweep_done = 0

        self.setWindowTitle("XFOIL Studio")
        self.resize(1480, 920)
        self.setAcceptDrops(True)
        self._build_ui()
        self._build_toolbar()

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.timer.start(20)

        self.load_airfoil(AirfoilSpec.from_naca("2412"))

    # ------------------------------------------------------------------ UI build
    def _build_ui(self):
        page = QtWidgets.QWidget()
        page.setObjectName("Page")
        self.setCentralWidget(page)
        root = QtWidgets.QHBoxLayout(page)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        # left: setup -------------------------------------------------------
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 4, 0)
        lv.setSpacing(10)
        lv.addWidget(self._airfoil_card())
        lv.addWidget(self._flow_card())
        lv.addWidget(self._analysis_card())
        lv.addStretch(1)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidget(left)
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(318)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(scroll)

        # centre: plots -----------------------------------------------------
        centre = QtWidgets.QFrame()
        centre.setObjectName("Card")
        cv = QtWidgets.QVBoxLayout(centre)
        cv.setContentsMargins(6, 6, 6, 6)
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.cp_view = PressureView(self.theme)
        self.polar_view = PolarView(self.theme)
        self.polar_view.pointClicked.connect(self.show_polar_point)
        self.bl_view = BoundaryLayerView(self.theme)
        self.table = QtWidgets.QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._table_selected)
        self.tabs.addTab(self.cp_view, "Pressure")
        self.tabs.addTab(self.polar_view, "Polars")
        self.tabs.addTab(self.bl_view, "Boundary layer")
        self.tabs.addTab(self.table, "Data")
        cv.addWidget(self.tabs)

        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(2000)
        self.log.setFixedHeight(120)
        self.log.setVisible(False)
        cv.addWidget(self.log)
        root.addWidget(centre, 1)

        # right: results + polars ------------------------------------------
        right = QtWidgets.QWidget()
        right.setFixedWidth(300)
        rv = QtWidgets.QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(12)
        rv.addWidget(self._results_card())
        rv.addWidget(self._polars_card(), 1)
        root.addWidget(right)

        self.status = QtWidgets.QLabel("Starting solver…")
        self.statusBar().addWidget(self.status, 1)
        self.statusBar().addPermanentWidget(muted(f"XFOIL 6.99 core · XFOIL Studio {__version__}"))

    def _airfoil_card(self):
        c = Card("Airfoil")
        self.af_name = QtWidgets.QLabel("—")
        self.af_name.setObjectName("AppTitle")
        c.body.addWidget(self.af_name)

        self.naca_edit = QtWidgets.QLineEdit("2412")
        self.naca_edit.setPlaceholderText("e.g. 0012, 4415, 23012")
        self.naca_edit.returnPressed.connect(self._naca_clicked)
        gen = QtWidgets.QPushButton("Generate")
        gen.clicked.connect(self._naca_clicked)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(muted("NACA"))
        row.addWidget(self.naca_edit, 1)
        row.addWidget(gen)
        c.body.addLayout(row)

        self.lib_combo = QtWidgets.QComboBox()
        self.lib_combo.addItem("Bundled airfoils…", None)
        for name, path in sample_airfoils().items():
            self.lib_combo.addItem(name, path)
        self.lib_combo.activated.connect(self._lib_chosen)
        openb = QtWidgets.QPushButton("Open .dat…")
        openb.clicked.connect(self.open_airfoil_dialog)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.lib_combo, 1)
        row.addWidget(openb)
        c.body.addLayout(row)

        self.n_panels = QtWidgets.QSpinBox()
        self.n_panels.setRange(40, 490)
        self.n_panels.setValue(160)
        self.n_panels.setKeyboardTracking(False)
        self.n_panels.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.bunch = spin(1.0, 0.0, 5.0, 2, 0.1)
        self.te_ratio = spin(0.15, 0.01, 2.0, 2, 0.05)
        for w in (self.n_panels, self.bunch, self.te_ratio):
            w.valueChanged.connect(self.repanel)
        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        for i, (lbl, w, tip) in enumerate((("Panels", self.n_panels, "Number of panel nodes"),
                                           ("LE bunch", self.bunch, "Panel bunching at the leading edge (CVPAR)"),
                                           ("TE/LE", self.te_ratio, "TE / LE panel density ratio (CTERAT)"))):
            w.setToolTip(tip)
            g.addWidget(muted(lbl), 0, i)
            g.addWidget(w, 1, i)
        c.body.addLayout(g)

        self.geo_stats = {k: Stat(lbl) for k, lbl in
                          [("thickness", "Thickness"), ("camber", "Camber"),
                           ("le_radius", "LE radius"), ("te_angle", "TE angle")]}
        g = QtWidgets.QGridLayout()
        g.setVerticalSpacing(10)
        for i, s in enumerate(self.geo_stats.values()):
            g.addWidget(s, i // 2, i % 2)
        c.body.addLayout(g)
        return c

    def _flow_card(self):
        c = Card("Flow conditions")
        self.re_edit = QtWidgets.QLineEdit("1e6")
        self.re_edit.setToolTip("Reynolds number. Several values (e.g. '200k, 500k, 1M') give one polar each in a sweep.")
        self.re_edit.textChanged.connect(self._validate_re)
        self.viscous = QtWidgets.QCheckBox("Viscous")
        self.viscous.setChecked(True)
        self.viscous.toggled.connect(lambda on: self.re_edit.setEnabled(on))
        self.mach = spin(0.0, 0.0, 0.95, 3, 0.05)
        self.ncrit = spin(9.0, 0.5, 20.0, 2, 1.0)
        self.ncrit.setToolTip("eⁿ transition criterion: 9 = average wind tunnel, 11–12 = sailplane, 4–6 = noisy")
        self.xtr_top = spin(1.0, 0.0, 1.0, 3, 0.05)
        self.xtr_bot = spin(1.0, 0.0, 1.0, 3, 0.05)
        for w in (self.xtr_top, self.xtr_bot):
            w.setToolTip("Forced transition location x/c (1.0 = free transition)")
        self.max_iter = QtWidgets.QSpinBox()
        self.max_iter.setRange(10, 500)
        self.max_iter.setValue(100)
        self.max_iter.setButtonSymbols(QtWidgets.QAbstractSpinBox.ButtonSymbols.NoButtons)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(muted("Reynolds"))
        row.addWidget(self.re_edit, 1)
        row.addWidget(self.viscous)
        c.body.addLayout(row)
        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(6)
        g.setVerticalSpacing(4)
        cells = [("Mach", self.mach), ("Ncrit", self.ncrit), ("Max iter", self.max_iter),
                 ("Trip upper", self.xtr_top), ("Trip lower", self.xtr_bot)]
        for i, (lbl, w) in enumerate(cells):
            r, col = divmod(i, 3)
            g.addWidget(muted(lbl), 2 * r, col)
            g.addWidget(w, 2 * r + 1, col)
        c.body.addLayout(g)
        return c

    def _analysis_card(self):
        c = Card("Analysis")
        self.mode = Segmented([("alpha", "Angle of attack α"), ("cl", "Lift coefficient CL")])
        self.mode.changed.connect(self._mode_changed)
        c.body.addWidget(self.mode)

        self.single = spin(4.0, -90, 90, 3, 0.5)
        self.single.lineEdit().returnPressed.connect(self.solve_single)
        self.solve_btn = QtWidgets.QPushButton("Solve")
        self.solve_btn.clicked.connect(self.solve_single)
        row = QtWidgets.QHBoxLayout()
        self.single_lbl = muted("α (deg)")
        row.addWidget(self.single_lbl)
        row.addWidget(self.single, 1)
        row.addWidget(self.solve_btn)
        c.body.addLayout(row)

        sep = QtWidgets.QFrame()
        sep.setObjectName("Sep")
        sep.setFixedHeight(1)
        c.body.addWidget(sep)

        self.sw_from = spin(-4.0, -90, 90, 2, 0.5)
        self.sw_to = spin(16.0, -90, 90, 2, 0.5)
        self.sw_step = spin(0.5, 0.01, 10, 2, 0.25)
        self.sweep_lbl = muted("Sweep α (deg)")
        c.body.addWidget(self.sweep_lbl)
        g = QtWidgets.QGridLayout()
        g.setHorizontalSpacing(6)
        for i, (lbl, w) in enumerate((("from", self.sw_from), ("to", self.sw_to), ("step", self.sw_step))):
            g.addWidget(muted(lbl), 0, i)
            g.addWidget(w, 1, i)
        c.body.addLayout(g)

        self.run_btn = QtWidgets.QPushButton("Run sweep")
        self.run_btn.setObjectName("Primary")
        self.run_btn.setShortcut("Ctrl+R")
        self.run_btn.setToolTip("Run sweep (Ctrl+R)")
        self.run_btn.clicked.connect(self.run_sweep)
        self.cancel_btn = QtWidgets.QPushButton("Stop")
        self.cancel_btn.setObjectName("Danger")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.run_btn, 1)
        row.addWidget(self.cancel_btn)
        c.body.addLayout(row)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setFixedHeight(6)
        self.progress.setVisible(False)
        c.body.addWidget(self.progress)
        return c

    def _results_card(self):
        c = Card("Operating point")
        head = QtWidgets.QHBoxLayout()
        self.res_title = muted("No solution yet")
        self.res_badge = QtWidgets.QLabel("")
        self.res_badge.setObjectName("Badge")
        head.addWidget(self.res_title, 1)
        head.addWidget(self.res_badge)
        c.body.addLayout(head)
        self.stats = {k: Stat(lbl) for k, lbl in [
            ("alpha", "α (deg)"), ("cl", "CL"), ("cd", "CD"), ("cm", "CM"), ("ld", "CL / CD"),
            ("cdp", "CD pressure"), ("cdf", "CD friction"), ("cpmin", "Cp min"),
            ("xtr_top", "Transition upper"), ("xtr_bot", "Transition lower")]}
        g = QtWidgets.QGridLayout()
        g.setVerticalSpacing(10)
        for i, s in enumerate(self.stats.values()):
            g.addWidget(s, i // 2, i % 2)
        c.body.addLayout(g)
        return c

    def _polars_card(self):
        c = Card("Polars")
        self.polar_list = QtWidgets.QListWidget()
        self.polar_list.itemChanged.connect(self._polar_toggled)
        self.polar_list.currentRowChanged.connect(lambda _: self._fill_table())
        self.polar_list.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
        self.polar_list.customContextMenuRequested.connect(self._polar_menu)
        c.body.addWidget(self.polar_list, 1)
        self.polar_empty = muted("Run a sweep or solve a point to start a polar. "
                                 "Points solved at the same conditions are added to the same polar.")
        self.polar_empty.setWordWrap(True)
        c.body.addWidget(self.polar_empty)
        row = QtWidgets.QHBoxLayout()
        exp = QtWidgets.QPushButton("Export…")
        exp.clicked.connect(self.export_polar)
        dele = QtWidgets.QPushButton("Delete")
        dele.clicked.connect(self.delete_polar)
        clr = QtWidgets.QPushButton("Clear all")
        clr.clicked.connect(self.clear_polars)
        for b in (exp, dele, clr):
            row.addWidget(b)
        c.body.addLayout(row)
        return c

    def _build_toolbar(self):
        tb = self.addToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextOnly)
        title = QtWidgets.QLabel("  XFOIL Studio   ")
        title.setObjectName("AppTitle")
        tb.addWidget(title)

        def act(text, slot, key=None, tip=None, checkable=False):
            a = QtGui.QAction(text, self)
            if key:
                a.setShortcut(key)
            a.setToolTip(f"{tip or text}" + (f"  ({QtGui.QKeySequence(key).toString()})" if key else ""))
            a.setCheckable(checkable)
            a.triggered.connect(slot)
            tb.addAction(a)
            return a

        act("Open airfoil", self.open_airfoil_dialog, "Ctrl+O")
        act("Save airfoil", self.save_airfoil, "Ctrl+S", "Save the paneled airfoil as a .dat file")
        act("Export polar", self.export_polar, "Ctrl+E")
        act("Save plot", self.save_plot, "Ctrl+Shift+S", "Save the current plot as PNG or SVG")
        spacer = QtWidgets.QWidget()
        spacer.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.log_act = act("Log", lambda on: self.log.setVisible(on), "Ctrl+L", "Show solver log", True)
        self.theme_act = act("Light theme" if self.theme.name == "dark" else "Dark theme",
                             self.toggle_theme, "Ctrl+T")
        act("About", self.about)

    # ---------------------------------------------------------------- solver I/O
    def _submit(self, cmd: str, ctx: dict, **kw):
        if not self.solver_ready:
            self.pending.append((cmd, {"ctx": ctx, **kw}))
            return
        job = self.solver.submit(cmd, **kw)
        self.jobs[job] = ctx
        self.last_msg = time.monotonic()
        self._update_busy()

    def _poll(self):
        for _ in range(200):
            msg = self.solver.get(timeout=0)
            if msg is None:
                break
            self.last_msg = time.monotonic()
            self._handle(msg)
        if self.jobs and time.monotonic() - self.last_msg > WATCHDOG_S:
            self._log(f"Solver did not respond for {WATCHDOG_S:.0f} s — restarting it.")
            self._restart_solver()
        elif not self.solver.alive() and self.solver_ready:
            self._log("Solver process exited unexpectedly — restarting it.")
            self._restart_solver()

    def _restart_solver(self):
        self.jobs.clear()
        self.solver_ready = False
        self.solver.restart()
        self._finish_sweep()
        if self.airfoil is not None:
            self.load_airfoil(self.airfoil, quiet=True)

    def _handle(self, msg: dict):
        t = msg["type"]
        if t == "ready":
            self.solver_ready = True
            self.status.setText("Solver ready")
            pend, self.pending = self.pending, []
            for cmd, kw in pend:
                self._submit(cmd, kw.pop("ctx"), **kw)
            return
        if t == "fatal":
            QtWidgets.QMessageBox.critical(self, "XFOIL Studio", f"Could not start the XFOIL core:\n\n{msg['message']}")
            return
        ctx = self.jobs.get(msg["job"])
        if ctx is None:
            return
        if t == "airfoil":
            self.geometry = msg
            self.cp_view.set_geometry(msg)
            self.bl_view.set_solution(None, None)
            info = msg["info"]
            self.geo_stats["thickness"].set(f"{info['thickness'] * 100:.2f} %")
            self.geo_stats["camber"].set(f"{info['camber'] * 100:.2f} %")
            self.geo_stats["le_radius"].set(f"{info['le_radius']:.4f}")
            self.geo_stats["te_angle"].set(f"{info['te_angle']:.1f}°")
            if not ctx.get("quiet"):
                self._log(f"Loaded {self.airfoil.name}: {len(msg['px'])} panel nodes")
                self._show_point(None, None)
        elif t == "point":
            polar = ctx.get("polar")
            if polar is not None:
                polar.add(msg["point"], msg["surface"])
                self._polars_changed(polar)
            self._show_point(msg["point"], msg["surface"], polar)
            p = msg["point"]
            self._log(f"  α = {p['alpha']:7.3f}  CL = {p['cl']:7.4f}  CD = {p['cd']:8.5f}  CM = {p['cm']:7.4f}")
        elif t == "failed":
            what = "α" if ctx.get("mode") == "alpha" else "CL"
            self._log(f"  {what} = {msg['value']:.3f}: not converged")
            if ctx.get("polar") is not None:
                ctx["polar"].failed.append(msg["value"])
            if ctx["kind"] == "solve":
                self._show_point(msg["point"], msg.get("surface"), None, converged=False)
                self.status.setText(f"{what} = {msg['value']:.3f} did not converge — try more iterations, "
                                    "a lower Ncrit, or approach it with a sweep")
        elif t == "progress":
            self.sweep_done += 1
            self.progress.setValue(self.sweep_done)
            self.status.setText(f"Sweeping… {self.sweep_done}/{self.sweep_total}")
        elif t == "error":
            self._log("Error: " + msg["message"])
            QtWidgets.QMessageBox.warning(self, "XFOIL Studio", msg["message"])
        elif t == "done":
            self.jobs.pop(msg["job"], None)
            if ctx["kind"] == "sweep":
                pol = ctx["polar"]
                n_fail = len(pol.failed)
                self._log(f"Sweep finished for {pol.label}: {len(pol.points)} converged"
                          + (f", {n_fail} not converged" if n_fail else "")
                          + (" (stopped)" if msg.get("cancelled") else ""))
            if not any(c["kind"] == "sweep" for c in self.jobs.values()):
                self._finish_sweep()
            self._update_busy()

    def _update_busy(self):
        busy = bool(self.jobs)
        self.cancel_btn.setEnabled(busy)
        if not busy and self.solver_ready and not self.status.text().endswith("converge"):
            self.status.setText("Ready")

    def _finish_sweep(self):
        self.progress.setVisible(False)
        self.run_btn.setEnabled(True)
        self.cancel_btn.setEnabled(bool(self.jobs))

    # ----------------------------------------------------------------- airfoils
    def _naca_clicked(self):
        try:
            self.load_airfoil(AirfoilSpec.from_naca(self.naca_edit.text()))
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "NACA airfoil", str(e))

    def _lib_chosen(self, idx):
        path = self.lib_combo.itemData(idx)
        if path:
            self.load_file(path)
        self.lib_combo.setCurrentIndex(0)

    def open_airfoil_dialog(self):
        start = self.settings.value("last_dir", os.path.expanduser("~"))
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Open airfoil", start, "Airfoil coordinates (*.dat *.txt *.csv);;All files (*)")
        if path:
            self.settings.setValue("last_dir", os.path.dirname(path))
            self.load_file(path)

    def load_file(self, path: str):
        try:
            self.load_airfoil(AirfoilSpec.from_file(path))
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Open airfoil", f"Could not read {os.path.basename(path)}:\n{e}")

    def load_airfoil(self, spec: AirfoilSpec, quiet: bool = False):
        self.airfoil = spec
        self.af_name.setText(spec.name)
        if spec.naca:
            self.naca_edit.setText(spec.naca)
        self._submit("airfoil", {"kind": "airfoil", "quiet": quiet}, airfoil=spec.to_message(),
                     panels=self._panel_settings())

    def repanel(self):
        if self.airfoil is not None:
            self.load_airfoil(self.airfoil, quiet=True)

    def _panel_settings(self):
        return {"n_panels": self.n_panels.value(), "bunching": self.bunch.value(),
                "te_le_ratio": self.te_ratio.value()}

    def save_airfoil(self):
        if not self.geometry:
            return
        name = (self.airfoil.name if self.airfoil else "airfoil").replace(" ", "")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save airfoil", f"{name}.dat", "Airfoil (*.dat)")
        if path:
            write_dat(path, self.airfoil.name, self.geometry["px"], self.geometry["py"])
            self._log(f"Saved {path}")

    # ------------------------------------------------------------------ analysis
    def _validate_re(self):
        try:
            ok = all(v > 0 for v in parse_number_list(self.re_edit.text()))
        except ValueError:
            ok = False
        self.re_edit.setProperty("invalid", not ok)
        self.re_edit.style().unpolish(self.re_edit)
        self.re_edit.style().polish(self.re_edit)
        return ok

    def _conditions(self) -> list[dict] | None:
        viscous = self.viscous.isChecked()
        if viscous:
            if not self._validate_re():
                QtWidgets.QMessageBox.warning(self, "Flow conditions", "Enter a positive Reynolds number "
                                              "(several values may be separated by commas).")
                return None
            res = parse_number_list(self.re_edit.text())
        else:
            res = [0.0]
        base = {"mach": self.mach.value(), "ncrit": self.ncrit.value(), "xtr_top": self.xtr_top.value(),
                "xtr_bot": self.xtr_bot.value(), "max_iter": self.max_iter.value(), "viscous": viscous}
        return [{**base, "re": re} for re in res]

    def _polar_for(self, cond: dict, mode: str, new: bool = False) -> Polar:
        re = cond["re"] if cond["viscous"] else 0.0
        key = (self.airfoil.name, re, cond["mach"], cond["ncrit"], cond["xtr_top"], cond["xtr_bot"],
               self._panel_key())
        if not new:
            for p in self.polars:
                if getattr(p, "key", None) == key:
                    return p
        p = Polar(self.airfoil.name, re, cond["mach"], cond["ncrit"], (cond["xtr_top"], cond["xtr_bot"]), mode)
        p.key = key
        p.slot = self._slot
        self._slot += 1
        self.polars.append(p)
        self._rebuild_polar_list()
        return p

    def _panel_key(self):
        return tuple(self._panel_settings().values())

    def _mode_changed(self, mode):
        if mode == "alpha":
            self.single_lbl.setText("α (deg)")
            self.sweep_lbl.setText("Sweep α (deg)")
            self.single.setValue(4.0)
            self.sw_from.setValue(-4.0), self.sw_to.setValue(16.0), self.sw_step.setValue(0.5)
        else:
            self.single_lbl.setText("CL")
            self.sweep_lbl.setText("Sweep CL")
            self.single.setValue(0.5)
            self.sw_from.setValue(-0.2), self.sw_to.setValue(1.2), self.sw_step.setValue(0.05)

    def solve_single(self):
        conds = self._conditions()
        if not conds or self.airfoil is None:
            return
        cond = conds[0]
        mode = self.mode.value()
        polar = self._polar_for(cond, mode)
        self.status.setText("Solving…")
        self._log(f"Solve {self.airfoil.name} at {'α' if mode == 'alpha' else 'CL'} = {self.single.value():g}"
                  f" ({'Re %g' % cond['re'] if cond['viscous'] else 'inviscid'})")
        self._submit("solve", {"kind": "solve", "polar": polar, "mode": mode}, mode=mode,
                     value=self.single.value(), cond=cond)

    def run_sweep(self):
        conds = self._conditions()
        if not conds or self.airfoil is None:
            return
        a, b, step = self.sw_from.value(), self.sw_to.value(), abs(self.sw_step.value())
        if a == b:
            return
        n = int(np.floor(abs(b - a) / step + 1e-9)) + 1
        values = list(np.round(a + np.sign(b - a) * step * np.arange(n), 6))
        mode = self.mode.value()
        self.sweep_total = len(values) * len(conds)
        self.sweep_done = 0
        self.progress.setRange(0, self.sweep_total)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.run_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.tabs.setCurrentWidget(self.polar_view)
        for cond in conds:
            polar = self._polar_for(cond, mode)
            polar.failed = []
            self._log(f"Sweep {polar.label}: {'α' if mode == 'alpha' else 'CL'} {a:g} → {b:g} step {step:g}")
            self._submit("sweep", {"kind": "sweep", "polar": polar, "mode": mode},
                         mode=mode, values=values, cond=cond)

    def cancel(self):
        if not self.jobs:
            return
        self.solver.cancel()  # stops the running job and drops queued ones
        self._log("Stopping…")

    # ------------------------------------------------------------------- display
    def _show_point(self, point, surface, polar=None, converged=True):
        self.cp_view.set_solution(surface, point)
        self.bl_view.set_solution(surface, point)
        if point is None:
            self.res_title.setText("No solution yet")
            self.res_badge.setText("")
            for s in self.stats.values():
                s.set("—")
            self.shown = None
            self.polar_view.select(None, None)
            return
        self.shown = (polar.id, point["alpha"]) if polar else None
        self.polar_view.select(*(self.shown or (None, None)))
        self.res_title.setText(polar.label if polar else (self.airfoil.name if self.airfoil else ""))
        self.res_title.setToolTip(self.res_title.text())
        self.res_badge.setText("✓ converged" if converged else "✕ not converged")
        self.res_badge.setProperty("ok", "true" if converged else "false")
        self.res_badge.style().unpolish(self.res_badge)
        self.res_badge.style().polish(self.res_badge)
        p = point
        ld = p["cl"] / p["cd"] if p["cd"] > 0 else float("nan")
        visc = p.get("viscous", True)
        self.stats["alpha"].set(f"{p['alpha']:.3f}")
        self.stats["cl"].set(f"{p['cl']:.4f}")
        self.stats["cd"].set(f"{p['cd']:.5f}" if visc else "—")
        self.stats["cm"].set(f"{p['cm']:.4f}")
        self.stats["ld"].set(f"{ld:.1f}" if visc and np.isfinite(ld) else "—")
        self.stats["cdp"].set(f"{p['cdp']:.5f}" if visc else "—")
        self.stats["cdf"].set(f"{p['cdf']:.5f}" if visc else "—")
        self.stats["cpmin"].set(f"{p['cpmin']:.3f}")
        self.stats["xtr_top"].set(f"{p['xtr_top']:.3f}" if visc else "—")
        self.stats["xtr_bot"].set(f"{p['xtr_bot']:.3f}" if visc else "—")

    def show_polar_point(self, polar_id: int, alpha: float):
        pol = next((p for p in self.polars if p.id == polar_id), None)
        if pol is None:
            return
        key, surf = pol.nearest_surface(alpha)
        pt = next((q for q in pol.points if abs(q["alpha"] - alpha) < 1e-6), None)
        if pt is None:
            return
        pt = {**pt, "viscous": pol.re > 0}
        self._show_point(pt, surf, pol)
        self.status.setText(f"Showing {pol.label} at α = {alpha:.2f}° — see the Pressure and Boundary layer tabs")

    # -------------------------------------------------------------------- polars
    def _polars_changed(self, polar=None):
        self.polar_view.set_polars(self.polars)
        self._update_polar_item(polar)
        cur = self._current_polar()
        if polar is None or (cur is not None and cur.id == polar.id):
            self._fill_table()

    def _polar_icon(self, slot):
        pm = QtGui.QPixmap(14, 14)
        pm.fill(QtCore.Qt.GlobalColor.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setBrush(QtGui.QColor(self.theme.series[slot % len(self.theme.series)]))
        p.setPen(QtCore.Qt.PenStyle.NoPen)
        p.drawRoundedRect(1, 1, 12, 12, 3, 3)
        p.end()
        return QtGui.QIcon(pm)

    def _rebuild_polar_list(self):
        cur = self._current_polar()
        self.polar_list.blockSignals(True)
        self.polar_list.clear()
        for p in self.polars:
            it = QtWidgets.QListWidgetItem(self._polar_icon(p.slot), "")
            it.setData(QtCore.Qt.ItemDataRole.UserRole, p.id)
            it.setFlags(it.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.CheckState.Checked if p.visible else QtCore.Qt.CheckState.Unchecked)
            self.polar_list.addItem(it)
            self._set_item_text(it, p)
        self.polar_list.blockSignals(False)
        if self.polars:
            ids = [p.id for p in self.polars]
            self.polar_list.setCurrentRow(ids.index(cur.id) if cur and cur.id in ids else len(ids) - 1)
        self.polar_empty.setVisible(not self.polars)
        self.polar_view.set_polars(self.polars)
        self._fill_table()

    def _set_item_text(self, it, p):
        it.setText(f"{p.label}\n{len(p.points)} points · Ncrit {p.ncrit:g}"
                   + (f" · trip {p.xtr[0]:g}/{p.xtr[1]:g}" if p.xtr != (1.0, 1.0) else ""))

    def _update_polar_item(self, polar):
        if polar is None:
            return
        for i in range(self.polar_list.count()):
            it = self.polar_list.item(i)
            if it.data(QtCore.Qt.ItemDataRole.UserRole) == polar.id:
                self.polar_list.blockSignals(True)
                self._set_item_text(it, polar)
                self.polar_list.blockSignals(False)

    def _polar_toggled(self, item):
        pid = item.data(QtCore.Qt.ItemDataRole.UserRole)
        for p in self.polars:
            if p.id == pid:
                p.visible = item.checkState() == QtCore.Qt.CheckState.Checked
        self.polar_view.set_polars(self.polars)

    def _current_polar(self) -> Polar | None:
        it = self.polar_list.currentItem() if hasattr(self, "polar_list") else None
        if it is None:
            return None
        pid = it.data(QtCore.Qt.ItemDataRole.UserRole)
        return next((p for p in self.polars if p.id == pid), None)

    def _polar_menu(self, pos):
        if self._current_polar() is None:
            return
        m = QtWidgets.QMenu(self)
        m.addAction("Export…", self.export_polar)
        m.addAction("Show only this polar", self._solo_polar)
        m.addAction("Delete", self.delete_polar)
        m.exec(self.polar_list.mapToGlobal(pos))

    def _solo_polar(self):
        cur = self._current_polar()
        for p in self.polars:
            p.visible = p is cur
        self._rebuild_polar_list()

    def delete_polar(self):
        cur = self._current_polar()
        if cur is None:
            return
        if any(c.get("polar") is cur for c in self.jobs.values()):
            QtWidgets.QMessageBox.information(self, "Polars", "This polar is still being computed.")
            return
        self.polars.remove(cur)
        self._rebuild_polar_list()

    def clear_polars(self):
        if self.jobs:
            QtWidgets.QMessageBox.information(self, "Polars", "Wait for the running analysis to finish or stop it.")
            return
        if self.polars and QtWidgets.QMessageBox.question(self, "Polars", "Remove all polars?") != \
                QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self.polars.clear()
        self._rebuild_polar_list()

    def export_polar(self):
        cur = self._current_polar()
        if cur is None or not cur.points:
            QtWidgets.QMessageBox.information(self, "Export polar", "Select a polar with at least one point.")
            return
        base = f"{cur.airfoil.replace(' ', '')}_Re{cur.re:.0f}"
        start = os.path.join(self.settings.value("last_dir", os.path.expanduser("~")), base)
        path, flt = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export polar", start, "XFOIL polar (*.pol *.txt);;CSV (*.csv)")
        if not path:
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        if path.lower().endswith(".csv") or "CSV" in flt:
            if not path.lower().endswith(".csv"):
                path += ".csv"
            cur.to_csv(path)
        else:
            if not os.path.splitext(path)[1]:
                path += ".pol"
            cur.to_xfoil(path)
        self._log(f"Exported {path}")

    TABLE_COLS = [("alpha", "α", 3), ("cl", "CL", 4), ("cd", "CD", 5), ("cdp", "CDp", 5), ("cdf", "CDf", 5),
                  ("cm", "CM", 4), ("ld", "CL/CD", 1), ("xtr_top", "Xtr upper", 3), ("xtr_bot", "Xtr lower", 3),
                  ("cpmin", "Cp min", 3)]

    def _fill_table(self):
        cur = self._current_polar()
        self.table.blockSignals(True)
        self.table.clear()
        self.table.setColumnCount(len(self.TABLE_COLS))
        self.table.setHorizontalHeaderLabels([c[1] for c in self.TABLE_COLS])
        pts = cur.points if cur else []
        self.table.setRowCount(len(pts))
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        for r, p in enumerate(pts):
            row = {**p, "ld": p["cl"] / p["cd"] if p["cd"] > 0 else float("nan")}
            for c, (k, _, dec) in enumerate(self.TABLE_COLS):
                it = QtWidgets.QTableWidgetItem(f"{row[k]:.{dec}f}")
                it.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
                it.setFont(font)
                self.table.setItem(r, c, it)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.table.blockSignals(False)

    def _table_selected(self):
        cur = self._current_polar()
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        r = self.table.currentRow()
        if cur and 0 <= r < len(cur.points):
            self.show_polar_point(cur.id, cur.points[r]["alpha"])
        del rows

    # --------------------------------------------------------------------- misc
    def _log(self, text: str):
        self.log.appendPlainText(time.strftime("%H:%M:%S  ") + text)

    def toggle_theme(self):
        self.theme = th.LIGHT if self.theme.name == "dark" else th.DARK
        self.settings.setValue("theme", self.theme.name)
        th.apply(QtWidgets.QApplication.instance(), self.theme)
        self.theme_act.setText("Light theme" if self.theme.name == "dark" else "Dark theme")
        for v in (self.cp_view, self.polar_view, self.bl_view):
            v.set_theme(self.theme)
        self.cp_view.set_geometry(self.geometry)
        if self.shown:
            self.show_polar_point(*self.shown)
        self.polar_view.set_polars(self.polars)
        self._rebuild_polar_list()

    def save_plot(self):
        import pyqtgraph.exporters as pex
        w = self.tabs.currentWidget()
        scene_owner = w.glw if isinstance(w, BoundaryLayerView) else w
        if not hasattr(scene_owner, "scene"):
            QtWidgets.QMessageBox.information(self, "Save plot", "Switch to a plot tab first.")
            return
        name = self.tabs.tabText(self.tabs.currentIndex()).lower().replace(" ", "_")
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save plot", f"{name}.png", "PNG (*.png);;SVG (*.svg)")
        if not path:
            return
        item = scene_owner.ci
        ex = pex.SVGExporter(item) if path.lower().endswith(".svg") else pex.ImageExporter(item)
        if isinstance(ex, pex.ImageExporter):
            ex.parameters()["width"] = int(item.boundingRect().width() * 2)
        ex.export(path)
        self._log(f"Saved {path}")

    def about(self):
        QtWidgets.QMessageBox.about(
            self, "About XFOIL Studio",
            f"<h3>XFOIL Studio {__version__}</h3>"
            "<p>A modern interface to XFOIL 6.99, the subsonic airfoil analysis code by "
            "Mark Drela (MIT) and Harold Youngren. Fortran 90 port of the numerical core by D. de Vries.</p>"
            "<p>Linear-vorticity panel method coupled to an integral boundary layer with "
            "e<sup>n</sup> transition prediction.</p>"
            "<p>Free software under the GNU General Public License v3.</p>")

    # drag & drop airfoil files
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            if url.isLocalFile():
                self.load_file(url.toLocalFile())
                break

    def closeEvent(self, e):
        self.timer.stop()
        self.solver.close()
        super().closeEvent(e)
