"""
Review page: step through the files that need review, see each candidate on the acceleration and pore pressure
records (with the neighbouring files as context), and accept, reject, pick a window by hand, add a missed drop or
mark the file as reviewed. Decisions go into the project's config (`Project.decide`) and the file is processed
again straight away.
"""
import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from bluedrop.constants import SAMPLE_RATE_HZ
from bluedrop.gui.common import (ACCEL, CONTEXT_FILL, MUTED, PRESSURE, TIER_COLORS, WINDOW_FILL, error_dialog,
                                 format_value, heading, hint, wait_cursor)
from bluedrop.pipeline import NEEDS_REVIEW

FILTERS = ["Files to review", "Files with drops", "All files", "Files with decisions"]
PICK_STEPS = ["release (where the fall starts)", "impact start", "impact end"]
COLUMNS = ["#", "tier", "state", "peak g", "fall s", "dip s", "pressure kPa/s", "decision"]


def tier_of(drop):
    tier = (drop.evidence or {}).get("tier")
    if tier is None:
        tier = "rejected" if drop.rejected else "drop"
    return tier


def state_of(drop):
    if drop.rejected:
        return f"rejected: {drop.rejected}"
    if drop.processed:
        return "processed"
    return "not processed: " + ("; ".join(drop.window.problems) or "incomplete window")


