"""Light and dark themes: Qt style sheet + plot colors.

Series colors use a fixed, colorblind-validated categorical order (with
separate steps for the dark surface). A polar keeps its slot for its whole
life, so hiding or deleting another polar never repaints it.
"""
from __future__ import annotations

from dataclasses import dataclass

import pyqtgraph as pg
from PySide6 import QtGui, QtWidgets


@dataclass(frozen=True)
class Theme:
    name: str
    page: str
    surface: str
    raised: str
    border: str
    ink: str
    ink2: str
    grid: str
    axis: str
    accent: str
    accent_ink: str
    good: str
    critical: str
    series: tuple


LIGHT = Theme(
    name="light", page="#f4f4f5", surface="#ffffff", raised="#fafafa", border="#e2e2e4",
    ink="#191919", ink2="#666666", grid="#e7e7e7", axis="#c2c2c2",
    accent="#257de0", accent_ink="#ffffff", good="#006c10", critical="#dc3c3d",
    series=("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"),
)

DARK = Theme(
    name="dark", page="#0b0b0b", surface="#191919", raised="#212121", border="#2c2c2c",
    ink="#efefef", ink2="#9c9c9c", grid="#303030", axis="#474747",
    accent="#338ced", accent_ink="#ffffff", good="#53c556", critical="#eb6263",
    series=("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"),
)


def series_pen(theme: Theme, slot: int, width: float = 2.0, dashed: bool = False):
    """Pen for categorical ``slot``. Past eight series the hue repeats with a
    dashed line so identity is never carried by a generated color."""
    color = theme.series[slot % len(theme.series)]
    style = pg.QtCore.Qt.PenStyle.DashLine if (dashed or slot >= len(theme.series)) else pg.QtCore.Qt.PenStyle.SolidLine
    return pg.mkPen(color, width=width, style=style)


