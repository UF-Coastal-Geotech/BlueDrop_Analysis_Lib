"""The desktop app, offscreen: set up, process, review decisions, results. Skipped without PySide6/pyqtgraph."""
import os
import time
import warnings

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtCore, QtWidgets  # noqa: E402

from tests.regression.pipeline import DATASETS  # noqa: E402

MOUTH = DATASETS["mouth_1"]
pytestmark = pytest.mark.skipif(not MOUTH.available(), reason="Mouth_1 data not available")


class Click:
    def __init__(self, pos):
        self.pos = pos

    def button(self):
        return QtCore.Qt.LeftButton

    def double(self):
        return False

    def scenePos(self):
        return self.pos

    def accept(self):
        pass


def test_workflow(tmp_path):
    from bluedrop.constants import SAMPLE_RATE_HZ
    from bluedrop.gui.app import MainWindow
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    w = MainWindow()
    w.show()

    def wait(cond, timeout=120):
        start = time.time()
        while not cond():
            app.processEvents()
            time.sleep(0.01)
            assert time.time() - start < timeout, "timed out"

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        setup = w.pages["setup"]
        setup.data_dir.setText(os.path.abspath(MOUTH.data_dir))
        setup.output_dir.setText(str(tmp_path))
        setup.identify()
        wait(lambda: setup.identify_table.isVisible())
        assert setup.calibration.currentText() == "BD3 Sequim_2021"
        assert setup.apply()
        proc = w.pages["process"]
        proc.workers.setValue(1)
        proc.start()
        wait(lambda: w.project.result is not None and proc.go.isEnabled())
        assert os.path.exists(tmp_path / "drops.csv")

        w.show_page("review")
        rv = w.pages["review"]
        rv.filter.setCurrentText("All files")
        names = [rv.files.item(i).data(QtCore.Qt.UserRole) for i in range(rv.files.count())]
        rv.files.setCurrentRow(names.index("bLog0D39.bin"))
        rv.table.selectRow(0)                                   # the rejected knock
        rv.reject()
        assert w.project.config.decisions_for("bLog0D39")[0].decision == "not a drop"
        rv.clear()
        assert not w.project.config.decisions_for("bLog0D39")
        rv.table.selectRow(0)
        knock = rv.selected_drop().window.peak
        rv.start_pick()                                         # pick a window with three clicks
        for t in (knock - 1000, knock - 20, knock + 60):
            rv._clicked(Click(rv.accel_plot.vb.mapViewToScene(QtCore.QPointF(t / SAMPLE_RATE_HZ, 1.0))))
        picked = next(d for d in rv.file_result.drops if abs(d.window.peak - knock) < 10)
        assert picked.window.manual and picked.processed
        assert abs(picked.window.release - (knock - 1000)) <= 2

        w.show_page("results")
        res = w.pages["results"]
        assert res.model.rowCount() == 9                       # 8 drops + the picked one
        res.table.selectRow(0)
        assert res.profile is not None
        w.save()
        assert not w.project.unsaved
        w.close()
