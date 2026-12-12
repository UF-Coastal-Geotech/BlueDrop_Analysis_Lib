"""
Check the vectorized binary reading and accelerometer stitching against simple per-value reference
implementations.
"""
import numpy as np
import pandas as pd

from bluedrop.data_classes.BinaryFile import BinaryFile
from bluedrop.data_classes.pffpFile import pffpFile


def test_read_binary_integers(tmp_path):
    rng = np.random.default_rng(0)
    raw = rng.integers(0, 256, 3002, dtype=np.uint8).tobytes()
    path = tmp_path / "data.bin"
    # 3 * 1000 bytes plus 2 trailing bytes that don't form a full value
    path.write_bytes(raw)
    file = BinaryFile(str(path))

    for byte_order in ["big", "little"]:
        for signed in [True, False]:
            expected = [int.from_bytes(raw[i:i + 3], byteorder=byte_order, signed=signed)
                        for i in range(0, 3000, 3)]
            actual = file.read_binary_integers(3, byte_order, signed)
            np.testing.assert_array_equal(actual, expected)


def tightest_sensor_reference(row, resolutions):
    """
    Row by row version of the stitching rule in pffpFile.stitch_accelerometers.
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
    values[5, :] = np.nan          # all NaN row
    values[6, 1] = np.nan          # partial NaN row
    values[7, :] = [400, 400, 400, 400]  # larger than every sensor range
    values[8, :] = [-1.7, -5.2, -5.3, -5.4]  # negative reading beyond the 2g range
    df = pd.DataFrame(values, columns=labels)

    expected = [tightest_sensor_reference(row, resolutions) for row in values]

    file = pffpFile.__new__(pffpFile)
    file.stitch_accelerometers(df, labels)
    np.testing.assert_array_equal(file.concat_accel.to_numpy(), expected)
    assert file.concat_accel[7] == 400
    assert file.concat_accel[8] == -5.2


def test_stitch_single_accelerometer():
    df = pd.DataFrame({"2g_accel": [0.5, 1.0, 3.0]})
    file = pffpFile.__new__(pffpFile)
    file.stitch_accelerometers(df, ["2g_accel"])
    np.testing.assert_array_equal(file.concat_accel.to_numpy(), [0.5, 1.0, 3.0])
