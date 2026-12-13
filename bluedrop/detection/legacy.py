"""
The original drop detection algorithm, kept so results stay identical while the library is restructured.

It works on a time base in minutes and its thresholds are in units per minute (issue #6). Don't build on it; it
will be replaced by the new detector.

Steps:

1. Find peaks in the stitched acceleration (in g).
2. If pore pressure is available, keep only the peaks with a peak of the pressure derivative close in time, and
   mark the file for review when the counts disagree.
3. For each peak: impulse end = second sample after the peak below `end_tol_g`; impulse start = first sample
   where the smoothed jerk exceeds a tolerance; release = last ~1 g sample before the free fall closest to the
   peak.
"""
from dataclasses import dataclass

import numpy as np
from scipy.signal import find_peaks

from bluedrop.detection.common import DetectionError, DropWindow
from bluedrop.constants import SAMPLE_RATE_HZ

SAMPLES_PER_MIN = SAMPLE_RATE_HZ * 60


@dataclass
class LegacyDetectionConfig:
    """
    Tolerances of the original detector, in its original units (minutes, g, kPa).
    """
    use_pore_pressure: bool = True
    # A peak without a pressure drop is still a drop when its fall was in air (no water column, so no pressure
    # signal) for at least this long (s)
    air_drop_min_fall_s: float = 0.1
    # A peak without a matching pressure drop is still a drop when the pressure rose at least this fast (kPa/s)
    # over the `fall_pressure_window_s` before its impact: the probe was moving down through water (about
    # 10 kPa/s per m/s). Boat waves on a hanging probe give at most ~2 kPa/s, lowering on the rope ~3 kPa/s.
    # None turns it off.
    fall_pressure_rate_kpa_s: float = 4.0
    fall_pressure_window_s: float = 0.5
    # A pressure rise without an acceleration peak puts the file up for review when it's at least this large
    # (kPa, ~0.1 m per kPa); smaller rises are the rope being let out by hand
    fall_pressure_min_rise_kpa: float = 5.0
    # Fall seen in the acceleration: the reading below `free_fall_below_g` for at least `free_fall_min_s` in the
    # `free_fall_search_s` before the impact (free fall reads ~0 g in air, ~0.35-0.6 g at the start of a fall in
    # water). Doesn't depend on the pressure zero, which is often off for old surveys.
    free_fall_below_g: float = 0.6
    free_fall_min_s: float = 0.2
    free_fall_search_s: float = 3.0
    # Plausibility of a processed drop: a longer fall or faster impact means the release wasn't found (the probe
    # hung or was lowered on the rope before the impact). Falls of 20-26 m take about 6 s; the BlueDrop's
    # terminal velocity in water is about 6-7 m/s.
    max_fall_s: float = 10.0
    max_impact_velocity_m_s: float = 10.0
    # A release at the impact (fall ~0 s, velocity ~0 with a 60-300 g impact) or a "fall" that ends almost at
    # rest (probe lowered on the rope) is just as wrong
    min_fall_s: float = 0.05
    min_impact_velocity_m_s: float = 0.3
    # Pore pressure above this (kPa) turns on the pressure check
    pressure_check_min_kpa: float = 0.5
    # Peak acceleration threshold: a fraction of the file's max acceleration, at least `min_peak_g`
    min_peak_g: float = 2.0
    low_max_accel_g: float = 6.0
    peak_fraction_low: float = 0.6
    peak_fraction_high: float = 0.4
    # Minimum time between acceleration peaks (min), with and without the pressure check
    peak_separation_min: float = 0.03
    peak_separation_no_pressure_min: float = 0.015
    peak_height_no_pressure_g: float = 2.8
    # Pressure derivative peaks
    pressure_window: int = 2500
    pressure_deriv_scale: float = 12.0
    # Fixed threshold on the smoothed pressure derivative (kPa/s) instead of `pressure_deriv_scale` times the file's
    # maximum pressure. None keeps the original relative threshold.
    pressure_rate_min_kpa_s: float = None
    pressure_peak_separation_min: float = 0.08
    pressure_match_min: float = 0.02
    # Impulse end and start
    end_tol_g: float = 1.05
    start_search_min: float = 0.005
    start_gradient_tol: float = 400.0
    start_accel_lim_g: tuple = (5.8, 25.0)
    start_window: int = 100
    # Release
    release_offset_g: float = 1.0
    release_height_g: float = 0.6
    release_bounds_g: tuple = (0.95, 1.15)


def time_minutes(num_samples):
    """Sample times in minutes, built the same way as the original code."""
    return np.arange(num_samples) / (SAMPLE_RATE_HZ * 60)


