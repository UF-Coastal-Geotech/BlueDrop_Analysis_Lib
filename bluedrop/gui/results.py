"""Results page: the drops table, profiles of the selected drop against depth, and export."""
import os

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from bluedrop.constants import GRAVITY
from bluedrop.gui.common import ACCEL, DataFrameModel, error_dialog, heading, hint, wait_cursor

# Categorical slots of the reference palette, in fixed order (q_sbc series: area type x K factor)
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
SUMMARY_COLUMNS = ["file", "drop", "tier", "reviewed", "medium", "drop_type", "impact_velocity_m_s", "max_decel_g",
                   "penetration_depth_m", "pressure_at_impact_corrected_kpa", "max_excess_pore_pressure_kpa"]


class ResultsPage(QtWidgets.QWidget):

    def __init__(self, main):
        super().__init__()
        self.main = main
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(heading("Results"))
        self.summary = hint("")
        layout.addWidget(self.summary)

        row = QtWidgets.QHBoxLayout()
        self.processed_only = QtWidgets.QCheckBox("Processed drops only")
        self.processed_only.setChecked(True)
        self.processed_only.toggled.connect(self.refresh)
        row.addWidget(self.processed_only)
        self.all_columns = QtWidgets.QCheckBox("All columns")
        self.all_columns.toggled.connect(self.refresh)
        row.addWidget(self.all_columns)
        row.addStretch()
        for text, slot in (("Save results", self.main_save), ("Export drops table…", self.export_drops),
                           ("Export profile of this drop…", self.export_profile)):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(slot)
            row.addWidget(button)
        layout.addLayout(row)

        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.table = QtWidgets.QTableView()
        self.model = DataFrameModel()
        self.table.setModel(self.model)
        self.table.setSortingEnabled(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.selectionModel().selectionChanged.connect(self._selected)
        split.addWidget(self.table)

        self.graphics = pg.GraphicsLayoutWidget()
        self.decel = self.graphics.addPlot(row=0, col=0, title="Deceleration")
        self.velocity = self.graphics.addPlot(row=0, col=1, title="Velocity")
        self.qsbc = self.graphics.addPlot(row=0, col=2, title="Quasi-static bearing capacity")
        self.qsbc.addLegend(offset=(-10, 10))
        for plot, label, unit in ((self.decel, "Deceleration", "g"), (self.velocity, "Velocity", "m/s"),
                                  (self.qsbc, "q_sbc", "kPa")):
            plot.setLabel("bottom", label, units=unit)
            plot.showGrid(x=True, y=True, alpha=0.15)
            plot.invertY(True)
            for axis in ("left", "bottom"):
                plot.getAxis(axis).enableAutoSIPrefix(False)
        self.decel.setLabel("left", "Depth", units="m")
        self.velocity.setYLink(self.decel)
        self.qsbc.setYLink(self.decel)
        split.addWidget(self.graphics)
        split.setSizes([300, 420])
        layout.addWidget(split, 1)
        self.profile = None

    def main_save(self):
        self.main.save()

    def refresh(self):
        project = self.main.project
        if project is None or project.result is None:
            self.model.set_frame(self._empty())
            self.summary.setText("Process the survey first.")
            self._plot(None)
            return
        drops = project.result.drops_table()
        if drops.empty:
            self.model.set_frame(drops)
            self.summary.setText("No drops found.")
            self._plot(None)
            return
        if self.processed_only.isChecked():
            drops = drops[drops["processed"]]
        if not self.all_columns.isChecked():
            keep = [c for c in SUMMARY_COLUMNS if c in drops] + [c for c in drops if c.startswith("qsbc_")
                                                               and c.endswith("_max_kpa")]
            drops = drops[keep]
        self.model.set_frame(drops)
        self.table.resizeColumnsToContents()
        files = project.result.files_table()
        review = int((files["status"] == "needs_review").sum())
        self.summary.setText(f"{len(drops)} drops shown from {len(files)} files"
                             + (f"; {review} files still need review" if review else "")
                             + ("; not saved yet" if project.unsaved else "") + ". Select a drop to see its profile.")
        self._plot(None)

    @staticmethod
    def _empty():
        import pandas as pd
        return pd.DataFrame()

    def _selected(self, *_):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            self._plot(None)
            return
        df = self.model.df
        row = df.iloc[rows[0].row()]
        project = self.main.project
        try:
            with wait_cursor():
                drop = project.result.drop(row["file"], int(row["drop"]))
                self.profile = project.result.drop_profile(row["file"], int(row["drop"])) if drop.processed else None
        except Exception as err:
            error_dialog(self, "Can't show the drop", str(err))
            self.profile = None
        self._plot(self.profile, f"{row['file']} drop {int(row['drop'])}")

    def _plot(self, profile, title=""):
        for plot in (self.decel, self.velocity, self.qsbc):
            plot.clear()
        if self.qsbc.legend is not None:
            self.qsbc.legend.clear()
        self.decel.setTitle(f"Deceleration {title}" if title else "Deceleration")
        if profile is None:
            return
        depth = profile["depth_m"].to_numpy()
        # The profile holds the net acceleration (measured - g); the measured deceleration matches max_decel_g
        self.decel.plot(profile["accel_m_s2"].to_numpy() / GRAVITY + 1, depth, pen=pg.mkPen(ACCEL, width=2))
        self.velocity.plot(profile["velocity_m_s"].to_numpy(), depth, pen=pg.mkPen(ACCEL, width=2))
        columns = [c for c in profile if c.startswith("qsbc_")]
        highs = []
        for i, column in enumerate(columns[:len(SERIES)]):
            values = profile[column].to_numpy(dtype=float) / 1000         # Pa -> kPa
            highs.append(np.nanpercentile(values, 98))
            area, k = column[len("qsbc_"):].rsplit("_", 1)
            name = {"mant": "mantle", "proj": "projected"}.get(area.split("_")[0], area) + \
                "".join(f" {p}" for p in area.split("_")[1:]) + f", K {k}"
            self.qsbc.plot(values, depth, pen=pg.mkPen(SERIES[i], width=2), name=name)
        if highs and np.isfinite(max(highs)):
            # The contact area is tiny at the surface, so q_sbc spikes there: range on the rest (zoom out to see it)
            self.qsbc.setXRange(0, max(highs) * 1.15, padding=0)

    def export_drops(self):
        project = self.main.project
        if project is None or project.result is None:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export the drops table",
                                                        os.path.join(project.output_dir, "drops_export.csv"),
                                                        "CSV (*.csv);;Excel (*.xlsx)")
        if not path:
            return
        table = project.result.drops_table()
        try:
            table.to_excel(path, index=False) if path.endswith(".xlsx") else table.to_csv(path, index=False)
            self.main.status(f"Drops table written to {path}")
        except Exception as err:
            error_dialog(self, "Couldn't export", str(err))

    def export_profile(self):
        if self.profile is None:
            QtWidgets.QToolTip.showText(self.cursor().pos(), "Select a processed drop first")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export the drop profile", "", "CSV (*.csv)")
        if path:
            self.profile.to_csv(path, index_label="sample")
            self.main.status(f"Profile written to {path}")
