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


def score_calibration(counts, calibration, still=None, rows=None):
    """
    Agreement checks of one calibration ({sensor: (offset, scale)}) on raw counts (rows x 10). `still` is the rest
    mask (`rest_mask`), computed from the counts when not given. `rows` ({"low", "impact", "rest"}: row indices)
    limits each check to the rows it needs (`check_rows`); by default every row is used.
    """
    still = rest_mask(counts) if still is None else still
    if rows is None:
        everything = np.arange(len(counts))
        rows = {"low": everything, "impact": everything, "rest": np.flatnonzero(still)}

    def convert(index, keys):
        return {k: (counts[index, RAW_COLUMNS.index(SENSORS[k])] + calibration[SENSORS[k]][0]) / calibration[SENSORS[k]][1]
                for k in keys}

    res = {}
    a = convert(rows["low"], ["2g", "18g", "50g", "200g", "250g"])
    low = np.abs(a["2g"]) < 1.5
    for k in ["18g", "50g", "200g", "250g"]:
        res[f"{k}-2g"] = np.median(a[k][low] - a["2g"][low]) if low.sum() > rows.get("low_min", 1000) else np.nan
    a = convert(rows["impact"], ["18g", "50g", "200g", "250g"])
    impact = (np.abs(a["18g"]) > 3) & (np.abs(a["18g"]) < 15)
    for k in ["50g", "200g", "250g"]:
        res[f"{k}/18g"] = np.median(a[k][impact] / a["18g"][impact]) if impact.sum() > 50 else np.nan
    a = convert(rows["rest"], ["2g", "x", "y"])
    magnitude = np.sqrt(a["2g"] ** 2 + a["x"] ** 2 + a["y"] ** 2)
    res["g_at_rest"] = np.median(magnitude) if len(magnitude) > rows.get("rest_min", 2000) else np.nan
    res["badness"] = (sum(abs(res[f"{k}-2g"]) for k in ["18g", "50g", "250g"])
                      + 10 * sum(abs(res[f"{k}/18g"] - 1) for k in ["50g", "250g"] if np.isfinite(res[f"{k}/18g"]))
                      + 10 * (abs(res["g_at_rest"] - 1) if np.isfinite(res["g_at_rest"]) else 0))
    return res


