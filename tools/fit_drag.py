"""
Fit the drag coefficient of the probe from the free fall through water.

During the fall the accelerometer reads every force except gravity, so (reading - rho_w V / m) in g is the drag
(and rope) force divided by m g, and the velocity comes from integrating the reading. For each drop with a
plausible fall (< 5 s, impact speed 0.5-8 m/s), the in-water part (reading > 0.2 g, speed > 1 m/s, away from the
impact) is fitted with reading - rho_w V / m = k v^2, so C_D = 2 m g k / (rho_w A) with A = pi * base_radius^2.
Drops with a fit R^2 below 0.7 are left out of the pooled value. The rope isn't modelled, so C_D includes it.

    python -m tools.fit_drag                       # the PRJ-2661 BlueDrop 3 rivers and Mouth_1
"""
import argparse
import glob
import os

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.general_functions.global_constants import GRAVITY_CONST as G

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RHO_WATER = 1020.0


def default_surveys():
    pattern = os.path.join(REPO_DIR, "test_data", "PRJ-2661", "*", "Field measurements", "Raw data", "Bluedrop", "BD 3*")
    surveys = [(f, 3, "Texas_2018") for f in sorted(glob.glob(pattern))]
    surveys.append((os.path.join(REPO_DIR, "Mouth_1"), 3, "Sequim_2021"))
    return [s for s in surveys if os.path.isdir(s[0])]


def fit_drop(drop, tip):
    """Per drop fit, None when the fall isn't usable."""
    w, rel = drop.window, drop.release
    fall = rel.loc[w.release:w.impulse_start - 1]
    if len(fall) < 20:
        return None
    reading = fall["accel"].to_numpy() / G + 1
    v = -fall["velocity"].to_numpy()
    t = fall["Time"].to_numpy()
    if t[-1] - t[0] > 5 or not 0.5 < v[-1] < 8:
        return None
    mask = (reading > 0.2) & (v > 1.0)
    mask[-20:] = False
    if mask.sum() < 100:
        return None
    m, V, A = tip["pffp_mass"], tip["pffp_volume"], np.pi * tip["base_radius"] ** 2
    y = reading[mask] - RHO_WATER * V / m
    x = v[mask] ** 2
    k = np.sum(y * x) / np.sum(x * x)
    r2 = 1 - np.sum((y - k * x) ** 2) / np.sum((y - y.mean()) ** 2)
    return {"Cd": 2 * m * G * k / (RHO_WATER * A), "r2": r2, "samples": int(mask.sum()),
            "fall_distance_m": -fall["displacement"].iloc[-1], "impact_velocity_m_s": v[-1]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", help="CSV with the per drop fits")
    args = parser.parse_args()

    rows = []
    for folder, unit, calibration in default_surveys():
        cfg = bd.SurveyConfig(data_dir=folder, unit=unit, calibration=calibration)
        survey = bd.Survey(cfg)
        for f in survey.process(workers=args.workers).files:
            for d in f.drops:
                if d.processed and (fit := fit_drop(d, survey.tip)):
                    rows.append({"survey": cfg.name, "file": f.file, "drop": d.index, **fit})
    df = pd.DataFrame(rows)
    good = df[df.r2 >= 0.7]
    pd.set_option("display.width", 200)
    print(df.groupby("survey")[["Cd", "r2", "fall_distance_m"]].median().round(3).to_string())
    print(f"\n{len(good)} of {len(df)} drops with R^2 >= 0.7: median Cd = {good.Cd.median():.3f} "
          f"(25-75 %: {good.Cd.quantile(0.25):.3f}-{good.Cd.quantile(0.75):.3f})")
    if args.out:
        df.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
