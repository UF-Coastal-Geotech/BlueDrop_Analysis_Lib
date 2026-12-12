"""
Tip (cone, parabola, blunt) properties from `bluedrop/data/BlueDrop_Cone_Values.xlsx`, one sheet per unit
with a `<tip type>_<date>` column. Lengths in the sheet are in cm and converted to m here.
"""
from dataclasses import dataclass
import os

import pandas as pd

from bluedrop.general_functions.global_constants import ALLOWED_TIP_TYPES_LIST
from bluedrop.general_functions.helper_functions import convert_length_units, convert_mass_units

# Shipped with the package; pass another file to use your own
DEFAULT_TIP_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data",
                                "BlueDrop_Cone_Values.xlsx")

# Properties that are lengths, radius_coeff too since radius^2 = radius_coeff * depth
LENGTH_PROPERTIES = {"cone": ["tip_height", "base_radius", "tip_radius"],
                     "parabola": ["tip_height", "base_radius", "radius_coeff"],
                     "blunt": ["tip_height", "base_radius"]}


@dataclass
class Tip:
    """
    Tip and probe properties in SI units (kg, m, m^3).

    `properties` has one entry per row of the tip sheet, e.g. {"pffp_mass": 7.71, "base_radius": 0.04375, ...}.
    """
    tip_type: str
    date: str
    properties: dict

    def __getitem__(self, name):
        return self.properties[name]

    def as_table(self):
        """The properties in the table form used by the contact area functions."""
        return pd.DataFrame({"Properties": list(self.properties), "value": list(self.properties.values())})


def load_tip(unit, tip_type="cone", date="April_2024", file=DEFAULT_TIP_FILE):
    """
    Load the tip properties of a unit and convert them to SI units.
    """
    if tip_type not in ALLOWED_TIP_TYPES_LIST:
        raise ValueError(f"Tip type {tip_type} isn't one of {ALLOWED_TIP_TYPES_LIST}")
    sheet = pd.read_excel(file, sheet_name=f"bluedrop_{unit}")
    col = f"{tip_type}_{date}"
    if col not in sheet.columns:
        raise KeyError(f"No tip column '{col}' for BlueDrop {unit}. Available: {list(sheet.columns[2:])}")

    properties = {}
    for name, unit_name, value in zip(sheet["Properties"], sheet["units"], sheet[col]):
        if name == "pffp_mass":
            value = convert_mass_units(value, unit_name, "kg")
        elif name in LENGTH_PROPERTIES[tip_type]:
            value = convert_length_units(value, unit_name, "m")
        properties[name] = value
    return Tip(tip_type=tip_type, date=date, properties=properties)
