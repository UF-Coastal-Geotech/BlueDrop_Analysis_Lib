"""
Process every survey folder under a directory: one folder at a time, with a line of progress per folder, the
results of each folder saved as soon as it's done, and a summary that lets an interrupted run continue.

    import bluedrop as bd
    summary = bd.process_tree("test_data/VT-14098790-Kiptoo", "outputs/kiptoo", workers=8)

    bluedrop process-tree test_data/VT-14098790-Kiptoo --out outputs/kiptoo --workers 8

Each folder with .bin files becomes a survey. Its calibration is identified (`best_calibration`) unless one is given;
a calibration that doesn't fit is used anyway and its verdict recorded. The results go to
<out_dir>/<folder relative to root>/ (`SurveyResult.save`: tables, drop profiles, detections.json) and one row per
folder to <out_dir>/summary.csv. Folders already in the summary are skipped, so running again continues where an
interrupted run stopped; `redo=True` processes everything again. A folder that fails is recorded with its error and
the run goes on.
"""
import csv
import os
import time
import traceback
import warnings

import pandas as pd

from bluedrop.config import SurveyConfig
from bluedrop.io.identify import best_calibration
from bluedrop.pipeline import NEEDS_REVIEW
from bluedrop.survey import Survey

SUMMARY_FILE = "summary.csv"
SUMMARY_FIELDS = ["folder", "files", "unit", "calibration", "calibration_verdict", "calibration_off",
                  "sensors_left_out", "drops", "possible_drops", "review_files", "pressure_ok",
                  "pressure_response", "seconds", "error"]


def survey_folders(root):
    """Folders under `root` (and `root` itself) that contain .bin files, sorted."""
    found = []
    for path, _, names in os.walk(root):
        if any(n.lower().endswith(".bin") for n in names):
            found.append(path)
    return sorted(found)


def read_summary(out_dir):
    """The summary of an earlier run as a DataFrame (empty when there's none)."""
    path = os.path.join(out_dir, SUMMARY_FILE)
    return pd.read_csv(path) if os.path.exists(path) else pd.DataFrame(columns=SUMMARY_FIELDS)


def process_folder(folder, out_dir, unit=None, calibration=None, workers=1, **config):
    """
    Process one folder and save its results to `out_dir`. Returns the summary row (see `SUMMARY_FIELDS`).
    `config` holds further SurveyConfig settings.
    """
    start = time.perf_counter()
    row = {"folder": folder, "files": sum(n.lower().endswith(".bin") for n in os.listdir(folder))}
    try:
        if unit is None or calibration is None:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                unit, calibration, fit, table = best_calibration(folder)
            row.update(calibration_verdict=fit, calibration_off=table.iloc[0]["sensors_off"])
        else:
            row["calibration_verdict"] = "given"
        row.update(unit=unit, calibration=calibration)
        cfg = SurveyConfig(data_dir=folder, unit=unit, calibration=calibration, **config)
        with warnings.catch_warnings():
            # Sensors left out and the pressure verdict are in the summary row and the progress line
            warnings.simplefilter("ignore")
            result = Survey(cfg).process(workers=workers)
        result.save(out_dir)
        drops = result.drops_table()
        row.update(sensors_left_out=", ".join(a for a in cfg.accelerometers if a not in result.accelerometers),
                   drops=int(drops["processed"].sum()) if len(drops) else 0,
                   possible_drops=int((drops["tier"] == "possible").sum()) if "tier" in drops else 0,
                   review_files=int((result.files_table()["status"] == NEEDS_REVIEW).sum()),
                   pressure_ok=result.pressure_ok, pressure_response=result.median_pressure_response)
    except Exception as err:            # one folder failing doesn't stop the run
        row["error"] = f"{type(err).__name__}: {err}"
        os.makedirs(out_dir, exist_ok=True)
        with open(os.path.join(out_dir, "error.txt"), "w") as f:
            f.write(traceback.format_exc())
    row["seconds"] = round(time.perf_counter() - start, 1)
    return row


def process_tree(root, out_dir, unit=None, calibration=None, workers=1, redo=False, progress=print, **config):
    """
    Process every survey folder under `root` (see the module docstring).

    Parameters
    ----------
    root : str
    out_dir : str
        Results go to <out_dir>/<folder relative to root>/, the summary to <out_dir>/summary.csv.
    unit, calibration : optional
        Use this calibration for every folder instead of identifying each folder's.
    workers : int
        Processes per survey.
    redo : bool
        Process folders that are already in the summary again.
    progress : callable or None
        Called with one line of text per folder.
    config
        Further SurveyConfig settings, e.g. k_factors=[0.5, 1.0].

    Returns
    -------
    pandas.DataFrame
        The summary, one row per folder.
    """
    os.makedirs(out_dir, exist_ok=True)
    summary_path = os.path.join(out_dir, SUMMARY_FILE)
    done = set() if redo else set(read_summary(out_dir)["folder"].astype(str))
    if redo and os.path.exists(summary_path):
        os.remove(summary_path)
    folders = survey_folders(root)
    todo = [f for f in folders if os.path.relpath(f, root) not in done]
    if progress:
        progress(f"{len(folders)} survey folders under {root}: {len(folders) - len(todo)} done, {len(todo)} to do")
    for i, folder in enumerate(todo, start=1):
        rel = os.path.relpath(folder, root)
        row = process_folder(folder, os.path.join(out_dir, rel), unit, calibration, workers, **config)
        row["folder"] = rel
        new = not os.path.exists(summary_path)
        with open(summary_path, "a", newline="") as f:
            writer = csv.DictWriter(f, SUMMARY_FIELDS, extrasaction="ignore")
            if new:
                writer.writeheader()
            writer.writerow(row)
        if progress:
            if row.get("error"):
                text = f"ERROR {row['error'][:120]}"
            else:
                calib = f"BD{row['unit']} {row['calibration']}"
                if row["calibration_verdict"] not in ("fits", "given"):
                    calib += f" ({row['calibration_verdict']}: {row.get('calibration_off') or '-'})"
                pressure = {True: "ok", False: "not following", None: "-"}[row["pressure_ok"]]
                left = f", left out {row['sensors_left_out']}" if row.get("sensors_left_out") else ""
                text = (f"{calib}{left}: {row['drops']} drops ({row['possible_drops']} possible), "
                        f"{row['review_files']} files for review, pressure {pressure}")
            progress(f"{time.strftime('%H:%M:%S')} [{len(folders) - len(todo) + i}/{len(folders)}] "
                     f"{rel[-60:]}  {row['files']} files, {row['seconds']:.0f} s  {text}")
    return read_summary(out_dir)
