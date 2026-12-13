"""
Compare drop detectors on every dataset with a reference:

- PRJ-2661 BD3 surveys with field logs (drops per file)
- Jaber and Bilici field logs (`tools.field_log_check`)
- Mouth_1 (one drop per file)

The references aren't ground truth (see `tools.field_log_check`); the numbers say where to look, and the files
listed at the end should be checked in the signal before deciding which side is wrong.

    python -m tools.evaluate_detection            # legacy vs falls
"""
import argparse
import os
import time

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.detection.falls import FallDetectionConfig
from bluedrop.detection.legacy import LegacyDetectionConfig
from tools import field_log_check
from tools.detection_survey import expected_drops, prj_2661_surveys

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DETECTORS = {"legacy": LegacyDetectionConfig, "falls": FallDetectionConfig}


def prj_2661(detection, workers):
    """One row per file of the BD3 surveys with field logs: logged and processed drops, status."""
    rows = []
    for s in prj_2661_surveys():
        logged = expected_drops(s)
        if not logged:
            continue
        cfg = bd.SurveyConfig(data_dir=s.folder, unit=s.pffp_id, calibration=s.calibration_date, detection=detection)
        t = time.perf_counter()
        files = bd.Survey(cfg).process(workers=workers).files
        print(f"{time.strftime('%H:%M:%S')}  PRJ-2661 {s.name}: {len(files)} files in {time.perf_counter() - t:.0f} s", flush=True)
        for f in files:
            rows.append({"survey": s.name, "file": f.file, "status": f.status, "logged": logged.get(f.file, 0),
                         "processed": sum(d.processed for d in f.drops),
                         "possible": sum((d.evidence or {}).get("tier") == "possible" for d in f.drops),
                         "rejected": sum(bool(d.rejected) for d in f.drops)})
    return pd.DataFrame(rows)


def mouth_1(detection):
    cfg = bd.SurveyConfig(data_dir=os.path.join(REPO_DIR, "Mouth_1"), unit=3, calibration="Sequim_2021",
                          detection=detection)
    return [(f.file, f.status, sum(d.processed for d in f.drops)) for f in bd.Survey(cfg).process().files]


def summarize(name, detection, workers):
    out = {"detector": name}
    prj = prj_2661(detection, workers)
    logged = prj[prj.logged > 0]
    out["PRJ logged drops found"] = f"{int(np.minimum(logged.processed, logged.logged).sum())}/{int(logged.logged.sum())}"
    silent = prj[(prj.status != "needs_review") & (prj.processed < prj.logged)]
    out["PRJ silent misses"] = len(silent)
    out["PRJ review files"] = int((prj.status == "needs_review").sum())
    out["PRJ processed in unlogged files"] = int(prj[prj.logged == 0].processed.sum())
    out["PRJ possible drops (logged files / unlogged files)"] = \
        f"{int(prj[prj.logged > 0].possible.sum())} / {int(prj[prj.logged == 0].possible.sum())}"

    logs, pea = field_log_check.check_all(workers, detection)
    single = logs[(logs.logged != "range") & (logs.logged.astype(str) != "0") & (logs.status != "missing")]
    single_logged = single.logged.astype(int)
    out["logs drops found"] = f"{int(np.minimum(single.processed.fillna(0), single_logged).sum())}/{int(single_logged.sum())}"
    out["logs silent misses"] = int(((single.status != "needs_review") & (single.processed.fillna(0) < single_logged)).sum())
    out["logs review entries"] = int((single.status == "needs_review").sum())
    out["logs processed in unlogged files"] = int(logs[logs.logged.astype(str) == "0"].processed.sum())
    out["Pea Island processed / logged"] = f"{pea['processed']}/{pea['logged']}"

    m1 = mouth_1(detection)
    out["Mouth_1 files with exactly 1 drop"] = f"{sum(n == 1 for _, _, n in m1)}/{len(m1)}"
    details = {"prj_silent": silent, "logs_silent": single[(single.status != "needs_review") &
                                                           (single.processed.fillna(0) < single_logged)]}
    return out, details


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--detectors", nargs="+", default=list(DETECTORS), choices=list(DETECTORS))
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    rows, details = [], {}
    for name in args.detectors:
        row, details[name] = summarize(name, DETECTORS[name](), args.workers)
        rows.append(row)
    print(pd.DataFrame(rows).set_index("detector").T.to_string())
    pd.set_option("display.width", 220)
    for name, d in details.items():
        for key, table in d.items():
            if len(table):
                print(f"\n{name} {key}:")
                print(table.drop(columns=[c for c in ("reasons", "notes") if c in table]).to_string(max_colwidth=40))


if __name__ == "__main__":
    main()
