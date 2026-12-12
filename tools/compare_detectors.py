"""
Compare the experimental phase based drop windows (`bluedrop.detection.phases`) with the legacy windows on every
drop of the PRJ-2661 surveys and Mouth_1: how often each finds a complete window, how far the release, impact
start and impact end are apart, and whether the phase windows change under a tiny perturbation of the signal.

    python -m tools.compare_detectors --out compare.csv
"""
import argparse
import glob
import os

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.detection import phases
from bluedrop.pipeline import load_accel

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def surveys():
    pattern = os.path.join(REPO_DIR, "test_data", "PRJ-2661", "*", "Field measurements", "Raw data", "Bluedrop", "*")
    found = [(f, 2 if "BD 2" in f else 3, "Texas_2018") for f in sorted(glob.glob(pattern))]
    found.append((os.path.join(REPO_DIR, "Mouth_1"), 3, "Sequim_2021"))
    return [s for s in found if os.path.isdir(s[0])]


def compare(folder, unit, calibration, workers):
    cfg = bd.SurveyConfig(data_dir=folder, unit=unit, calibration=calibration)
    survey = bd.Survey(cfg)
    result = survey.process(workers=workers)
    tasks = {os.path.basename(p): (p, prev, nxt) for p, prev, nxt in survey.tasks()}
    rng = np.random.default_rng(0)
    rows = []
    for f in result.files:
        if not f.drops:
            continue
        path, prev, nxt = tasks[f.file]
        parts = [load_accel(p, survey.calibration, cfg.accelerometers) if p else np.empty(0) for p in (prev, path, nxt)]
        parts = [np.empty(0) if p is None else p for p in parts]
        context, origin = np.concatenate(parts), len(parts[0])
        for d in f.drops:
            legacy = d.window
            new, info = phases.find_window(context, legacy.peak + origin, origin=origin)
            again, _ = phases.find_window(context + rng.normal(0, 1e-9, len(context)), legacy.peak + origin, origin=origin)
            both = legacy.complete and new.complete
            rows.append({"survey": cfg.name, "file": f.file, "drop": d.index,
                         "candidate": "no matching pressure drop" in legacy.problems,
                         "legacy_complete": legacy.complete, "phase_complete": new.complete,
                         "phase_problems": "; ".join(new.problems),
                         **{f"diff_{k}": (getattr(new, k) - getattr(legacy, k)) if both else np.nan
                            for k in ("release", "impulse_start", "impulse_end")},
                         "phase_stable": (new.release, new.impulse_start, new.impulse_end)
                         == (again.release, again.impulse_start, again.impulse_end),
                         "drop_type": info.drop_type, "air_fraction": info.air_fraction})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", help="CSV with one row per drop")
    args = parser.parse_args()
    df = pd.DataFrame([r for s in surveys() for r in compare(*s, args.workers)])
    confirmed = df[~df.candidate]
    print(f"{len(confirmed)} confirmed drops")
    print(pd.crosstab(confirmed.legacy_complete, confirmed.phase_complete).to_string())
    for col in ("diff_release", "diff_impulse_start", "diff_impulse_end"):
        d = confirmed[col].dropna()
        print(f"{col}: median {d.median():.0f} samples, within 2 samples {np.mean(np.abs(d) <= 2):.0%}")
    print(f"phase windows stable: {confirmed.phase_stable.mean():.0%}")
    print("phase problems:", confirmed.phase_problems.replace("", "none").value_counts().to_dict())
    if args.out:
        df.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
