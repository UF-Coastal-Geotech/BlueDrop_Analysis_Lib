"""Integrating deceleration to velocity and penetration depth."""
import numpy as np
import pandas as pd
from scipy.integrate import cumulative_trapezoid

from bluedrop.general_functions.global_constants import GRAVITY_CONST, SAMPLE_RATE_HZ


def sample_times(num_samples):
    """Time of each sample in s."""
    return np.arange(num_samples) / (SAMPLE_RATE_HZ * 60) * 60.0


def integrate_drop(accel_g, window, origin=0):
    """
    Integrate a drop from its release to the end of the impulse.

    The sensor reads 1 g at rest, so the probe acceleration is (reading - 1 g). Velocity and displacement are
    integrated from rest at the release.

    Parameters
    ----------
    accel_g : numpy.ndarray
        Stitched acceleration in g. Can include neighbouring files.
    window : DropWindow
        A complete window, indices relative to `origin`.
    origin : int, optional
        Position in `accel_g` of the start of the drop's file. Times are measured from there.

    Returns
    -------
    release : pandas.DataFrame
        From release to impulse end: Time (s), accel (m/s^2, gravity removed), velocity (m/s, downward negative),
        displacement (m, downward negative). Indexed by sample relative to the file start (negative in the
        previous file).
    impulse : pandas.DataFrame
        From impulse start to end: Time (s), accel (m/s^2), velocity (m/s, positive downward), displacement (m,
        penetration depth from the impulse start). Same index.
    """
    index = np.arange(window.release, window.impulse_end)
    rel = slice(window.release + origin, window.impulse_end + origin)
    # Same expression as sample_times so times are identical to processing the file on its own
    time_s = index / (SAMPLE_RATE_HZ * 60) * 60.0

    accel = accel_g[rel] * GRAVITY_CONST - GRAVITY_CONST
    velocity = cumulative_trapezoid(accel, time_s, initial=0.0)
    displacement = cumulative_trapezoid(velocity, time_s, initial=0.0)
    release = pd.DataFrame({"Time": time_s, "accel": accel, "velocity": velocity,
                            "displacement": displacement}, index=index)

    imp = release.loc[window.impulse_start:window.impulse_end - 1].copy()
    imp["velocity"] = -1 * imp["velocity"]
    imp["displacement"] = -1 * (imp["displacement"] - imp["displacement"].iloc[0])
    return release, imp
