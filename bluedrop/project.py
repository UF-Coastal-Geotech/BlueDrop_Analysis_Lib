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
import os
import warnings

import numpy as np

from bluedrop.config import SurveyConfig
from bluedrop.constants import SAMPLE_RATE_HZ
from bluedrop.io import best_calibration
from bluedrop.survey import DETECTIONS_FILE, Survey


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
        review decisions applied) unless `redetect`.
        """
        reuse = self.output_dir if self.has_results and not redetect else None
        self.result = self.survey.process(progress=progress, workers=workers, reuse=reuse, mp_context=mp_context)
        self.save()
        return self.result

    def load_results(self, progress=None, workers=1, mp_context=None):
        """The results of a saved project: processed again from its stored drop windows (no detection)."""
        if not self.has_results:
            raise FileNotFoundError(f"{self.output_dir} has no results yet; use process()")
        reuse = self.output_dir
        self.result = self.survey.process(progress=progress, workers=workers, reuse=reuse, mp_context=mp_context)
        return self.result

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

    def reprocess_file(self, name):
        """Process one file again (its stored drop windows and the current decisions) and update the results."""
        self._need_result()
        old = self.result.file(name)
        task = next(t for t in self.survey.tasks([old.path]) if t[0] == old.path)
        new = self.survey.process_file(*task, stored_detection=old.detection)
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

