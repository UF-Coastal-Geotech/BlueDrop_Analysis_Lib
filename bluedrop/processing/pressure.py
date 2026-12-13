"""
Pore pressure corrections for a moving probe.

While the probe falls through water the pore pressure sensor (behind the cone, u2) reads less than the
hydrostatic pressure, for two reasons:

- Bernoulli: the water speeds up around the base of the cone, which lowers the pressure at the filter by
  1/2 rho v^2 Cp with Cp < 0 (Mumtaz 2018, CFD: Cp = -0.5 at 6 m/s).
- Filter lag: the porous filter responds to pressure changes with a delay tau, so while the pressure rises the
  reading trails it by about tau * dp/dt.

Fitting both to the falls of 101 PRJ-2661 / Mouth_1 water drops (measured minus hydrostatic, hydrostatic from the
integrated fall distance) gives Cp = -0.24 to -0.62 (river surveys, about -0.4) and tau = 60 to 200 ms (about
75 ms), R^2 0.94-0.98. Without the lag term the fitted Cp depends on the speed, which is why a single Cp from CFD
at 6 m/s under-corrects slower drops.

The Bernoulli term is only applied until the impact (it isn't valid once the probe is in the sediment); the lag
correction is a property of the sensor and applies throughout.
"""
import numpy as np

from bluedrop.constants import GRAVITY, SAMPLE_RATE_HZ

# Fitted on the PRJ-2661 river drops, see tools/fit_pressure.py
DEFAULT_PRESSURE_CP = -0.4
DEFAULT_PRESSURE_LAG_S = 0.075
RHO_WATER = 1000.0


def smoothed_derivative(values, window_s=0.02):
    """Time derivative (per s) of a signal sampled at SAMPLE_RATE_HZ, smoothed with a centred moving average."""
    values = np.asarray(values, dtype=float)
    if len(values) < 2:
        return np.zeros(len(values))
    # The kernel can't be longer than the signal: np.convolve(mode="same") returns the longer of the two
    n = min(max(int(window_s * SAMPLE_RATE_HZ), 1), len(values))
    kernel = np.ones(n) / n
    smooth = np.convolve(values, kernel, mode="same")
    return np.gradient(smooth) * SAMPLE_RATE_HZ


def correct_pressure(pressure_kpa, velocity_m_s, impact_index, cp=DEFAULT_PRESSURE_CP, lag_s=DEFAULT_PRESSURE_LAG_S,
                     rho=RHO_WATER):
    """
    Corrected pore pressure (kPa).

    Parameters
    ----------
    pressure_kpa : numpy.ndarray
        Measured pore pressure.
    velocity_m_s : numpy.ndarray
        Downward velocity of the probe at the same samples (NaN where unknown).
    impact_index : int
        Position of the impact start in the arrays; the Bernoulli term is only applied before it.
    cp : float
        Pressure coefficient at the filter (negative: the reading is below the hydrostatic pressure).
    lag_s : float
        Response time of the filter (s).
    rho : float
        Water density (kg/m^3).
    """
    pressure_kpa = np.asarray(pressure_kpa, dtype=float)
    corrected = pressure_kpa + lag_s * smoothed_derivative(pressure_kpa)
    v = np.nan_to_num(np.asarray(velocity_m_s, dtype=float), nan=0.0)
    bernoulli = -0.5 * rho * v ** 2 * cp / 1e3
    bernoulli[max(impact_index, 0):] = 0.0
    return corrected + bernoulli


def drop_pressure(pressure_kpa, drop, origin=0, cp=DEFAULT_PRESSURE_CP, lag_s=DEFAULT_PRESSURE_LAG_S,
                  rho=RHO_WATER):
    """
    Pressure profile of a processed drop from its release to the end of the impact.

    `pressure_kpa` is the pore pressure of the drop's file (or with neighbouring files, `origin` being the start of
    the drop's file in it). Samples outside the array (e.g. a release in the previous file) are NaN.

    Returns
    -------
    pandas.DataFrame indexed like `drop.release` with columns
        pressure_kpa : measured
        pressure_corrected_kpa : corrected (`correct_pressure`)
        excess_pore_pressure_kpa : during the impact, corrected pressure minus the hydrostatic pressure at the
            filter, taken as the corrected pressure at the impact start plus rho g (penetration depth); NaN before.
    """
    import pandas as pd

    w = drop.window
    index = drop.release.index.to_numpy()
    positions = index + origin
    inside = (positions >= 0) & (positions < len(pressure_kpa))
    measured = np.full(len(index), np.nan)
    measured[inside] = np.asarray(pressure_kpa, dtype=float)[positions[inside]]
    velocity = -drop.release["velocity"].to_numpy()
    impact = int(w.impulse_start - w.release)

    corrected = np.full(len(index), np.nan)
    if inside.any():
        first, last = np.argmax(inside), len(inside) - np.argmax(inside[::-1])
        corrected[first:last] = correct_pressure(measured[first:last], velocity[first:last], impact - first, cp,
                                                 lag_s, rho)

    excess = np.full(len(index), np.nan)
    depth = drop.impulse["displacement"].reindex(index).to_numpy()
    if 0 <= impact < len(index) and np.isfinite(corrected[impact]):
        hydrostatic = corrected[impact] + rho * GRAVITY * depth / 1e3
        excess[impact:] = corrected[impact:] - hydrostatic[impact:]
    return pd.DataFrame({"pressure_kpa": measured, "pressure_corrected_kpa": corrected,
                         "excess_pore_pressure_kpa": excess}, index=index)
