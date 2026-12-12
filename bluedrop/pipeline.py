"""
Processing one file from raw counts to drop profiles. Nothing is moved or printed; every problem is recorded in
the result so it can be reviewed later.
"""
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from bluedrop.detection import legacy
from bluedrop.detection.common import DropWindow
from bluedrop.io.calibration import calibrate
from bluedrop.io.raw import UnreadableFileError, read_raw
from bluedrop.processing.integration import integrate_drop, sample_times
from bluedrop.processing.stitch import stitch_accelerometers

DEFAULT_ACCELEROMETERS = ("2g_accel", "18g_accel", "50g_accel", "250g_accel")

# File statuses
PROCESSED = "processed"        # every drop found and processed
NO_DROP = "no_drop"            # no drop found
NEEDS_REVIEW = "needs_review"  # possible drop(s) that couldn't be fully processed automatically
UNREADABLE = "unreadable"      # the file can't be read


@dataclass
class DropResult:
    """
    One drop.

    Attributes
    ----------
    file : str
        Name of the file the drop is in.
    index : int
        1 based position of the drop in the file.
    window : DropWindow
        Sample indices of the release and impulse.
    release, impulse : pandas.DataFrame or None
        Integrated profiles from release and from impulse start (see `integrate_drop`), None if not processed.
    drop_type, drop_type_source : str
        "water" or "air", and where it came from. Set by the survey.
    bearing : dict
        Bearing table (see `bearing_table`) per area type. Set by the survey.
    """
    file: str
    index: int
    window: DropWindow
    release: pd.DataFrame = None
    impulse: pd.DataFrame = None
    drop_type: str = None
    drop_type_source: str = None
    bearing: dict = field(default_factory=dict)

    @property
    def processed(self):
        return self.impulse is not None


@dataclass
class FileResult:
    """
    Result of processing one file.

    Attributes
    ----------
    file : str
        File name.
    path : str
    status : str
        One of PROCESSED, NO_DROP, NEEDS_REVIEW, UNREADABLE.
    reasons : list of str
        Why the file needs review or couldn't be read.
    sensors : pandas.DataFrame or None
        Calibrated sensor data with a Time column (s).
    accel : numpy.ndarray or None
        Stitched acceleration (g).
    drops : list of DropResult
    """
    file: str
    path: str
    status: str
    reasons: list = field(default_factory=list)
    sensors: pd.DataFrame = None
    accel: np.ndarray = None
    drops: list = field(default_factory=list)


def load_sensors(path, calibration):
    """Read and calibrate a file, returning a DataFrame with Time (s) and one column per sensor."""
    raw = read_raw(path)
    sensors = calibrate(raw, calibration)
    sensors.insert(0, "Time", sample_times(raw.num_rows))
    return raw, sensors


def process_file(path, calibration, accelerometers=DEFAULT_ACCELEROMETERS,
                 detection=legacy.LegacyDetectionConfig(), manual_drops=()):
    """
    Read, calibrate, detect and integrate every drop in one file.

    Parameters
    ----------
    path : str
    calibration : Calibration
    accelerometers : sequence of str, optional
        Accelerometers used for the stitched acceleration.
    detection : LegacyDetectionConfig, optional
    manual_drops : sequence, optional
        Hand picked drops (objects with release, impulse_start and impulse_end sample indices). When given they
        replace detection for this file.

    Returns
    -------
    FileResult
    """
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    try:
        raw, sensors = load_sensors(path, calibration)
    except UnreadableFileError as err:
        return FileResult(file=name, path=path, status=UNREADABLE, reasons=[str(err)])

    result = FileResult(file=name, path=path, status=NO_DROP, sensors=sensors)
    if raw.trailing_bytes:
        result.reasons.append(f"{raw.trailing_bytes} bytes of an incomplete last row ignored")

    accel = stitch_accelerometers(sensors, list(accelerometers))
    result.accel = accel

    if manual_drops:
        time_s = sensors["Time"].to_numpy()
        for i, m in enumerate(sorted(manual_drops, key=lambda m: m.release), start=1):
            peak = m.impulse_start + int(np.argmax(accel[m.impulse_start:m.impulse_end]))
            window = DropWindow(peak=peak, release=m.release, impulse_start=m.impulse_start,
                                impulse_end=m.impulse_end, manual=True)
            drop = DropResult(file=name, index=i, window=window)
            drop.release, drop.impulse = integrate_drop(accel, window, time_s)
            result.drops.append(drop)
        result.status = PROCESSED
        result.reasons.append("drops picked by hand")
        return result
    peaks, problems, unconfirmed = legacy.find_drop_peaks(accel, sensors["pore_pressure"].to_numpy(), detection)
    result.reasons.extend(problems)
    if len(peaks) == 0 and len(unconfirmed) == 0 and (not problems or np.nanmax(accel) < detection.min_peak_g):
        # Without an acceleration peak large enough to be an impact there's no drop, even if the pressure
        # changed (e.g. the probe was lowered or raised). The pressure reason stays in `reasons`.
        return result

    # Unconfirmed peaks are listed as candidate drops so a reviewer can see where they are, but they aren't
    # processed automatically
    candidates = sorted([(int(p), True) for p in peaks] + [(int(p), False) for p in unconfirmed])
    for i, (peak, confirmed) in enumerate(candidates, start=1):
        window = legacy.find_window(accel, peak, detection)
        if not confirmed:
            window.problems.insert(0, "no matching pressure drop")
        result.drops.append(DropResult(file=name, index=i, window=window))

    # Drops with a complete window are processed even when the file needs review, so only the uncertain parts
    # have to be looked at again
    for drop in result.drops:
        if "no matching pressure drop" in drop.window.problems:
            continue
        if drop.window.complete:
            drop.release, drop.impulse = integrate_drop(accel, drop.window, sensors["Time"].to_numpy())
        else:
            result.reasons.extend(f"drop {drop.index}: {p} not found" for p in drop.window.problems)

    complete = all(d.processed for d in result.drops) and len(unconfirmed) == 0
    result.status = PROCESSED if complete and not problems else NEEDS_REVIEW
    return result
