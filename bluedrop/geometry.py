"""Tip geometry: surface areas and the soil contact area of the cone, blunt and parabola tips."""
import numpy as np
import pandas as pd

from bluedrop.constants import TIP_TYPES

def cylinder_surface_area(radius, height):
    r"""
    Purpose: Calculates the Surface area of a cylinder
    where:
        radius: Radius of the cylinder
        height of the cylinder

    Parameters
    ----------

    radius : float
        The radius of the cylinder's base, typically in units of length (e.g., meters).
    height : float
        The height of the cylinder, typically in units of length (e.g., meters).

    Returns
    -------

    float
        The total surface area of the cylinder, typically in square units (e.g., square meters).

    Notes
    -----

    The total surface area is calculated as the sum of the area of the two circular bases and the area of the lateral surface. The formula used is:

    .. math::

        A_{\text{total}} = 2 \pi r^2 + 2 \pi r h

    where:
    - :math:`r` is the radius of the cylinder's base.
    - :math:`h` is the height of the cylinder.
    - :math:`\pi` is a mathematical constant approximately equal to 3.14159.

    Example
    -------

    Calculate the surface area of a cylinder with a radius of 3 units and a height of 5 units:

    >>> radius = 3
    >>> height = 5
    >>> surface_area = cylinder_surface_area(radius, height)
    >>> print(surface_area)
    150.79644737231007  # example output

    """
    baseArea = np.pi * radius**2 # Surface area of the base of the cylinder
    sideArea = 2 * np.pi * radius * height # Surface area on the side of the cylinder
    totalSurfaceArea = baseArea + sideArea
    return totalSurfaceArea

def cone_lateral_surface_area(radius, height):
    """
    Calculates the lateral surface area of a cone.

    Parameters
    ----------

    radius : float
        The radius of the base of the cone.
    height : float
        The height of the cone, measured perpendicular to the base.

    Returns
    -------

    float
        The lateral surface area of the cone.

    Notes
    -----

    The lateral surface area of a cone is calculated using the formula:
        A = π * radius * sideSlope
    where the sideSlope (slant height) of the cone is calculated as:
        sideSlope = sqrt(height^2 + radius^2)
    """
    return np.pi * radius * np.sqrt(height**2 + radius**2)

def circle_area(radius):
    """
    Calculates the area of a circle.

    Parameters
    ----------

    radius : float
        The radius of the circle.

    Returns
    -------

    float
        The area of the circle.

    Notes
    -----
    
    The area of a circle is calculated using the formula:
        A = π * radius^2
    """

    return np.pi * radius**2

def parabola_surface_area(depth, radius_coeff):
    r"""
    Calculate the lateral surface area of a parabolic tip up to a given depth.

    The tip radius at a distance z from the point is r(z) = sqrt(r_c z). The surface of revolution
    from z = 0 to z = d is

        A = \int_0^d 2 \pi r(z) \sqrt{1 + (dr/dz)^2} dz = \int_0^d 2 \pi \sqrt{r_c z + r_c^2/4} dz

    which has the analytic solution

        A_{mantle} = \frac{4}{3} \frac{\pi}{r_c} \left[ \left( r_c d + \frac{r_c^2}{4} \right)^{3/2} - \left( \frac{r_c^2}{4} \right)^{3/2} \right]

    where:
        r_c : radius coefficient, r^2 = r_c d (length units, same as depth)
        d   : depth of penetration measured from the tip

    Parameters
    ----------
    
    depth : float
        The depth of penetration measured from the tip. Must be zero or positive.
    radius_coeff : float
        The radius coefficient in the same length units as depth. Must be positive.

    Returns
    -------

    float
        The lateral surface area of the parabolic tip, zero when depth is zero.

    Examples
    --------
    >>> parabola_surface_area(10, 5)
    334.23874119161055
    """
    if depth < 0 or radius_coeff <= 0:
        raise ValueError("depth must be zero or positive and radius_coeff must be positive.")

    area = 4/3 * np.pi/radius_coeff * ( (radius_coeff * depth + radius_coeff**2/4)**(3/2) - (radius_coeff**2/4)**(3/2) )

    return area


