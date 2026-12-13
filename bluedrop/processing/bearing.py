"""Contact area and dynamic and quasi-static bearing capacity of a drop."""
import numpy as np
import pandas as pd

from bluedrop.constants import GRAVITY
from bluedrop.mechanics.bearing import calc_dyn_bearing_capacity, calc_qs_bearing_capacity
from bluedrop.geometry import circle_area
from bluedrop.geometry import tip_contact_area

AREA_TYPES = ("mantle", "projected")


def contact_area(depth, tip, area_type):
    """Soil contact area (m^2) at each penetration depth (m) for "mantle" or "projected" area."""
    if area_type not in AREA_TYPES:
        raise ValueError(f"area_type must be one of {AREA_TYPES}")
    return tip_contact_area(penetration_depth=depth, area_type=area_type, tip_type=tip.tip_type,
                                  tip_props=tip.as_table(), value_col="value")


def dynamic_bearing(impulse, area, tip, water_drop, drag_coeff=0.0, gravity=GRAVITY, rho_water=1020,
                    rho_air=1.293):
    """
    Dynamic bearing capacity (Pa) from the impulse accel (m/s^2, gravity removed) and velocity (m/s).
    The drag force uses the frontal area pi * base_radius^2.
    """
    return calc_dyn_bearing_capacity(pffp_accel=impulse["accel"], pffp_velocity=impulse["velocity"],
                                     pffp_mass=tip["pffp_mass"], pffp_frontal_area=circle_area(tip["base_radius"]),
                                     soil_contact_area=area, pffp_volume=tip["pffp_volume"], water_drop=water_drop,
                                     drag_coeff=drag_coeff, gravity=gravity, rho_water=rho_water, rho_air=rho_air)


def qsbc_column(area_type, correction, k_factor):
    """Column name, `qsbc_<area[:4]>_<k>` for "log" and `qsbc_<area[:4]>_<correction>_<k>` for the others."""
    if correction == "log":
        return f"qsbc_{area_type[:4]}_{k_factor}"
    return f"qsbc_{area_type[:4]}_{correction}_{k_factor}"


def bearing_table(impulse, tip, water_drop, area_type, k_factors=(), correction="log", ref_velocity=0.02,
                  drag_coeff=0.0):
    """
    Contact area, q_dyn and q_sbc for each k factor, one row per impulse sample.
    """
    area = np.asarray(contact_area(impulse["displacement"], tip, area_type))
    table = pd.DataFrame({f"contact_area_{area_type}": area}, index=impulse.index)
    qdyn = np.asarray(dynamic_bearing(impulse, area, tip, water_drop, drag_coeff))
    table[f"qDyn_{area_type}"] = qdyn
    for k in k_factors:
        table[qsbc_column(area_type, correction, k)] = calc_qs_bearing_capacity(
            velocity=impulse["velocity"], correction=correction, q_dyn=qdyn, k_factor=k,
            ref_velocity=ref_velocity)
    return table
