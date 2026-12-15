"""
The BlueDrop desktop app: set up a survey, process it, review the files that need it, look at and export the
results. Every step goes through `bluedrop.Project`, so what's done here is the same as in code or the CLI and is
saved in the project's output folder (config.json and the results).
"""
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

from bluedrop.config import SurveyConfig
from bluedrop.constants import TIP_TYPES
from bluedrop.gui.common import DataFrameModel, error_dialog, heading, hint, run_in_thread
from bluedrop.gui.results import ResultsPage
from bluedrop.gui.review import ReviewPage
from bluedrop.project import Project

CORRECTIONS = ["log", "Brilli", "invHyperSin", "powerLaw"]
DROP_TYPES = ["auto", "water", "air"]
DEFAULT_WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2))


def _browse_folder(parent, edit, title):
    folder = QtWidgets.QFileDialog.getExistingDirectory(parent, title, edit.text() or os.getcwd())
    if folder:
        edit.setText(folder)
    return folder


class SetupPage(QtWidgets.QWidget):
    """Data and output folders, calibration (identified from the data), tip and processing settings."""

    def __init__(self, window):
        super().__init__()
        self.main = window
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(heading("Set up a survey"))
        layout.addWidget(hint("Pick the folder with the .bin files and where the results go (nothing is written "
                              "to the data folder). Identify the calibration from the data, check the settings, "
                              "then process."))

        form = QtWidgets.QFormLayout()
        self.data_dir = QtWidgets.QLineEdit()
        self.data_dir.editingFinished.connect(self._suggest_output)
        form.addRow("Data folder", self._with_browse(self.data_dir, "Data folder", self._suggest_output))
        self.output_dir = QtWidgets.QLineEdit()
        form.addRow("Output folder", self._with_browse(self.output_dir, "Output folder"))
        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText("optional, e.g. Potomac C1 Aug 2018")
        form.addRow("Survey name", self.name)

        calib_row = QtWidgets.QHBoxLayout()
        self.calibration = QtWidgets.QComboBox()
        self.calibration.addItems(self._calibrations())
        calib_row.addWidget(self.calibration, 1)
        self.identify_button = QtWidgets.QPushButton("Identify from the data")
        self.identify_button.clicked.connect(self.identify)
        calib_row.addWidget(self.identify_button)
        form.addRow("Calibration", calib_row)
        layout.addLayout(form)

        self.identify_table = QtWidgets.QTableView()
        self.identify_model = DataFrameModel()
        self.identify_table.setModel(self.identify_model)
        self.identify_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.identify_table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.identify_table.setMaximumHeight(150)
        self.identify_table.clicked.connect(self._pick_identified)
        self.identify_table.hide()
        self.identify_note = hint("")
        self.identify_note.hide()
        layout.addWidget(self.identify_note)
        layout.addWidget(self.identify_table)

        settings = QtWidgets.QGroupBox("Processing")
        grid = QtWidgets.QFormLayout(settings)
        self.tip_type = QtWidgets.QComboBox()
        self.tip_type.addItems(TIP_TYPES)
        grid.addRow("Tip", self.tip_type)
        self.tip_date = QtWidgets.QLineEdit("April_2024")
        grid.addRow("Tip values (date)", self.tip_date)
        self.drop_type = QtWidgets.QComboBox()
        self.drop_type.addItems(DROP_TYPES)
        self.drop_type.setToolTip("auto: water or air from the pore pressure of each drop")
        grid.addRow("Drop type", self.drop_type)
        self.correction = QtWidgets.QComboBox()
        self.correction.addItems(CORRECTIONS)
        grid.addRow("Strain rate correction", self.correction)
        self.k_factors = QtWidgets.QLineEdit("0.5")
        self.k_factors.setToolTip("Strain rate factors K, separated by commas")
        grid.addRow("K factors", self.k_factors)
        areas = QtWidgets.QHBoxLayout()
        self.mantle = QtWidgets.QCheckBox("mantle")
        self.projected = QtWidgets.QCheckBox("projected")
        self.mantle.setChecked(True)
        self.projected.setChecked(True)
        areas.addWidget(self.mantle)
        areas.addWidget(self.projected)
        areas.addStretch()
        grid.addRow("Contact area", areas)
        self.recursive = QtWidgets.QCheckBox("include sub-folders")
        grid.addRow("Files", self.recursive)
        layout.addWidget(settings)

        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch()
        save = QtWidgets.QPushButton("Save settings")
        save.clicked.connect(lambda: self.apply() and self.main.status("Settings saved"))
        buttons.addWidget(save)
        go = QtWidgets.QPushButton("Next: process  ▶")
        go.setDefault(True)
        go.clicked.connect(lambda: self.apply() and self.main.show_page("process"))
        buttons.addWidget(go)
        layout.addLayout(buttons)
        layout.addStretch()

    def _with_browse(self, edit, title, after=None):
        row = QtWidgets.QHBoxLayout()
        row.addWidget(edit, 1)
        button = QtWidgets.QPushButton("Browse…")
        button.clicked.connect(lambda: _browse_folder(self, edit, title) and after and after())
        row.addWidget(button)
        return row

    @staticmethod
    def _calibrations():
        try:
            from bluedrop.io.identify import all_calibrations
            return list(all_calibrations())
        except Exception:
            return []

    def _suggest_output(self):
        data = self.data_dir.text().strip()
        if data and not self.output_dir.text().strip():
            data = os.path.normpath(data)
            self.output_dir.setText(os.path.join(os.path.dirname(data), os.path.basename(data) + "_results"))

    def identify(self):
        folder = self.data_dir.text().strip()
        if not os.path.isdir(folder):
            error_dialog(self, "No data folder", f"{folder or 'No folder'} doesn't exist")
            return
        from bluedrop.io import identify_calibration
        self.identify_button.setEnabled(False)
        self.identify_button.setText("Identifying…")

        def finished(table):
            self.identify_button.setEnabled(True)
            self.identify_button.setText("Identify from the data")
            best = table.iloc[0]
            self.calibration.setCurrentText(table.index[0])
            note = {"fits": "fits the data", "check": "needs checking: some sensors read off",
                    "no fit": "doesn't fit the data: none of the calibrations does"}[best["verdict"]]
            off = f" (off: {best['sensors_off']})" if best["sensors_off"] else ""
            self.identify_note.setText(f"Best: {table.index[0]}, {note}{off}. Sensors that read off are left out "
                                       "when processing. Click a row to use another calibration.")
            shown = table.reset_index()[["calibration", "verdict", "badness", "sensors_off"]].head(5)
            self.identify_model.set_frame(shown.rename(columns={"badness": "score (lower fits better)",
                                                                "sensors_off": "sensors off"}))
            self.identify_table.resizeColumnsToContents()
            self.identify_note.show()
            self.identify_table.show()

        def failed(text):
            self.identify_button.setEnabled(True)
            self.identify_button.setText("Identify from the data")
            error_dialog(self, "Couldn't identify the calibration", text)

        run_in_thread(self, lambda progress: identify_calibration(folder), finished, failed)

    def _pick_identified(self, index):
        self.calibration.setCurrentText(str(self.identify_model.df.iat[index.row(), 0]))

    def load(self, config, output_dir):
        self.data_dir.setText(config.data_dir)
        self.output_dir.setText(output_dir)
        self.name.setText(config.name)
        self.calibration.setCurrentText(f"BD{config.unit} {config.calibration}")
        self.tip_type.setCurrentText(config.tip_type)
        self.tip_date.setText(config.tip_date)
        self.drop_type.setCurrentText(config.drop_type)
        self.correction.setCurrentText(config.strain_rate_correction)
        self.k_factors.setText(", ".join(f"{k:g}" for k in config.k_factors))
        self.mantle.setChecked("mantle" in config.area_types)
        self.projected.setChecked("projected" in config.area_types)
        self.recursive.setChecked(config.recursive)
        self.identify_table.hide()
        self.identify_note.hide()

    def apply(self):
        """Create or update the project from the form. Returns False (after telling the user) when invalid."""
        data, out = self.data_dir.text().strip(), self.output_dir.text().strip()
        problems = []
        if not os.path.isdir(data):
            problems.append("The data folder doesn't exist.")
        if not out:
            problems.append("Pick an output folder.")
        elif os.path.isdir(data) and os.path.abspath(out) == os.path.abspath(data):
            problems.append("The output folder can't be the data folder.")
        calib = self.calibration.currentText().split()
        if len(calib) != 2:
            problems.append("Pick a calibration (or identify it from the data).")
        try:
            k_factors = [float(k) for k in self.k_factors.text().replace(";", ",").split(",") if k.strip()]
            if not k_factors:
                raise ValueError
        except ValueError:
            problems.append("K factors must be numbers separated by commas.")
            k_factors = []
        areas = [a for a, box in (("mantle", self.mantle), ("projected", self.projected)) if box.isChecked()]
        if not areas:
            problems.append("Pick at least one contact area.")
        if problems:
            error_dialog(self, "Check the settings", "\n".join(problems))
            return False
        settings = dict(data_dir=data, unit=int(calib[0][2:]), calibration=calib[1], name=self.name.text().strip(),
                        tip_type=self.tip_type.currentText(), tip_date=self.tip_date.text().strip(),
                        drop_type=self.drop_type.currentText(), strain_rate_correction=self.correction.currentText(),
                        k_factors=k_factors, area_types=areas, recursive=self.recursive.isChecked())
        project = self.main.project
        if project is not None and os.path.abspath(project.output_dir) == os.path.abspath(out):
            changed = {k: v for k, v in settings.items() if getattr(project.config, k) != v}
            for key, value in changed.items():
                setattr(project.config, key, value)
            if changed:
                project.settings_changed()
                project.result = None        # results were made with other settings: process again
            project.save_config()
        else:
            existing = os.path.join(out, "config.json")
            if os.path.exists(existing):
                answer = QtWidgets.QMessageBox.question(
                    self, "Output folder in use", f"{out} already has a project. Open it instead?\n\n"
                    "Yes: open it. No: replace its settings with these (its review decisions are kept).")
                if answer == QtWidgets.QMessageBox.Yes:
                    self.main.open_project(out)
                    return False
                old = SurveyConfig.load(existing)
                settings.update(drop_decisions=old.drop_decisions, reviewed_files=old.reviewed_files,
                                manual_drops=old.manual_drops, drop_type_overrides=old.drop_type_overrides)
            project = Project(SurveyConfig(**settings), out)
            project.save_config()
            self.main.set_project(project)
        return True


