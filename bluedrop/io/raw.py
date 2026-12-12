"""
Reading raw BlueDrop binary files.

Each file holds rows of 10 values, each a 3-byte big-endian signed integer:

    Count, Unknown, 2g, 18g, 50g, pore_pressure, 200g, 55g_x_tilt, 55g_y_tilt, 250g

`Count` is a sample counter that increases by 1 per row and carries on across consecutive files. It's 24-bit
signed so it wraps at 2**24.
"""
from dataclasses import dataclass
import os

import numpy as np

RAW_COLUMNS = ["count", "unknown", "2g_accel", "18g_accel", "50g_accel", "pore_pressure", "200g_accel",
               "55g_x_tilt", "55g_y_tilt", "250g_accel"]
SENSOR_COLUMNS = RAW_COLUMNS[2:]

BYTES_PER_VALUE = 3
COUNTER_MODULUS = 2**24


class UnreadableFileError(Exception):
    """The file can't be read as BlueDrop data, e.g. it's empty."""


@dataclass
class RawFile:
    """
    Raw integer counts from one BlueDrop file.

    Attributes
    ----------
    path : str
        Path of the file.
    counts : numpy.ndarray
        int64 array with shape (rows, 10), columns in the order of RAW_COLUMNS.
    trailing_bytes : int
        Bytes at the end of the file that don't make up a full row (the logger stopped mid write). They're
        ignored.
    """
    path: str
    counts: np.ndarray
    trailing_bytes: int = 0

    @property
    def name(self):
        return os.path.basename(self.path)

    @property
    def num_rows(self):
        return self.counts.shape[0]

    @property
    def counter(self):
        """The sample counter column."""
        return self.counts[:, 0]

    def column(self, name):
        return self.counts[:, RAW_COLUMNS.index(name)]


def decode_integers(raw_bytes, size_byte=BYTES_PER_VALUE, byte_order="big", signed=True):
    """
    Decode a uint8 array of fixed size integers into an int64 array. Trailing bytes that don't make up a full
    integer are ignored.
    """
    num_values = raw_bytes.size // size_byte
    chunks = raw_bytes[:num_values * size_byte].reshape(num_values, size_byte).astype(np.int64)

    if byte_order == "little":
        chunks = chunks[:, ::-1]
    elif byte_order != "big":
        raise ValueError("byte_order must be 'big' or 'little'")

    # Combine the bytes, most significant first
    shifts = 8 * np.arange(size_byte - 1, -1, -1, dtype=np.int64)
    values = (chunks << shifts).sum(axis=1)

    if signed:
        # Two's complement: values with the top bit set are negative
        sign_bit = np.int64(1) << (8 * size_byte - 1)
        values = np.where(values >= sign_bit, values - 2 * sign_bit, values)
    return values


def read_raw(path, num_columns=len(RAW_COLUMNS)):
    """
    Read a BlueDrop binary file.

    Parameters
    ----------
    path : str
        Path of the .bin file.
    num_columns : int, optional
        Values per row. Default 10.

    Returns
    -------
    RawFile

    Raises
    ------
    UnreadableFileError
        If the file has no complete rows.
    """
    raw_bytes = np.fromfile(path, dtype=np.uint8)
    row_bytes = BYTES_PER_VALUE * num_columns
    num_rows = raw_bytes.size // row_bytes
    if num_rows == 0:
        raise UnreadableFileError(f"{os.path.basename(path)} has no complete rows ({raw_bytes.size} bytes)")

    values = decode_integers(raw_bytes[:num_rows * row_bytes])
    return RawFile(path=path, counts=values.reshape(num_rows, num_columns),
                   trailing_bytes=int(raw_bytes.size - num_rows * row_bytes))
