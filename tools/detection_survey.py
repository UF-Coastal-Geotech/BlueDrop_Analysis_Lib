"""
Run drop detection and processing on every file in one or more survey folders and record what happened to each
file, so detection changes can be measured against the same data.

Each file is analyzed on its own so one crash doesn't stop the survey. Where a field log gives the number of drops
per file it's used as the expected count.

    python -m tools.detection_survey --out survey.csv

By default this runs the DesignSafe PRJ-2661 surveys in test_data/ (see test_data/PRJ-2661/SOURCE.md).
"""
import argparse
import contextlib
import io
import os
import re
import traceback
from dataclasses import dataclass

import numpy as np
import pandas as pd

from bluedrop.data_classes.pffpFile import pffpFile
from bluedrop.data_classes.pffpFolder import pffpDataFolder
from bluedrop.data_classes.exceptions import zeroLenError

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CALIBRATION_DIR = os.path.join(REPO_DIR, "calibration_factors", "BlueDrop_Calibration_Factors.xlsx")
SELECT_ACCEL = ["2g_accel", "18g_accel", "50g_accel", "250g_accel"]
PRJ_2661 = os.path.join(REPO_DIR, "test_data", "PRJ-2661")


@dataclass
class Survey:
    name: str
    folder: str
    pffp_id: int
    calibration_date: str
    # Field log and the sheet with one row per drop, None when there's no per drop log
    field_log: str = None
    log_sheet: str = None


def prj_2661_surveys():
    def raw(river, folder):
        return os.path.join(PRJ_2661, river, "Field measurements", "Raw data", "Bluedrop", folder)

    def log(river, name):
        return os.path.join(PRJ_2661, river, "Field measurements", name)

    brazos = log("Brazos River", "Brazos River 19 July-field log.xlsx")
    colorado = log("Colorado River", "Colorado River 18 July-field log.xlsx")
    guadalupe = log("Guadalupe River", "Guadalupe River 16-17 July-field log.xlsx")
    return [
        Survey("brazos_bd3", raw("Brazos River", "BD 3 Brazos River July 19 bin files"), 3, "Texas_2018",
               brazos, "BlueDrop #3"),
        Survey("colorado_bd3", raw("Colorado River", "BD 3 Colorado River July 18 bin files"), 3, "Texas_2018",
               colorado, "BlueDrop #3"),
        Survey("guadalupe_bd3_jul16", raw("Guadalupe River", "BD 3 Guadalupe July 16 bin files"), 3, "Texas_2018",
               guadalupe, "BlueDrop #3"),
        Survey("guadalupe_bd3_jul17", raw("Guadalupe River", "BD 3 Guadalupe July 17 bin files"), 3, "Texas_2018",
               guadalupe, "BlueDrop #3"),
        # The BlueDrop 2 logs only give the first and last file of a deployment, not drops per file
        Survey("colorado_bd2", raw("Colorado River", "BD 2 Colorado River July 18 bin files"), 2, "Texas_2018"),
        Survey("guadalupe_bd2", raw("Guadalupe River", "BD 2 Guadalupe July 16 bin files"), 2, "Texas_2018"),
    ]


def expected_drops(survey):
    """
    Number of logged drops per file name from the field log, e.g. {"bLog059E.bin": 4}.
    """
    if survey.field_log is None:
        return {}
    df = pd.read_excel(survey.field_log, sheet_name=survey.log_sheet)
    col = [c for c in df.columns if c.lower().startswith("data file")][0]
    counts = {}
    for value in df[col].dropna():
        match = re.search(r"blog([0-9a-f]{4})", str(value), re.I)
        if match:
            name = f"bLog{match.group(1).upper()}.bin"
            counts[name] = counts.get(name, 0) + 1
    return counts


def classify_messages(text):
    """
    Short reasons from the warnings the library prints.
    """
    reasons = []
    if "Number of predicted drops should match" in text:
        reasons.append("accel/pressure drop count mismatch")
    if "Multiple acceleration evaluated to the same pore pressure" in text:
        reasons.append("several accel peaks for one pressure drop")
    for criteria in re.findall(r"Criteria not met: (.*)", text):
        reasons.append(f"processing: {criteria.strip()}")
    return reasons