def check_rows(counts, still, step=10, impact_margin_counts=200_000):
    """
    The rows each check needs, the same for every calibration: every `step`-th row for the sensor offsets (a
    median), every `step`-th rest row for the magnitude at rest, and for the impact ratios every row where the raw
    18g reading is more than `impact_margin_counts` from its typical value (about 1.2-1.6 g with the 18g scales of
    all calibrations, a superset of each calibration's 3-15 g range). Thresholds on the counts of rows scale with
    `step`.
    """
    col = RAW_COLUMNS.index(SENSORS["18g"])
    sparse = np.arange(0, len(counts), step)
    typical = np.median(counts[sparse, col])
    return {"low": sparse, "low_min": 1000 // step,
            "impact": np.flatnonzero(np.abs(counts[:, col] - typical) > impact_margin_counts),
            "rest": np.flatnonzero(still)[::step], "rest_min": 2000 // step}


def sample_counts(folder_or_files, num_files=40):
    """Raw counts (rows x 10) of up to `num_files` full size files spread over a folder or a list of files."""
    if isinstance(folder_or_files, str):
        files = sorted(glob.glob(os.path.join(folder_or_files, "*.bin")))
    else:
        files = sorted(folder_or_files)
    files = [f for f in files if os.path.getsize(f) >= 3_000_000]
    if not files:
        raise ValueError("No full size .bin files to check")
    files = files[::max(1, len(files) // num_files)][:num_files]
    return np.vstack([read_raw(f).counts.astype(float) for f in files])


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
    counts = sample_counts(folder_or_files, num_files)
    still = rest_mask(counts)
    subsets = check_rows(counts, still)
    rows = [{"calibration": name, **score_calibration(counts, cal, still, subsets)}
            for name, cal in all_calibrations(calibration_file).items()]
    table = pd.DataFrame(rows).set_index("calibration").sort_values("badness")
    table["verdict"] = [verdict(b) for b in table["badness"]]
    table["sensors_off"] = [", ".join(sensors_off(row)) for _, row in table.iterrows()]
    return table


# Below FITS the calibration fits, above NO_FIT it doesn't; between, look at `sensors_off`. On every folder with a
# known unit the right calibration scored below about 0.7 and wrong ones above about 3.
FITS, NO_FIT = 1.0, 3.0
# Largest deviation of each check seen with right calibrations, with margin (g, or fraction for the ratios). The
# 250g is coarse (0.19 g seen); the 200g is judged like it (it isn't in the score, which picks the calibration).
TOLERANCES = {"18g-2g": 0.05, "50g-2g": 0.1, "200g-2g": 0.3, "250g-2g": 0.3, "50g/18g": 0.1, "200g/18g": 0.1,
              "250g/18g": 0.1, "g_at_rest": 0.1}


def verdict(badness):
    """"fits", "check" (look at the sensors that are off) or "no fit"."""
    return "fits" if badness < FITS else ("check" if badness <= NO_FIT else "no fit")


def sensors_off(row):
    """The checks of one calibration (a row of `identify_calibration`) outside `TOLERANCES`."""
    off = []
    for check, tolerance in TOLERANCES.items():
        value = row.get(check)
        if value is None or not np.isfinite(value):
            continue
        deviation = abs(value - 1) if check.endswith("/18g") or check == "g_at_rest" else abs(value)
        if deviation > tolerance:
            off.append(f"{check} {value:+.2f}" if not check.endswith("/18g") and check != "g_at_rest"
                       else f"{check} {value:.2f}")
    return off


def best_calibration(folder_or_files, calibration_file=DEFAULT_CALIBRATION_FILE, num_files=40, strict=False):
    """
    The best calibration for raw files and whether it fits.

    Returns
    -------
    unit : int
    calibration : str
        e.g. "Texas_2018".
    verdict : str
        "fits", "check" or "no fit" (see `verdict`).
    table : pandas.DataFrame
        The full ranking (`identify_calibration`).

    A warning is given for "check" and "no fit" naming the checks that are off; with `strict` a ValueError
    instead. The pore pressure isn't checked here: a pressure calibration that doesn't fit shows after processing
    (`SurveyResult.check_pressure`).
    """
    import warnings
    table = identify_calibration(folder_or_files, calibration_file, num_files)
    name = table.index[0]
    best = table.iloc[0]
    unit, calibration = int(name.split()[0][2:]), name.split()[1]
    if best["verdict"] != "fits":
        where = folder_or_files if isinstance(folder_or_files, str) else f"{len(folder_or_files)} files"
        message = (f"{where}: best calibration {name} {'does not fit' if best['verdict'] == 'no fit' else 'needs checking'} "
                   f"(score {best['badness']:.2f}; off: {best['sensors_off'] or 'none'})")
        if strict:
            raise ValueError(message)
        warnings.warn(message, stacklevel=2)
    return unit, calibration, best["verdict"], table


# Which sensor a failing check points at. The 2g is the reference of the offset checks and the 18g of the ratio
# checks, so they aren't judged here; the magnitude at rest involves the tilt sensors and is only reported.
CHECK_SENSOR = {"18g-2g": "18g_accel", "50g-2g": "50g_accel", "50g/18g": "50g_accel", "250g-2g": "250g_accel",
                "250g/18g": "250g_accel", "200g-2g": "200g_accel", "200g/18g": "200g_accel"}


def check_sensors(folder_or_files, calibration, num_files=40):
    """
    The identification checks for one calibration (a `Calibration`) on raw files, and which accelerometers don't
    agree with it.

    Returns
    -------
    dict
        checks (the values, as in `identify_calibration`), verdict, off (the checks outside `TOLERANCES`) and
        untrusted (the accelerometers those checks point at, see `CHECK_SENSOR`).
    """
    counts = sample_counts(folder_or_files, num_files)
    still = rest_mask(counts)
    factors = {name: (calibration.offsets[name], calibration.scales[name]) for name in SENSORS.values()}
    checks = score_calibration(counts, factors, still, check_rows(counts, still))
    off = sensors_off(pd.Series(checks))
    untrusted = sorted({CHECK_SENSOR[c.split()[0]] for c in off if c.split()[0] in CHECK_SENSOR})
    return {"checks": checks, "verdict": verdict(checks["badness"]), "off": off, "untrusted": untrusted}
