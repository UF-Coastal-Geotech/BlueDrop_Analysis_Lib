"""
Check the vectorized code paths against the original row-by-row implementations.
"""
import numpy as np
import pandas as pd

from lib.data_classes.BinaryFile import BinaryFile
from lib.data_classes.pffpFile import pffpFile


def test_read_binary_integers_matches_chunked_reader(tmp_path):
    rng = np.random.default_rng(0)
    path = tmp_path / "data.bin"
    # 3 * 1000 bytes plus 2 trailing bytes that don't form a full value
    path.write_bytes(rng.integers(0, 256, 3002, dtype=np.uint8).tobytes())
    file = BinaryFile(str(path))

    for byte_order in ["big", "little"]:
        for signed in [True, False]:
            expected = BinaryFile.binary_arr_2_integer_arr(
                [c for c in file.read_binary(3) if len(c) == 3], byte_order, signed)
            actual = file.read_binary_integers(3, byte_order, signed)
            np.testing.assert_array_equal(actual, expected)


def test_stitch_accelerometers_matches_row_apply():
    labels = ["2g_accel", "18g_accel", "50g_accel", "250g_accel"]
    resolutions = [1.7, 18, 50, 250]
    rng = np.random.default_rng(1)
    values = rng.uniform(-5, 300, size=(2000, len(labels)))
    values[5, :] = np.nan          # all NaN row
    values[6, 1] = np.nan          # partial NaN row
    values[7, :] = [400, 400, 400, 400]  # larger than every sensor range
    df = pd.DataFrame(values, columns=labels)

    expected = df.apply(pffpFile.get_tightest_sensor, axis=1, args=(resolutions, labels))

    file = pffpFile.__new__(pffpFile)
    file.stitch_accelerometers(df, labels)
    pd.testing.assert_series_equal(file.concat_accel, expected, check_names=False)


def test_stitch_single_accelerometer():
    df = pd.DataFrame({"2g_accel": [0.5, 1.0, 3.0]})
    file = pffpFile.__new__(pffpFile)
    file.stitch_accelerometers(df, ["2g_accel"])
    np.testing.assert_array_equal(file.concat_accel.to_numpy(), [0.5, 1.0, 3.0])
