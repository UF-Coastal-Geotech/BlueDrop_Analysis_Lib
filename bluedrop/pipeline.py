"""
Processing one file from raw counts to drop profiles. Nothing is moved or printed; every problem is recorded in
the result so it can be reviewed later.
"""
from dataclasses import dataclass, field
import os

import numpy as np
import pandas as pd

from bluedrop.detection import falls, legacy
from bluedrop.detection.phases import classify_medium
from bluedrop.constants import SAMPLE_RATE_HZ

TILT_COLUMNS = ("55g_x_tilt", "55g_y_tilt")
from bluedrop.detection.common import DropWindow
from bluedrop.io.calibration import calibrate
from bluedrop.io.raw import UnreadableFileError, read_raw
from bluedrop.io.recording import counter_range
from bluedrop.processing.pressure import DEFAULT_PRESSURE_CP, DEFAULT_PRESSURE_LAG_S, drop_pressure, pressure_response
from bluedrop.processing.integration import find_still_period, integrate_drop, integration_residual, sample_times
from bluedrop.processing.stitch import SENSOR_RANGES_G, stitch_accelerometers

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
    pressure_response : float or None
        Corrected pressure rise during the fall in water over the hydrostatic change, ~1 when the sensor follows
        (`processing.pressure.pressure_response`).
    evidence : dict or None
        What the detector measured to decide (`detection.falls`): peak_g, fall_s, dip_s, pressure_rate_kpa_s.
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
    evidence: dict = None
    pressure_response: float = None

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


def _detect(result, accel, context, origin, pressure, detection, pressure_context=None):
    """
    Detection stage of `process_file`: candidate drops with their windows (added to `result.drops`) and the
    detection reasons (added to `result.reasons`). Returns (problems, number of unconfirmed peaks, no drop).
    """
    if isinstance(detection, legacy.LegacyDetectionConfig):
        return _detect_legacy(result, accel, context, origin, pressure, detection)
    pressure_context = pressure if pressure_context is None else pressure_context
    # Free fall reads ~0 g on every axis; a probe on its side reads 0 g vertically but 1 g on a tilt axis. The tilt
    # axes are only known for this file, the neighbouring files contribute their vertical reading.
    tilt = result.sensors[list(TILT_COLUMNS)].to_numpy()
    magnitude = np.sqrt(accel ** 2 + np.sum(tilt ** 2, axis=1))
    magnitude = np.concatenate([context[:origin], magnitude, context[origin + len(accel):]])
    candidates, problems = falls.detect(context, pressure_context, origin, len(accel), detection, magnitude)
    problems = list(problems)
    for i, c in enumerate(candidates, start=1):
        if c.rejected:
            c.window.problems.insert(0, f"not a drop: {c.rejected}")
        c.evidence["tier"] = c.tier
        if c.possible:
            ev = c.evidence
            problems.append(f"drop {i}: possible drop (free fall below 0.6 g for {ev['dip_s']:.2f} s, the reading fell "
                            f"{ev['fall_depth_g']:.2f} g below the held level for {ev['fall_low_s']:.2f} s)")
        result.drops.append(DropResult(file=result.file, index=i, window=c.window, rejected=c.rejected,
                                       medium=c.medium, water_entry=c.water_entry, air_fraction=c.air_fraction,
                                       evidence=c.evidence))
    result.reasons.extend(problems)
    return problems, 0, not candidates and not problems


def _detect_legacy(result, accel, context, origin, pressure, detection):
    """The original detector (`detection.legacy`): unconfirmed peaks are listed and put the file up for review."""
    peaks, problems, unconfirmed = legacy.find_drop_peaks(accel, pressure, detection)
    result.reasons.extend(problems)
    if len(peaks) == 0 and len(unconfirmed) == 0 and (not problems or np.nanmax(accel) < detection.min_peak_g):
        # Without an acceleration peak large enough to be an impact there's no drop, even if the pressure
        # changed (e.g. the probe was lowered or raised). The pressure reason stays in `reasons`.
        return problems, 0, True
    candidates = sorted([(int(p), True) for p in peaks] + [(int(p), False) for p in unconfirmed])
    for i, (peak, confirmed) in enumerate(candidates, start=1):
        window = legacy.find_window(context, peak + origin, detection, origin)
        if not confirmed:
            window.problems.insert(0, "no matching pressure drop")
        drop = DropResult(file=result.file, index=i, window=window)
        set_medium(drop, context, origin)
        result.drops.append(drop)
    return problems, len(unconfirmed), False


