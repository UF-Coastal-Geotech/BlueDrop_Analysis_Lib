"""
Drop detection: a drop is an impact that follows a fall.

1. Candidates: peaks of the stitched acceleration of at least `min_peak_g`, at least `min_separation_s` apart.
   Fixed thresholds, not fractions of the file's largest peak.
2. Window: release, impact start and end and the medium of the fall from the phase model (`detection.phases`):
   the release is the end of a quiet held period before a free fall, so it always comes before the impact.
3. Evidence, measured for every candidate and kept with it (`Candidate.evidence`):
   - peak_g: peak reading
   - fall_s: release to impact start (None without a release)
   - dip_s: longest stretch of the fall with the magnitude of the acceleration (vertical and both tilt axes)
     below `free_fall_below_g`. Free fall reads ~0 g on every axis in air and ~0.35-0.6 g at the start of a fall
     in water. The magnitude, not the vertical reading alone, because a probe lying on its side also reads ~0 g
     vertically but 1 g on a tilt axis. Measured between the release and the impact, or over the `dip_search_s`
     before the impact when there's no release or the fall is implausibly long.
   - pressure_rate_kpa_s: least squares rate of the pore pressure over the `pressure_window_s` before the impact.
     Falling through water raises it by about 10 kPa/s per m/s; boat waves on a hanging probe give at most
     ~2 kPa/s and lowering on the rope ~3 kPa/s. Only the rate is used, so a wrong pressure zero doesn't matter.
   - medium, air_fraction: from the reading during the fall (`phases.classify_medium`)
   Decision: a drop if dip_s >= `min_dip_s` or pressure_rate_kpa_s >= `min_pressure_rate_kpa_s`. Otherwise the
   candidate is rejected (knocks against the boat or deck, the probe laid on its side, lowered on the rope); it's
   kept with the reason but doesn't put the file up for review.
4. File check: a stretch where the pressure rose at least `min_pressure_rate_kpa_s` for `pressure_fall_min_s` by
   at least `pressure_fall_min_rise_kpa` (or still rising at the end of the file) without a candidate at its end
   is a drop the acceleration may have missed, and puts the file up for review.

After integration the pipeline checks each drop's fall time and impact velocity against `max_fall_s` and
`max_impact_velocity_m_s` (a release that wasn't found properly) and its integration residual.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.signal import find_peaks

from bluedrop.constants import SAMPLE_RATE_HZ
from bluedrop.detection import phases
from bluedrop.detection.phases import PhaseDetectionConfig


@dataclass
class FallDetectionConfig:
    """Thresholds of the fall based detector. Times in s, accelerations in g, pressures in kPa."""
    # Candidates
    min_peak_g: float = 2.0
    min_separation_s: float = 1.0
    # Evidence of a fall
    free_fall_below_g: float = 0.6
    min_dip_s: float = 0.2
    dip_search_s: float = 3.0
    min_pressure_rate_kpa_s: float = 4.0
    pressure_window_s: float = 0.5
    # Pressure rises without a candidate
    pressure_fall_min_s: float = 0.25
    pressure_fall_min_rise_kpa: float = 5.0
    # Plausibility of a processed drop (checked by the pipeline after integration)
    max_fall_s: float = 10.0
    max_impact_velocity_m_s: float = 10.0
    # Window finder
    phases: PhaseDetectionConfig = field(default_factory=PhaseDetectionConfig)


@dataclass
class Candidate:
    """One acceleration peak: its window, the evidence of a fall and the decision."""
    window: object
    evidence: dict
    is_drop: bool
    rejected: str = None
    medium: str = None
    water_entry: int = None
    air_fraction: float = None


def _samples(seconds):
    return int(round(seconds * SAMPLE_RATE_HZ))


def find_candidates(accel, config=FallDetectionConfig()):
    """Peaks of at least `min_peak_g`, the highest within `min_separation_s`."""
    peaks, _ = find_peaks(np.nan_to_num(accel, nan=0.0), height=config.min_peak_g,
                          distance=max(_samples(config.min_separation_s), 1))
    return peaks


def longest_run(mask):
    """Length of the longest run of True in a boolean array."""
    if not len(mask):
        return 0
    edges = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    lengths = np.where(edges == -1)[0] - np.where(edges == 1)[0]
    return int(lengths.max()) if len(lengths) else 0


def pressure_rate(pressure, index, config=FallDetectionConfig()):
    """Rate (kPa/s) of the pressure over the `pressure_window_s` before `index`, None outside the array."""
    n = _samples(config.pressure_window_s)
    if index is None or index - n < 0 or index > len(pressure):
        return None
    segment = np.asarray(pressure[index - n:index], dtype=float)
    return float(np.polyfit(np.arange(n) / SAMPLE_RATE_HZ, segment, 1)[0])


def moving_average(values, k):
    """Centred moving average over `k` samples with a running sum (same length, shorter windows at the ends)."""
    values = np.asarray(values, dtype=float)
    csum = np.concatenate([[0.0], np.cumsum(values)])
    i = np.arange(len(values))
    lo = np.clip(i - k // 2, 0, len(values))
    hi = np.clip(i - k // 2 + k, 0, len(values))
    return (csum[hi] - csum[lo]) / np.maximum(hi - lo, 1)


def pressure_falls(pressure, config=FallDetectionConfig()):
    """
    (start, end, rise kPa) of stretches where the pressure (smoothed over 0.1 s) rose at least
    `min_pressure_rate_kpa_s`, measured over `pressure_window_s`, for at least `pressure_fall_min_s`.
    """
    n = _samples(config.pressure_window_s)
    if len(pressure) <= n:
        return []
    smooth = moving_average(pressure, _samples(0.1))
    rate = np.full(len(smooth), -np.inf)
    rate[n:] = (smooth[n:] - smooth[:-n]) / config.pressure_window_s
    edges = np.diff(np.concatenate([[0], (rate >= config.min_pressure_rate_kpa_s).astype(np.int8), [0]]))
    out = []
    for a, b in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]):
        if b - a >= _samples(config.pressure_fall_min_s):
            start, end = max(int(a) - n, 0), int(b)
            rise = float(np.median(pressure[max(end - 100, 0):end + 1]) - np.median(pressure[start:start + 100]))
            out.append((start, end, rise))
    return out


def assess(accel, pressure, peak, origin=0, config=FallDetectionConfig(), magnitude=None):
    """
    Window, evidence and decision for the candidate at `peak` (index into `accel`, which may include the
    neighbouring files; `origin` is where the candidate's file starts in it). `pressure` covers the file only.
    `magnitude` is the acceleration magnitude aligned with `accel` (default: `accel`).
    """
    magnitude = accel if magnitude is None else magnitude
    window, info = phases.find_window(accel, peak, config.phases, origin)
    impact = window.impulse_start + origin if window.impulse_start is not None else peak
    fall_s = None if window.release is None or window.impulse_start is None else \
        (window.impulse_start - window.release) / SAMPLE_RATE_HZ
    if fall_s is not None and fall_s <= config.max_fall_s:
        fall = magnitude[window.release + origin:impact]
    else:
        fall = magnitude[max(impact - _samples(config.dip_search_s), 0):impact]
    dip_s = longest_run(np.asarray(fall) < config.free_fall_below_g) / SAMPLE_RATE_HZ
    rate = pressure_rate(pressure, impact - origin, config)
    evidence = {"peak_g": float(accel[peak]), "fall_s": fall_s, "dip_s": dip_s, "pressure_rate_kpa_s": rate}
    is_drop = dip_s >= config.min_dip_s or (rate is not None and rate >= config.min_pressure_rate_kpa_s)
    candidate = Candidate(window=window, evidence=evidence, is_drop=is_drop, medium=info.drop_type,
                          water_entry=info.water_entry, air_fraction=info.air_fraction)
    if not is_drop:
        candidate.rejected = "no fall before the peak"
    return candidate


def detect(accel, pressure, origin=0, num_samples=None, config=FallDetectionConfig(), magnitude=None):
    """
    Candidates of one file and the file level problems.

    Parameters
    ----------
    accel : numpy.ndarray
        Stitched acceleration (g), possibly with the neighbouring files around the file.
    pressure : numpy.ndarray
        Pore pressure (kPa) of the file.
    origin : int
        Where the file starts in `accel`.
    num_samples : int, optional
        Samples in the file (default: len(pressure)).
    magnitude : numpy.ndarray, optional
        Magnitude of the acceleration (vertical and tilt axes, g) aligned with `accel`, for the free fall dip.

    Returns
    -------
    candidates : list of Candidate
    problems : list of str
        Reasons to review the file found by detection.
    """
    num_samples = len(pressure) if num_samples is None else num_samples
    peaks = find_candidates(accel[origin:origin + num_samples], config) + origin
    candidates = [assess(accel, pressure, int(p), origin, config, magnitude) for p in peaks]

    problems = []
    for start, end, rise in pressure_falls(pressure, config):
        at_end = end >= num_samples - _samples(config.pressure_window_s)
        near = any(start <= p - origin <= end + _samples(2.0) for p in peaks)
        if at_end and not near:
            # Still falling when the file ends: fine if the next file has an impact right at its start
            following = accel[origin + num_samples:origin + num_samples + _samples(2.0)]
            near = len(following) > 0 and float(np.max(following)) >= config.min_peak_g
        if not near and (rise >= config.pressure_fall_min_rise_kpa or at_end):
            where = "at the end of the file" if at_end else \
                f"at {start / SAMPLE_RATE_HZ:.1f}-{end / SAMPLE_RATE_HZ:.1f} s"
            problems.append(f"pressure rose {rise:.0f} kPa {where} without an acceleration peak")
    return candidates, problems