class ProcessPage(QtWidgets.QWidget):
    """Process the survey in the background with a progress bar, then summarize."""

    def __init__(self, window):
        super().__init__()
        self.main = window
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(heading("Process"))
        self.about = hint("")
        layout.addWidget(self.about)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Parallel workers"))
        self.workers = QtWidgets.QSpinBox()
        self.workers.setRange(1, max(1, os.cpu_count() or 1))
        self.workers.setValue(DEFAULT_WORKERS)
        row.addWidget(self.workers)
        self.redetect = QtWidgets.QCheckBox("Detect the drops again (ignore the stored drop windows)")
        row.addWidget(self.redetect)
        row.addStretch()
        layout.addLayout(row)
        buttons = QtWidgets.QHBoxLayout()
        self.go = QtWidgets.QPushButton("Process")
        self.go.setDefault(True)
        self.go.clicked.connect(self.start)
        buttons.addWidget(self.go)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setFormat("%v of %m files")
        layout.addWidget(self.bar)
        self.summary = QtWidgets.QLabel("")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(QtCore.Qt.RichText)
        layout.addWidget(self.summary)
        next_row = QtWidgets.QHBoxLayout()
        self.to_review = QtWidgets.QPushButton("Review files  ▶")
        self.to_review.clicked.connect(lambda: self.main.show_page("review"))
        self.to_results = QtWidgets.QPushButton("Results  ▶")
        self.to_results.clicked.connect(lambda: self.main.show_page("results"))
        for b in (self.to_review, self.to_results):
            b.hide()
            next_row.addWidget(b)
        next_row.addStretch()
        layout.addLayout(next_row)
        layout.addWidget(QtWidgets.QLabel("Log"))
        self.log = QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 1)

    def refresh(self):
        project = self.main.project
        if project is None:
            self.about.setText("Set up or open a project first.")
            self.go.setEnabled(False)
            return
        self.go.setEnabled(True)
        c = project.config
        stored = "Stored drop windows and review decisions are reused." if project.has_results else ""
        self.about.setText(f"{c.data_dir}  →  {project.output_dir}\nBD{c.unit} {c.calibration}, {c.tip_type} tip, "
                           f"{c.drop_type} drop type. {stored}")
        self.redetect.setEnabled(project.has_results)
        if project.result is not None:
            self.show_summary(project.result)

    def start(self, load_only=False):
        project = self.main.project
        if project is None:
            return
        if self.redetect.isChecked() and project.config.drop_decisions:
            self.log.appendPlainText("Detecting again: review decisions still apply to the candidates they "
                                     "name (matched by peak).")
        self.go.setEnabled(False)
        self.main.set_busy(True)
        self.to_review.hide()
        self.to_results.hide()
        self.summary.setText("")
        self.bar.setValue(0)
        workers, redetect = self.workers.value(), self.redetect.isChecked()
        self.log.appendPlainText(f"Loading the saved results of {project.output_dir}…" if load_only else
                                 f"Processing {project.config.data_dir} with {workers} worker(s)…")
        timer = QtCore.QElapsedTimer()
        timer.start()

        def work(progress):
            if load_only:
                return project.load_results(progress, workers, mp_context="spawn")
            return project.process(progress, workers, redetect, mp_context="spawn")

        def progress(done, total, name):
            self.bar.setMaximum(total)
            self.bar.setValue(done)

        def finished(result):
            self.go.setEnabled(True)
            self.main.set_busy(False)
            self.log.appendPlainText(f"Done in {timer.elapsed() / 1000:.1f} s; results "
                                     f"{'loaded from' if load_only else 'saved in'} {project.output_dir}")
            for note in project.notes:
                self.log.appendPlainText("Note: " + note)
            self.show_summary(result)
            self.main.results_changed()

        def failed(text):
            self.go.setEnabled(True)
            self.main.set_busy(False)
            self.log.appendPlainText("Failed: " + text.partition("\n\n")[0])
            error_dialog(self, "Processing failed", text)

        run_in_thread(self, work, finished, failed, progress, self.log.appendPlainText)

    def show_summary(self, result):
        table = result.files_table()
        counts = table["status"].value_counts()
        drops = sum(d.processed for f in result.files for d in f.drops)
        review = int(counts.get("needs_review", 0))
        parts = [f"<b>{len(table)}</b> files: {int(counts.get('processed', 0))} with drops, "
                 f"{int(counts.get('no_drop', 0))} without, <b>{review}</b> to review"
                 + (f", {int(counts.get('unreadable', 0))} unreadable" if counts.get("unreadable") else ""),
                 f"<b>{drops}</b> drops processed"]
        if result.accelerometers != list(result.config.accelerometers):
            left = sorted(set(result.config.accelerometers) - set(result.accelerometers))
            parts.append(f"Left out (reads off against the calibration): {', '.join(left)}")
        if result.pressure_ok is False:
            parts.append(f"Pore pressure didn't follow the falls (median response "
                         f"{result.median_pressure_response:.2f}): pressure results are left out")
        self.summary.setText("<br>".join(parts))
        self.to_review.setText(f"Review {review} files  ▶")
        self.to_review.setVisible(review > 0)
        self.to_results.show()


