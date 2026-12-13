"""
Identify the BlueDrop unit and calibration of data recorded without a known calibration.

Every calibration in the calibration spreadsheet is scored against raw files with two checks that don't depend on
the orientation of the probe:

- inside their ranges the vertical accelerometers measure the same acceleration, so they must agree (offsets of the
  18g, 50g and 250g sensors against the 2g sensor at low acceleration, 50g/18g and 250g/18g ratios during impacts);
- at rest the magnitude of (axial, x tilt, y tilt) is 1 g.

Lower badness is better. On data with a known calibration the right one scores 0.3-0.6 and the next best 4.7 or
more. Calibrations carry over between years, so the best match is often an older or newer calibration of the same
unit.

    from bluedrop.io import identify_calibration
    identify_calibration("path/to/bin/files").head(3)
"""
import glob
import os

import numpy as np
import pandas as pd

from bluedrop.io.calibration import DEFAULT_CALIBRATION_FILE
from bluedrop.io.raw import RAW_COLUMNS, read_raw

SENSORS = {"2g": "2g_accel", "18g": "18g_accel", "50g": "50g_accel", "200g": "200g_accel", "250g": "250g_accel",
           "x": "55g_x_tilt", "y": "55g_y_tilt"}


def all_calibrations(file=DEFAULT_CALIBRATION_FILE):
    """{"BD<unit> <date>": {sensor: (offset, scale)}} for every calibration in the spreadsheet."""
    out = {}
    for sheet, df in pd.read_excel(file, sheet_name=None).items():
        if not sheet.startswith("bluedrop"):
            continue
        for col in df.columns:
            if col.endswith("_offset"):
                date = col[:-len("_offset")]
                out[f"BD{sheet.split('_')[1]} {date}"] = {
                    s: (o, sc) for s, o, sc in zip(df["Sensor"], df[col], df[f"{date}_scale"])}
    return out


def rest_mask(counts, window=400, floor_factor=2.0):
    """
    Samples where the probe is at rest, from the raw 2g counts alone: the rolling standard deviation is within
    `floor_factor` times the sensor's noise floor (5th percentile of the rolling standard deviation). Found once for
    all calibrations, so they are all judged on the same samples: a threshold in g would depend on each
    calibration's scale, and a calibration whose scale makes the noise look larger would find no rest period.
    """
    std = pd.Series(counts[:, RAW_COLUMNS.index(SENSORS["2g"])]).rolling(window, center=True).std().to_numpy()
    floor = np.nanpercentile(std, 5)
    return std <= floor_factor * floor


def score_calibration(counts, calibration, still=None):
    """
    Agreement checks of one calibration ({sensor: (offset, scale)}) on raw counts (rows x 10). `still` is the rest
    mask (`rest_mask`), computed from the counts when not given.
    """
    a = {short: (counts[:, RAW_COLUMNS.index(name)] + calibration[name][0]) / calibration[name][1]
         for short, name in SENSORS.items()}
    res = {}
    low = np.abs(a["2g"]) < 1.5
    for k in ["18g", "50g", "200g", "250g"]:
        res[f"{k}-2g"] = np.median(a[k][low] - a["2g"][low]) if low.sum() > 1000 else np.nan
    impact = (np.abs(a["18g"]) > 3) & (np.abs(a["18g"]) < 15)
    for k in ["50g", "250g"]:
        res[f"{k}/18g"] = np.median(a[k][impact] / a["18g"][impact]) if impact.sum() > 50 else np.nan
    still = rest_mask(counts) if still is None else still
    magnitude = np.sqrt(a["2g"] ** 2 + a["x"] ** 2 + a["y"] ** 2)
    res["g_at_rest"] = np.median(magnitude[still]) if still.sum() > 2000 else np.nan
    res["badness"] = (sum(abs(res[f"{k}-2g"]) for k in ["18g", "50g", "250g"])
                      + 10 * sum(abs(res[f"{k}/18g"] - 1) for k in ["50g", "250g"] if np.isfinite(res[f"{k}/18g"]))
                      + 10 * (abs(res["g_at_rest"] - 1) if np.isfinite(res["g_at_rest"]) else 0))
    return res


def identify_calibration(folder_or_files, calibration_file=DEFAULT_CALIBRATION_FILE, num_files=40):
    """
    Score every calibration against raw files.

    Parameters
    ----------
    folder_or_files : str or list of str
        A folder of .bin files or a list of files. Up to `num_files` full size files spread over the folder are
        used.
    calibration_file : str, optional

    Returns
    -------
    pandas.DataFrame
        One row per calibration ("BD<unit> <date>"), sorted by badness (best first), with the checks: sensor
        offsets against the 2g sensor (g), sensor ratios during impacts, magnitude at rest (g). A check that
        can't be made (no impacts, the probe never still) is NaN and left out of the badness.

    Notes
    -----
    On the data with known calibrations the right one scores below about 0.7 and wrong ones above 3. Between,
    look at the individual checks: a probe lying tilted on a beach or deck between drops raises `g_at_rest`
    (e.g. 0.83 g on the Zenodo beach data) without the calibration being wrong. Fewer files miss impacts and
    rest periods; 12 files gave scores up to 2.1 on folders whose calibration fits at 0.4 with 40.
    """
    if isinstance(folder_or_files, str):
        files = sorted(glob.glob(os.path.join(folder_or_files, "*.bin")))
    else:
        files = sorted(folder_or_files)
    files = [f for f in files if os.path.getsize(f) >= 3_000_000]
    if not files:
        raise ValueError("No full size .bin files to check")
    files = files[::max(1, len(files) // num_files)][:num_files]
    counts = np.vstack([read_raw(f).counts.astype(float) for f in files])
    still = rest_mask(counts)
    rows = [{"calibration": name, **score_calibration(counts, cal, still)}
            for name, cal in all_calibrations(calibration_file).items()]
    return pd.DataFrame(rows).set_index("calibration").sort_values("badness")