def raw_counter(path):
    """
    First and last value of the sample counter column, used to find which files are back to back.
    """
    b = np.fromfile(path, np.uint8)
    n = (b.size // 30) * 30
    if n == 0:
        return np.nan, np.nan, 0
    first = int.from_bytes(b[0:3].tobytes(), "big", signed=True)
    last = int.from_bytes(b[n - 30:n - 27].tobytes(), "big", signed=True)
    return first, last, n // 30


def survey_file(path, calibration_params):
    row = {"file": os.path.basename(path), "size": os.path.getsize(path)}
    row["count_first"], row["count_last"], row["rows"] = raw_counter(path)
    file = pffpFile(path, calibration_params)
    log = io.StringIO()
    stage = "analyze"
    try:
        with contextlib.redirect_stdout(log):
            file.analyze_file(use_pore_pressure=True, store_df=True, select_accel=SELECT_ACCEL)
            row["max_accel_g"] = float(np.nanmax(file.concat_accel))
            row["max_pressure_kpa"] = float(np.nanmax(file.df["pore_pressure"]))
            row["detected_drops"] = len(file.drops)
            row["funky"] = bool(file.funky)
            if not file.check_drop_in_file():
                row["outcome"] = "no_drop"
            elif file.funky:
                row["outcome"] = "funky_detect"
            else:
                stage = "process"
                try:
                    file.process_drops()
                    row["outcome"] = "drop"
                except zeroLenError:
                    row["outcome"] = "funky_process"
                row["processed_drops"] = sum(bool(d.processed) for d in file.drops)
    except Exception as err:
        row["outcome"] = f"crash_{stage}"
        frame = traceback.extract_tb(err.__traceback__)[-1]
        row["error"] = f"{type(err).__name__}: {err} ({os.path.basename(frame.filename)}:{frame.lineno})"
    row["reasons"] = "; ".join(classify_messages(log.getvalue()))
    return row


def run_survey(survey):
    folder = pffpDataFolder(survey.folder, pffp_id=survey.pffp_id, calibration_factor_dir=CALIBRATION_DIR,
                            survey_name=survey.name)
    folder.read_calibration_excel_sheet()
    folder.get_sensor_calibration_params(survey.calibration_date)
    expected = expected_drops(survey)

    rows = []
    for name in sorted(f for f in os.listdir(survey.folder) if f.lower().endswith(".bin")):
        row = survey_file(os.path.join(survey.folder, name), folder.calibration_params)
        row["survey"] = survey.name
        if expected:
            row["expected_drops"] = expected.get(name, 0)
            row["logged"] = name in expected
        rows.append(row)
    return pd.DataFrame(rows)


def summarize(df):
    """
    Per survey outcome counts and, where there's a field log, how the detected drops compare.
    """
    out = df.pivot_table(index="survey", columns="outcome", values="file", aggfunc="count", fill_value=0)
    if "expected_drops" in df:
        logged = df[df["logged"] == True].copy()
        # Drops only count as found when the file was fully processed
        found = logged["detected_drops"].where(logged["outcome"] == "drop", 0).fillna(0)
        logged["found"] = found
        g = logged.groupby("survey")
        out["logged_files"] = g.size()
        out["logged_drops"] = g["expected_drops"].sum()
        out["files_count_correct"] = g.apply(lambda x: (x["found"] == x["expected_drops"]).sum())
        out["drops_found_capped"] = g.apply(lambda x: np.minimum(x["found"], x["expected_drops"]).sum())
        unlogged = df[df["logged"] == False]
        out["unlogged_files_with_drops"] = unlogged.groupby("survey")["outcome"].apply(lambda x: (x == "drop").sum())
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="detection_survey.csv", help="CSV with one row per file")
    parser.add_argument("--surveys", nargs="*", help="Only run these surveys")
    args = parser.parse_args()

    surveys = [s for s in prj_2661_surveys() if not args.surveys or s.name in args.surveys]
    results = []
    for survey in surveys:
        if not os.path.isdir(survey.folder):
            print(f"Skipping {survey.name}, folder not found")
            continue
        print(f"Running {survey.name}")
        results.append(run_survey(survey))
    df = pd.concat(results, ignore_index=True)
    df.to_csv(args.out, index=False)
    pd.set_option("display.width", 250)
    print(summarize(df).to_string())
    print(f"\nPer file results written to {args.out}")


if __name__ == "__main__":
    main()