def style_sheet(t: Theme) -> str:
    return f"""
    * {{ font-size: 13px; }}
    QMainWindow, QWidget#Page {{ background: {t.page}; color: {t.ink}; }}
    QWidget {{ color: {t.ink}; }}
    QToolTip {{ background: {t.surface}; color: {t.ink}; border: 1px solid {t.border}; padding: 6px; }}

    QFrame#Card {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 10px; }}
    QLabel#CardTitle {{ font-size: 11px; font-weight: 600; letter-spacing: 0.8px; color: {t.ink2}; }}
    QLabel#Muted {{ color: {t.ink2}; }}
    QLabel#Stat {{ font-size: 18px; font-weight: 600; }}
    QLabel#StatLabel {{ font-size: 11px; color: {t.ink2}; }}
    QLabel#Badge[ok="true"] {{ color: {t.good}; font-weight: 600; }}
    QLabel#Badge[ok="false"] {{ color: {t.critical}; font-weight: 600; }}
    QFrame#Sep {{ background: {t.border}; border: none; }}
    QLabel#AppTitle {{ font-size: 15px; font-weight: 700; }}

    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {t.raised}; border: 1px solid {t.border}; border-radius: 6px;
        padding: 5px 8px; selection-background-color: {t.accent}; min-height: 18px;
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: 1px solid {t.accent}; }}
    QLineEdit[invalid="true"] {{ border: 1px solid {t.critical}; }}
    QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: none; }}
    QComboBox::drop-down {{ border: none; width: 18px; }}
    QComboBox QAbstractItemView {{ background: {t.surface}; border: 1px solid {t.border}; selection-background-color: {t.accent}; selection-color: {t.accent_ink}; }}

    QPushButton {{
        background: {t.raised}; border: 1px solid {t.border}; border-radius: 6px; padding: 6px 12px;
    }}
    QPushButton:hover {{ border-color: {t.accent}; }}
    QPushButton:pressed {{ background: {t.border}; }}
    QPushButton:disabled {{ color: {t.ink2}; }}
    QPushButton#Primary {{ background: {t.accent}; color: {t.accent_ink}; border: none; font-weight: 600; }}
    QPushButton#Primary:hover {{ background: {t.accent}; border: 1px solid {t.ink}; }}
    QPushButton#Primary:disabled {{ background: {t.border}; color: {t.ink2}; }}
    QPushButton#Danger {{ color: {t.critical}; }}
    QPushButton#Danger:disabled {{ color: {t.ink2}; }}

    QPushButton#Seg {{ border-radius: 0; padding: 5px 10px; }}
    QPushButton#Seg:checked {{ background: {t.accent}; color: {t.accent_ink}; border-color: {t.accent}; }}
    QPushButton#SegL {{ border-top-right-radius: 0; border-bottom-right-radius: 0; padding: 5px 10px; }}
    QPushButton#SegR {{ border-top-left-radius: 0; border-bottom-left-radius: 0; padding: 5px 10px; }}
    QPushButton#SegL:checked, QPushButton#SegR:checked {{ background: {t.accent}; color: {t.accent_ink}; border-color: {t.accent}; }}

    QCheckBox {{ spacing: 6px; }}
    QProgressBar {{ background: {t.raised}; border: 1px solid {t.border}; border-radius: 4px; height: 6px; text-align: center; color: transparent; }}
    QProgressBar::chunk {{ background: {t.accent}; border-radius: 3px; }}

    QTabWidget::pane {{ border: none; }}
    QTabBar::tab {{ background: transparent; color: {t.ink2}; padding: 8px 14px; border: none; border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected {{ color: {t.ink}; border-bottom: 2px solid {t.accent}; font-weight: 600; }}
    QTabBar::tab:hover {{ color: {t.ink}; }}

    QListWidget, QTableWidget, QPlainTextEdit {{
        background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; alternate-background-color: {t.raised};
    }}
    QListWidget::item {{ padding: 6px 4px; border-radius: 6px; }}
    QListWidget::item:selected {{ background: {t.raised}; color: {t.ink}; border: 1px solid {t.accent}; }}
    QHeaderView::section {{ background: {t.raised}; color: {t.ink2}; border: none; border-bottom: 1px solid {t.border}; padding: 6px; }}
    QTableWidget {{ gridline-color: {t.grid}; }}
    QPlainTextEdit {{ font-family: "JetBrains Mono", "Cascadia Code", "DejaVu Sans Mono", monospace; font-size: 12px; }}

    QScrollArea {{ border: none; background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; }}
    QScrollBar::handle:vertical {{ background: {t.border}; border-radius: 5px; min-height: 30px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QSplitter::handle {{ background: {t.page}; }}
    QStatusBar {{ background: {t.surface}; color: {t.ink2}; border-top: 1px solid {t.border}; }}
    QToolBar {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border}; spacing: 4px; padding: 4px 8px; }}
    QToolButton {{ border-radius: 6px; padding: 5px 9px; }}
    QToolButton:hover {{ background: {t.raised}; }}
    QMenu {{ background: {t.surface}; border: 1px solid {t.border}; }}
    QMenu::item:selected {{ background: {t.accent}; color: {t.accent_ink}; }}
    """


def apply(app: QtWidgets.QApplication, t: Theme) -> None:
    app.setStyle("Fusion")
    pal = QtGui.QPalette()
    pal.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor(t.page))
    pal.setColor(QtGui.QPalette.ColorRole.Base, QtGui.QColor(t.surface))
    pal.setColor(QtGui.QPalette.ColorRole.AlternateBase, QtGui.QColor(t.raised))
    pal.setColor(QtGui.QPalette.ColorRole.Text, QtGui.QColor(t.ink))
    pal.setColor(QtGui.QPalette.ColorRole.WindowText, QtGui.QColor(t.ink))
    pal.setColor(QtGui.QPalette.ColorRole.ButtonText, QtGui.QColor(t.ink))
    pal.setColor(QtGui.QPalette.ColorRole.Button, QtGui.QColor(t.raised))
    pal.setColor(QtGui.QPalette.ColorRole.Highlight, QtGui.QColor(t.accent))
    pal.setColor(QtGui.QPalette.ColorRole.HighlightedText, QtGui.QColor(t.accent_ink))
    pal.setColor(QtGui.QPalette.ColorRole.PlaceholderText, QtGui.QColor(t.ink2))
    app.setPalette(pal)
    app.setStyleSheet(style_sheet(t))
    pg.setConfigOptions(antialias=True, background=t.surface, foreground=t.ink2)
