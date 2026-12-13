"""
Drop windows from the phases of a drop: held at rest, free fall (through air, water or both), impact, at rest in
the sediment. Release, water entry, impact start and impact end are the boundaries between phases.

Unlike `detection.legacy`, which compares smoothed derivatives with thresholds in units per minute, the boundaries
are found on the raw stitched acceleration (in g) relative to the level and noise of the neighbouring phase, so
they don't move with small changes of the time base, and the release has to come before the impact.

    window, info = find_window(accel, peak, origin=0)

Used by the fall detector (`detection.falls`) for the window of every candidate. The release is the end of the
last quiet held period before the free fall, so drops without one (probe already at terminal velocity on the
rope) get no release.
"""
from dataclasses import dataclass, field

import numpy as np

from bluedrop.detection.common import DropWindow
from bluedrop.constants import SAMPLE_RATE_HZ


@dataclass
class PhaseDetectionConfig:
    """
    Tolerances of the phase based window finder. Times in s, accelerations in g.
    """
    # Free fall level just before the impact, measured over this window before the rough impact onset
    baseline_window_s: tuple = (0.2, 0.02)
    # The impact starts where the reading leaves the free fall level by more than this many noise levels ...
    onset_noise_factor: float = 4.0
    # ... and at least this much
    onset_min_rise_g: float = 0.05
    # Held at rest before the release: reading in this band, quiet over the window
    held_band_g: tuple = (0.8, 1.2)
    held_window_s: float = 0.1
    held_max_std_g: float = 0.03
    held_min_duration_s: float = 0.2
    # The held period must end within this time of the start of the free fall dip (a gradual let-go can look
    # quiet for a moment between the two, so shorter quiet runs in between are skipped)
    held_max_gap_s: float = 1.0
    # Free fall: the release is followed by the reading dropping below this level for at least
    # `free_fall_min_s` (a one or two sample dip at the impact onset isn't a free fall)
    free_fall_below_g: float = 0.6
    free_fall_min_s: float = 0.05
    # Longest fall looked for (s)
    max_fall_s: float = 60.0
    # Longest impact (s) after the peak before giving up on the end, and the reading below which it has ended
    max_impact_s: float = 1.0
    end_below_g: float = 1.05
    # Free fall in air reads about 0 g (air drag is negligible), in water at least the buoyancy fraction (~0.33 g)
    # plus drag. The medium at the impact is decided from the median reading over the end of the fall.
    air_below_g: float = 0.15
    water_entry_above_g: float = 0.25
    medium_end_s: float = 0.02


@dataclass
class PhaseInfo:
    """Extra results of the phase model for one drop."""
    free_fall_level_g: float = None
    free_fall_noise_g: float = None
    water_entry: int = None
    drop_type: str = None
    air_fraction: float = None
    notes: list = field(default_factory=list)


def _seconds(s):
    return int(round(s * SAMPLE_RATE_HZ))


def find_impact_start(accel, peak, config):
    """
    Last sample before the impact rise that's still at the free fall level. Returns (index, level, noise) or
    (None, ...) when the free fall level can't be measured.
    """
    # Rough onset: half way between the free fall level a little before the peak and the peak
    early = accel[max(peak - _seconds(0.6), 0):max(peak - _seconds(0.3), 1)]
    level0 = np.median(early) if len(early) else accel[max(peak - _seconds(0.3), 0)]
    half = level0 + 0.5 * (accel[peak] - level0)
    below = np.where(accel[:peak] < half)[0]
    if len(below) == 0:
        return None, None, None
    rough = below[-1]

    lo, hi = config.baseline_window_s
    base = accel[max(rough - _seconds(lo), 0):max(rough - _seconds(hi), 1)]
    if len(base) < 10:
        return None, None, None
    level = float(np.median(base))
    noise = float(1.4826 * np.median(np.abs(base - level)))
    threshold = level + max(config.onset_noise_factor * noise, config.onset_min_rise_g)
    at_level = np.where(accel[:rough + 1] <= threshold)[0]
    if len(at_level) == 0:
        return None, level, noise
    return int(at_level[-1]), level, noise


