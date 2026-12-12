"""
Check the vectorized binary reading and accelerometer stitching against simple per-value reference
implementations.
"""
import numpy as np
import pandas as pd
import pytest

from bluedrop.io.raw import UnreadableFileError, decode_integers, read_raw
from bluedrop.processing.stitch import stitch_accelerometers


def test_decode_integers():
    rng = np.random.default_rng(0)
    raw = rng.integers(0, 256, 3002, dtype=np.uint8)
    for byte_order in ["big", "little"]:
        for signed in [True, False]:
            expected = [int.from_bytes(raw[i:i + 3].tobytes(), byteorder=byte_order, signed=signed)
                        for i in range(0, 3000, 3)]
            np.testing.assert_array_equal(decode_integers(raw, 3, byte_order, signed), expected)


def test_read_raw_ignores_incomplete_last_row(tmp_path):
    rng = np.random.default_rng(1)
    raw = rng.integers(0, 256, 30 * 5 + 7, dtype=np.uint8)
    path = tmp_path / "bLog0001.bin"
    path.write_bytes(raw.tobytes())
    data = read_raw(str(path))
    assert data.num_rows == 5 and data.trailing_bytes == 7
    np.testing.assert_array_equal(data.counts.ravel(), decode_integers(raw[:150]))


def test_read_raw_empty_file(tmp_path):
    path = tmp_path / "bLog0002.bin"
    path.write_bytes(b"")
    with pytest.raises(UnreadableFileError):
        read_raw(str(path))


def tightest_sensor_reference(row, resolutions):
    """
    Row by row version of the stitching rule.
    """
    value = np.nanmax(np.abs(row)) if not np.all(np.isnan(row)) else np.nan
    valid = [res for res in resolutions if res >= value]
    chosen = min(valid) if valid else max(resolutions)
    return row[resolutions.index(chosen)]


def test_stitch_accelerometers():
    labels = ["2g_accel", "18g_accel", "50g_accel", "250g_accel"]
    resolutions = [1.7, 18, 50, 250]
    rng = np.random.default_rng(1)
    values = rng.uniform(-5, 300, size=(2000, len(labels)))
    values[5, :] = np.nan                    # all NaN row
    values[6, 1] = np.nan                    # partial NaN row
    values[7, :] = [400, 400, 400, 400]      # larger than every sensor range
    values[8, :] = [-1.7, -5.2, -5.3, -5.4]  # negative reading beyond the 2g range
    df = pd.DataFrame(values, columns=labels)

    expected = [tightest_sensor_reference(row, resolutions) for row in values]
    stitched = stitch_accelerometers(df, labels)
    np.testing.assert_array_equal(stitched, expected)
    assert stitched[7] == 400
    assert stitched[8] == -5.2


def test_stitch_single_accelerometer():
    df = pd.DataFrame({"2g_accel": [0.5, 1.0, 3.0]})
    np.testing.assert_array_equal(stitch_accelerometers(df, ["2g_accel"]), [0.5, 1.0, 3.0])


def test_shift_samples():
    from bluedrop.io.calibration import shift_samples
    v = np.array([1.0, 2.0, 3.0, 4.0])
    np.testing.assert_array_equal(shift_samples(v, 1), [2.0, 3.0, 4.0, 4.0])
    np.testing.assert_array_equal(shift_samples(v, -2), [1.0, 1.0, 1.0, 2.0])
    np.testing.assert_array_equal(shift_samples(v, 0), v)


def test_calibration_sample_shifts_loaded():
    from bluedrop.io import load_calibration
    cal = load_calibration(3, "Texas_2018")
    assert cal.shifts == {"50g_accel": 1, "250g_accel": 1}
    assert load_calibration(9, "October_2023").shifts == {}
