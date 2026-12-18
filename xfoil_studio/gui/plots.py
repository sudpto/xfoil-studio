"""Plot widgets: pressure distribution, polars, boundary layer."""
from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from .theme import Theme, series_pen

SYMBOL_SIZE = 8


def _style_plot(p: pg.PlotItem, t: Theme, xlabel: str, ylabel: str, title: str | None = None) -> None:
    p.showGrid(x=True, y=True, alpha=0.35)
    for name in ("left", "bottom"):
        ax = p.getAxis(name)
        ax.setPen(pg.mkPen(t.axis))
        ax.setTextPen(pg.mkPen(t.ink2))
        ax.setStyle(tickLength=-5)
        ax.enableAutoSIPrefix(False)
    p.setLabel("bottom", xlabel, color=t.ink2)
    p.setLabel("left", ylabel, color=t.ink2)
    if title:
        p.setTitle(f"<span style='color:{t.ink};font-weight:600'>{title}</span>", size="11pt")
    p.getViewBox().setBackgroundColor(t.surface)
    p.hideButtons()


def _split_surfaces(s: dict):
    """Return (top, bottom) node indices, each running from the stagnation
    point to the trailing edge. Panel nodes run TE -> upper -> LE -> lower -> TE,
    so the upper side is simply reversed (no sorting by x, which would
    zig-zag around the leading edge)."""
    side = np.asarray(s["side"])
    top = np.where(side == 1)[0][::-1]
    bot = np.where(side == 2)[0]
    return top, bot


class Crosshair(QtCore.QObject):
    """Vertical crosshair with a readout for every curve in a plot."""

    def __init__(self, plot: pg.PlotItem, theme: Theme, fmt: str = "{:.4f}"):
        super().__init__()
        self.plot = plot
        self.fmt = fmt
        self.curves: list[tuple[str, np.ndarray, np.ndarray]] = []
        self.vline = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(theme.axis, width=1))
        self.label = pg.TextItem(anchor=(0, 1), color=theme.ink, fill=pg.mkBrush(theme.surface + "e6"),
                                 border=pg.mkPen(theme.border))
        for it in (self.vline, self.label):
            it.setVisible(False)
            it.setZValue(100)
            plot.addItem(it, ignoreBounds=True)
        self._proxy = pg.SignalProxy(plot.scene().sigMouseMoved, rateLimit=60, slot=self._moved)

    def set_curves(self, curves):
        self.curves = curves

    def _moved(self, evt):
        pos = evt[0]
        vb = self.plot.getViewBox()
        if not self.curves or not self.plot.sceneBoundingRect().contains(pos):
            self.vline.setVisible(False)
            self.label.setVisible(False)
            return
        pt = vb.mapSceneToView(pos)
        x = pt.x()
        lines = [f"x/c = {x:.4f}"]
        for name, cx, cy in self.curves:
            if len(cx) < 2 or x < cx.min() or x > cx.max():
                continue
            lines.append(f"{name}: {self.fmt.format(np.interp(x, cx, cy))}")
        self.vline.setPos(x)
        self.label.setText("\n".join(lines))
        (x0, x1), (y0, y1) = vb.viewRange()
        inverted = vb.yInverted()
        self.label.setAnchor((1, 0) if x > (x0 + x1) / 2 else (0, 0))
        self.label.setPos(x, y0 if inverted else y1)
        self.vline.setVisible(True)
        self.label.setVisible(True)


