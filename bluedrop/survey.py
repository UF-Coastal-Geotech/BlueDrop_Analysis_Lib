"""
Processing a whole survey folder.

    import bluedrop as bd

    cfg = bd.SurveyConfig(data_dir="...", unit=3, calibration="Texas_2018", k_factors=[0.5, 1.0])
    result = bd.Survey(cfg).process()
    result.drops_table()          # one row per drop
    result.files_table()          # one row per file with its status and reasons
    result.needs_review()         # files to look at by hand
    result.save("outputs/brazos") # tables, per drop profiles, the config and the detections

    # Later: reuse the stored drop windows, only new or changed files are detected again
    result = bd.Survey(cfg).process(reuse="outputs/brazos")
"""

DETECTIONS_FILE = "detections.json"
RESULT_FILE = "result.json"
RESULT_FORMAT = 1
# Config fields that only affect single files (review): saved results stay valid for the other files
REVIEW_FIELDS = ("drop_decisions", "reviewed_files", "manual_drops", "drop_type_overrides")
# Sensor checks already made in this session, by calibration and files (`Survey.check_sensors`)
_SENSOR_CHECKS = {}
DETECTIONS_FORMAT = 1
from concurrent.futures import ProcessPoolExecutor, as_completed
import glob
import hashlib
import json
import multiprocessing
import os
import shutil
import warnings

import numpy as np
import pandas as pd

from bluedrop.config import SurveyConfig, file_key
from bluedrop.constants import GRAVITY, SAMPLE_RATE_HZ
from bluedrop.io import find_recordings, load_calibration, load_tip
from bluedrop.io.identify import check_sensors
from bluedrop.io.raw import UnreadableFileError
from bluedrop.detection.common import DropWindow
from bluedrop.pipeline import (NEEDS_REVIEW, DropResult, FileResult, file_identity, load_sensors, process_file,
                               stored_no_drop)
from bluedrop.processing.stitch import SENSOR_RANGES_G, stitch_accelerometers
from bluedrop.processing.bearing import bearing_table, rope_length