def tip_contact_area(penetration_depth, area_type, tip_type, tip_props, value_col):
    """
    Wrapper for the contact area functions for all cones.

    Assumes a consistent set of units.

    Parameters
    ----------

    penetration_depth : array-like
        Array of depths the FFP has penetrated.
    area_type : str
        Calculation type for the area, either "mantle" or "projected".
    tip_type : str
        Type of the tip, either "blunt", "cone", or "parabola".
    tip_props : pandas.DataFrame
        DataFrame containing the tip properties required for the area calculation.
    value_col : str
        The column name in `tip_props` that contains the tip property values.

    Returns
    -------
    
    area : array-like
        Calculated contact area.

    Raises
    ------

    TypeError
        If `tip_props` is not a pandas DataFrame.
    ValueError
        If `tip_type` is not a valid type. Valid options are "blunt", "cone", or "parabola".

    Notes
    -----

    This function assumes a consistent set of units for all input parameters.

    Examples
    --------

    >>> import pandas as pd
    >>> tip_props = pd.DataFrame({
    ...     'Properties': ['tip_height', 'base_radius', 'tip_radius', 'radius_coeff'],
    ...     'Values': [10, 5, 1, 0.5]
    ... })
    >>> penetration_depth = [1, 2, 3]
    >>> tip_contact_area(penetration_depth, 'projected', 'cone', tip_props, 'Values')
    [calculated area array]
    """

    if not isinstance(tip_props, pd.DataFrame):
        raise TypeError("Tip props should be a dataframe of the tip properties") 
    
    # Unpack the general tip properties
    tip_height = tip_props.loc[tip_props["Properties"] == "tip_height"][value_col].iloc[0]
    base_radius = tip_props.loc[tip_props["Properties"] == "base_radius"][value_col].iloc[0] 

    # Calc area for cone tip
    match tip_type:
        case "cone":
            # Unpack the cone properties
            tip_radius = tip_props.loc[tip_props["Properties"] == "tip_radius"][value_col].iloc[0] 

            area = cone_contact_area(penetration_depth, tip_height, base_radius, tip_radius,  area_type)

        # Calc area for blunt tip
        case "blunt":
            area = blunt_contact_area(penetration_depth, tip_height, base_radius, area_type)
        
        case "parabola":
            # Unpack the radius coefficient
            radius_coeff = tip_props.loc[tip_props["Properties"] == "radius_coeff"][value_col].iloc[0]

            area = parabola_contact_area(penetration_depth, tip_height, area_type, radius_coeff)
        case _: 
            raise ValueError("{} is not a valid contact area calculation type\n \
                             Valid options are {}".format(tip_type, TIP_TYPES))
    return area 

#TODO: Could use a mask to calc the values for the whole array that is below the tip_height and init array for the part that is above

def cone_contact_area(penetration_depth, tip_height, base_radius, tip_radius, area_type):
    """ 
    Purpose: calculates the contact area for the cone top of the FFP

    where:
        penetration_depth: Array of penetration depth values
        base_radius: Radius of the Cone at the base (Circular side)
        tip_radius: Radius of the cone tip (is not zero)
        tip_height: Height of the cone when measured normal to the circular base
        area_type: Selection of mantle or projected

    return: Array of calculated contact area values for each penetration depth.
    rtype: np.ndarray
    raises ValueError: If `area_type` is not "mantle" or "projected"
    """

    # Init array to store area
    area = np.ones(len(penetration_depth))

    # Calc cone side slope
    coneSideSlope = (base_radius-tip_radius)/tip_height

    for i, depth in enumerate(penetration_depth):
        
        # if the depth is greater than the tip_height of the cone
        if depth > tip_height:
            # decrease the depth used in the calculation to the tip_height
            depth = tip_height
        
        # Calc the radius
        radius = tip_radius + depth * coneSideSlope

        # Check area selection
        if area_type == "mantle":
            # if selected calc mantle area (Same as surface area without the base of cone)
            area[i] = cone_lateral_surface_area(radius, depth)

        elif area_type == "projected":
            # if selected calc projected area
            area[i] = circle_area(radius)

        else: 
            return ValueError("area_type must be mantle or projected. Currently is: {}".format(area_type))

    return area

def blunt_contact_area(penetration_depth, tip_height, base_radius, area_type):
    """
    Purpose: Calc contact area for the blunt pffp tip
    
    where:
        penetration_depth: Array of penetration depth values
        tip_height: Height of the tip measured normal to the circular base
        base_radius: Radius of the Cone at the base (Circular side)
        area_type: Selection of mantle or projected
    """
    # init array to store area calcs
    area = np.zeros(len(penetration_depth))

    for i, depth in enumerate(penetration_depth):
        # if the depth is greater than the tip_height of the blunt cylinder
        if depth > tip_height:
            # decrease the depth used in the calculation to the tip_height
            depth = tip_height
        
        # Check the tip_height in one line than calc the area in one line instead of looping
        # radius is constant for cylinder
        radius = base_radius

        # Check area selection
        if area_type == "mantle":
            # if selected calc mantle area (Surface Area of a cylinder)
            area[i] = cylinder_surface_area(radius, depth)

        elif area_type == "projected":
            # if selected calc projected area
            area[i] = circle_area(radius)

        else: 
            return ValueError("area_type must be mantle or projected. Currently is: {}".format(area_type))
        
    return area

def parabola_contact_area(penetration_depth, tip_height, area_type, radius_coeff = 2.4184):
    r"""
    Purpose: Calc the contact area for the parabolic type of  the bluedrop

    where:
    penetration_depth: Array of penetration depth values
    tip_height: Height of the tip measured normal to the circular base
    area_type: Selection of mantle or projected
    radius_coeff: The coefficient required to calc the radius of the parabola from the depth of penetration
                  radius = \sqrt{depth/a} where a is from the parabola eqn. depth = a * radius^{2}
    """
    # init array to store the area calcs
    area = np.zeros(len(penetration_depth))

    for i, depth in enumerate(penetration_depth):
        #if the depth  is greater than the max length of the parabolic  cylinder
        if depth  > tip_height:
            # decrease the depth used in the calculatiion to the tip_height
            depth = tip_height

        # calc the radius
        radius = np.sqrt(radius_coeff * depth) 

        # Check area selection
        if area_type == "mantle":
            # if selected  calc mantle area (Surface area of a parabola with the form y = f(x) = a*x^{2})
            area[i] = parabola_surface_area(depth, radius_coeff)
        
        elif area_type == "projected":
            #if selected calc projected area
            area[i] = circle_area(radius)
    
    return area