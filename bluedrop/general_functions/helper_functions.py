"""Unit conversions."""


def convert_length_units(val, input_unit, output_unit):
    # Purpose: Convert one length unit to another
    """
    Convert a length value from one unit to another.

    Parameters
    ----------
    
    val : float
        The length value to be converted.
    input_unit : str
        The unit of the input value. Must be one of "cm", "mm", "m".
    output_unit : str
        The desired output unit. Must be one of "cm", "mm", "m".

    Returns
    -------
    
    float
        The converted length value.

    Notes
    -----
    
    The function first converts the input value to meters and then to the desired output unit.
    
    """

    input_to_standard = {
        "cm":1e-2,
        "mm":1e-3,
        "m" : 1.0
    }
    standard_to_output = {
        "cm":1/input_to_standard["cm"],
        "mm":1/input_to_standard["mm"],
        "m" :1/input_to_standard["m"]
    }

    # Convert the val to standard value
    standard = val * input_to_standard[input_unit]

    # Conver the standard valuye to the desired output
    output_val = standard * standard_to_output[output_unit]

    return output_val

def convert_mass_units(val, input_unit, output_unit):
    # Purpose: Convert one mass unit to another
    """
    Convert a mass value from one unit to another.

    Parameters
    ----------
    
    val : float
        The mass value to be converted.
    input_unit : str
        The unit of the input value. Must be one of "g", "lb", "kg".
    output_unit : str
        The desired output unit. Must be one of "g", "lb", "kg".

    Returns
    -------
    
    float
        The converted mass value.

    Notes
    -----
    
    The function first converts the input value to kilograms and then to the desired output unit.
    """

    # Convert everything to kg
    input_to_standard = {
        "g" :1e-3,
        "lb":0.453592,
        "kg":1
    }
    standard_to_output = {
        "g":1/input_to_standard["g"],
        "lb":1/input_to_standard["lb"],
        "kg" :1/input_to_standard["kg"]
    }

    # Convert the val to standard value
    standard = val * input_to_standard[input_unit]

    # Conver the standard valuye to the desired output
    output_val = standard * standard_to_output[output_unit]

    return output_val
