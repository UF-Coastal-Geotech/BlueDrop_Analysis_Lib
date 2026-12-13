"""
Processing one file from raw counts to drop profiles. Nothing is moved or printed; every problem is recorded in
the result so it can be reviewed later.
"""
from dataclasses import dataclass, field
import os

import numpy as np
import pandas as pd

from bluedrop.detection import legacy
from bluedrop.detection.phases import classify_medium
from bluedrop.constants import SAMPLE_RATE_HZ
from bluedrop.detection.common import DropWindow
from bluedrop.io.calibration import calibrate
from bluedrop.io.raw import UnreadableFileError, read_raw
from bluedrop.io.recording import counter_range
from bluedrop.processing.pressure import DEFAULT_PRESSURE_CP, DEFAULT_PRESSURE_LAG_S, drop_pressure
from bluedrop.processing.integration import find_still_period, integrate_drop, integration_residual, sample_times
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
    medium : str or None
        Medium of the fall detected from the acceleration: "air", "water" or "air_then_water" (released above the
        water). None when the release or impact start wasn't found.
    water_entry : int or None
        Sample of the water entry (air_then_water), relative to the file start.
    air_fraction : float or None
        Fraction of the fall in air.
    drop_type, drop_type_source : str
        "water" or "air" used for buoyancy and drag, and where it came from ("detected", "survey", "file
        override", "drop override"). Set by the survey.
    bearing : dict
        Bearing table (see `bearing_table`) per area type. Set by the survey.
    integration_residual : float or None
        Velocity (m/s) integrated from the release to the first still moment after the impact (quiet 1 g and flat
        pore pressure), which should be zero. None when the probe isn't still within 5 s in the same file.
    rejected : str or None
        Why an acceleration peak isn't considered a drop (kept so it can be checked).
    pressure : pandas.DataFrame or None
        Measured and corrected pore pressure and excess pore pressure from release to impact end (see
        `bluedrop.processing.pressure.drop_pressure`).
    """
    file: str
    index: int
    window: DropWindow
    release: pd.DataFrame = None
    impulse: pd.DataFrame = None
    medium: str = None
    water_entry: int = None
    air_fraction: float = None
    drop_type: str = None
    drop_type_source: str = None
    bearing: dict = field(default_factory=dict)
    integration_residual: float = None
    pressure: pd.DataFrame = None
    rejected: str = None

    @property
    def processed(self):
        return self.impulse is not None

    def spans_files(self, num_samples):
        """True if the release or impulse end is outside the file (which has `num_samples` samples)."""
        w = self.window
        return (w.release is not None and w.release < 0) or (w.impulse_end is not None and w.impulse_end > num_samples)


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
    num_samples : int
        Number of samples in the file.
    max_accel_g, max_pressure_kpa : float
        Largest stitched acceleration and pore pressure.
    sensors : pandas.DataFrame or None
        Calibrated sensor data with a Time column (s). Dropped by the survey to save memory, reload with
        `load_sensors`.
    accel : numpy.ndarray or None
        Stitched acceleration (g). Dropped by the survey like `sensors`.
    drops : list of DropResult
    detection : dict or None
        Record of the detection stage (windows, rejected peaks, detection reasons), saved to detections.json so
        a later run can reuse it (`Survey.process(reuse=...)`).
    detection_source : str or None
        "detected", "stored" (reused from an earlier run) or "manual" (drops picked by hand).
    """
    file: str
    path: str
    status: str
    reasons: list = field(default_factory=list)
    num_samples: int = 0
    max_accel_g: float = None
    max_pressure_kpa: float = None
    sensors: pd.DataFrame = None
    accel: np.ndarray = None
    drops: list = field(default_factory=list)
    detection: dict = None
    detection_source: str = None

    def drop_signals(self):
        """Remove the full sensor arrays, keeping the drops and summaries."""
        self.sensors, self.accel = None, None
        return self


def load_sensors(path, calibration):
    """Read and calibrate a file, returning a DataFrame with Time (s) and one column per sensor."""
    raw = read_raw(path)
    sensors = calibrate(raw, calibration)
    sensors.insert(0, "Time", sample_times(raw.num_rows))
    return raw, sensors


def load_accel(path, calibration, accelerometers):
    """Stitched acceleration (g) of a file, or None when it can't be read."""
    try:
        _, sensors = load_sensors(path, calibration)
    except UnreadableFileError:
        return None
    return stitch_accelerometers(sensors, list(accelerometers))


def set_medium(drop, accel, origin=0):
    """Classify the medium of a drop's fall (`classify_medium`); `accel` may include neighbouring files."""
    w = drop.window
    if w.release is None or w.impulse_start is None or w.release >= w.impulse_start:
        return
    drop.medium, entry, drop.air_fraction = classify_medium(accel, w.release + origin, w.impulse_start + origin)
    drop.water_entry = None if entry is None else entry - origin


def _detect(result, accel, context, origin, pressure, detection):
    """
    Detection stage of `process_file`: candidate drops with their windows (added to `result.drops`), detection
    reasons (added to `result.reasons`). Returns (problems, number of unconfirmed peaks, no drop).
    """
    name = result.file
    peaks, problems, unconfirmed = legacy.find_drop_peaks(accel, pressure, detection)
    result.reasons.extend(problems)
    if len(peaks) == 0 and len(unconfirmed) == 0 and (not problems or np.nanmax(accel) < detection.min_peak_g):
        # Without an acceleration peak large enough to be an impact there's no drop, even if the pressure
        # changed (e.g. the probe was lowered or raised). The pressure reason stays in `reasons`.
        if detection.fall_pressure_rate_kpa_s is not None:
            # The count comparison with pressure derivative peaks isn't used with the fall check
            result.reasons[:] = [r for r in result.reasons if "pressure drops" not in r]
            problems[:] = [p for p in problems if "pressure drops" not in p]
        return problems, 0, True

    # Unconfirmed peaks are listed as candidate drops so a reviewer can see where they are, but they aren't
    # processed automatically
    # A peak without a matching pressure drop is still a drop when the probe fell through air (no pressure signal)
    # or the pressure rose before its impact (long falls, where the pressure derivative peak can be seconds before
    # the impact). With the fall check on, a peak with neither isn't a drop (knocks on deck, the probe laid down,
    # lowering on the rope): it's kept as a rejected candidate and doesn't put the file up for review.
    fall_check = detection.fall_pressure_rate_kpa_s is not None
    candidates = sorted([(int(p), True) for p in peaks] + [(int(p), False) for p in unconfirmed])
    still_unconfirmed = 0
    for i, (peak, confirmed) in enumerate(candidates, start=1):
        window = legacy.find_window(context, peak + origin, detection, origin)
        drop = DropResult(file=name, index=i, window=window)
        set_medium(drop, context, origin)
        air_fall_s = (window.impulse_start - window.release) / SAMPLE_RATE_HZ if drop.medium == "air" else 0
        if not confirmed and fall_check:
            impact = window.impulse_start if window.impulse_start is not None else peak
            rate = legacy.pressure_rate_before(pressure, impact, detection)
            confirmed = (rate is not None and rate >= detection.fall_pressure_rate_kpa_s) or \
                legacy.free_fall_before(context, impact + origin, detection)
        if not confirmed and air_fall_s < detection.air_drop_min_fall_s:
            if fall_check:
                drop.rejected = "no fall before the peak"
                window.problems.insert(0, f"not a drop: {drop.rejected}")
            else:
                window.problems.insert(0, "no matching pressure drop")
                still_unconfirmed += 1
        result.drops.append(drop)

    # Pressure checks only mean something for drops in water: drop them when every unconfirmed peak was resolved,
    # and the drop count comparison when every drop was in air
    dropped = []
    if unconfirmed.size and not still_unconfirmed:
        dropped.append("without a pressure drop")
    if fall_check or (result.drops and all(d.medium == "air" for d in result.drops)):
        dropped.append("pressure drops")
    for text in dropped:
        result.reasons[:] = [r for r in result.reasons if text not in r]
        problems[:] = [p for p in problems if text not in p]
    if fall_check:
        # Instead of comparing counts of pressure derivative peaks, look for falls through water (pressure rising)
        # that don't end in an acceleration peak: a drop the acceleration missed
        peaks_all = np.array([c[0] for c in candidates], dtype=int)
        for start, end in legacy.pressure_falls(pressure, detection):
            near = (peaks_all >= start) & (peaks_all <= end + 2 * SAMPLE_RATE_HZ)
            rise = np.median(pressure[max(end - 100, 0):end + 1]) - np.median(pressure[max(start, 0):start + 100])
            at_end = end >= len(pressure) - int(detection.fall_pressure_window_s * SAMPLE_RATE_HZ)
            if at_end:
                # Still falling when the file ends: fine if the next file has an impact right at its start
                following = context[origin + len(accel):origin + len(accel) + 2 * SAMPLE_RATE_HZ]
                near = near | (len(following) > 0 and np.max(following) >= detection.min_peak_g)
            if not near.any() and (rise >= detection.fall_pressure_min_rise_kpa or at_end):
                where = "at the end of the file" if at_end else f"at {start / SAMPLE_RATE_HZ:.1f}-{end / SAMPLE_RATE_HZ:.1f} s"
                message = f"pressure rose {rise:.0f} kPa {where} without an acceleration peak"
                problems.append(message)
                result.reasons.append(message)

    return problems, still_unconfirmed, False


def detection_record(result, problems, still_unconfirmed, no_drop):
    """JSON-able record of the detection stage of a file, see `restore_detection`."""
    return {"no_drop": bool(no_drop), "reasons": list(result.reasons), "problems": list(problems),
            "still_unconfirmed": int(still_unconfirmed),
            "drops": [{"peak": _int(d.window.peak), "release": _int(d.window.release),
                       "impulse_start": _int(d.window.impulse_start), "impulse_end": _int(d.window.impulse_end),
                       "problems": list(d.window.problems), "rejected": d.rejected} for d in result.drops]}


def file_identity(path):
    """Size and first / last sample counter of a raw file, to notice when a stored detection is out of date."""
    first, last, _ = counter_range(path)
    return {"size": os.path.getsize(path), "count_first": first, "count_last": last}


def _int(value):
    return None if value is None else int(value)


def stored_no_drop(path, record):
    """
    FileResult of a file whose stored detection found no drop, without reading the file. None when the record
    has drops or problems (the file has to be read and processed).
    """
    if not record.get("no_drop") and (record["drops"] or record["problems"]):
        return None
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    return FileResult(file=name, path=path, status=NO_DROP, reasons=record["file_reasons"] + record["reasons"],
                      num_samples=record["num_samples"], max_accel_g=record["max_accel_g"],
                      max_pressure_kpa=record["max_pressure_kpa"], detection=record, detection_source="stored")


def restore_detection(result, record, context, origin):
    """Detection stage from a stored record (`detection_record`) instead of detecting again."""
    result.reasons.extend(record["reasons"])
    for i, w in enumerate(record["drops"], start=1):
        window = DropWindow(peak=w["peak"], release=w["release"], impulse_start=w["impulse_start"],
                            impulse_end=w["impulse_end"], problems=list(w["problems"]))
        drop = DropResult(file=result.file, index=i, window=window, rejected=w["rejected"])
        set_medium(drop, context, origin)
        result.drops.append(drop)
    return list(record["problems"]), record["still_unconfirmed"], record["no_drop"]


def process_file(path, calibration, accelerometers=DEFAULT_ACCELEROMETERS,
                 detection=legacy.LegacyDetectionConfig(), manual_drops=(), previous=None, following=None,
                 max_integration_residual=0.5, pressure_cp=DEFAULT_PRESSURE_CP,
                 pressure_lag_s=DEFAULT_PRESSURE_LAG_S, stored_detection=None, loaded=None):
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
        Hand picked drops (objects with release, impulse_start and impulse_end sample indices relative to the
        file start). When given they replace detection for this file.
    previous, following : numpy.ndarray, optional
        Stitched acceleration of the files recorded directly before and after this one. Drops are still found
        in this file only, but their release can be in the previous file and their impulse end in the next one.
    max_integration_residual : float, optional
        Drops whose integration residual (m/s) is larger are processed but the file is marked for review.
    pressure_cp, pressure_lag_s : float, optional
        Pore pressure correction (Bernoulli pressure coefficient and filter lag, see `processing.pressure`).
    loaded : tuple, optional
        (RawFile, sensors, stitched acceleration) of this file, when the caller already read it. The acceleration
        must have been stitched from `accelerometers`.
    stored_detection : dict, optional
        Detection record of this file from an earlier run (`FileResult.detection`): its windows are used instead
        of detecting again; integration, pressure and status are recomputed.

    Returns
    -------
    FileResult
    """
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    try:
        raw, sensors = loaded[:2] if loaded is not None else load_sensors(path, calibration)
    except UnreadableFileError as err:
        return FileResult(file=name, path=path, status=UNREADABLE, reasons=[str(err)])

    result = FileResult(file=name, path=path, status=NO_DROP, sensors=sensors)
    if raw.trailing_bytes:
        result.reasons.append(f"{raw.trailing_bytes} bytes of an incomplete last row ignored")

    accel = loaded[2] if loaded is not None else stitch_accelerometers(sensors, list(accelerometers))
    result.accel = accel
    result.num_samples = raw.num_rows
    result.max_accel_g = float(np.nanmax(accel))
    result.max_pressure_kpa = float(np.nanmax(sensors["pore_pressure"]))

    # Neighbouring files as context, `origin` is where this file starts in it
    before = previous if previous is not None else np.empty(0)
    after = following if following is not None else np.empty(0)
    context = np.concatenate([before, accel, after])
    origin = len(before)

    if manual_drops:
        for i, m in enumerate(sorted(manual_drops, key=lambda m: m.release), start=1):
            segment = context[m.impulse_start + origin:m.impulse_end + origin]
            peak = m.impulse_start + int(np.argmax(segment))
            window = DropWindow(peak=peak, release=m.release, impulse_start=m.impulse_start,
                                impulse_end=m.impulse_end, manual=True)
            drop = DropResult(file=name, index=i, window=window)
            set_medium(drop, context, origin)
            drop.release, drop.impulse = integrate_drop(context, window, origin)
            pressure = sensors["pore_pressure"].to_numpy()
            still = find_still_period(accel, pressure, m.impulse_end)
            if still is not None:
                drop.integration_residual = integration_residual(context, window, still, origin)
            drop.pressure = drop_pressure(pressure, drop, cp=pressure_cp, lag_s=pressure_lag_s)
            result.drops.append(drop)
        result.status = PROCESSED
        result.detection_source = "manual"
        result.reasons.append("drops picked by hand")
        return result
    pressure = sensors["pore_pressure"].to_numpy()
    if stored_detection is None:
        file_reasons = list(result.reasons)
        del result.reasons[:]
        problems, still_unconfirmed, no_drop = _detect(result, accel, context, origin, pressure, detection)
        result.detection = {**file_identity(path), "num_samples": result.num_samples,
                            "max_accel_g": result.max_accel_g, "max_pressure_kpa": result.max_pressure_kpa,
                            "file_reasons": file_reasons,
                            **detection_record(result, problems, still_unconfirmed, no_drop)}
        result.reasons[:0] = file_reasons
        result.detection_source = "detected"
    else:
        problems, still_unconfirmed, no_drop = restore_detection(result, stored_detection, context, origin)
        result.detection = stored_detection
        result.detection_source = "stored"
    if no_drop:
        return result

    # Drops with a complete window are processed even when the file needs review, so only the uncertain parts
    # have to be looked at again
    for drop in result.drops:
        if "no matching pressure drop" in drop.window.problems or drop.rejected:
            continue
        if drop.window.complete:
            drop.release, drop.impulse = integrate_drop(context, drop.window, origin)
        else:
            result.reasons.extend(f"drop {drop.index}: {p} not found" for p in drop.window.problems)

    # Plausibility: a fall that's too long or an impact that's too fast means the release is wrong
    for drop in result.drops:
        if not drop.processed:
            continue
        fall_s = (drop.window.impulse_start - drop.window.release) / SAMPLE_RATE_HZ
        velocity = float(drop.impulse["velocity"].iloc[0])
        if not detection.min_fall_s <= fall_s <= detection.max_fall_s:
            result.reasons.append(f"drop {drop.index}: fall of {fall_s:.2f} s (release probably not found)")
            problems.append("implausible fall")
        if not detection.min_impact_velocity_m_s <= velocity <= detection.max_impact_velocity_m_s:
            result.reasons.append(f"drop {drop.index}: impact velocity {velocity:.2f} m/s is implausible")
            problems.append("implausible velocity")

    # Integration drift check: velocity at the first still moment after the impact should be zero
    pressure = sensors["pore_pressure"].to_numpy()
    for drop in result.drops:
        if not drop.processed:
            continue
        still = find_still_period(accel, pressure, drop.window.impulse_end)
        if still is not None:
            drop.integration_residual = integration_residual(context, drop.window, still, origin)
            if abs(drop.integration_residual) > max_integration_residual:
                result.reasons.append(f"drop {drop.index}: velocity {drop.integration_residual:.2f} m/s when still "
                                      f"after the impact (integration drift)")
                problems.append("integration drift")

    for drop in result.drops:
        if drop.processed:
            drop.pressure = drop_pressure(pressure, drop, cp=pressure_cp, lag_s=pressure_lag_s)

    complete = all(d.processed or d.rejected for d in result.drops) and still_unconfirmed == 0
    if complete and not problems:
        # Only rejected candidates: no drop
        result.status = PROCESSED if any(d.processed for d in result.drops) else NO_DROP
    else:
        result.status = NEEDS_REVIEW
    rejected = [d for d in result.drops if d.rejected]
    if rejected:
        result.reasons.append(f"{len(rejected)} acceleration peak(s) rejected: no fall before "
                              f"them ({', '.join(f'{accel[d.window.peak]:.1f} g' for d in rejected)})")
    return result
