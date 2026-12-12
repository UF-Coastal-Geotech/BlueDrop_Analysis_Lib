"""
Grouping files into recordings: runs of files written back to back, found from the sample counter. A drop can
start in one file of a recording and end in the next.
"""
import os

import numpy as np

from bluedrop.io.raw import BYTES_PER_VALUE, COUNTER_MODULUS, RAW_COLUMNS, decode_integers

ROW_BYTES = BYTES_PER_VALUE * len(RAW_COLUMNS)


def counter_range(path):
    """
    First and last sample counter values and the number of complete rows, read from the first and last row
    only. Returns (None, None, 0) for a file without complete rows.
    """
    size = os.path.getsize(path)
    num_rows = size // ROW_BYTES
    if num_rows == 0:
        return None, None, 0
    with open(path, "rb") as f:
        first = f.read(BYTES_PER_VALUE)
        f.seek((num_rows - 1) * ROW_BYTES)
        last = f.read(BYTES_PER_VALUE)
    values = decode_integers(np.frombuffer(first + last, dtype=np.uint8))
    return int(values[0]), int(values[1]), num_rows


def find_recordings(paths):
    """
    Split files into recordings. Files follow each other when the counter of the first row of a file is one more
    than the counter of the last row of the previous file (modulo 2**24). Files are taken in the given order,
    which should be the order they were written in (sorted by name). Unreadable files are recordings of their own.

    Returns
    -------
    list of list of str
    """
    recordings, current, last = [], [], None
    for path in paths:
        first, end, rows = counter_range(path)
        if rows == 0:
            if current:
                recordings.append(current)
            recordings.append([path])
            current, last = [], None
            continue
        if current and (first - last) % COUNTER_MODULUS != 1:
            recordings.append(current)
            current = []
        current.append(path)
        last = end
    if current:
        recordings.append(current)
    return recordings
