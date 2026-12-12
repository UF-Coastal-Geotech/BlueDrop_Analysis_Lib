"""
Score every calibration in the calibration spreadsheet against raw files from a folder to find which BlueDrop unit
and calibration fit the data. Two checks that don't depend on the orientation of the probe:

- inside their ranges the vertical accelerometers measure the same acceleration, so they must agree
  (2g vs 18g/50g/250g offsets at low acceleration, 50g/18g and 250g/18g ratios during impacts);
- at rest the magnitude of (axial, x tilt, y tilt) is 1 g.

Lower badness is better. On data with a known calibration the right one scores 0.3-0.6 and the next best 4.7 or
more.

    python -m tools.identify_calibration FOLDER [FOLDER ...]
"""
import argparse
import glob
import os

import numpy as np
import pandas as pd

from bluedrop.io.calibration import DEFAULT_CALIBRATION_FILE
from bluedrop.io.raw import read_raw

COLS = ["count", "unknown", "2g", "18g", "50g", "pp", "200g", "x", "y", "250g"]
NAME = {"2g_accel": "2g", "18g_accel": "18g", "50g_accel": "50g", "pore_pressure": "pp", "200g_accel": "200g",
        "55g_x_tilt": "x", "55g_y_tilt": "y", "250g_accel": "250g"}


def load_calibrations(file=DEFAULT_CALIBRATION_FILE):
    out = {}
    for sheet, df in pd.read_excel(file, sheet_name=None).items():
        if not sheet.startswith("bluedrop"):
            continue
        for col in df.columns:
            if col.endswith("_offset"):
                date = col[:-len("_offset")]
                out[f"BD{sheet.split('_')[1]} {date}"] = {
                    NAME[s]: (o, sc) for s, o, sc in zip(df["Sensor"], df[col], df[f"{date}_scale"])}
    return out


def score(counts, cal):
    a = {k: (counts[:, COLS.index(k)] + cal[k][0]) / cal[k][1] for k in ["2g", "18g", "50g", "200g", "250g", "x", "y"]}
    res = {}
    low = np.abs(a["2g"]) < 1.5
    for k in ["18g", "50g", "200g", "250g"]:
        res[f"{k}-2g"] = np.median(a[k][low] - a["2g"][low]) if low.sum() > 1000 else np.nan
    impact = (np.abs(a["18g"]) > 3) & (np.abs(a["18g"]) < 15)
    for k in ["50g", "250g"]:
        res[f"{k}/18g"] = np.median(a[k][impact] / a["18g"][impact]) if impact.sum() > 50 else np.nan
    still = pd.Series(a["2g"]).rolling(400, center=True).std().to_numpy() < 0.003
    res["|g| at rest"] = np.median(np.sqrt(a["2g"] ** 2 + a["x"] ** 2 + a["y"] ** 2)[still]) if still.sum() > 2000 else np.nan
    res["badness"] = (sum(abs(res[f"{k}-2g"]) for k in ["18g", "50g", "250g"])
                      + 10 * sum(abs(res[f"{k}/18g"] - 1) for k in ["50g", "250g"] if np.isfinite(res[f"{k}/18g"]))
                      + 10 * (abs(res["|g| at rest"] - 1) if np.isfinite(res["|g| at rest"]) else 1))
    return res


def check_folder(folder, calibrations, num_files=12):
    files = sorted(f for f in glob.glob(os.path.join(folder, "*.bin")) if os.path.getsize(f) >= 3_000_000)
    files = files[::max(1, len(files) // num_files)][:num_files]
    if not files:
        return None
    counts = np.vstack([read_raw(f).counts.astype(float) for f in files])
    rows = [{"calibration": name, **score(counts, cal)} for name, cal in calibrations.items()]
    return pd.DataFrame(rows).set_index("calibration").sort_values("badness")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--top", type=int, default=3)
    args = parser.parse_args()
    calibrations = load_calibrations()
    pd.set_option("display.width", 200)
    pd.set_option("display.precision", 3)
    for folder in args.folders:
        table = check_folder(folder, calibrations)
        print(f"\n== {folder}")
        print("no full size .bin files" if table is None else table.head(args.top).to_string())


if __name__ == "__main__":
    main()
