from bluedrop.mechanics.white import (calc_white_qnet_dyn,
                                                            calc_qnet_undrained,
                                                            find_qnet_dry)

import numpy as np

# Libary imports
# Standard imports

# Lib imports

def test_calc_qNet_dyn_at_vel():
    """
    
    """
    #NOT CURRENTLY SETUP/WORKING

def test_calc_white_qNet_dyn():
    '''Test the net dynamic bearing resistance q_{net, dyn}, also referred to as the "backbone curve" equation. This is a test.'''

    #Given Values
    q_net_ud = 105 #[kPa]
    q_net_d = 230 #[kPa] 
    V = 5.6 #[m/s]
    V_50 = 1.0 #[m/s]

    # Expected result
    expected_white_qNet_dyn =  123.939

    # Call the function
    result = calc_white_qnet_dyn(q_net_ud,q_net_d,V,V_50)

    # Check if the result is correct
    print("test_calc_white_qNet_dyn")
    np.testing.assert_almost_equal(result,expected_white_qNet_dyn, decimal = 3)

def test_calc_qNet_undrained():
    '''Test the Net undrained bearing resistance from Undrained strength (Su) and a cone factor (Nkt) equation. This is a test.'''

    #Given Values
    undrained_strength = 250 #[kPa]
    Nkt = 12 #[cone factor default value]

    # Expected result
    expected_qNet_undrained = 3000 

    # Call the function
    result = calc_qnet_undrained(undrained_strength,Nkt)

    # Check if the result is correct
    print("test_calc_qNet_undrained")
    np.testing.assert_almost_equal(result,expected_qNet_undrained, decimal = 6)

def test_find_qNet_dry():
    '''Test the det drained bearing resistance solver. This is a test.'''

    #Given Values
    q_net_d_guess = 100 #[kPa]
    q_net_dyn = 123.939 #[kPa]
    relative_density = 60 #[%]
    V = 5.6 #[m/s]
    V_50 = 1 #[m/s]
    Q = 10 #[crushing coefficient default value]
    phi_cv = 32 #[degrees]
    Nkt = 12 #[cone factor default value]

    # Hand Calc for p_f: 21662.40033777
    # Hand Calc for su: 13942.0421555
    # Hand Calc for q_net_ud: 167304.505866
    # Hand Calc for q_net_dyn_calc: 141670.4898257

    # Expected result
    expected_qNet_dry = 141846.5508257

    # Call the function
    result = find_qnet_dry(q_net_d_guess, q_net_dyn, relative_density, V, V_50, Q, phi_cv, Nkt)

    # Check if the result is correct
    print("test_calc_qNet_undrained")
    np.testing.assert_almost_equal(result,expected_qNet_dry, decimal = 6)

#def test_find_qNet_dry2(): 
    '''Test the det drained bearing resistance solver. This is a test.'''
    '''
    #Given Values
    q_net_d_guess = 100 #[kPa]
    q_net_dyn = 123.939 #[kPa]
    depth = 1.5 #[m]
    V = 5.6 #[m/s]
    V_50 = 1 #[m/s]
    Q = 10 #[crushing coefficient default value]
    phi_cv = 32 #[degrees]
    Nkt = 12 #[cone factor default value]

    # Hand Calc for relative_density: -0.6943092560273
    # Hand Calc for p_f: 92993.081908145
    # Hand Calc for su: 59850.868228701
    # Hand Calc for q_net_ud: 71810.41874441
    # Hand Calc for q_net_dyn_calc: 609405.80984374
    # Expected result
    expected_qNet_dry2 = 609405.80984374

    # Call the function
    result = find_qnet_dry_jamiolkowski(q_net_d_guess, q_net_dyn, depth, V, V_50, Q, phi_cv, Nkt)
    
    # Check if the result is correct
    print("test_calc_qNet_undrained")
    np.testing.assert_almost_equal(result,expected_qNet_dry2, decimal = 4)
    '''