def detection_record(result, problems, still_unconfirmed, no_drop):
    """JSON-able record of the detection stage of a file, see `restore_detection`."""
    return {"no_drop": bool(no_drop), "reasons": list(result.reasons), "problems": list(problems),
            "still_unconfirmed": int(still_unconfirmed),
            "drops": [{"peak": _int(d.window.peak), "release": _int(d.window.release),
                       "impulse_start": _int(d.window.impulse_start), "impulse_end": _int(d.window.impulse_end),
                       "problems": list(d.window.problems), "rejected": d.rejected, "evidence": d.evidence}
                      for d in result.drops]}


def apply_decisions(result, decisions, problems, context, origin, tolerance=1000):
    """
    Apply review decisions (`config.DropDecision`) to the detected candidates of a file: accept, reject, replace
    the window, or add a drop the detector missed. The review reasons about decided candidates are dropped.
    Returns True when the file has no drop left to process.
    """
    for dec in decisions:
        near = [d for d in result.drops if abs(d.window.peak - dec.peak) <= tolerance]
        match = min(near, key=lambda d: abs(d.window.peak - dec.peak)) if near else None
        window_given = dec.release is not None
        if match is None:
            if dec.decision == "drop" and window_given:
                window = DropWindow(peak=dec.peak, release=dec.release, impulse_start=dec.impulse_start,
                                    impulse_end=dec.impulse_end, manual=True)
                drop = DropResult(file=result.file, index=len(result.drops) + 1, window=window,
                                  evidence={"tier": "drop", "reviewed": "added"})
                set_medium(drop, context, origin)
                result.drops.append(drop)
            continue
        prefix = f"drop {match.index}:"
        problems[:] = [p for p in problems if not p.startswith(prefix)]
        result.reasons[:] = [r for r in result.reasons if not r.startswith(prefix)]
        evidence = dict(match.evidence or {})
        if dec.decision == "not a drop":
            match.rejected = "reviewed: not a drop"
            match.window.problems = ["not a drop: reviewed"]
            evidence["tier"] = "rejected"
        else:
            match.rejected = None
            if window_given:
                w = match.window
                w.release, w.impulse_start, w.impulse_end, w.manual = (dec.release, dec.impulse_start,
                                                                       dec.impulse_end, True)
                w.problems = []
                set_medium(match, context, origin)
            else:
                match.window.problems = [p for p in match.window.problems if not p.startswith("not a drop")]
            evidence["tier"] = "drop"
        evidence["reviewed"] = dec.decision + (" (window picked)" if window_given else "")
        match.evidence = evidence
    return not any(not d.rejected for d in result.drops)


def _reviewed(result, note, problems):
    """A file marked as reviewed leaves the review list; its reasons stay, marked as reviewed."""
    if note is None:
        return result
    if result.status == NEEDS_REVIEW or problems:
        result.status = PROCESSED if any(d.processed for d in result.drops) else NO_DROP
    result.reasons.append("reviewed" + (f": {note}" if note else ""))
    return result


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
        drop = DropResult(file=result.file, index=i, window=window, rejected=w["rejected"],
                          evidence=w.get("evidence"))
        set_medium(drop, context, origin)
        result.drops.append(drop)
    return list(record["problems"]), record["still_unconfirmed"], record["no_drop"]


def _check_pressure(result, drop, min_response=None):
    """Pressure response of a drop (judged over the whole survey by `SurveyResult`)."""
    drop.pressure_response = pressure_response(drop)