def moving_average(data, window_size):
    """Moving average via cumulative sums, the output is `window_size - 1` samples shorter."""
    data = np.array(data)
    averaged = np.cumsum(data)
    averaged[window_size:] = averaged[window_size:] - averaged[:-window_size]
    return averaged[window_size - 1:] / window_size


def find_peaks_separated(data, min_height, separation_min):
    peaks, _ = find_peaks(data, height=min_height, distance=separation_min * SAMPLES_PER_MIN)
    return peaks


def pressure_drop_times(pressure, time_min, config):
    """Times (min) of the peaks of the smoothed pore pressure derivative, which mark drops."""
    smoothed_pressure = moving_average(pressure, config.pressure_window)
    smoothed_time = moving_average(time_min, config.pressure_window)
    deriv = np.gradient(smoothed_pressure, smoothed_time)
    if config.pressure_rate_min_kpa_s is not None:
        min_height = config.pressure_rate_min_kpa_s * 60          # the derivative is per minute
    else:
        min_height = np.max(smoothed_pressure) * config.pressure_deriv_scale
    peaks = find_peaks_separated(deriv, min_height, config.pressure_peak_separation_min)
    return smoothed_time[peaks]


def find_drop_peaks(accel, pressure, config=LegacyDetectionConfig()):
    """
    Find the peak deceleration sample of each drop.

    Returns
    -------
    peaks : numpy.ndarray
        Sample index of each drop peak.
    problems : list of str
        Reasons the file needs review, empty when detection agreed.
    unconfirmed : numpy.ndarray
        Acceleration peaks without a matching pressure drop (only with the pressure check).
    """
    time_min = time_minutes(len(accel))
    problems, unconfirmed = [], []

    if config.use_pore_pressure and np.max(pressure > config.pressure_check_min_kpa):
        max_accel = np.max(accel)
        fraction = config.peak_fraction_low if max_accel < config.low_max_accel_g else config.peak_fraction_high
        min_height = max(fraction * max_accel, config.min_peak_g)
        peaks = find_peaks_separated(accel, min_height, config.peak_separation_min)

        pressure_times = pressure_drop_times(pressure, time_min, config)
        keep = []
        for peak in peaks:
            matches = np.where(np.abs(pressure_times - time_min[peak]) < config.pressure_match_min)[0]
            if len(matches) == 0:
                unconfirmed.append(peak)
                continue
            if len(matches) > 1:
                problems.append("several acceleration peaks match one pressure drop")
            keep.append(peak)
        peaks = np.array(keep, dtype=int)
        if unconfirmed:
            # The original code dropped these silently, flag them so a drop isn't missed
            g = ", ".join(f"{accel[p]:.1f} g" for p in unconfirmed)
            problems.append(f"{len(unconfirmed)} acceleration peak(s) without a pressure drop ({g})")
        if len(peaks) != len(pressure_times):
            problems.append(f"{len(peaks)} acceleration drops but {len(pressure_times)} pressure drops")
    elif config.fall_pressure_rate_kpa_s is not None:
        # No usable pressure: every peak above the impact threshold is a candidate that needs evidence of a fall
        # (see `process_file`) instead of being taken as a drop
        unconfirmed = list(find_peaks_separated(accel, config.min_peak_g, config.peak_separation_no_pressure_min))
        peaks = np.array([], dtype=int)
    else:
        peaks = find_peaks_separated(accel, config.peak_height_no_pressure_g, config.peak_separation_no_pressure_min)
    return peaks, problems, np.array(unconfirmed, dtype=int)


def find_impulse_end(accel, peak, config=LegacyDetectionConfig()):
    """Second sample after the peak where the acceleration is below `end_tol_g`."""
    index = np.where(accel[peak:] < config.end_tol_g)[0]
    if len(index) < 2:
        raise DetectionError("peak at impulse end")
    return peak + index[1]


def find_impulse_start(accel, peak, config=LegacyDetectionConfig(), origin=0):
    """
    First sample before the peak where the smoothed jerk (g/min) exceeds the tolerance. `origin` is the sample
    where time is zero (the start of the file the drop is in), which keeps the time base of the original code.
    """
    start = max(peak - int(config.start_search_min * SAMPLES_PER_MIN), 0)
    time = (np.arange(start, peak) - origin) / (SAMPLE_RATE_HZ * 60)
    window = accel[start:peak]

    window_size, gradient_tol = config.start_window, config.start_gradient_tol
    max_val = window.max()
    # Higher accelerations need a shorter smoothing window and a higher jerk tolerance
    if config.start_accel_lim_g[0] < max_val < config.start_accel_lim_g[1]:
        window_size, gradient_tol = 7, max_val * 250
    elif max_val >= config.start_accel_lim_g[1]:
        window_size, gradient_tol = 7, max_val * 1000

    smoothed_time = moving_average(time, window_size)
    jerk = np.gradient(moving_average(window, window_size), smoothed_time)
    above = np.where(jerk > gradient_tol)[0]
    if len(above) == 0:
        raise DetectionError("start impulse point")
    return start + np.where(time < smoothed_time[above[0]])[0][-1]