class Survey:
    """
    A survey folder and the settings to process it.

    Parameters
    ----------
    config : SurveyConfig
    """

    def __init__(self, config):
        self.config = config
        self.calibration = load_calibration(config.unit, config.calibration, config.calibration_file)
        self.tip = load_tip(config.unit, config.tip_type, config.tip_date, config.tip_file)
        # Accelerometers used for processing: the config's, minus those the sensor check leaves out
        self.accelerometers = list(config.accelerometers)
        self.sensor_check = None
        self.sensor_check_key = None

    def check_sensors(self):
        """
        Check the accelerometers against the calibration on the survey's files (once) and leave out of the
        stitched acceleration the ones that don't agree with it, with a warning. The 2g sensor, the reference of
        the checks, is never left out. Returns the check (`bluedrop.io.identify.check_sensors`).
        """
        if self.sensor_check is None:
            files, key = self._sensor_check_files()
            if key not in _SENSOR_CHECKS:
                _SENSOR_CHECKS[key] = check_sensors(files, self.calibration)
            self.sensor_check = _SENSOR_CHECKS[key]
            self.sensor_check_key = key
            dropped = [a for a in self.accelerometers if a in self.sensor_check["untrusted"] and a != "2g_accel"]
            if dropped:
                self.accelerometers = [a for a in self.accelerometers if a not in dropped]
                warnings.warn(f"{self.config.data_dir}: {', '.join(dropped)} left out of the stitched acceleration, "
                              f"they don't agree with calibration BD{self.config.unit} {self.config.calibration} "
                              f"({'; '.join(self.sensor_check['off'])}). Impacts beyond the "
                              f"{max(SENSOR_RANGES_G[a] for a in self.accelerometers):.0f} g sensor's range are clipped "
                              f"and put the file up for review. SurveyConfig(check_sensors=False) uses every "
                              f"configured sensor.", stacklevel=3)
        return self.sensor_check

    def _sensor_check_files(self):
        """
        The files the sensor check runs on, and a key of the check: the calibration and the files' names and
        sizes. The check runs on the folder's files, not only the selected ones: the fit belongs to the folder
        and the calibration, and a check on a few files would be unreliable.
        """
        pattern = os.path.join(self.config.data_dir, "**" if self.config.recursive else "", "*.[bB][iI][nN]")
        files = sorted(glob.glob(pattern, recursive=self.config.recursive)) or self.files()
        text = repr((self.calibration.unit, self.calibration.date, sorted(self.calibration.offsets.items()),
                     sorted(self.calibration.scales.items()),
                     [(os.path.relpath(f, self.config.data_dir), os.path.getsize(f)) for f in files]))
        return files, hashlib.sha1(text.encode()).hexdigest()

    def use_saved_sensor_check(self, check, key):
        """
        Use a sensor check saved with earlier results (result.json) instead of running it, when the calibration
        and the raw files' names and sizes are the same. Returns True when it was used.
        """
        if check is None or key is None or self.sensor_check is not None:
            return False
        if self._sensor_check_files()[1] != key:
            return False
        _SENSOR_CHECKS[key] = check
        self.check_sensors()
        return True

    @classmethod
    def load(cls, config_path):
        """Create a survey from a saved config.json."""
        return cls(SurveyConfig.load(config_path))

    def files(self):
        """Paths of the .bin files in the survey, sorted by name."""
        pattern = os.path.join(self.config.data_dir, "**" if self.config.recursive else "", "*.bin")
        paths = glob.glob(pattern, recursive=self.config.recursive)
        paths += glob.glob(pattern[:-3] + "BIN", recursive=self.config.recursive)
        if self.config.files:
            wanted = {file_key(f) for f in self.config.files}
            paths = [p for p in paths if os.path.basename(p) in wanted]
        return sorted(set(paths), key=lambda p: (os.path.basename(p).lower(), p))

    def recordings(self):
        """The survey's files grouped into recordings (runs of files written back to back)."""
        return find_recordings(self.files())

    def _load(self, path):
        """
        (RawFile, sensors, stitched acceleration) of a file, (None, None, None) if it can't be read. The last few
        files are kept: files are processed in recording order, so each one is also the next file's previous
        file and the previous file's next file, and is decoded once instead of three times.
        """
        cache = self.__dict__.setdefault("_cache", {})
        if path not in cache:
            try:
                raw, sensors = load_sensors(path, self.calibration)
                cache[path] = (raw, sensors, stitch_accelerometers(sensors, list(self.accelerometers)))
            except UnreadableFileError:
                cache[path] = (None, None, None)
            while len(cache) > 3:
                cache.pop(next(iter(cache)))
        return cache[path]

    def process_file(self, path, previous=None, following=None, stored_detection=None):
        """
        Process one file, including the bearing capacity of each processed drop. `previous` and `following`
        are the paths of the files recorded directly before and after it, used as context for drops that cross
        a file boundary. `stored_detection` is the file's detection record from an earlier run.
        """
        cfg = self.config
        if stored_detection is not None and not cfg.manual_drops_for(path) and not cfg.decisions_for(path):
            # A stored file without drops doesn't need to be read again
            result = stored_no_drop(path, stored_detection)
            if result is not None:
                return result
        loaded = [self._load(p) if p else (None, None, None) for p in (previous, following)]
        context = [x[2] for x in loaded]
        context_pressure = [None if x[1] is None else x[1]["pore_pressure"].to_numpy() for x in loaded]
        raw, sensors, accel = self._load(path)
        result = process_file(path, self.calibration, self.accelerometers, cfg.detection,
                              manual_drops=cfg.manual_drops_for(path), decisions=cfg.decisions_for(path),
                              reviewed_note=cfg.reviewed_note(path), previous=context[0], following=context[1],
                              previous_pressure=context_pressure[0], following_pressure=context_pressure[1],
                              max_integration_residual=cfg.max_integration_residual, pressure_cp=cfg.pressure_cp,
                              pressure_lag_s=cfg.pressure_lag_s, stored_detection=stored_detection,
                              loaded=None if raw is None else (raw, sensors, accel))
        for drop in result.drops:
            drop.drop_type, drop.drop_type_source = cfg.drop_type_for(result.file, drop.index, drop.medium)
            if not drop.processed:
                continue
            water = drop.drop_type == "water"
            rope = None
            if water and cfg.rope_drag_per_m:
                start = drop.water_entry if drop.medium == "air_then_water" and drop.water_entry is not None \
                    else drop.window.release
                rope = rope_length(drop.release, drop.impulse.index, start)
            drop.rope_length_at_impact = None if rope is None else float(rope[0])
            for area in cfg.area_types:
                drop.bearing[area] = bearing_table(
                    drop.impulse, self.tip, water, area, cfg.k_factors,
                    cfg.strain_rate_correction, cfg.ref_velocity, cfg.drag_coeff, cfg.rope_drag_per_m, rope)
        return result.drop_signals()

    def tasks(self, files=None):
        """
        (path, previous path, next path) for each file to process, in recording order. Neighbours are only set
        within a recording.
        """
        wanted = None
        if files is not None:
            wanted = {os.path.basename(f) for f in files} | {os.path.basename(f) + ".bin" for f in files}
        tasks = []
        for recording in self.recordings():
            for i, path in enumerate(recording):
                if wanted is not None and os.path.basename(path) not in wanted:
                    continue
                tasks.append((path, recording[i - 1] if i > 0 else None,
                              recording[i + 1] if i + 1 < len(recording) else None))
        return tasks

    def process(self, files=None, progress=None, workers=1, chunk_size=16, reuse=None, redetect=False,
                mp_context=None):
        """
        Process the survey.

        Parameters
        ----------
        files : list of str, optional
            Only process these files (names or paths), e.g. `result.needs_review()` after picking drops by hand.
            Their neighbours are still used as context.
        progress : callable, optional
            Called as progress(done, total, file_name) after each file (after each chunk with workers > 1).
        workers : int, optional
            Number of processes. 1 processes in this process; results are identical either way.
        chunk_size : int, optional
            Files per parallel task.
        reuse : str or SurveyResult, optional
            Detections of an earlier run: a folder written by `SurveyResult.save`, its detections.json, or a
            SurveyResult. Files that are unchanged (same size and sample counters) keep their stored drop windows
            and rejected peaks; integration, pressure, bearing capacity and status are recomputed with the current
            settings. New or changed files are detected. Hand picked drops (`add_manual_drop`) still win. A
            warning lists detection settings that differ from the stored ones.
        redetect : bool, optional
            Ignore `reuse` and detect every file again.
        mp_context : str, optional
            How worker processes start ("spawn", "fork", ...; default: the platform's). A GUI should use "spawn":
            forking a process that runs Qt can deadlock.

        Returns
        -------
        SurveyResult
        """
        if self.config.check_sensors:
            self.check_sensors()
        tasks = self.tasks(files)
        stored = {} if reuse is None or redetect else self._stored_detections(reuse)
        tasks = [(path, prev, nxt, stored.get(os.path.basename(path))) for path, prev, nxt in tasks]
        tasks = [(path, prev, nxt, record if record is not None and _unchanged(path, record) else None)
                 for path, prev, nxt, record in tasks]
        results = {}
        if workers == 1:
            for i, (path, prev, nxt, record) in enumerate(tasks, start=1):
                results[path] = self.process_file(path, prev, nxt, record)
                if progress is not None:
                    progress(i, len(tasks), os.path.basename(path))
        else:
            chunks = [tasks[i:i + chunk_size] for i in range(0, len(tasks), chunk_size)]
            # Workers use the checked accelerometers without checking again
            config = self.config.to_dict()
            config["accelerometers"], config["check_sensors"] = list(self.accelerometers), False
            done = 0
            context = multiprocessing.get_context(mp_context) if mp_context else None
            with ProcessPoolExecutor(max_workers=workers, mp_context=context) as pool:
                futures = [pool.submit(_process_chunk, config, chunk) for chunk in chunks]
                for future in as_completed(futures):
                    for result in future.result():
                        results[result.path] = result
                        done += 1
                    if progress is not None:
                        progress(done, len(tasks), result.file)
        ordered = [results[t[0]] for t in sorted(tasks, key=lambda t: (os.path.basename(t[0]).lower(), t[0]))]
        result = SurveyResult(self.config, ordered)
        result.accelerometers, result.sensor_check = list(self.accelerometers), self.sensor_check
        result.sensor_check_key = self.sensor_check_key
        result.check_pressure()
        return result

    def _stored_detections(self, reuse):
        """{file name: detection record} from `reuse`, warning about settings that differ from the current ones."""
        if isinstance(reuse, SurveyResult):
            data = reuse.detections()
        else:
            path = os.path.join(reuse, DETECTIONS_FILE) if os.path.isdir(reuse) else reuse
            with open(path) as f:
                data = json.load(f)
        if data.get("format", DETECTIONS_FORMAT) > DETECTIONS_FORMAT:
            raise ValueError(f"Detections format {data['format']} is newer than this library supports")
        current = detection_settings(self.config, self.accelerometers)
        differ = [k for k in current if k != "bluedrop_version" and data.get("settings", {}).get(k) != current[k]]
        if differ:
            warnings.warn(f"Reusing detections made with different settings ({', '.join(differ)}); "
                          f"use redetect=True to detect again", stacklevel=3)
        return data.get("files", {})

    def load_signals(self, file):
        """Reload the calibrated sensors (with Time in s) of a file, e.g. for plotting."""
        path = next(p for p in self.files() if os.path.basename(p) in (file, file + ".bin"))
        return load_sensors(path, self.calibration)[1]


