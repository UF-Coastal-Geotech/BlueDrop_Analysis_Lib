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
    return window
