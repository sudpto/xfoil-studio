"""Application entry point."""
from __future__ import annotations

import multiprocessing as mp
import sys


def main(argv: list[str] | None = None) -> int:
    mp.freeze_support()
    argv = sys.argv if argv is None else argv

    import pyqtgraph as pg  # noqa: F401  (selects the Qt binding)
    from PySide6 import QtWidgets

    from .main_window import MainWindow

    app = QtWidgets.QApplication(argv)
    app.setApplicationName("XFOIL Studio")
    app.setOrganizationName("XFOIL Studio")
    win = MainWindow()
    for arg in argv[1:]:
        if not arg.startswith("-"):
            win.load_file(arg)
            break
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
