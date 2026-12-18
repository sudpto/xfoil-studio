"""Headless smoke test of the GUI."""
import time

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


def _wait(app, cond, t=30):
    end = time.time() + t
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_main_window_flow(tmp_path):
    from xfoil_studio.airfoils import sample_airfoils
    from xfoil_studio.gui.main_window import MainWindow

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = MainWindow()
    w.show()
    try:
        assert _wait(app, lambda: w.geometry is not None)
        w.re_edit.setText("300k, 1M")
        w.sw_from.setValue(0), w.sw_to.setValue(6), w.sw_step.setValue(1)
        w.run_sweep()
        assert _wait(app, lambda: not w.jobs, 60)
        assert len(w.polars) == 2 and all(len(p.points) == 7 for p in w.polars)
        assert w.table.rowCount() == 7

        # click-through from a polar point to its Cp distribution
        w.show_polar_point(w.polars[0].id, 3.0)
        assert w.stats["alpha"].value.text() == "3.000"

        # CL mode, single point, accumulates into the matching polar
        w.re_edit.setText("1e6")
        w.mode.buttons["cl"].click()
        w.single.setValue(0.6)
        w.solve_single()
        assert _wait(app, lambda: not w.jobs)
        assert float(w.stats["cl"].value.text()) == pytest.approx(0.6, abs=1e-3)
        assert len(w.polars[1].points) == 8

        # inviscid
        w.viscous.setChecked(False)
        w.solve_single()
        assert _wait(app, lambda: not w.jobs)
        assert w.stats["cd"].value.text() == "—"

        # load a coordinate file and switch theme
        w.load_file(sample_airfoils()["E387"])
        assert _wait(app, lambda: w.af_name.text() == "E387" and not w.jobs)
        w.toggle_theme()
        w.toggle_theme()

        # export
        w.polar_list.setCurrentRow(0)
        w._current_polar().to_xfoil(str(tmp_path / "x.pol"))
        assert (tmp_path / "x.pol").exists()
    finally:
        w.close()
