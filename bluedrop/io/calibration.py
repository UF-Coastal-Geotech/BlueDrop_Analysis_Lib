"""
Calibration factors that convert raw counts to engineering units: value = (raw + offset) / scale. Accelerometers
convert to g and the pressure sensor to psi.

The factors live in `bluedrop/data/BlueDrop_Calibration_Factors.xlsx`, one sheet per unit (`bluedrop_<id>`)
with `<date>_offset`, `<date>_scale` and `<date>_sample_shift` columns. The sample shift lines channels up in time:
the 50g and 250g sensors record events one sample after the 2g and 18g sensors (issue #8), so their shift is +1
(`tools/estimate_sensor_shifts.py` measures it).
"""
from dataclasses import dataclass, field
import os

import numpy as np
import pandas as pd

from bluedrop.io.raw import SENSOR_COLUMNS

PSI_TO_KPA = 6.89476

# Shipped with the package; pass another file to use your own
DEFAULT_CALIBRATION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data",
                                        "BlueDrop_Calibration_Factors.xlsx")


@dataclass
class Calibration:
    """
    Offset and scale for each sensor of one BlueDrop unit.

    Attributes
    ----------
    unit : int
        BlueDrop unit id.
    date : str
        Calibration name, e.g. "Texas_2018".
    offsets, scales : dict
        Per sensor name, e.g. {"2g_accel": -38285.6, ...}.
    shifts : dict
        Whole samples each sensor is shifted by, value[i] = converted[i + shift]. Missing sensors aren't shifted.
    """
    unit: int
    date: str
    offsets: dict = field(default_factory=dict)
    scales: dict = field(default_factory=dict)
    shifts: dict = field(default_factory=dict)


def load_calibration(unit, date, file=DEFAULT_CALIBRATION_FILE):
    """
    Load the calibration for a unit and date from the calibration spreadsheet.
    """
    sheet = pd.read_excel(file, sheet_name=f"bluedrop_{unit}")
    offset_col, scale_col = f"{date}_offset", f"{date}_scale"
    if offset_col not in sheet.columns:
        dates = [c[:-len("_offset")] for c in sheet.columns if c.endswith("_offset")]
        raise KeyError(f"No calibration '{date}' for BlueDrop {unit}. Available: {dates}")
    shift_col = f"{date}_sample_shift"
    shifts = dict(zip(sheet["Sensor"], sheet[shift_col].astype(int))) if shift_col in sheet.columns else {}
    return Calibration(unit=unit, date=date,
                       offsets=dict(zip(sheet["Sensor"], sheet[offset_col])),
                       scales=dict(zip(sheet["Sensor"], sheet[scale_col])),
                       shifts={k: v for k, v in shifts.items() if v != 0})


def shift_samples(values, shift):
    """
    values[i + shift] at position i. The samples shifted in at the end (or start) repeat the last (or first) value,
    so a file processed on its own keeps its length.
    """
    if shift == 0:
        return values
    out = np.empty_like(values)
    if shift > 0:
        out[:-shift] = values[shift:]
        out[-shift:] = values[-1]
    else:
        out[-shift:] = values[:shift]
        out[:-shift] = values[0]
    return out


def calibrate(raw, calibration, pressure_unit="kPa"):
    """
    Convert raw counts to engineering units.

    Parameters
    ----------
    raw : RawFile
    calibration : Calibration
    pressure_unit : {"kPa", "psi"}, optional

    Returns
    -------
    pandas.DataFrame
        One column per sensor in SENSOR_COLUMNS: accelerations in g, pore pressure in `pressure_unit`.
    """
    data = {}
    for name in SENSOR_COLUMNS:
        values = (raw.column(name) + calibration.offsets[name]) / calibration.scales[name]
        data[name] = shift_samples(values, calibration.shifts.get(name, 0))
    df = pd.DataFrame(data)

    if pressure_unit == "kPa":
        df["pore_pressure"] = df["pore_pressure"] * PSI_TO_KPA
    elif pressure_unit != "psi":
        raise ValueError("pressure_unit must be 'kPa' or 'psi'")
    return df
