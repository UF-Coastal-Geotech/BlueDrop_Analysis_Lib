"""Combining the vertical accelerometers into one acceleration record."""
import numpy as np

# Range used for each accelerometer, the 2g sensor switches over before it saturates at ~2 g
SENSOR_RANGES_G = {"2g_accel": 1.7, "18g_accel": 18, "50g_accel": 50, "200g_accel": 200, "250g_accel": 250}


def stitch_accelerometers(accel, labels, ranges=SENSOR_RANGES_G):
    """
    Pick, for every sample, the accelerometer with the smallest range that still contains the largest reading
    magnitude across the sensors. When every sensor is saturated the largest range sensor is used.

    Parameters
    ----------
    accel : pandas.DataFrame
        Calibrated accelerations in g, one column per sensor.
    labels : list of str
        Sensors to use, e.g. ["2g_accel", "18g_accel", "50g_accel", "250g_accel"].

    Returns
    -------
    numpy.ndarray
        Stitched acceleration in g.
    """
    resolutions = np.array([ranges[label] for label in labels])
    values = accel[labels].to_numpy(dtype=float)

    with np.errstate(invalid="ignore"):
        row_max = np.fmax.reduce(np.abs(values), axis=1)
        valid = resolutions[np.newaxis, :] >= row_max[:, np.newaxis]

    valid_res = np.where(valid, resolutions[np.newaxis, :], np.inf)
    col_index = np.where(valid.any(axis=1), np.argmin(valid_res, axis=1), np.argmax(resolutions))
    return values[np.arange(len(values)), col_index]