class ReviewPage(QtWidgets.QWidget):

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.file_result = None
        self.signals = None
        self.pick = None                   # {"peak": peak or None, "points": [...]} while picking a window
        self.plot_items = []

        outer = QtWidgets.QVBoxLayout(self)
        outer.addWidget(heading("Review"))
        self.help = hint("Select a candidate in the table (or click its marker). D: drop, N: not a drop, P: pick its "
                         "window with the mouse, A: add a drop the detector missed, C: clear the decision, "
                         "R: mark the file reviewed, ←/→: previous/next file. Drag to pan, scroll to zoom.")
        outer.addWidget(self.help)
        split = QtWidgets.QSplitter()
        outer.addWidget(split, 1)

        # Files
        left = QtWidgets.QWidget()
        left_layout = QtWidgets.QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.filter = QtWidgets.QComboBox()
        self.filter.addItems(FILTERS)
        self.filter.currentIndexChanged.connect(self.refresh)
        left_layout.addWidget(self.filter)
        self.files = QtWidgets.QListWidget()
        self.files.currentRowChanged.connect(self._file_selected)
        left_layout.addWidget(self.files, 1)
        self.count = QtWidgets.QLabel("")
        left_layout.addWidget(self.count)
        split.addWidget(left)

        # Plots
        middle = QtWidgets.QWidget()
        mid_layout = QtWidgets.QVBoxLayout(middle)
        mid_layout.setContentsMargins(0, 0, 0, 0)
        self.title = QtWidgets.QLabel("")
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        mid_layout.addWidget(self.title)
        self.graphics = pg.GraphicsLayoutWidget()
        self.accel_plot = self.graphics.addPlot(row=0, col=0)
        self.pressure_plot = self.graphics.addPlot(row=1, col=0)
        self.graphics.ci.layout.setRowStretchFactor(0, 3)
        self.graphics.ci.layout.setRowStretchFactor(1, 2)
        self.pressure_plot.setXLink(self.accel_plot)
        for plot, label, unit in ((self.accel_plot, "Deceleration", "g"), (self.pressure_plot, "Pore pressure", "kPa")):
            plot.setLabel("left", label, units=unit)
            plot.showGrid(x=True, y=True, alpha=0.15)
            plot.setDownsampling(auto=True, mode="peak")
            plot.setClipToView(True)
            plot.getAxis("left").enableAutoSIPrefix(False)
            plot.getAxis("bottom").enableAutoSIPrefix(False)
        self.pressure_plot.setLabel("bottom", "Time from the start of the file", units="s")
        self.accel_curve = self.accel_plot.plot(pen=pg.mkPen(ACCEL, width=1))
        self.pressure_curve = self.pressure_plot.plot(pen=pg.mkPen(PRESSURE, width=1))
        self.accel_plot.scene().sigMouseClicked.connect(self._clicked)
        mid_layout.addWidget(self.graphics, 1)
        self.reasons = QtWidgets.QLabel("")
        self.reasons.setWordWrap(True)
        self.reasons.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        mid_layout.addWidget(self.reasons)
        self.pick_label = QtWidgets.QLabel("")
        self.pick_label.setStyleSheet("background: #fff4d6; padding: 6px; font-weight: bold;")
        self.pick_label.hide()
        mid_layout.addWidget(self.pick_label)
        split.addWidget(middle)

        # Candidates and actions
        right = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(QtWidgets.QLabel("Candidates (acceleration peaks)"))
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.itemSelectionChanged.connect(self._candidate_selected)
        right_layout.addWidget(self.table, 1)
        self.detail = QtWidgets.QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        right_layout.addWidget(self.detail)

        grid = QtWidgets.QGridLayout()
        self.buttons = {}
        for i, (key, text, slot, shortcut) in enumerate((
                ("drop", "Drop", self.accept, "D"),
                ("not", "Not a drop", self.reject, "N"),
                ("pick", "Pick window…", self.start_pick, "P"),
                ("add", "Add missed drop…", self.start_add, "A"),
                ("clear", "Clear decision", self.clear, "C"),
                ("reviewed", "File reviewed…", self.toggle_reviewed, "R"),
                ("prev", "◀ Previous file", lambda: self.step(-1), "Left"),
                ("next", "Next file ▶", lambda: self.step(1), "Right"))):
            button = QtWidgets.QPushButton(f"{text}  ({shortcut.replace('Left', '←').replace('Right', '→')})")
            button.clicked.connect(slot)
            QtGui.QShortcut(QtGui.QKeySequence(shortcut), self, activated=slot)
            grid.addWidget(button, i // 2, i % 2)
            self.buttons[key] = button
        QtGui.QShortcut(QtGui.QKeySequence("Escape"), self, activated=self.cancel_pick)
        right_layout.addLayout(grid)
        self.zoom_file = QtWidgets.QPushButton("Show the whole file")
        self.zoom_file.clicked.connect(self.show_file)
        right_layout.addWidget(self.zoom_file)
        split.addWidget(right)
        split.setSizes([200, 800, 420])
        self._enable(False)

    # -- File list ------------------------------------------------------------------------------------------------

    def refresh(self):
        project = self.main.project
        current = self.file_result.file if self.file_result is not None else None
        self.files.blockSignals(True)
        self.files.clear()
        if project is None or project.result is None:
            self.files.blockSignals(False)
            self.count.setText("Process the survey first.")
            self._show_file(None)
            return
        decided = {d.file for d in project.config.drop_decisions} | {r.file for r in project.config.reviewed_files}
        mode = self.filter.currentText()
        shown = []
        for f in project.result.files:
            keep = {"Files to review": f.status == NEEDS_REVIEW,
                    "Files with drops": any(d.processed for d in f.drops),
                    "Files with decisions": f.file in decided}.get(mode, True)
            if keep:
                shown.append(f)
        for f in shown:
            processed = sum(d.processed for d in f.drops)
            mark = "●" if f.status == NEEDS_REVIEW else ("✓" if f.file in decided else " ")
            item = QtWidgets.QListWidgetItem(f"{mark} {f.file}   {processed} drop{'s' * (processed != 1)}")
            item.setData(QtCore.Qt.UserRole, f.file)
            item.setToolTip("\n".join(f.reasons) or f.status)
            self.files.addItem(item)
        self.files.blockSignals(False)
        review = len(project.result.needs_review())
        self.count.setText(f"{len(shown)} shown · {review} to review")
        names = [f.file for f in shown]
        row = names.index(current) if current in names else (0 if names else -1)
        self.files.setCurrentRow(row)
        if row == -1:
            self._show_file(None)
        elif names[row] == current:
            self._file_selected(row)

    def _file_selected(self, row):
        if row < 0:
            self._show_file(None)
            return
        name = self.files.item(row).data(QtCore.Qt.UserRole)
        self._show_file(name)

    def step(self, by):
        row = self.files.currentRow() + by
        if 0 <= row < self.files.count():
            self.files.setCurrentRow(row)

    # -- Showing a file -------------------------------------------------------------------------------------------

    def _show_file(self, name, keep_view=False):
        self.cancel_pick()
        project = self.main.project
        if name is None or project is None or project.result is None:
            self.file_result, self.signals = None, None
            self.title.setText("")
            self.reasons.setText("")
            self.table.setRowCount(0)
            self.accel_curve.setData([], [])
            self.pressure_curve.setData([], [])
            self._clear_items()
            self._enable(False)
            return
        new_file = self.file_result is None or self.file_result.file != name
        self.file_result = project.result.file(name)
        if new_file or self.signals is None:
            try:
                with wait_cursor():
                    self.signals = project.signals(name)
            except Exception as err:
                self.signals = None
                error_dialog(self, "Can't read the file", str(err))
        f = self.file_result
        note = project.config.reviewed_note(f.file)
        status = f.status.replace("_", " ") + (" (marked reviewed)" if note is not None else "")
        self.title.setText(f"{f.file}  ·  {status}")
        self.reasons.setText("Why: " + ("; ".join(f.reasons) if f.reasons else "—"))
        self.buttons["reviewed"].setText("Unmark reviewed  (R)" if note is not None else "File reviewed…  (R)")
        self._fill_table()
        self._draw(keep_view=keep_view and not new_file)
        self._enable(True)

    def _fill_table(self):
        decisions = self.main.project.config.decisions_for(self.file_result.file)
        self.table.setRowCount(len(self.file_result.drops))
        for row, d in enumerate(self.file_result.drops):
            ev = d.evidence or {}
            decision = next((x.decision for x in decisions if abs(x.peak - d.window.peak) <= 1000), "")
            values = [d.index, tier_of(d), state_of(d), ev.get("peak_g"), ev.get("fall_s"), ev.get("dip_s"),
                      ev.get("pressure_rate_kpa_s"), decision or ev.get("reviewed") or ""]
            for col, value in enumerate(values):
                item = QtWidgets.QTableWidgetItem(format_value(value))
                if col == 1:
                    item.setForeground(QtGui.QColor(TIER_COLORS.get(tier_of(d), MUTED)))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if col == 2:
                    item.setToolTip(state_of(d))
                self.table.setItem(row, col, item)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(2, min(self.table.columnWidth(2), 220))

    def _clear_items(self):
        for plot, item in self.plot_items:
            plot.removeItem(item)
        self.plot_items = []

    def _add(self, plot, item):
        plot.addItem(item)
        self.plot_items.append((plot, item))
        return item

    def _draw(self, keep_view=False):
        self._clear_items()
        s = self.signals
        if s is None:
            self.accel_curve.setData([], [])
            self.pressure_curve.setData([], [])
            return
        view = self.accel_plot.viewRange()[0]
        self.accel_curve.setData(s["time"], s["accel"])
        self.pressure_curve.setData(s["time"], s["pressure"])
        for plot in (self.accel_plot, self.pressure_plot):
            # The neighbouring files, as context
            if s["time"][0] < s["file_start"]:
                self._add(plot, pg.LinearRegionItem((s["time"][0], s["file_start"]), movable=False,
                                                    brush=pg.mkBrush(*CONTEXT_FILL), pen=pg.mkPen(None)))
            if s["time"][-1] > s["file_end"]:
                self._add(plot, pg.LinearRegionItem((s["file_end"], s["time"][-1]), movable=False,
                                                    brush=pg.mkBrush(*CONTEXT_FILL), pen=pg.mkPen(None)))
        selected = self.selected_drop()
        for d in self.file_result.drops:
            color = TIER_COLORS.get(tier_of(d), MUTED)
            width = 3 if d is selected else 1.5
            line = pg.InfiniteLine(d.window.peak / SAMPLE_RATE_HZ, angle=90,
                                   pen=pg.mkPen(color, width=width, style=QtCore.Qt.DashLine),
                                   label=f"{d.index} {tier_of(d)}", labelOpts={"position": 0.95, "color": color})
            self._add(self.accel_plot, line)
        if selected is not None:
            w = selected.window
            if w.release is not None and w.impulse_end is not None:
                for plot in (self.accel_plot, self.pressure_plot):
                    self._add(plot, pg.LinearRegionItem((w.release / SAMPLE_RATE_HZ, w.impulse_end / SAMPLE_RATE_HZ),
                                                        movable=False, brush=pg.mkBrush(*WINDOW_FILL),
                                                        pen=pg.mkPen(None)))
            for index, name, height in ((w.release, "release", 0.08), (w.impulse_start, "impact", 0.18),
                                        (w.impulse_end, "end", 0.28)):
                if index is not None:
                    self._add(self.accel_plot, pg.InfiniteLine(
                        index / SAMPLE_RATE_HZ, angle=90, pen=pg.mkPen(ACCEL, width=1),
                        label=name, labelOpts={"position": height, "color": ACCEL}))
        if keep_view:
            self.accel_plot.setXRange(*view, padding=0)
        elif selected is not None:
            self.zoom_to(selected)
        else:
            self.show_file()

    def show_file(self):
        if self.signals is not None:
            self.accel_plot.setXRange(self.signals["file_start"], self.signals["file_end"], padding=0.01)
            self.accel_plot.enableAutoRange(axis="y")

    def zoom_to(self, drop):
        w = drop.window
        start = (w.release if w.release is not None else w.peak - 2 * SAMPLE_RATE_HZ) / SAMPLE_RATE_HZ
        end = (w.impulse_end if w.impulse_end is not None else w.peak) / SAMPLE_RATE_HZ
        span = max(end - start, 0.5)
        self.accel_plot.setXRange(start - 0.4 * span, end + 0.4 * span, padding=0)
        s = self.signals
        if s is not None:
            visible = (s["time"] >= start - 0.4 * span) & (s["time"] <= end + 0.4 * span)
            if visible.any():
                a, p = s["accel"][visible], s["pressure"][visible]
                self.accel_plot.setYRange(min(-0.2, np.nanmin(a)), np.nanmax(a) * 1.1 + 0.2, padding=0)
                lo, hi = np.nanmin(p), np.nanmax(p)
                self.pressure_plot.setYRange(lo - 0.05 * (hi - lo + 1), hi + 0.05 * (hi - lo + 1), padding=0)

    # -- Candidates -----------------------------------------------------------------------------------------------

    def selected_drop(self):
        if self.file_result is None:
            return None
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows or rows[0].row() >= len(self.file_result.drops):
            return None
        return self.file_result.drops[rows[0].row()]

    def _candidate_selected(self):
        d = self.selected_drop()
        if d is None:
            self.detail.setText("")
        else:
            ev = d.evidence or {}
            w = d.window
            parts = [f"<b>Candidate {d.index}</b>: {state_of(d)}",
                     f"window (samples): release {w.release}, impact {w.impulse_start}–{w.impulse_end}, peak {w.peak}"
                     + (" (picked by hand)" if w.manual else "")]
            if d.processed and d.impulse is not None:
                parts.append(f"impact velocity {d.impulse['velocity'].iloc[0]:.2f} m/s, "
                             f"medium {d.medium}, drop type {d.drop_type}")
            shown = {k: ev[k] for k in ("score", "fall_depth_g", "fall_low_s", "noise_g", "impact_snr", "fall_snr",
                                        "pressure_rate_error_kpa_s") if ev.get(k) is not None}
            if shown:
                parts.append(", ".join(f"{k} {format_value(v)}" for k, v in shown.items()))
            self.detail.setText("<br>".join(parts))
        if self.signals is not None:
            self._draw(keep_view=d is None)

    def _select_peak(self, peak):
        for row, d in enumerate(self.file_result.drops):
            if abs(d.window.peak - peak) <= 1000:
                self.table.blockSignals(True)
                self.table.clearSelection()
                self.table.blockSignals(False)
                self.table.selectRow(row)          # always signals, so the details and plot follow
                return

    # -- Decisions ------------------------------------------------------------------------------------------------

    def _decide(self, action, *args):
        f = self.file_result
        try:
            with wait_cursor():
                new = action(f.file, *args)
        except Exception as err:
            error_dialog(self, "Couldn't apply the decision", str(err))
            return
        self.file_result = new
        self.main.results_changed_quietly()
        self._show_file(new.file, keep_view=True)
        self._update_list_item()

    def _update_list_item(self):
        item = self.files.currentItem()
        if item is None:
            return
        f = self.file_result
        project = self.main.project
        decided = f.file in {d.file for d in project.config.drop_decisions} or \
            project.config.reviewed_note(f.file) is not None
        processed = sum(d.processed for d in f.drops)
        mark = "●" if f.status == NEEDS_REVIEW else ("✓" if decided else " ")
        item.setText(f"{mark} {f.file}   {processed} drop{'s' * (processed != 1)}")
        item.setToolTip("\n".join(f.reasons) or f.status)
        review = len(project.result.needs_review())
        self.count.setText(f"{self.files.count()} shown · {review} to review")

    def accept(self):
        d = self._need_candidate()
        if d is not None:
            peak = d.window.peak
            self._decide(self.main.project.decide, peak, "drop")
            self._select_peak(peak)

    def reject(self):
        d = self._need_candidate()
        if d is not None:
            peak = d.window.peak
            self._decide(self.main.project.decide, peak, "not a drop")
            self._select_peak(peak)

    def clear(self):
        d = self._need_candidate()
        if d is not None:
            peak = d.window.peak
            if not self.main.project.config.decisions_for(self.file_result.file):
                return
            self._decide(self.main.project.undecide, peak)
            self._select_peak(peak)

    def toggle_reviewed(self):
        if self.file_result is None:
            return
        project = self.main.project
        if project.config.reviewed_note(self.file_result.file) is not None:
            self._decide(project.unmark_reviewed)
            return
        note, ok = QtWidgets.QInputDialog.getText(
            self, "Mark the file as reviewed", "Its remaining reasons were looked at and are fine. Note (optional):")
        if ok:
            self._decide(project.mark_reviewed, note)

    def _need_candidate(self):
        d = self.selected_drop()
        if d is None and self.file_result is not None:
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "Select a candidate in the table first")
        return d

    # -- Picking a window -----------------------------------------------------------------------------------------

    def start_pick(self):
        d = self._need_candidate()
        if d is not None:
            self._begin_pick(d.window.peak)

    def start_add(self):
        if self.file_result is not None:
            self.table.clearSelection()
            self._begin_pick(None)

    def _begin_pick(self, peak):
        self.pick = {"peak": peak, "points": [], "items": []}
        self._update_pick_label()
        self.pick_label.show()
        self.accel_plot.setCursor(QtCore.Qt.CrossCursor)

    def cancel_pick(self):
        if self.pick is not None:
            for item in self.pick["items"]:
                self.accel_plot.removeItem(item)
        self.pick = None
        self.pick_label.hide()
        self.accel_plot.unsetCursor()

    def _update_pick_label(self):
        what = "the window of the selected candidate" if self.pick["peak"] is not None else "a missed drop"
        step = PICK_STEPS[len(self.pick["points"])]
        self.pick_label.setText(f"Picking {what}: click the {step} on the deceleration plot (zoom first if needed; "
                                "Esc cancels)")

    def _clicked(self, event):
        if self.pick is None or event.button() != QtCore.Qt.LeftButton:
            if self.pick is None and event.double():
                self._click_select(event)
            return
        vb = self.accel_plot.vb
        if not vb.sceneBoundingRect().contains(event.scenePos()):
            return
        x = vb.mapSceneToView(event.scenePos()).x()
        sample = int(round(x * SAMPLE_RATE_HZ))
        points = self.pick["points"]
        if points and sample <= points[-1]:
            QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "Click to the right of the previous point")
            return
        points.append(sample)
        line = pg.InfiniteLine(x, angle=90, pen=pg.mkPen("#e34948", width=1.5))
        self.accel_plot.addItem(line)
        self.pick["items"].append(line)
        event.accept()
        if len(points) < 3:
            self._update_pick_label()
            return
        release, start, end = points
        peak = self.pick["peak"]
        if peak is None:
            s = self.signals
            inside = (s["time"] >= start / SAMPLE_RATE_HZ) & (s["time"] <= end / SAMPLE_RATE_HZ)
            peak = int(round(s["time"][inside][np.argmax(s["accel"][inside])] * SAMPLE_RATE_HZ)) if inside.any() \
                else (start + end) // 2
        self.cancel_pick()
        self._decide(self.main.project.decide, peak, "drop", release, start, end)
        self._select_peak(peak)

    def _click_select(self, event):
        """Double click near a candidate's marker selects it."""
        if self.file_result is None:
            return
        x = self.accel_plot.vb.mapSceneToView(event.scenePos()).x() * SAMPLE_RATE_HZ
        if self.file_result.drops:
            nearest = min(self.file_result.drops, key=lambda d: abs(d.window.peak - x))
            self._select_peak(nearest.window.peak)

    def _enable(self, on):
        for button in self.buttons.values():
            button.setEnabled(on)
        self.zoom_file.setEnabled(on)