def process_file(path, calibration, accelerometers=DEFAULT_ACCELEROMETERS,
                 detection=falls.FallDetectionConfig(), manual_drops=(), previous=None, following=None,
                 previous_pressure=None, following_pressure=None,
                 max_integration_residual=0.5, pressure_cp=DEFAULT_PRESSURE_CP,
                 pressure_lag_s=DEFAULT_PRESSURE_LAG_S, stored_detection=None, loaded=None, decisions=(),
                 reviewed_note=None):
    """
    Read, calibrate, detect and integrate every drop in one file.

    Parameters
    ----------
    path : str
    calibration : Calibration
    accelerometers : sequence of str, optional
        Accelerometers used for the stitched acceleration.
    detection : FallDetectionConfig or LegacyDetectionConfig, optional
        Which detector to use and its thresholds (`detection.falls` by default, `detection.legacy` for the
        original algorithm).
    manual_drops : sequence, optional
        Hand picked drops (objects with release, impulse_start and impulse_end sample indices relative to the
        file start). When given they replace detection for this file.
    previous_pressure, following_pressure : numpy.ndarray, optional
        Pore pressure of the neighbouring files (same lengths as `previous` and `following`), so the detector can
        use the pressure before an impact near the start of this file.
    previous, following : numpy.ndarray, optional
        Stitched acceleration of the files recorded directly before and after this one. Drops are still found
        in this file only, but their release can be in the previous file and their impulse end in the next one.
    max_integration_residual : float, optional
        Drops whose integration residual (m/s) is larger are processed but the file is marked for review.
    pressure_cp, pressure_lag_s : float, optional
        Pore pressure correction (Bernoulli pressure coefficient and filter lag, see `processing.pressure`).
    decisions : sequence of config.DropDecision, optional
        Review decisions on this file's candidates (`apply_decisions`).
    reviewed_note : str, optional
        Not None when the file was marked as reviewed: it doesn't stay up for review.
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
            _check_pressure(result, drop)
            result.drops.append(drop)
        result.status = PROCESSED
        result.detection_source = "manual"
        result.reasons.append("drops picked by hand")
        return result
    pressure = sensors["pore_pressure"].to_numpy()
    if stored_detection is None:
        file_reasons = list(result.reasons)
        del result.reasons[:]
        def neighbour(values, like):
            if like is None:
                return np.empty(0)
            return np.asarray(values, dtype=float) if values is not None and len(values) == len(like) \
                else np.full(len(like), np.nan)
        pressure_context = np.concatenate([neighbour(previous_pressure, previous), pressure,
                                           neighbour(following_pressure, following)])
        problems, still_unconfirmed, no_drop = _detect(result, accel, context, origin, pressure, detection,
                                                       pressure_context)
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
    if decisions:
        no_drop = apply_decisions(result, decisions, problems, context, origin) and no_drop
    if no_drop:
        return _reviewed(result, reviewed_note, problems)

    # Drops with a complete window are processed even when the file needs review, so only the uncertain parts
    # have to be looked at again
    for drop in result.drops:
        if "no matching pressure drop" in drop.window.problems or drop.rejected:
            continue
        if drop.window.complete:
            drop.release, drop.impulse = integrate_drop(context, drop.window, origin)
        else:
            result.reasons.extend(f"drop {drop.index}: {p} not found" for p in drop.window.problems)

    # Plausibility: a fall that's too long or an impact that's too fast means the release wasn't found properly
    max_fall_s = getattr(detection, "max_fall_s", None)
    max_velocity = getattr(detection, "max_impact_velocity_m_s", None)
    for drop in result.drops:
        if not drop.processed:
            continue
        fall_s = (drop.window.impulse_start - drop.window.release) / SAMPLE_RATE_HZ
        velocity = float(drop.impulse["velocity"].iloc[0])
        if max_fall_s is not None and fall_s > max_fall_s:
            result.reasons.append(f"drop {drop.index}: fall of {fall_s:.1f} s (release probably not found)")
            problems.append("implausible fall")
        if max_velocity is not None and abs(velocity) > max_velocity:
            result.reasons.append(f"drop {drop.index}: impact velocity {velocity:.1f} m/s is implausible")
            problems.append("implausible velocity")

    # With the high range sensor left out (it didn't agree with the calibration), an impact beyond the largest
    # remaining sensor's range is clipped there: the deceleration and bearing are too low
    top = max(SENSOR_RANGES_G.get(a, 0) for a in accelerometers)
    if top < max(SENSOR_RANGES_G.values()):
        for drop in result.drops:
            if drop.processed and np.nanmax(context[drop.window.impulse_start + origin:drop.window.impulse_end + origin]) \
                    >= 0.97 * top:
                result.reasons.append(f"drop {drop.index}: the deceleration reaches the top of the {top:.0f} g "
                                      f"sensor's range and is clipped (the higher range sensors aren't used)")
                problems.append("clipped deceleration")

    # Integration drift check: velocity at the first still moment after the impact should be zero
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
            _check_pressure(result, drop)

    complete = all(d.processed or d.rejected for d in result.drops) and still_unconfirmed == 0
    if complete and not problems:
        # Only rejected candidates: no drop
        result.status = PROCESSED if any(d.processed for d in result.drops) else NO_DROP
    else:
        result.status = NEEDS_REVIEW
    _reviewed(result, reviewed_note, problems)
    rejected = [d for d in result.drops if d.rejected]
    if rejected:
        result.reasons.append(f"{len(rejected)} acceleration peak(s) rejected: no fall before "
                              f"them ({', '.join(f'{accel[d.window.peak]:.1f} g' for d in rejected)})")
    return result