def find_release(accel, impact_start, config, not_before=0):
    """
    End of the last quiet, held period (reading in `held_band_g`, rolling std below `held_max_std_g` for at least
    `held_min_duration_s`) before the free fall leading to the impact. None when there isn't one.
    """
    # A fall can't run through an earlier impact: search only after `not_before`
    start = max(impact_start - _seconds(config.max_fall_s), 0, not_before)
    seg = accel[start:impact_start]
    if len(seg) < _seconds(config.held_min_duration_s):
        return None
    # The fall must reach the free fall level somewhere before the impact
    falling = np.where(seg < config.free_fall_below_g)[0]
    if len(falling) == 0:
        return None

    w = _seconds(config.held_window_s)
    csum = np.cumsum(np.insert(seg, 0, 0.0))
    csum2 = np.cumsum(np.insert(seg ** 2, 0, 0.0))
    mean = (csum[w:] - csum[:-w]) / w
    std = np.sqrt(np.maximum((csum2[w:] - csum2[:-w]) / w - mean ** 2, 0))
    # quiet[i]: window seg[i:i+w] is held
    lo, hi = config.held_band_g
    quiet = (std < config.held_max_std_g) & (mean > lo) & (mean < hi)

    # Free fall dips (reading below free_fall_below_g), latest first; a held period must end just before one
    starts = falling[np.insert(np.diff(falling) > 1, 0, True)]
    ends = falling[np.append(np.diff(falling) > 1, True)]
    dip_starts = starts[ends - starts + 1 >= _seconds(config.free_fall_min_s)]
    min_len = _seconds(config.held_min_duration_s)
    # Quiet runs as (first window, last window)
    edges = np.diff(np.concatenate([[0], quiet.astype(np.int8), [0]]))
    runs = list(zip(np.where(edges == 1)[0], np.where(edges == -1)[0] - 1))
    max_gap = _seconds(config.held_max_gap_s)
    for dip in dip_starts[::-1]:
        # The latest quiet run that ends before the dip, is long enough and ends within `held_max_gap_s` of it
        found = None
        for run_start, last in runs[::-1]:
            if last + w > dip:
                continue
            if dip - (last + w) > max_gap:
                break
            if (last - run_start) + w >= min_len:
                found = run_start, last
                break
        if found is None:
            # No quiet held period, but the probe was held (moving on the rope or in the hand): the last sample
            # at the held level before the free fall, like the legacy release. Only if it wasn't held either is
            # the free fall looked for further back.
            before = seg[max(dip - max_gap, 0):dip]
            held_lo = config.held_band_g[0]
            at_level = np.where(before >= held_lo)[0]
            if len(at_level):
                return start + int(max(dip - max_gap, 0) + at_level[-1])
            continue
        run_start, last = found
        # Release: the last sample still at the held level (within its noise) before the reading drops towards
        # the free fall, the same rule as the impact start relative to the free fall level
        held = seg[run_start:last + w]
        level = np.median(held)
        noise = 1.4826 * np.median(np.abs(held - level))
        threshold = level - max(config.onset_noise_factor * noise, config.onset_min_rise_g)
        leave = np.where(seg[last + w:dip + 1] < threshold)[0]
        release = last + w + (leave[0] if len(leave) else 0) - 1
        return start + int(max(release, 0))
    return None


def find_impact_end(accel, impact_start, release, peak, config):
    """
    End of the impact: the first sample after the peak where the reading falls below `end_below_g` (the probe has
    stopped decelerating). Not where the integrated velocity reaches zero, because that velocity drifts over long
    falls (see `integration_residual`).
    """
    end_limit = min(peak + _seconds(config.max_impact_s), len(accel))
    below = np.where(accel[peak:end_limit] < config.end_below_g)[0]
    if len(below) == 0:
        return None
    return int(peak + below[0])


def classify_medium(accel, release, impact_start, config=PhaseDetectionConfig()):
    """
    Medium of the fall from release to impact: "air", "water" or "air_then_water" (released above the water), the
    sample of the water entry (air_then_water only) and the fraction of the fall in air.

    The medium at the impact comes from the median reading over the last `medium_end_s` of the fall (about 0 g
    in air, above `water_entry_above_g` in water); the water entry is the end of the last stretch in air. On
    data with a known medium (560 beach and 180 river and estuary drops) this agrees with the pressure rise during
    the fall for all drops.
    """
    fall = np.asarray(accel[release + 1:impact_start])
    if len(fall) == 0:
        return None, None, None
    in_air = fall < config.air_below_g
    air_fraction = float(np.mean(in_air))
    end = fall[-max(_seconds(config.medium_end_s), 1):]
    impact_in_water = np.median(end) > config.water_entry_above_g
    if air_fraction < 0.02:
        return "water", None, air_fraction
    if impact_in_water:
        last_air = np.where(in_air)[0][-1]
        return "air_then_water", int(release + 1 + last_air + 1), air_fraction
    return "air", None, air_fraction


def find_window(accel, peak, config=PhaseDetectionConfig(), origin=0, not_before=0):
    """
    Release, impact start and impact end of the drop at `peak` (an index into `accel`, which may include
    neighbouring files). Returned indices are relative to `origin`. The release is only looked for after
    `not_before` (an index into `accel`), e.g. the end of the previous drop's impact.

    Returns
    -------
    DropWindow, PhaseInfo
    """
    peak = int(peak)
    window, info = DropWindow(peak=peak - origin), PhaseInfo()

    start, level, noise = find_impact_start(accel, peak, config)
    info.free_fall_level_g, info.free_fall_noise_g = level, noise
    if start is None:
        window.problems.append("impact start (free fall level not found)")
        return window, info
    window.impulse_start = start - origin

    release = find_release(accel, start, config, not_before)
    if release is None:
        window.problems.append("release (no held period before the free fall)")
        return window, info
    window.release = release - origin

    end = find_impact_end(accel, start, release, peak, config)
    if end is None:
        window.problems.append("impact end (reading doesn't fall back below the resting level)")
        return window, info
    window.impulse_end = end - origin

    info.drop_type, entry, info.air_fraction = classify_medium(accel, release, start, config)
    info.water_entry = None if entry is None else entry - origin
    return window, info
