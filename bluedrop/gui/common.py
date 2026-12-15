"""Pieces shared by the GUI pages: colors, running work in a background thread, a pandas table model."""
import traceback
import warnings

import numpy as np
import pandas as pd
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

# Reference palette (light mode): series slots 1 and 2, status colors for tiers, recessive ink
ACCEL = "#2a78d6"
PRESSURE = "#eb6834"
SURFACE = "#fcfcfb"
INK = "#52514e"
MUTED = "#898781"
TIER_COLORS = {"drop": "#0ca30c", "possible": "#e0a000", "rejected": MUTED}
WINDOW_FILL = (42, 120, 214, 45)
CONTEXT_FILL = (195, 194, 183, 70)

pg.setConfigOptions(background=SURFACE, foreground=INK, antialias=False)


class _Worker(QtCore.QObject):
    progress = QtCore.Signal(int, int, str)
    message = QtCore.Signal(str)
    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    @QtCore.Slot()
    def run(self):
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                out = self.fn(lambda done, total, name: self.progress.emit(int(done), int(total), str(name)))
            seen = set()
            for w in caught:
                text = str(w.message)
                if text not in seen:
                    seen.add(text)
                    self.message.emit(f"Warning: {text}")
            self.done.emit(out)
        except Exception as err:      # shown to the user instead of crashing the app
            self.failed.emit(f"{type(err).__name__}: {err}\n\n{traceback.format_exc()}")


class _Relay(QtCore.QObject):
    """Lives in the GUI thread, so the callbacks run there (queued connections)."""

    def __init__(self, parent, done, failed, progress, message):
        super().__init__(parent)
        self.callbacks = {"done": done, "failed": failed, "progress": progress, "message": message}

    def _call(self, name, *args):
        if self.callbacks[name] is not None:
            self.callbacks[name](*args)

    @QtCore.Slot(object)
    def on_done(self, out):
        self._call("done", out)

    @QtCore.Slot(str)
    def on_failed(self, text):
        self._call("failed", text)

    @QtCore.Slot(int, int, str)
    def on_progress(self, done, total, name):
        self._call("progress", done, total, name)

    @QtCore.Slot(str)
    def on_message(self, text):
        self._call("message", text)


def run_in_thread(parent, fn, done=None, failed=None, progress=None, message=None):
    """
    Run fn(progress) in a background thread; fn calls progress(done, total, name). The callbacks run in the GUI
    thread. Warnings raised by fn are passed to `message`, exceptions to `failed` (default: an error dialog).
    """
    if failed is None:
        failed = lambda text: error_dialog(parent, "Something went wrong", text)  # noqa: E731
    thread = QtCore.QThread(parent)
    worker = _Worker(fn)
    worker.moveToThread(thread)
    relay = _Relay(parent, done, failed, progress, message)
    worker.progress.connect(relay.on_progress)
    worker.message.connect(relay.on_message)
    worker.done.connect(relay.on_done)
    worker.failed.connect(relay.on_failed)
    worker.done.connect(thread.quit)
    worker.failed.connect(thread.quit)
    thread.started.connect(worker.run)
    running = parent.__dict__.setdefault("_running_threads", [])
    entry = (thread, worker, relay)
    running.append(entry)
    thread.finished.connect(lambda: running.remove(entry) if entry in running else None)
    thread.start()
    return thread


def error_dialog(parent, title, text):
    first, _, details = text.partition("\n\n")
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Critical, title, first, parent=parent)
    if details:
        box.setDetailedText(details)
    box.exec()


def format_value(value):
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "yes" if value else "no"
    if isinstance(value, (float, np.floating)):
        return f"{value:.4g}"
    return str(value)


class DataFrameModel(QtCore.QAbstractTableModel):
    """Read-only table model of a DataFrame, sortable."""

    def __init__(self, df=None, parent=None):
        super().__init__(parent)
        self.df = pd.DataFrame() if df is None else df

    def set_frame(self, df):
        self.beginResetModel()
        self.df = df.reset_index(drop=True)
        self.endResetModel()

    def rowCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.df)

    def columnCount(self, parent=QtCore.QModelIndex()):
        return 0 if parent.isValid() else len(self.df.columns)

    def data(self, index, role=QtCore.Qt.DisplayRole):
        if not index.isValid():
            return None
        value = self.df.iat[index.row(), index.column()]
        if role == QtCore.Qt.DisplayRole:
            return format_value(value)
        if role == QtCore.Qt.TextAlignmentRole and isinstance(value, (int, float, np.number)) \
                and not isinstance(value, bool):
            return int(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.DisplayRole):
        if role != QtCore.Qt.DisplayRole:
            return None
        return str(self.df.columns[section]) if orientation == QtCore.Qt.Horizontal else str(section + 1)

    def sort(self, column, order=QtCore.Qt.AscendingOrder):
        if self.df.empty:
            return
        self.beginResetModel()
        self.df = self.df.sort_values(self.df.columns[column], ascending=order == QtCore.Qt.AscendingOrder,
                                      kind="stable", na_position="last").reset_index(drop=True)
        self.endResetModel()


def heading(text):
    label = QtWidgets.QLabel(text)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.35)
    font.setBold(True)
    label.setFont(font)
    return label


def hint(text):
    label = QtWidgets.QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color: {INK};")
    return label


def wait_cursor():
    """Context manager: busy cursor while the GUI thread works."""
    class _Busy:
        def __enter__(self):
            QtWidgets.QApplication.setOverrideCursor(QtGui.QCursor(QtCore.Qt.WaitCursor))

        def __exit__(self, *exc):
            QtWidgets.QApplication.restoreOverrideCursor()
    return _Busy()
