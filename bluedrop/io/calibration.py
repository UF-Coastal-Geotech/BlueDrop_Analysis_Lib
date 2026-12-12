"""
Calibration factors that convert raw counts to engineering units: value = (raw + offset) / scale. Accelerometers
convert to g and the pressure sensor to psi.

The factors live in `calibration_factors/BlueDrop_Calibration_Factors.xlsx`, one sheet per unit (`bluedrop_<id>`)
with `<date>_offset` and `<date>_scale` columns.
"""
from dataclasses import dataclass, field
import os

import numpy as np
import pandas as pd

from bluedrop.io.raw import SENSOR_COLUMNS

PSI_TO_KPA = 6.89476

DEFAULT_CALIBRATION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                                        "calibration_factors", "BlueDrop_Calibration_Factors.xlsx")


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
    """
    unit: int
    date: str
    offsets: dict = field(default_factory=dict)
    scales: dict = field(default_factory=dict)


def load_calibration(unit, date, file=DEFAULT_CALIBRATION_FILE):
    """
    Load the calibration for a unit and date from the calibration spreadsheet.
    """
    sheet = pd.read_excel(file, sheet_name=f"bluedrop_{unit}")
    offset_col, scale_col = f"{date}_offset", f"{date}_scale"
    if offset_col not in sheet.columns:
        dates = [c[:-len("_offset")] for c in sheet.columns if c.endswith("_offset")]
        raise KeyError(f"No calibration '{date}' for BlueDrop {unit}. Available: {dates}")
    return Calibration(unit=unit, date=date,
                       offsets=dict(zip(sheet["Sensor"], sheet[offset_col])),
                       scales=dict(zip(sheet["Sensor"], sheet[scale_col])))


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
        data[name] = (raw.column(name) + calibration.offsets[name]) / calibration.scales[name]
    df = pd.DataFrame(data)

    if pressure_unit == "kPa":
        df["pore_pressure"] = df["pore_pressure"] * PSI_TO_KPA
    elif pressure_unit != "psi":
        raise ValueError("pressure_unit must be 'kPa' or 'psi'")
    return df