# --------------------------------------------------------------------------- Cp
class PressureView(pg.GraphicsLayoutWidget):
    """Cp(x) over the airfoil with displacement-thickness envelope (XFOIL OPER plot)."""

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.surface = None
        self.geometry = None
        self.xtr = None
        self._build()

    def _build(self):
        t = self.theme
        self.clear()
        self.setBackground(t.surface)
        self.ci.setContentsMargins(12, 12, 12, 8)
        self.cp = self.addPlot(row=0, col=0)
        _style_plot(self.cp, t, "x/c", "Cp")
        self.cp.invertY(True)
        self.cp.addLegend(offset=(-10, 10), labelTextColor=t.ink2, brush=pg.mkBrush(t.surface + "cc"),
                          pen=pg.mkPen(t.border))
        self.cp.addItem(pg.InfiniteLine(pos=0, angle=0, pen=pg.mkPen(t.axis, width=1)))
        self.c_top = self.cp.plot([], [], pen=series_pen(t, 0), name="Upper surface")
        self.c_bot = self.cp.plot([], [], pen=series_pen(t, 1), name="Lower surface")
        inv_pen = pg.mkPen(t.ink2, width=1.2, style=QtCore.Qt.PenStyle.DashLine)
        self.c_inv_t = self.cp.plot([], [], pen=inv_pen, name="Inviscid")
        self.c_inv_b = self.cp.plot([], [], pen=inv_pen)
        for c in (self.c_inv_t, self.c_inv_b):
            c.setZValue(5)
        self.cross = Crosshair(self.cp, t, "{:.3f}")

        self.ci.layout.setRowStretchFactor(0, 3)
        self.geo = self.addPlot(row=1, col=0)
        _style_plot(self.geo, t, "x/c", "y/c")
        self.ci.layout.setRowStretchFactor(1, 1)
        # true-aspect airfoil that still follows the Cp plot's x zoom
        self.geo.setXLink(self.cp)
        self.geo.setMouseEnabled(x=True, y=False)
        self.geo.getViewBox().sigResized.connect(self._fit_geo)
        self.geo.getViewBox().sigXRangeChanged.connect(self._fit_geo)
        self.g_dstar = self.geo.plot([], [], pen=pg.mkPen(t.series[2], width=1.2, style=QtCore.Qt.PenStyle.DashLine))
        self.g_shape = self.geo.plot([], [], pen=pg.mkPen(t.ink, width=2))
        self.g_nodes = pg.ScatterPlotItem(size=3, pen=None, brush=pg.mkBrush(t.ink2))
        self.geo.addItem(self.g_nodes)
        self.g_tr = pg.ScatterPlotItem(size=11, symbol="t1", pen=pg.mkPen(t.surface, width=2),
                                       brush=pg.mkBrush(t.series[3]))
        self.geo.addItem(self.g_tr)
        self.cp.setXRange(-0.02, 1.02, padding=0)
        self.redraw()

    def set_theme(self, theme: Theme):
        self.theme = theme
        self._build()

    def _fit_geo(self, *_):
        vb = self.geo.getViewBox()
        (x0, x1), _ = vb.viewRange()
        r = vb.sceneBoundingRect()
        if r.width() <= 0 or r.height() <= 0:
            return
        yc = 0.0
        if self.geometry is not None:
            py = np.asarray(self.geometry["py"])
            yc = 0.5 * (py.max() + py.min())
        half = 0.5 * (x1 - x0) * r.height() / r.width()
        vb.setYRange(yc - half, yc + half, padding=0, update=False)

    def set_geometry(self, msg: dict | None):
        self.geometry = msg
        self.surface = None
        self.xtr = None
        self.redraw()

    def set_solution(self, surface: dict | None, point: dict | None):
        self.surface = surface
        self.xtr = (point["xtr_top"], point["xtr_bot"]) if point and point.get("viscous") else None
        self.redraw()

    def redraw(self):
        g = self.geometry
        if g is not None:
            px, py = np.asarray(g["px"]), np.asarray(g["py"])
            self.g_shape.setData(np.r_[px, px[:1]], np.r_[py, py[:1]])
            self.g_nodes.setData(px, py)
            self._fit_geo()
        else:
            self.g_shape.setData([], [])
            self.g_nodes.setData([], [])

        s = self.surface
        if s is None:
            for c in (self.c_top, self.c_bot, self.c_inv_t, self.c_inv_b, self.g_dstar):
                c.setData([], [])
            self.g_tr.setData([], [])
            self.cross.set_curves([])
            return

        x, y = np.asarray(s["x"]), np.asarray(s["y"])
        cpv, cpi = np.asarray(s["cp_vis"]), np.asarray(s["cp_inv"])
        top, bot = _split_surfaces(s)
        self.c_top.setData(x[top], cpv[top])
        self.c_bot.setData(x[bot], cpv[bot])
        viscous = np.any(np.asarray(s["dstar"]) > 0)
        if viscous:
            self.c_inv_t.setData(x[top], cpi[top])
            self.c_inv_b.setData(x[bot], cpi[bot])
        else:
            self.c_inv_t.setData([], [])
            self.c_inv_b.setData([], [])
        self.cross.set_curves([("Cp upper", x[top], cpv[top]), ("Cp lower", x[bot], cpv[bot])])

        # displacement-thickness envelope along outward normals
        if viscous:
            ds = np.asarray(s["dstar"])
            dx = np.gradient(x)
            dy = np.gradient(y)
            nrm = np.hypot(dx, dy)
            nrm[nrm == 0] = 1
            nx, ny = dy / nrm, -dx / nrm  # outward for TE->top->LE->bottom ordering
            self.g_dstar.setData(np.r_[x + nx * ds, x[0] + nx[0] * ds[0]], np.r_[y + ny * ds, y[0] + ny[0] * ds[0]])
        else:
            self.g_dstar.setData([], [])

        if self.xtr and viscous:
            pts = []
            for side_idx, xt in ((top, self.xtr[0]), (bot, self.xtr[1])):
                if len(side_idx) > 1 and xt < 0.999:
                    pts.append((xt, float(np.interp(xt, x[side_idx], y[side_idx]))))
            self.g_tr.setData([p[0] for p in pts], [p[1] for p in pts])
        else:
            self.g_tr.setData([], [])