def find_release(accel, peak, config=LegacyDetectionConfig()):
    """Last ~1 g sample before the free fall closest to the peak."""
    flipped = -1 * (accel - config.release_offset_g)
    free_fall, _ = find_peaks(flipped, height=config.release_height_g)
    before = free_fall[free_fall < peak]
    if len(before) == 0:
        raise DetectionError("peak before impulse (release point)")
    closest = peak - np.min(peak - before)
    lower, upper = config.release_bounds_g
    release = np.where((accel[:closest] > lower) & (accel[:closest] < upper))[0]
    if len(release) == 0:
        raise DetectionError("release point")
    return release[-1]


def find_window(accel, peak, config=LegacyDetectionConfig(), origin=0):
    """
    Find the release and impulse of the drop at `peak`. Problems are recorded instead of raised.

    `accel` can include neighbouring files; `origin` is where the drop's own file starts in it. The returned
    indices are relative to `origin`, so the release is negative when it's in the previous file.
    """
    window = DropWindow(peak=int(peak) - origin)
    finders = [("impulse_end", lambda: find_impulse_end(accel, peak, config)),
               ("impulse_start", lambda: find_impulse_start(accel, peak, config, origin)),
               ("release", lambda: find_release(accel, peak, config))]
    for name, finder in finders:
        try:
            setattr(window, name, int(finder()) - origin)
        except DetectionError as err:
            window.problems.append(err.criteria)
            # The original code stopped at the first failure
            break
    if window.complete and window.release >= window.impulse_start:
        # The release search can land after the impact start (a dip during the impact); integrating such a window
        # gives nonsense, so treat the release as not found
        window.release = None
        window.problems.append("release point (after the impact start)")
    return window


def pressure_rate_before(pressure, index, config=LegacyDetectionConfig()):
    """
    Rate (kPa/s) of the pressure over the `fall_pressure_window_s` before sample `index` (least squares slope),
    None when the window isn't inside the array.
    """
    n = int(config.fall_pressure_window_s * SAMPLE_RATE_HZ)
    if index is None or index - n < 0 or index > len(pressure):
        return None
    segment = np.asarray(pressure[index - n:index], dtype=float)
    t = np.arange(n) / SAMPLE_RATE_HZ
    return float(np.polyfit(t, segment, 1)[0])


def pressure_falls(pressure, config=LegacyDetectionConfig(), min_duration_s=0.25):
    """
    Stretches where the pressure rose at least `fall_pressure_rate_kpa_s` (rate over `fall_pressure_window_s`,
    pressure smoothed over 0.1 s) for at least `min_duration_s`: the probe moving down through water. Returns a
    list of (start, end) sample indices; `end` is about the impact.
    """
    n = int(config.fall_pressure_window_s * SAMPLE_RATE_HZ)
    if len(pressure) <= n:
        return []
    smooth = moving_average(np.asarray(pressure, dtype=float), int(0.1 * SAMPLE_RATE_HZ))
    rate = np.full(len(smooth), -np.inf)
    rate[n:] = (smooth[n:] - smooth[:-n]) / config.fall_pressure_window_s
    rising = rate >= config.fall_pressure_rate_kpa_s
    edges = np.diff(np.concatenate([[0], rising.astype(int), [0]]))
    starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0]
    return [(int(a) - n, int(b)) for a, b in zip(starts, ends) if b - a >= min_duration_s * SAMPLE_RATE_HZ]


def free_fall_before(accel, index, config=LegacyDetectionConfig()):
    """
    True if the reading was below `free_fall_below_g` for at least `free_fall_min_s` (contiguous) in the
    `free_fall_search_s` before sample `index`.
    """
    if index is None:
        return False
    segment = np.asarray(accel[max(index - int(config.free_fall_search_s * SAMPLE_RATE_HZ), 0):index])
    low = np.concatenate([[0], (segment < config.free_fall_below_g).astype(int), [0]])
    edges = np.diff(low)
    lengths = np.where(edges == -1)[0] - np.where(edges == 1)[0]
    return bool(len(lengths)) and lengths.max() >= config.free_fall_min_s * SAMPLE_RATE_HZ
