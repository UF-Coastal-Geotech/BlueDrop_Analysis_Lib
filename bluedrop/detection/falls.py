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
   Decision: a drop if dip_s >= `min_dip_s` (for falls up to `max_dip_fall_s`) or pressure_rate_kpa_s >=
   `min_pressure_rate_kpa_s`. Candidates are decided in time order and the release of each is looked for after
   the impact of the previous accepted drop (a fall can't run through an impact). Otherwise the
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
    # The dip alone only confirms falls up to this long: a longer fall must be through deep water, where the
    # pressure rises fast (a 2 s fall through air is 20 m)
    max_dip_fall_s: float = 2.0
    # A candidate this soon after an accepted drop that has no release only because of that drop is checked for
    # a fall containing it (the earlier one then was a jolt during this fall)
    conflict_s: float = 3.0
    # Possible drop (processed, file up for review): no drop by the rules above, but a release was found and the
    # magnitude (smoothed over 20 ms) fell at least `possible_drop_g` below the held level for `possible_low_s`
    # (a short fall with the rope still partly holding the probe reads 0.5 g instead of ~0.3 or 0)
    possible_drop_g: float = 0.3
    possible_low_s: float = 0.15
    # ... and it has to stand out from the noise of the record (hand labelled possible drops: most of the false ones
    # happen while the probe is jostled, with a noise level about 4x that before real drops): an impact at least
    # `possible_min_impact_snr` noise levels above the held level, or a quiet fall (the reading fell at least
    # `possible_quiet_fall_g` below a held level whose noise is at most `possible_quiet_noise_g`). The noise level is
    # the robust spread (1.4826 x median absolute deviation) of the magnitude over `noise_window_s` before the
    # release.
    possible_min_impact_snr: float = 100.0
    possible_quiet_fall_g: float = 0.4
    possible_quiet_noise_g: float = 0.15
    noise_window_s: float = 2.0
    # A real impact takes out at least this fraction of the speed the probe arrived with (`stopped_probe`)
    min_stop_fraction: float = 0.5
    dip_search_s: float = 3.0
    min_pressure_rate_kpa_s: float = 4.0
    pressure_window_s: float = 0.5
    # Pressure rises without a candidate
    pressure_fall_min_s: float = 0.25
    pressure_fall_min_rise_kpa: float = 5.0
    # Pressure evidence only counts when it stands out from the record's noise: a rate of at least this many
    # times the larger of its fit's standard error and the record's own rate variation, a rise of at least
    # `pressure_rise_min_sigma` times the record's own variation of pressure changes (`pressure_change_noise`)
    min_pressure_rate_sigma: float = 3.0
    pressure_rise_min_sigma: float = 5.0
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
    possible: bool = False

    @property
    def tier(self):
        """"drop", "possible" (processed, the file goes to review) or "rejected"."""
        return "drop" if self.is_drop else ("possible" if self.possible else "rejected")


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


def pressure_rate(pressure, index, config=FallDetectionConfig(), with_error=False):
    """
    Rate (kPa/s) of the pressure over the `pressure_window_s` before `index` (least squares slope); None outside the
    array or where the pressure isn't known (NaN, e.g. no neighbouring file). With `with_error`, (rate, standard
    error of the slope from the fit residuals), so a rate can be judged against the noise of the record.
    """
    n = _samples(config.pressure_window_s)
    if index is None or index - n < 0 or index > len(pressure):
        return (None, None) if with_error else None
    segment = np.asarray(pressure[index - n:index], dtype=float)
    if np.isnan(segment).any():
        return (None, None) if with_error else None
    t = np.arange(n) / SAMPLE_RATE_HZ
    slope, intercept = np.polyfit(t, segment, 1)
    if not with_error:
        return float(slope)
    residual = segment - (slope * t + intercept)
    error = float(np.sqrt(np.sum(residual ** 2) / (n - 2) / np.sum((t - t.mean()) ** 2)))
    return float(slope), error


def pressure_change_noise(pressure, config=FallDetectionConfig()):
    """
    How much the pressure (smoothed over 0.1 s) changes over `pressure_window_s` by itself in this record (kPa):
    the robust spread of those changes over the whole record. Measured directly, so slowly wandering noise counts
    too (estimating it from sample to sample differences underestimated it 4x on Kiptoo Coast Guard).
    """
    n = _samples(config.pressure_window_s)
    values = np.asarray(pressure, dtype=float)
    if len(values) <= n or not np.isfinite(values).any():
        return 0.0
    smooth = moving_average(values, _samples(0.1))
    change = smooth[n:] - smooth[:-n]
    change = change[np.isfinite(change)]
    # From the quietest quarter: for normal noise the 25th percentile of |change| is 0.319 standard deviations.
    # Unlike the median spread this holds while up to about 3/4 of the record changes for real (long falls,
    # lowering on the rope).
    # Measured from zero (without an event the pressure doesn't change), not from the median, which a record half
    # taken up by a fall pulls between the quiet and the falling changes
    return float(np.percentile(np.abs(change), 25)) / 0.319 if len(change) else 0.0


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


def assess(accel, pressure, peak, origin=0, config=FallDetectionConfig(), magnitude=None, not_before=0,
           rate_noise=0.0):
    """
    Window, evidence and decision for the candidate at `peak` (index into `accel`, which may include the
    neighbouring files; `origin` is where the candidate's file starts in it). `pressure` is aligned with `accel`.
    `magnitude` is the acceleration magnitude aligned with `accel` (default: `accel`). The release and the free
    fall are only looked for after `not_before` (index into `accel`): the end of the previous drop's impact.
    `rate_noise` is how much the pressure rate of this record varies by itself (kPa/s, see `pressure_change_noise`).
    """
    magnitude = accel if magnitude is None else magnitude
    window, info = phases.find_window(accel, peak, config.phases, origin, not_before)
    impact = window.impulse_start + origin if window.impulse_start is not None else peak
    fall_s = None if window.release is None or window.impulse_start is None else \
        (window.impulse_start - window.release) / SAMPLE_RATE_HZ
    if fall_s is not None and fall_s <= config.max_fall_s:
        fall = magnitude[window.release + origin:impact]
    else:
        fall = magnitude[max(impact - _samples(config.dip_search_s), 0, not_before):impact]
    dip_s = longest_run(np.asarray(fall) < config.free_fall_below_g) / SAMPLE_RATE_HZ
    rate, rate_error = pressure_rate(pressure, impact, config, with_error=True)
    # How far the magnitude fell below the level it was held at, and for how long (evidence of a weaker fall)
    fall_depth = fall_low_s = None
    if fall_s is not None and fall_s <= config.max_fall_s:
        held = magnitude[max(window.release + origin - _samples(0.2), 0):window.release + origin + 1]
        level = float(np.median(held)) if len(held) else 1.0
        smooth = moving_average(fall, _samples(0.02)) if len(fall) else np.asarray(fall)
        fall_depth = level - float(np.min(smooth)) if len(smooth) else 0.0
        fall_low_s = longest_run(smooth < level - config.possible_drop_g) / SAMPLE_RATE_HZ
    dip_ok = dip_s >= config.min_dip_s and (fall_s is None or fall_s <= config.max_dip_fall_s)
    # The rate has to stand out from the record's noise: a slope fitted through +-40 kPa of noise varies by about
    # +-10 kPa/s by chance
    rate_ok = rate is not None and rate >= config.min_pressure_rate_kpa_s and \
        rate >= config.min_pressure_rate_sigma * max(rate_error, rate_noise)
    is_drop = dip_ok or rate_ok
    weak_fall = not is_drop and fall_depth is not None and fall_depth >= config.possible_drop_g and \
        fall_low_s >= config.possible_low_s and fall_s <= config.max_dip_fall_s
    noise, impact_snr, fall_snr = signal_to_noise(magnitude, peak, window, origin, fall_depth, config)
    stands_out = (impact_snr is not None and impact_snr >= config.possible_min_impact_snr) or \
        (noise is not None and fall_depth is not None and fall_depth >= config.possible_quiet_fall_g and
         noise <= config.possible_quiet_noise_g)
    possible = weak_fall and stands_out
    evidence = {"peak_g": float(accel[peak]), "fall_s": fall_s, "dip_s": dip_s, "pressure_rate_kpa_s": rate,
                "pressure_rate_error_kpa_s": rate_error,
                "fall_depth_g": fall_depth, "fall_low_s": fall_low_s, "noise_g": noise, "impact_snr": impact_snr,
                "fall_snr": fall_snr,
                "score": score(dip_s, rate if rate_ok else 0.0, fall_depth, fall_low_s, fall_s, config)}
    candidate = Candidate(window=window, evidence=evidence, is_drop=is_drop, medium=info.drop_type,
                          water_entry=info.water_entry, air_fraction=info.air_fraction, possible=possible)
    if not is_drop and not possible:
        candidate.rejected = "a weak fall within the noise" if weak_fall else "no fall before the peak"
    return candidate


def signal_to_noise(magnitude, peak, window, origin, fall_depth, config=FallDetectionConfig()):
    """
    Noise level of the magnitude before the release (robust spread over `noise_window_s`, ending 50 ms before the
    release; before the peak when there's no release), and the impact and fall in noise levels: (peak - held
    level) / noise and fall depth / noise. (None, None, None) when there isn't enough record.
    """
    n = _samples(config.noise_window_s)
    end = window.release + origin - _samples(0.05) if window.release is not None else peak - _samples(2.0)
    background = np.asarray(magnitude[max(end - n, 0):max(end, 0)], dtype=float)
    if len(background) < _samples(0.1):
        return None, None, None
    level = float(np.median(background))
    noise = 1.4826 * float(np.median(np.abs(background - level)))
    if noise <= 0:
        return noise, None, None
    peak_value = float(np.max(magnitude[max(peak - 20, 0):peak + 20]))
    return noise, (peak_value - level) / noise, (None if fall_depth is None else fall_depth / noise)


def score(dip_s, rate, fall_depth, fall_low_s, fall_s, config=FallDetectionConfig()):
    """
    How well a candidate matches a drop, 0-1: 1 when a drop rule is met (free fall dip or pressure rise), up to 0.75
    from the evidence of a weaker fall (depth and duration below the held level). Logged with every candidate so a
    rule can later be learned from reviewed candidates.
    """
    dip = min(dip_s / config.min_dip_s, 1.0) if (fall_s is None or fall_s <= config.max_dip_fall_s) else 0.0
    pressure = min(max(rate, 0.0) / config.min_pressure_rate_kpa_s, 1.0) if rate is not None else 0.0
    weak = 0.0
    if fall_depth is not None and fall_s is not None and fall_s <= config.max_dip_fall_s:
        weak = 0.75 * min(max(fall_depth, 0.0) / config.possible_drop_g, 1.0) * \
            min(fall_low_s / config.possible_low_s, 1.0)
    return float(max(dip if dip >= 1 else 0.75 * dip, pressure if pressure >= 1 else 0.75 * pressure, weak))


def stopped_probe(candidate, accel, origin, config=FallDetectionConfig()):
    """
    True when the candidate's impact took out at least `min_stop_fraction` of the speed the probe arrived with
    (both from the vertical reading: speed gained from the release to the impact start, speed lost from the
    impact start to its end). A rope snag during a fall only takes out a little. True when the window is
    incomplete (nothing to compare).
    """
    w = candidate.window
    if None in (w.release, w.impulse_start, w.impulse_end):
        return True
    g = 9.80665 / SAMPLE_RATE_HZ
    arrival = float(np.sum(1 - np.asarray(accel[w.release + origin:w.impulse_start + origin]))) * g
    lost = float(np.sum(np.asarray(accel[w.impulse_start + origin:w.impulse_end + origin]) - 1)) * g
    return arrival <= 0 or lost >= config.min_stop_fraction * arrival


def detect(accel, pressure, origin=0, num_samples=None, config=FallDetectionConfig(), magnitude=None):
    """
    Candidates of one file and the file level problems.

    Parameters
    ----------
    accel : numpy.ndarray
        Stitched acceleration (g), possibly with the neighbouring files around the file.
    pressure : numpy.ndarray
        Pore pressure (kPa) aligned with `accel` (with the neighbouring files, NaN where unknown), or of the file
        only. With the neighbours, a drop near the start of a file still has the pressure before its impact.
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
    pressure = np.asarray(pressure, dtype=float)
    if len(pressure) != len(accel):
        # File only: unknown in the neighbouring files
        pressure = np.concatenate([np.full(origin, np.nan), pressure,
                                   np.full(len(accel) - origin - len(pressure), np.nan)])
    peaks = find_candidates(accel[origin:origin + num_samples], config) + origin
    # Candidates in time order: a fall can't run through an impact, so each accepted drop limits where the next
    # release and free fall are looked for. Rejected candidates don't (a knock before a release, a splash at the
    # water entry). In the previous file the decisions aren't known, so any impact sized peak there limits it.
    before = np.where(np.asarray(accel[:origin]) >= config.min_peak_g)[0]
    barrier = int(before[-1]) + 1 if len(before) else 0
    magnitude = accel if magnitude is None else magnitude
    file_pressure = pressure[origin:origin + num_samples]
    change_noise = pressure_change_noise(file_pressure, config)
    rate_noise = change_noise / config.pressure_window_s
    candidates = []
    last = None          # (index in candidates, peak, barrier it was assessed with) of the last accepted drop
    for p in peaks:
        c = assess(accel, pressure, int(p), origin, config, magnitude, barrier, rate_noise)
        if last is not None and c.window.release is None and c.window.impulse_start is not None and \
                c.window.impulse_start + origin - last[1] < _samples(config.conflict_s):
            # No release only because of the previous drop, which is close. If the previous drop stopped the probe
            # (a real impact) this is a bounce or the probe settling. If it didn't (a rope snag during the fall),
            # this is the real impact: it gets the fall and the previous peak is rejected.
            earlier = candidates[last[0]]
            if stopped_probe(earlier, accel, origin, config):
                c.is_drop, c.possible, c.rejected = False, False, "a bounce or settling after the previous drop"
            else:
                retry = assess(accel, pressure, int(p), origin, config, magnitude, last[2], rate_noise)
                if retry.is_drop and retry.window.release is not None and retry.window.release + origin < last[1]:
                    earlier.is_drop, earlier.possible, earlier.rejected = False, False, \
                        "a jolt during the fall of the next drop"
                    c, barrier = retry, last[2]
        candidates.append(c)
        if c.is_drop or c.possible:
            last = (len(candidates) - 1, int(p), barrier)
            end = c.window.impulse_end if c.window.impulse_end is not None else int(p) - origin
            barrier = max(barrier, end + origin + 1)

    problems = []
    for start, end, rise in pressure_falls(file_pressure, config):
        if rise < config.pressure_rise_min_sigma * change_noise:
            continue                                      # within the noise of this pressure record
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
