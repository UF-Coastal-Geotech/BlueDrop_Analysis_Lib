"""
Run drop detection and processing on every file in one or more survey folders and record what happened to each
file, so detection changes can be measured against the same data.

Each file is analyzed on its own so one crash doesn't stop the survey. Where a field log gives the number of drops
per file it's used as the expected count.

    python -m tools.detection_survey --out survey.csv

By default this runs the DesignSafe PRJ-2661 surveys in test_data/ (see test_data/PRJ-2661/SOURCE.md).
"""
import argparse
import os
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.io import counter_range
from bluedrop.pipeline import PROCESSED

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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


def run_survey(survey, workers=1, detection=None):
    cfg = bd.SurveyConfig(data_dir=survey.folder, unit=survey.pffp_id, calibration=survey.calibration_date,
                          name=survey.name)
    if detection is not None:
        cfg.detection = detection
    result = bd.Survey(cfg).process(workers=workers)
    expected = expected_drops(survey)

    rows = []
    for f in result.files:
        first, last, _ = counter_range(f.path)
        row = {"survey": survey.name, "file": f.file, "size": os.path.getsize(f.path), "rows": f.num_samples,
               "count_first": first, "count_last": last, "status": f.status, "reasons": "; ".join(f.reasons),
               "max_accel_g": f.max_accel_g, "max_pressure_kpa": f.max_pressure_kpa,
               "detected_drops": len(f.drops), "processed_drops": sum(d.processed for d in f.drops),
               "spanning_drops": sum(d.spans_files(f.num_samples) for d in f.drops if d.processed)}
        if expected:
            row["expected_drops"] = expected.get(f.file, 0)
            row["logged"] = f.file in expected
        rows.append(row)
    return pd.DataFrame(rows)


def summarize(df):
    """
    Per survey outcome counts and, where there's a field log, how the detected drops compare.
    """
    out = df.pivot_table(index="survey", columns="status", values="file", aggfunc="count", fill_value=0)
    if "expected_drops" in df:
        logged = df[df["logged"] == True].copy()
        # Drops only count as found when the file was fully processed
        found = logged["processed_drops"].fillna(0)
        logged["found"] = found
        g = logged.groupby("survey")
        out["logged_files"] = g.size()
        out["logged_drops"] = g["expected_drops"].sum()
        out["files_count_correct"] = g.apply(lambda x: (x["found"] == x["expected_drops"]).sum())
        out["drops_found_capped"] = g.apply(lambda x: np.minimum(x["found"], x["expected_drops"]).sum())
        unlogged = df[df["logged"] == False]
        out["unlogged_files_with_drops"] = unlogged.groupby("survey")["status"].apply(lambda x: (x == PROCESSED).sum())
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", default="detection_survey.csv", help="CSV with one row per file")
    parser.add_argument("--surveys", nargs="*", help="Only run these surveys")
    parser.add_argument("--workers", type=int, default=1, help="Number of processes")
    args = parser.parse_args()

    surveys = [s for s in prj_2661_surveys() if not args.surveys or s.name in args.surveys]
    results = []
    for survey in surveys:
        if not os.path.isdir(survey.folder):
            print(f"Skipping {survey.name}, folder not found")
            continue
        print(f"Running {survey.name}")
        results.append(run_survey(survey, args.workers))
    df = pd.concat(results, ignore_index=True)
    df.to_csv(args.out, index=False)
    pd.set_option("display.width", 250)
    print(summarize(df).to_string())
    print(f"\nPer file results written to {args.out}")


if __name__ == "__main__":
    main()
