"""
Rope drag term in the dynamic bearing capacity of water drops.
"""
import numpy as np
import pandas as pd

import bluedrop as bd
from bluedrop.processing.bearing import bearing_table, rope_length

TIP = bd.load_tip(3, "cone", "April_2024")


def impulse(n=50):
    return pd.DataFrame({"accel": np.full(n, 40.0), "velocity": np.linspace(-5, -1, n),
                         "displacement": np.linspace(0.0, 0.1, n)}, index=np.arange(1000, 1000 + n))


def test_rope_length_counts_from_water_start():
    release = pd.DataFrame({"displacement": -np.linspace(0, 10, 1050)}, index=np.arange(0, 1050))
    imp = impulse()
    np.testing.assert_allclose(rope_length(release, imp.index, 0)[0], 10 * 1000 / 1049)
    np.testing.assert_allclose(rope_length(release, imp.index, 500)[0], 10 * 500 / 1049)


def test_rope_drag_lowers_qdyn_in_water_only():
    imp = impulse()
    rope = np.full(len(imp), 12.0)
    base = bearing_table(imp, TIP, True, "projected", drag_coeff=0.33)["qDyn_projected"]
    with_rope = bearing_table(imp, TIP, True, "projected", drag_coeff=0.33, rope_drag_per_m=0.017, rope_length=rope)
    assert (with_rope["qDyn_projected"] < base).all()
    # Same as a drag coefficient of 0.33 + 0.017 * 12
    same = bearing_table(imp, TIP, True, "projected", drag_coeff=0.33 + 0.017 * 12)["qDyn_projected"]
    np.testing.assert_allclose(with_rope["qDyn_projected"], same)
    # No rope drag in air
    air = bearing_table(imp, TIP, False, "projected", drag_coeff=0.33, rope_drag_per_m=0.017, rope_length=rope)
    np.testing.assert_allclose(air["qDyn_projected"], bearing_table(imp, TIP, False, "projected", drag_coeff=0.33)["qDyn_projected"])
