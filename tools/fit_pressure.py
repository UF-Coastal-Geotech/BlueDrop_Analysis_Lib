"""
Fit the pore pressure correction (Bernoulli pressure coefficient Cp and filter lag tau) from falls through water,
and check the corrected pressure against the hydrostatic pressure.

While falling through water the true pressure at the filter is hydrostatic: p_release + rho g s, with s the
integrated fall distance. Per drop the measured deficit is fitted with
    deficit = 1/2 rho v^2 Cp - rho g v tau
(the lag term is the pressure trailing a rising hydrostatic pressure at rate rho g v).

    python -m tools.fit_pressure
"""
import argparse
import glob
import os

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.constants import GRAVITY as G
from bluedrop.processing.pressure import RHO_WATER as RHO

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def surveys():
    pattern = os.path.join(REPO_DIR, "test_data", "PRJ-2661", "*", "Field measurements", "Raw data", "Bluedrop", "BD 3*")
    found = [(f, 3, "Texas_2018") for f in sorted(glob.glob(pattern))]
    found.append((os.path.join(REPO_DIR, "Mouth_1"), 3, "Sequim_2021"))
    return [s for s in found if os.path.isdir(s[0])]


def fit_drop(drop, pressure_kpa):
    """Per drop fit on the fall through water, None when the fall isn't usable."""
    w = drop.window
    fall = drop.release.loc[w.release:w.impulse_start - 1]
    if not 0.5 < len(fall) / 2000 < 5 or w.release < 400:
        return None
    reading = fall["accel"].to_numpy() / G + 1
    if np.mean(reading < 0.15) > 0.02:                       # part of the fall in air
        return None
    v = -fall["velocity"].to_numpy()
    s = -fall["displacement"].to_numpy()
    p0 = np.median(pressure_kpa[w.release - 400:w.release])
    measured = pressure_kpa[w.release:w.impulse_start]
    deficit = (measured - (p0 + RHO * G * s / 1e3)) * 1e3     # Pa
    m = v > 1.0
    if m.sum() < 200:
        return None
    X = np.column_stack([0.5 * RHO * v[m] ** 2, -RHO * G * v[m]])
    (cp, tau), *_ = np.linalg.lstsq(X, deficit[m], rcond=None)
    r2 = 1 - np.sum((deficit[m] - X @ np.array([cp, tau])) ** 2) / np.sum((deficit[m] - deficit[m].mean()) ** 2)
    # Corrected with the library defaults vs hydrostatic
    corr = drop.pressure["pressure_corrected_kpa"].loc[w.release:w.impulse_start - 1].to_numpy()
    after = (corr - (p0 + RHO * G * s / 1e3))[m]
    return {"Cp": cp, "lag_ms": tau * 1e3, "r2": r2, "fall_m": s[-1], "v_max": v.max(),
            "rms_before_kpa": np.sqrt(np.mean((deficit[m] / 1e3) ** 2)), "rms_after_kpa": np.sqrt(np.mean(after ** 2))}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", help="CSV with the per drop fits")
    args = parser.parse_args()
    rows = []
    for folder, unit, calibration in surveys():
        cfg = bd.SurveyConfig(data_dir=folder, unit=unit, calibration=calibration)
        survey = bd.Survey(cfg)
        for f in survey.process(workers=args.workers).files:
            drops = [d for d in f.drops if d.processed and not d.spans_files(f.num_samples)]
            if not drops:
                continue
            pressure = survey.load_signals(f.file)["pore_pressure"].to_numpy()
            for d in drops:
                if (fit := fit_drop(d, pressure)):
                    rows.append({"survey": cfg.name, "file": f.file, "drop": d.index, **fit})
    df = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    print(df.groupby("survey")[["fall_m", "v_max", "Cp", "lag_ms", "r2", "rms_before_kpa", "rms_after_kpa"]]
          .median().round(3).to_string())
    river = df[~df.survey.str.startswith("Mouth") & (df.r2 > 0.5)]
    print(f"\nriver drops (R^2 > 0.5, {len(river)}): Cp median {river.Cp.median():.3f} "
          f"({river.Cp.quantile(.25):.3f} to {river.Cp.quantile(.75):.3f}), lag median {river.lag_ms.median():.0f} ms "
          f"({river.lag_ms.quantile(.25):.0f} to {river.lag_ms.quantile(.75):.0f})")
    if args.out:
        df.to_csv(args.out, index=False)


if __name__ == "__main__":
    main()