class MainWindow(QtWidgets.QMainWindow):
    PAGES = [("setup", "1  Set up"), ("process", "2  Process"), ("review", "3  Review"), ("results", "4  Results")]

    def __init__(self):
        super().__init__()
        self.project = None
        self.setWindowTitle("BlueDrop")
        self.resize(1400, 860)

        self.nav = QtWidgets.QListWidget()
        self.nav.setFixedWidth(150)
        self.nav.setStyleSheet("QListWidget { font-size: 11pt; } QListWidget::item { padding: 8px 6px; }")
        self.stack = QtWidgets.QStackedWidget()
        self.pages = {"setup": SetupPage(self), "process": ProcessPage(self), "review": ReviewPage(self),
                      "results": ResultsPage(self)}
        for key, label in self.PAGES:
            self.nav.addItem(label)
            self.stack.addWidget(self.pages[key])
        self.nav.currentRowChanged.connect(self._page_changed)
        central = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(central)
        layout.addWidget(self.nav)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        bar = self.addToolBar("Project")
        bar.setMovable(False)
        for text, slot, key in (("New", self.new_project, QtGui.QKeySequence.New),
                                ("Open…", self.ask_open_project, QtGui.QKeySequence.Open),
                                ("Save", self.save, QtGui.QKeySequence.Save)):
            action = QtGui.QAction(text, self)
            action.setShortcut(key)
            action.triggered.connect(slot)
            bar.addAction(action)
        self.project_label = QtWidgets.QLabel("")
        self.statusBar().addPermanentWidget(self.project_label)
        self.nav.setCurrentRow(0)

    # -- Project --------------------------------------------------------------------------------------------------

    def new_project(self):
        if not self._maybe_save():
            return
        self.project = None
        self.pages["setup"].load(SurveyConfig(data_dir="", unit=3, calibration="Texas_2018"), "")
        self.pages["setup"].calibration.setCurrentIndex(-1)
        self._update_label()
        self.show_page("setup")

    def ask_open_project(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Open a project (its output folder)")
        if folder:
            self.open_project(folder)

    def open_project(self, folder):
        if not os.path.exists(os.path.join(folder, "config.json")):
            error_dialog(self, "Not a project", f"{folder} has no config.json")
            return
        if not self._maybe_save():
            return
        project = Project.open(folder)
        if not project.data_found:
            QtWidgets.QMessageBox.information(self, "Data folder not found",
                                              f"The data folder {project.config.data_dir} doesn't exist. "
                                              "Pick where the data is now.")
            data = QtWidgets.QFileDialog.getExistingDirectory(self, "Data folder")
            if not data:
                return
            project.config.data_dir = data
            project.save_config()
        self.set_project(project)
        if project.has_results:
            self.show_page("process")
            self.pages["process"].start(load_only=True)
        else:
            self.show_page("setup")

    def set_project(self, project):
        self.project = project
        self.pages["setup"].load(project.config, project.output_dir)
        self._update_label()
        self.results_changed()

    def results_changed(self):
        for key in ("review", "results"):
            self.pages[key].refresh()
        self._update_label()

    def results_changed_quietly(self):
        """After a review decision: the review page updates itself, the results page is refreshed."""
        self.pages["results"].refresh()
        self._update_label()

    def save(self):
        if self.project is None:
            return
        try:
            self.project.save()
            self.status(f"Saved in {self.project.output_dir}")
        except Exception as err:
            error_dialog(self, "Couldn't save", str(err))
        self._update_label()

    def _maybe_save(self):
        if self.project is None or not self.project.unsaved:
            return True
        answer = QtWidgets.QMessageBox.question(
            self, "Unsaved results", "Save the results first? (Review decisions are already saved.)",
            QtWidgets.QMessageBox.Save | QtWidgets.QMessageBox.Discard | QtWidgets.QMessageBox.Cancel)
        if answer == QtWidgets.QMessageBox.Save:
            self.save()
        return answer != QtWidgets.QMessageBox.Cancel

    def _update_label(self):
        p = self.project
        text = "No project" if p is None else f"{p.config.name or os.path.basename(p.output_dir)}  ·  {p.output_dir}"
        if p is not None and p.unsaved:
            text += "  ·  results not saved"
        self.project_label.setText(text)
        self.setWindowTitle("BlueDrop" + ("" if p is None else f" — {p.config.name or os.path.basename(p.output_dir)}"))

    # -- Navigation -----------------------------------------------------------------------------------------------

    def show_page(self, key):
        self.nav.setCurrentRow([k for k, _ in self.PAGES].index(key))

    def _page_changed(self, row):
        self.stack.setCurrentIndex(row)
        page = self.stack.currentWidget()
        if hasattr(page, "refresh") and not isinstance(page, SetupPage):
            page.refresh()

    def status(self, text, ms=5000):
        self.statusBar().showMessage(text, ms)
        self._update_label()

    def set_busy(self, busy):
        self.nav.setEnabled(not busy)

    def closeEvent(self, event):
        if self._maybe_save():
            event.accept()
        else:
            event.ignore()


def main(argv=None):
    """Start the app; an optional argument opens a project (output folder) or sets up a data folder."""
    argv = sys.argv[1:] if argv is None else argv
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    app.setApplicationName("BlueDrop")
    window = MainWindow()
    window.show()
    if argv:
        path = argv[0]
        if os.path.exists(os.path.join(path, "config.json")):
            window.open_project(path)
        elif os.path.isdir(path):
            window.pages["setup"].data_dir.setText(path)
            window.pages["setup"]._suggest_output()
    return app.exec()