# ------------------------------------------------------------------------ polars
POLAR_PLOTS = [
    ("cl_alpha", "alpha", "cl", "Lift curve", "α (deg)", "CL"),
    ("drag", "cd", "cl", "Drag polar", "CD", "CL"),
    ("cm_alpha", "alpha", "cm", "Pitching moment", "α (deg)", "CM"),
    ("ld_alpha", "alpha", "ld", "Glide ratio", "α (deg)", "CL / CD"),
]


class PolarView(pg.GraphicsLayoutWidget):
    pointClicked = QtCore.Signal(int, float)  # polar id, alpha

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.polars = []
        self.selected = None  # (polar_id, alpha)
        self._build()

    def _build(self):
        t = self.theme
        self.clear()
        self.setBackground(t.surface)
        self.ci.setContentsMargins(12, 12, 12, 8)
        self.ci.setSpacing(18)
        self.plots = {}
        for i, (key, xk, yk, title, xl, yl) in enumerate(POLAR_PLOTS):
            p = self.addPlot(row=i // 2, col=i % 2)
            _style_plot(p, t, xl, yl, title)
            if xk == "alpha" or yk in ("cm",):
                p.addItem(pg.InfiniteLine(pos=0, angle=0, pen=pg.mkPen(t.axis, width=1)))
            self.plots[key] = p
        self.legend = self.plots["cl_alpha"].addLegend(offset=(-10, -10), labelTextColor=t.ink2,
                                                       brush=pg.mkBrush(t.surface + "cc"), pen=pg.mkPen(t.border))
        self.redraw()

    def set_theme(self, theme: Theme):
        self.theme = theme
        self._build()

    def set_polars(self, polars):
        self.polars = polars
        self.redraw()

    def select(self, polar_id, alpha):
        self.selected = (polar_id, alpha) if polar_id is not None else None
        self.redraw()

    def redraw(self):
        t = self.theme
        for p in self.plots.values():
            for it in list(p.listDataItems()):
                p.removeItem(it)
            for it in [i for i in p.items if isinstance(i, pg.ScatterPlotItem)]:
                p.removeItem(it)
        self.legend.clear()

        visible = [pl for pl in self.polars if pl.visible and pl.points]
        for pl in visible:
            pen = series_pen(t, pl.slot)
            color = t.series[pl.slot % len(t.series)]
            cols = {"alpha": pl.array("alpha"), "cl": pl.array("cl"), "cd": pl.array("cd"),
                    "cm": pl.array("cm"), "ld": pl.ld()}
            for key, xk, yk, *_ in POLAR_PLOTS:
                if pl.re <= 0 and "cd" in (xk, yk) or pl.re <= 0 and yk == "ld":
                    continue  # no drag in an inviscid analysis
                plot = self.plots[key]
                xs, ys = cols[xk], cols[yk]
                curve = plot.plot(xs, ys, pen=pen, name=pl.label if key == "cl_alpha" else None)
                curve.setZValue(1)
                spots = [{"pos": (xv, yv), "data": (pl.id, a)} for xv, yv, a in zip(xs, ys, cols["alpha"])
                         if np.isfinite(yv)]
                sc = pg.ScatterPlotItem(spots=spots, size=SYMBOL_SIZE, symbol="o",
                                        pen=pg.mkPen(t.surface, width=1.5), brush=pg.mkBrush(color),
                                        hoverable=True, hoverSize=SYMBOL_SIZE + 4,
                                        tip=self._tip(pl, xk, yk))
                sc.setZValue(2)
                sc.sigClicked.connect(self._clicked)
                plot.addItem(sc)

        if self.selected:
            pid, a = self.selected
            pl = next((p for p in visible if p.id == pid), None)
            if pl is not None:
                pts = [q for q in pl.points if abs(q["alpha"] - a) < 1e-6]
                if pts:
                    q = dict(pts[0])
                    q["ld"] = q["cl"] / q["cd"] if q["cd"] > 0 else np.nan
                    for key, xk, yk, *_ in POLAR_PLOTS:
                        if not (np.isfinite(q[xk]) and np.isfinite(q[yk])) or (pl.re <= 0 and "cd" in (xk, yk)):
                            continue
                        ring = pg.ScatterPlotItem([q[xk]], [q[yk]], size=SYMBOL_SIZE + 8, symbol="o",
                                                  pen=pg.mkPen(t.ink, width=2), brush=None)
                        ring.setZValue(3)
                        self.plots[key].addItem(ring)

    @staticmethod
    def _tip(pl, xk, yk):
        names = {"alpha": "α", "cl": "CL", "cd": "CD", "cm": "CM", "ld": "CL/CD"}

        def tip(x, y, data):
            return f"{pl.label}\n{names[xk]} = {x:.4g}\n{names[yk]} = {y:.4g}\nclick to show Cp at α = {data[1]:.2f}°"
        return tip

    def _clicked(self, item, points, ev=None):
        if len(points):
            pid, a = points[0].data()
            self.pointClicked.emit(int(pid), float(a))


# ------------------------------------------------------------------ boundary layer
BL_QUANTITIES = [
    ("cf", "Skin friction  Cf", "Cf"),
    ("h", "Shape factor  H", "H"),
    ("dstar", "Displacement thickness  δ*/c", "δ*/c"),
    ("theta", "Momentum thickness  θ/c", "θ/c"),
    ("ue", "Edge velocity  Ue/V∞", "Ue/V∞"),
    ("cp_vis", "Pressure coefficient  Cp", "Cp"),
]


class BoundaryLayerView(QtWidgets.QWidget):
    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.surface = None
        self.xtr = None
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        bar = QtWidgets.QHBoxLayout()
        bar.setContentsMargins(12, 10, 12, 0)
        lbl = QtWidgets.QLabel("Quantity")
        lbl.setObjectName("Muted")
        self.combo = QtWidgets.QComboBox()
        for key, name, _ in BL_QUANTITIES:
            self.combo.addItem(name, key)
        self.combo.currentIndexChanged.connect(self.redraw)
        bar.addWidget(lbl)
        bar.addWidget(self.combo)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.glw = pg.GraphicsLayoutWidget()
        lay.addWidget(self.glw, 1)
        self._build()

    def _build(self):
        t = self.theme
        self.glw.clear()
        self.glw.setBackground(t.surface)
        self.glw.ci.setContentsMargins(12, 8, 12, 8)
        self.plot = self.glw.addPlot()
        _style_plot(self.plot, t, "x/c", "")
        self.plot.addLegend(offset=(-10, 10), labelTextColor=t.ink2, brush=pg.mkBrush(t.surface + "cc"),
                            pen=pg.mkPen(t.border))
        self.c_top = self.plot.plot([], [], pen=series_pen(t, 0), name="Upper surface")
        self.c_bot = self.plot.plot([], [], pen=series_pen(t, 1), name="Lower surface")
        self.tr_lines = []
        self.cross = Crosshair(self.plot, t, "{:.5g}")
        self.redraw()

    def set_theme(self, theme: Theme):
        self.theme = theme
        self._build()

    def set_solution(self, surface, point):
        self.surface = surface
        self.xtr = (point["xtr_top"], point["xtr_bot"]) if point and point.get("viscous") else None
        self.redraw()

    def redraw(self):
        key = self.combo.currentData()
        label = next(lbl for k, _, lbl in BL_QUANTITIES if k == key)
        self.plot.setLabel("left", label, color=self.theme.ink2)
        self.plot.invertY(key == "cp_vis")
        for ln in self.tr_lines:
            self.plot.removeItem(ln)
        self.tr_lines = []
        s = self.surface
        if s is None:
            self.c_top.setData([], [])
            self.c_bot.setData([], [])
            self.cross.set_curves([])
            return
        x = np.asarray(s["x"])
        v = np.asarray(s[key], dtype=float)
        if key == "ue":
            v = np.abs(v)
        top, bot = _split_surfaces(s)
        if key in ("h", "cf", "dstar", "theta"):
            # BL quantities are undefined at the stagnation node
            top = top[np.asarray(s["theta"])[top] > 0]
            bot = bot[np.asarray(s["theta"])[bot] > 0]
        self.c_top.setData(x[top], v[top])
        self.c_bot.setData(x[bot], v[bot])
        self.cross.set_curves([("upper", x[top], v[top]), ("lower", x[bot], v[bot])])
        if self.xtr:
            t = self.theme
            for i, xt in enumerate(self.xtr):
                if xt < 0.999:
                    ln = pg.InfiniteLine(pos=xt, angle=90,
                                         pen=pg.mkPen(t.series[i], width=1, style=QtCore.Qt.PenStyle.DotLine),
                                         label=f"transition {'upper' if i == 0 else 'lower'}",
                                         labelOpts={"position": 0.9 - 0.08 * i, "color": t.ink2})
                    self.plot.addItem(ln)
                    self.tr_lines.append(ln)