def profile_path(output_dir, file, index):
    return os.path.join(output_dir, "drops", f"{os.path.splitext(file)[0]}_drop{index}.csv")


def _value(v):
    """A value read from a CSV: None for missing, Python scalars otherwise."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, np.generic):
        return v.item()
    return v


def _jsonable(value):
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


IMPULSE_COLUMNS = {"time_s": "Time", "accel_m_s2": "accel", "velocity_m_s": "velocity", "depth_m": "displacement"}
PRESSURE_COLUMNS = ["pressure_kpa", "pressure_corrected_kpa", "excess_pore_pressure_kpa"]
EVIDENCE_COLUMNS = {"tier": "tier", "reviewed": "reviewed", "score": "score", "dip_s": "dip_s",
                    "fall_depth_g": "fall_depth_g", "fall_low_s": "fall_low_s", "noise_g": "noise_g",
                    "impact_snr": "impact_snr", "fall_snr": "fall_snr",
                    "pressure_rate_before_impact_kpa_s": "pressure_rate_kpa_s",
                    "pressure_rate_error_kpa_s": "pressure_rate_error_kpa_s"}


def _load_drop(output_dir, file_result, r, evidence_by_peak, config):
    """A DropResult from a saved drops.csv row and its profile CSV."""
    v = {k: _value(x) for k, x in r.items()}
    as_int = lambda x: None if x is None else int(x)  # noqa: E731
    window = DropWindow(peak=int(v["peak_index"]), release=as_int(v.get("release_index")),
                        impulse_start=as_int(v.get("impulse_start_index")),
                        impulse_end=as_int(v.get("impulse_end_index")),
                        problems=[p for p in str(v.get("problems") or "").split("; ") if p],
                        manual=bool(v.get("manual")))
    evidence = dict(evidence_by_peak.get(window.peak) or {})
    for column, key in EVIDENCE_COLUMNS.items():
        if column in v and (v[column] is not None or key in ("tier", "reviewed")):
            evidence[key] = v[column]
    if not evidence.get("reviewed"):
        evidence.pop("reviewed", None)
    drop = DropResult(file=file_result.file, index=int(v["drop"]), window=window, medium=v.get("medium"),
                      air_fraction=v.get("air_fraction"), drop_type=v.get("drop_type"),
                      drop_type_source=v.get("drop_type_source"),
                      integration_residual=v.get("integration_residual_m_s"), rejected=v.get("rejected"),
                      evidence=evidence or None, pressure_response=v.get("pressure_response"))
    drop.rope_length_at_impact = v.get("rope_length_at_impact_m")
    if v.get("processed"):
        profile = pd.read_csv(profile_path(output_dir, file_result.file, drop.index), index_col="sample")
        profile.index.name = None
        drop.impulse = profile[list(IMPULSE_COLUMNS)].rename(columns=IMPULSE_COLUMNS)
        for area in config.area_types:
            columns = [c for c in profile if c.endswith(f"_{area}") or c.startswith(f"qsbc_{area[:4]}_")]
            if columns:
                drop.bearing[area] = profile[columns]
        if all(c in profile for c in PRESSURE_COLUMNS):
            drop.pressure = profile[PRESSURE_COLUMNS]
    return drop


def _process_chunk(config, tasks):
    """Worker for parallel processing: process consecutive files of a survey."""
    survey = Survey(SurveyConfig.from_dict(config))
    return [survey.process_file(path, prev, nxt, record) for path, prev, nxt, record in tasks]


def detection_settings(config, accelerometers=None):
    """Settings the detection depends on, stored with the detections."""
    from bluedrop import __version__
    return {"unit": config.unit, "calibration": config.calibration, "calibration_file": config.calibration_file,
            "accelerometers": list(accelerometers or config.accelerometers), "detection": config.detection_dict(),
            "bluedrop_version": __version__}


def _unchanged(path, record):
    return all(record.get(k) == v for k, v in file_identity(path).items())


def summary_stats(prefix, values, depth, decel, out):
    """
    Max, value at max deceleration, median over the loading phase (until max depth) and depth of the max.
    Values in Pa are reported in kPa.
    """
    loading = slice(0, int(np.nanargmax(depth)) + 1)
    i_max = int(np.nanargmax(values))
    out[f"{prefix}_max_kpa"] = values[i_max] / 1e3
    out[f"{prefix}_depth_of_max_m"] = depth[i_max]
    out[f"{prefix}_at_max_decel_kpa"] = values[int(np.nanargmax(decel))] / 1e3
    out[f"{prefix}_median_kpa"] = np.nanmedian(values[loading]) / 1e3


class SurveyResult:
    """
    Results of processing a survey: one FileResult per file.
    """

    def __init__(self, config, files):
        self.config = config
        self.files = files
        self.accelerometers = list(config.accelerometers)      # used for processing (see Survey.check_sensors)
        self.sensor_check = None
        self.sensor_check_key = None
        self.saved = None          # result.json of loaded results (`load`)
        self.pressure_ok = None
        self.median_pressure_response = None

    def file(self, name):
        name = os.path.basename(name)
        for f in self.files:
            if f.file in (name, name + ".bin"):
                return f
        raise KeyError(name)

    def drop(self, file, index):
        """The DropResult of drop `index` (1 based) in `file`."""
        for d in self.file(file).drops:
            if d.index == index:
                return d
        raise KeyError(f"{file} has no drop {index}")

    def check_pressure(self, min_drops=5):
        """
        Judge the pore pressure of the survey from the median pressure response of its drops
        (`processing.pressure.pressure_response`: corrected rise during the fall in water over the hydrostatic
        change, ~1 when the sensor follows). Below `config.min_pressure_response` the sensor didn't follow the
        falls (slow or clogged filter, or a pressure calibration that doesn't fit): the corrected and excess pore
        pressure of every drop are removed and a warning is given. Sets `pressure_ok` (None with fewer than
        `min_drops` drops to judge from) and `median_pressure_response`.
        """
        responses = [d.pressure_response for f in self.files for d in f.drops if d.pressure_response is not None]
        self.median_pressure_response = float(np.median(responses)) if responses else None
        threshold = self.config.min_pressure_response
        if len(responses) < min_drops or threshold is None:
            self.pressure_ok = None
            return self.pressure_ok
        self.pressure_ok = self.median_pressure_response >= threshold
        if not self.pressure_ok:
            for f in self.files:
                for d in f.drops:
                    if d.pressure is not None:
                        d.pressure[["pressure_corrected_kpa", "excess_pore_pressure_kpa"]] = np.nan
            warnings.warn(f"The pore pressure rose a median {self.median_pressure_response:.2f} of the hydrostatic "
                          f"change during {len(responses)} falls through water (about 1 expected): the sensor didn't "
                          f"follow the falls (slow or clogged filter, or the pressure calibration doesn't fit). "
                          f"Corrected and excess pore pressure are left out.", stacklevel=3)
        return self.pressure_ok

    def detections(self):
        """
        Detection records of the files (windows, rejected peaks, detection reasons) with the settings they were
        made with, as saved to detections.json. Files with hand picked drops or that couldn't be read aren't
        included.
        """
        files = {}
        for f in self.files:
            if f.detection is not None:
                files[f.file] = f.detection
        return {"format": DETECTIONS_FORMAT, "settings": detection_settings(self.config, self.accelerometers),
                "files": files}

    def needs_review(self):
        """Names of the files that need to be looked at by hand."""
        return [f.file for f in self.files if f.status == NEEDS_REVIEW]

    def files_table(self):
        """One row per file: status, reasons, number of drops found and processed."""
        return pd.DataFrame([{"file": f.file, "status": f.status, "drops": len(f.drops),
                              "processed_drops": sum(d.processed for d in f.drops), "samples": f.num_samples,
                              "max_accel_g": f.max_accel_g, "max_pressure_kpa": f.max_pressure_kpa,
                              "reasons": "; ".join(f.reasons), "detection": f.detection_source, "path": f.path}
                             for f in self.files])

    def drops_table(self):
        """
        One row per drop with its window, drop type, impact values and bearing capacity summaries.

        Bearing summaries per area type and column: max, value at max deceleration, median over the loading
        phase and depth of the max. Note the max is often at the first impulse samples (see the manual).
        """
        rows = []
        for f in self.files:
            for d in f.drops:
                w = d.window
                row = {"file": f.file, "drop": d.index, "file_status": f.status, "processed": d.processed,
                       "manual": w.manual, "rejected": d.rejected, "tier": (d.evidence or {}).get("tier"),
                       "reviewed": (d.evidence or {}).get("reviewed"),
                       "score": (d.evidence or {}).get("score"), "dip_s": (d.evidence or {}).get("dip_s"),
                       "fall_depth_g": (d.evidence or {}).get("fall_depth_g"),
                       "fall_low_s": (d.evidence or {}).get("fall_low_s"),
                       "noise_g": (d.evidence or {}).get("noise_g"), "impact_snr": (d.evidence or {}).get("impact_snr"),
                       "fall_snr": (d.evidence or {}).get("fall_snr"),
                    "pressure_rate_before_impact_kpa_s": (d.evidence or {}).get("pressure_rate_kpa_s"),
                    "pressure_rate_error_kpa_s": (d.evidence or {}).get("pressure_rate_error_kpa_s"),
                    "medium": d.medium, "air_fraction": d.air_fraction, "drop_type": d.drop_type,
                    "drop_type_source": d.drop_type_source,
                       "drag_coeff": self.config.drag_coeff,
                       "rope_length_at_impact_m": getattr(d, "rope_length_at_impact", None),
                       "drag_coeff_at_impact": None if getattr(d, "rope_length_at_impact", None) is None else
                       self.config.drag_coeff + self.config.rope_drag_per_m * d.rope_length_at_impact,
                       "release_index": w.release, "impulse_start_index": w.impulse_start,
                       "impulse_end_index": w.impulse_end, "peak_index": w.peak,
                       "spans_files": d.spans_files(f.num_samples), "problems": "; ".join(w.problems)}
                if d.processed:
                    imp = d.impulse
                    depth = imp["displacement"].to_numpy()
                    decel_g = imp["accel"].to_numpy() / GRAVITY + 1
                    row.update({"impact_time_s": w.impulse_start / SAMPLE_RATE_HZ,
                                "fall_time_s": (w.impulse_start - w.release) / SAMPLE_RATE_HZ,
                                "impulse_duration_s": (w.impulse_end - w.impulse_start) / SAMPLE_RATE_HZ,
                                "impact_velocity_m_s": imp["velocity"].iloc[0],
                                "max_decel_g": np.nanmax(decel_g),
                                "penetration_depth_m": np.nanmax(depth),
                                "integration_residual_m_s": d.integration_residual})
                    if d.pressure is not None:
                        p = d.pressure.loc[w.impulse_start:w.impulse_end - 1]
                        row["pressure_response"] = d.pressure_response
                        row["pressure_at_impact_corrected_kpa"] = d.pressure["pressure_corrected_kpa"].get(w.impulse_start)
                        excess = p["excess_pore_pressure_kpa"]
                        row["max_excess_pore_pressure_kpa"] = excess.max() if excess.notna().any() else np.nan
                    for area, table in d.bearing.items():
                        for col in table.columns:
                            if col.startswith(("qDyn", "qsbc")):
                                summary_stats(col, table[col].to_numpy(), depth, decel_g, row)
                rows.append(row)
        return pd.DataFrame(rows)

    def drop_profile(self, file, index):
        """Impulse profile of one drop with the bearing columns of every area type, indexed by sample."""
        d = self.drop(file, index)
        if not d.processed:
            raise ValueError(f"Drop {index} in {file} wasn't processed")
        tables = [d.impulse.rename(columns={"accel": "accel_m_s2", "velocity": "velocity_m_s",
                                            "displacement": "depth_m", "Time": "time_s"})]
        tables += [t.drop(columns=[c for c in t.columns if c in tables[0].columns]) for t in d.bearing.values()]
        if d.pressure is not None:
            tables.append(d.pressure.reindex(d.impulse.index))
        return pd.concat(tables, axis=1)

    def save(self, output_dir):
        """
        Save config.json, files.csv, drops.csv, detections.json (the drop windows of every file, with and
        without drops, for `Survey.process(reuse=...)`), result.json (what the results were made with, for
        `load`) and one profile CSV per processed drop in `drops/`. Nothing is written to the data folder.
        """
        from bluedrop import __version__
        os.makedirs(os.path.join(output_dir, "drops"), exist_ok=True)
        self.config.save(os.path.join(output_dir, "config.json"))
        info = {"format": RESULT_FORMAT, "bluedrop_version": __version__, "config": self.config.to_dict(),
                "accelerometers": list(self.accelerometers), "sensor_check": _jsonable(self.sensor_check),
                "sensor_check_key": self.sensor_check_key, "pressure_ok": self.pressure_ok,
                "median_pressure_response": self.median_pressure_response}
        with open(os.path.join(output_dir, RESULT_FILE), "w") as f:
            json.dump(info, f, indent=1)
        stale = glob.glob(os.path.join(output_dir, "drops", "*.csv"))
        with open(os.path.join(output_dir, DETECTIONS_FILE), "w") as f:
            json.dump(self.detections(), f, indent=1)
        self.files_table().to_csv(os.path.join(output_dir, "files.csv"), index=False)
        self.drops_table().to_csv(os.path.join(output_dir, "drops.csv"), index=False)
        written = set()
        for f in self.files:
            for d in f.drops:
                if d.processed:
                    path = profile_path(output_dir, f.file, d.index)
                    self.drop_profile(f.file, d.index).to_csv(path, index_label="sample")
                    written.add(os.path.abspath(path))
        for path in stale:          # profiles of drops that are no longer processed
            if os.path.abspath(path) not in written:
                os.remove(path)
        return output_dir

    @classmethod
    def load(cls, output_dir, config=None):
        """
        Saved results (`save`) without processing: files, drops, drop windows, candidates and the profiles of the
        processed drops, as they were saved. `config` (default: the saved config.json) replaces the config,
        e.g. with another data folder or newer review decisions; the results aren't changed by it (see
        `bluedrop.Project.load_results`, which processes the files whose decisions changed). `saved` holds
        result.json: the library version and config the results were made with.
        """
        with open(os.path.join(output_dir, RESULT_FILE)) as f:
            info = json.load(f)
        if info.get("format", RESULT_FORMAT) > RESULT_FORMAT:
            raise ValueError(f"Results format {info['format']} is newer than this library supports")
        saved_config = SurveyConfig.from_dict(info["config"])
        config = saved_config if config is None else config
        with open(os.path.join(output_dir, DETECTIONS_FILE)) as f:
            detections = json.load(f).get("files", {})
        files_table = pd.read_csv(os.path.join(output_dir, "files.csv"), keep_default_na=False,
                                  na_values=[""])
        drops = pd.read_csv(os.path.join(output_dir, "drops.csv")) \
            if os.path.getsize(os.path.join(output_dir, "drops.csv")) > 1 else pd.DataFrame()
        by_file = {name: rows for name, rows in drops.groupby("file", sort=False)} if len(drops) else {}
        files = []
        for row in files_table.itertuples(index=False):
            path = row.path
            if not os.path.exists(path):           # the data folder moved
                path = os.path.join(config.data_dir, os.path.relpath(row.path, saved_config.data_dir))
            record = detections.get(row.file)
            f = FileResult(file=row.file, path=path, status=row.status,
                           reasons=[r for r in str(_value(row.reasons) or "").split("; ") if r],
                           num_samples=int(row.samples), max_accel_g=_value(row.max_accel_g),
                           max_pressure_kpa=_value(row.max_pressure_kpa), detection=record,
                           detection_source="saved")
            evidence_by_peak = {d["peak"]: d.get("evidence") for d in (record or {}).get("drops", [])}
            for r in (by_file.get(row.file).to_dict("records") if row.file in by_file else []):
                f.drops.append(_load_drop(output_dir, f, r, evidence_by_peak, config))
            files.append(f)
        result = cls(config, files)
        result.accelerometers = info.get("accelerometers", list(config.accelerometers))
        result.sensor_check = info.get("sensor_check")
        result.sensor_check_key = info.get("sensor_check_key")
        result.pressure_ok = info.get("pressure_ok")
        result.median_pressure_response = info.get("median_pressure_response")
        result.saved = info
        return result

    def export_review_folder(self, folder):
        """Copy the files that need review into `folder` (the data folder isn't changed)."""
        os.makedirs(folder, exist_ok=True)
        for f in self.files:
            if f.status == NEEDS_REVIEW:
                shutil.copy2(f.path, folder)
        return folder
