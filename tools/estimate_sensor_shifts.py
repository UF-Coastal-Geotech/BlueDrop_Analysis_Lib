"""
Estimate the sample shift of each accelerometer from processed drops.

Overlapping accelerometers measure the same acceleration, so during the steep rise of an impact a time offset
between channels shows as a mismatch. For each drop and sensor this finds the whole sample shift that best lines
the sensor up with a reference sensor over the range where both are valid, and reports how often each shift wins.
A shift of +1 means the sensor records events one sample late (use its next sample).

    python -m tools.estimate_sensor_shifts --data-dir DIR --unit 3 --calibration Texas_2018 [--workers 8]

The 18g sensor is the reference for the 50g, 200g and 250g sensors, and the 2g sensor for the 18g sensor.
"""
import argparse
from collections import Counter

import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.io import calibrate, load_calibration, read_raw

# (sensor, reference, valid range of the reference in g)
PAIRS = [("18g_accel", "2g_accel", (0.6, 1.6)), ("50g_accel", "18g_accel", (2, 17)),
         ("200g_accel", "18g_accel", (2, 17)), ("250g_accel", "18g_accel", (2, 17))]
MAX_SHIFT = 4


def best_shift(ref, other, valid):
    """Shift of `other` (other[i + shift] compared with ref[i]) with the smallest mean absolute difference."""
    errors = {}
    for shift in range(-MAX_SHIFT, MAX_SHIFT + 1):
        rolled = np.roll(other, -shift)
        mask = valid.copy()
        mask[:MAX_SHIFT] = mask[-MAX_SHIFT:] = False
        if mask.sum() >= 3:
            errors[shift] = np.mean(np.abs(rolled[mask] - ref[mask]))
    return min(errors, key=errors.get) if errors else None


def estimate(cfg, workers=1):
    """Counter of best shifts per sensor over the processed drops of a survey."""
    calibration = load_calibration(cfg.unit, cfg.calibration, cfg.calibration_file)
    # Raw calibration without shifts, the point is to measure them
    calibration.shifts = {}
    result = bd.Survey(cfg).process(workers=workers)
    counts = {sensor: Counter() for sensor, _, _ in PAIRS}
    for f in result.files:
        drops = [d for d in f.drops if d.processed and d.window.release >= 0 and d.window.impulse_end <= f.num_samples]
        if not drops:
            continue
        sensors = calibrate(read_raw(f.path), calibration)
        for d in drops:
            w = d.window
            seg = sensors.iloc[max(w.impulse_start - 60, 0):w.impulse_end + 10]
            for sensor, reference, (lo, hi) in PAIRS:
                ref = seg[reference].to_numpy()
                shift = best_shift(ref, seg[sensor].to_numpy(), (ref > lo) & (ref < hi))
                if shift is not None:
                    counts[sensor][shift] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--unit", type=int, required=True)
    parser.add_argument("--calibration", required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    cfg = bd.SurveyConfig(data_dir=args.data_dir, unit=args.unit, calibration=args.calibration)
    counts = estimate(cfg, args.workers)
    table = pd.DataFrame(counts).T.fillna(0).astype(int).sort_index(axis=1)
    table["drops"] = table.sum(axis=1)
    table["most_common"] = [c.most_common(1)[0][0] if c else None for c in counts.values()]
    print(table.to_string())


if __name__ == "__main__":
    main()
