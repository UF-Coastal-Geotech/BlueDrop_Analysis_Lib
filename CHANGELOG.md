# Changelog

## Unreleased

### Added
- Typst user and theory manual in `docs/` with references verified against the source papers. Build with `make pdf`.
- End-to-end regression test on the Mouth_1 data (`tests/regression/`). The `.bin` files aren't tracked; the test is skipped when they're missing. Set `BLUEDROP_TEST_DATA` to point at another copy of the data.
- Second regression dataset: raw Brazos River data from DesignSafe PRJ-2661 (BlueDrop 3, July 2018), also checked against the drop counts in the field log. See `test_data/PRJ-2661/SOURCE.md` for where to get it.
- `Texas_2018` calibration factors for BlueDrop 2 and 3 in `BlueDrop_Calibration_Factors.xlsx`, from the PRJ-2661 MATLAB scripts.
- `BinaryFile.read_binary_integers()`: reads a binary file straight into a numpy integer array.

### Changed
- `BinaryFile.binary_file_2_df()` decodes all values at once with numpy instead of one 3-byte chunk at a time.
- `pffpFile.stitch_accelerometers()` selects the sensor for every row at once instead of with a row-wise `DataFrame.apply`.
- Together these make `pffpDataFolder.analyze_all_files()` about 70x faster on the Mouth_1 data (30 s to 0.4 s). Output is unchanged.

### Removed
- `BinaryFile.read_binary()`: replaced by `read_binary_integers()`.
- `TypeMixin.binary_arr_2_integer_arr()`: replaced by `BinaryFile.read_binary_integers()`.
- `pffpFile.get_tightest_sensor()`: the logic now lives inside `stitch_accelerometers()`.

### Fixed
- `pffpFile.stitch_accelerometers()` failed when only one accelerometer was selected (#8).
- `pffpFile.stitch_accelerometers()` now picks the sensor using the largest reading magnitude, so negative readings beyond a sensor's range (e.g. rebound after impact) no longer use a saturated sensor. When every sensor is saturated the largest range sensor is used instead of the smallest. In the Mouth_1 data this only changes samples in `bLog0D39.bin` outside the drop.
