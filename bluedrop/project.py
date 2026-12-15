"""
A project: a survey's config, its output folder and its results, with review decisions that reprocess the file
they concern straight away. The GUI works through this class; it's just as usable from code:

    project = Project.new("data/May 22", "outputs/may22")     # identifies the calibration
    project.process(progress=print)                            # saves into the output folder
    for name in project.review_files():
        ...
    project.decide("bLog0054", 71902, "drop")                  # saved in config.json, file reprocessed
    project.save()

    project = Project.open("outputs/may22")                    # later: reuses the stored drop windows
    project.load_results()
"""
import json
import os
import warnings

import numpy as np

from bluedrop.config import SurveyConfig, file_key
from bluedrop.constants import SAMPLE_RATE_HZ
from bluedrop.io import best_calibration
from bluedrop.survey import DETECTIONS_FILE, REVIEW_FIELDS, RESULT_FILE, Survey, SurveyResult, _unchanged


class Project:
    """
    Parameters
    ----------
    config : SurveyConfig
    output_dir : str
        Where config.json and the results are saved. Nothing is written to the data folder.
    """

    def __init__(self, config, output_dir):
        self.config = config
        self.output_dir = output_dir
        self.result = None
        self.unsaved = False            # results changed since the last save
        self.notes = []                 # what differs between loaded results and now (`load_results`)
        self._survey = None

    # -- Creating and opening -------------------------------------------------------------------------------------

    @classmethod
    def new(cls, data_dir, output_dir, unit=None, calibration=None, **settings):
        """
        A project for a data folder. Without `unit` and `calibration` the best fitting calibration is used
        (`best_calibration`, which warns when it doesn't fit). `settings` are SurveyConfig fields.
        """
        if (unit is None) != (calibration is None):
            raise ValueError("Give unit and calibration together, or neither")
        if unit is None:
            unit, calibration, _, _ = best_calibration(data_dir)
        project = cls(SurveyConfig(data_dir=data_dir, unit=unit, calibration=calibration, **settings), output_dir)
        project.save_config()
        return project

    @classmethod
    def open(cls, output_dir, data_dir=None):
        """
        A saved project (an output folder with config.json). `data_dir` replaces the config's data folder, e.g.
        when the data moved; `data_found` says whether it exists.
        """
        config = SurveyConfig.load(os.path.join(output_dir, "config.json"))
        if data_dir is not None:
            config.data_dir = data_dir
        return cls(config, output_dir)

    @property
    def data_found(self):
        return os.path.isdir(self.config.data_dir)

    @property
    def has_results(self):
        """True when the output folder has saved drop windows to reuse."""
        return os.path.exists(os.path.join(self.output_dir, DETECTIONS_FILE))

    def _reuse_sensor_check(self):
        """Use the sensor check saved with earlier results when the raw files are the same."""
        path = os.path.join(self.output_dir, RESULT_FILE)
        if os.path.exists(path) and self.config.check_sensors:
            with open(path) as f:
                info = json.load(f)
            saved = SurveyConfig.from_dict(info["config"])
            if (saved.unit, saved.calibration, saved.calibration_file) == \
                    (self.config.unit, self.config.calibration, self.config.calibration_file):
                self.survey.use_saved_sensor_check(info.get("sensor_check"), info.get("sensor_check_key"))

    @property
    def survey(self):
        if self._survey is None:
            self._survey = Survey(self.config)
        return self._survey

    def settings_changed(self):
        """Call after changing config settings (calibration, tip, ...) so the survey is rebuilt."""
        self._survey = None

    # -- Processing -----------------------------------------------------------------------------------------------

    def process(self, progress=None, workers=1, redetect=False, mp_context=None):
        """
        Process the survey and save the results. Stored drop windows in the output folder are reused (and the
        review decisions applied) unless `redetect`; so is the saved sensor check when the raw files are the same.
        """
        reuse = self.output_dir if self.has_results and not redetect else None
        self._reuse_sensor_check()
        self.result = self.survey.process(progress=progress, workers=workers, reuse=reuse, mp_context=mp_context)
        self.notes = []
        self.save()
        return self.result

    def load_results(self, progress=None, workers=1, mp_context=None):
        """
        The saved results of the project, without processing (`SurveyResult.load`). Files whose review decisions
        changed since the results were saved, and files whose raw data changed, are processed again. `notes`
        lists what else differs from when the results were made (library version, settings, new or missing
        files): process again to bring those in. Results saved before result.json existed are processed again
        from their stored drop windows.
        """
        if not self.has_results:
            raise FileNotFoundError(f"{self.output_dir} has no results yet; use process()")
        if not os.path.exists(os.path.join(self.output_dir, RESULT_FILE)):
            self.notes = ["Results saved by an older version of the library: processed again from the stored drop "
                          "windows. Save to open them without processing next time."]
            self.result = self.survey.process(progress=progress, workers=workers, reuse=self.output_dir,
                                              mp_context=mp_context)
            self.unsaved = True
            return self.result
        result = SurveyResult.load(self.output_dir, self.config)
        self.result = result
        info = result.saved
        self.notes = self._differences(info)
        self.survey.use_saved_sensor_check(info.get("sensor_check"), info.get("sensor_check_key"))
        if self.survey.sensor_check is None:
            self.survey.accelerometers = list(result.accelerometers)    # data folder changed: keep the saved ones
        redo = self._files_to_reprocess(SurveyConfig.from_dict(info["config"]))
        for i, (name, redetect) in enumerate(redo, start=1):
            self.reprocess_file(name, redetect=redetect)
            if progress is not None:
                progress(i, len(redo), name)
        if redo:
            self.notes.append(f"Processed {len(redo)} file(s) again: review decisions or raw data changed since the "
                              "results were saved.")
        self.unsaved = bool(redo)
        return self.result

    def _differences(self, info):
        """What differs between the saved results and now, other than review decisions."""
        from bluedrop import __version__
        notes = []
        if info.get("bluedrop_version") != __version__:
            notes.append(f"Results made with bluedrop {info.get('bluedrop_version')}, this is {__version__}: "
                         "process again to update them.")
        saved = SurveyConfig.from_dict(info["config"]).to_dict()
        current = self.config.to_dict()
        changed = [k for k in current if k not in REVIEW_FIELDS + ("data_dir", "bluedrop_version", "name")
                   and saved.get(k) != current[k]]
        if changed:
            notes.append(f"Settings changed since the results were made ({', '.join(changed)}): process again to "
                         "apply them.")
        if self.data_found:
            on_disk = {os.path.basename(p) for p in self.survey.files()}
            saved_files = {f.file for f in self.result.files}
            new, missing = on_disk - saved_files, saved_files - on_disk
            if new:
                notes.append(f"{len(new)} file(s) in the data folder aren't in the results: process again to add them.")
            if missing:
                notes.append(f"{len(missing)} file(s) of the results are no longer in the data folder.")
        else:
            notes.append(f"The data folder {self.config.data_dir} wasn't found: the results can be looked at, not "
                         "reviewed or processed.")
        return notes

    def _files_to_reprocess(self, saved_config):
        """(file, redetect) for files whose review decisions or raw data changed since the results were saved."""
        if not self.data_found:
            return []
        def entries(config, field):
            return {(getattr(e, "file", None), repr(e)) for e in getattr(config, field)}
        changed = set()
        for field in REVIEW_FIELDS:
            for name, _ in entries(saved_config, field) ^ entries(self.config, field):
                changed |= {f.file for f in self.result.files} if name is None else {file_key(name)}
        redo = {}
        for f in self.result.files:
            if f.detection is not None and os.path.exists(f.path) and not _unchanged(f.path, f.detection):
                redo[f.file] = True
            elif f.file in changed:
                redo.setdefault(f.file, False)
        return sorted(redo.items())

    def save_config(self):
        os.makedirs(self.output_dir, exist_ok=True)
        self.config.save(os.path.join(self.output_dir, "config.json"))

    def save(self):
        """Save the config and, when processed, the results (`SurveyResult.save`)."""
        self.save_config()
        if self.result is not None:
            self.result.save(self.output_dir)
            self.unsaved = False

    # -- Review ---------------------------------------------------------------------------------------------------

    def review_files(self):
        return [] if self.result is None else self.result.needs_review()

    def reprocess_file(self, name, redetect=False):
        """
        Process one file again (its stored drop windows, or detecting again with `redetect`, and the current
        decisions) and update the results.
        """
        self._need_result()
        old = self.result.file(name)
        task = next(t for t in self.survey.tasks([old.path]) if t[0] == old.path)
        new = self.survey.process_file(*task, stored_detection=None if redetect else old.detection)
        if new.detection is None:
            new.detection = old.detection
        files = self.result.files
        files[files.index(old)] = new
        self.result.check_pressure()
        self.unsaved = True
        return new

    def decide(self, file, peak, decision, release=None, impulse_start=None, impulse_end=None, note=""):
        """`SurveyConfig.decide`, saved, and the file reprocessed. Returns the file's new FileResult."""
        self.config.decide(file, peak, decision, release, impulse_start, impulse_end, note)
        return self._changed(file)

    def undecide(self, file, peak):
        self.config.undecide(file, peak)
        return self._changed(file)

    def mark_reviewed(self, file, note=""):
        self.config.mark_reviewed(file, note)
        return self._changed(file)

    def unmark_reviewed(self, file):
        self.config.unmark_reviewed(file)
        return self._changed(file)

    def _changed(self, file):
        self.save_config()
        return self.reprocess_file(file) if self.result is not None else None

    def _need_result(self):
        if self.result is None:
            raise RuntimeError("Process the project (or load its results) first")

    # -- Signals for plotting -------------------------------------------------------------------------------------

    def signals(self, name, context=True):
        """
        The stitched acceleration (g) and pore pressure (kPa) of a file, with the files recorded directly before
        and after it when `context`. `time` is in s from the start of the file (negative in the previous file),
        so sample indices of drop windows are `time * SAMPLE_RATE_HZ`. `file_start` / `file_end` (s) bound the
        file itself.
        """
        self._need_result()
        path = self.result.file(name).path
        path, previous, following = next(t for t in self.survey.tasks([path]) if t[0] == path)
        parts = [(p, self.survey._load(p)) for p in ((previous, path, following) if context else (path,)) if p]
        accel, pressure, start = [], [], None
        offset = 0
        for p, (_, sensors, stitched) in parts:
            if stitched is None:
                continue
            if p == path:
                start = offset
            accel.append(np.asarray(stitched, dtype=float))
            pressure.append(sensors["pore_pressure"].to_numpy(dtype=float))
            offset += len(stitched)
        if start is None:
            raise ValueError(f"{name} can't be read")
        accel, pressure = np.concatenate(accel), np.concatenate(pressure)
        time = (np.arange(len(accel)) - start) / SAMPLE_RATE_HZ
        length = len(self.survey._load(path)[2])
        return {"time": time, "accel": accel, "pressure": pressure, "file_start": 0.0,
                "file_end": length / SAMPLE_RATE_HZ}


def open_result(output_dir, progress=None, workers=1):
    """Shortcut: the SurveyResult of a saved project."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Project.open(output_dir).load_results(progress, workers)

