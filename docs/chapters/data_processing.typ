#import "../template.typ": *

= Data Processing Workflow

== Reading binary files

BlueDrop binary files store each sensor sample as a 3-byte, big-endian, signed
integer. #fn("BinaryFile.read_binary_integers") decodes the whole file at once
with NumPy, and #fn("BinaryFile.binary_file_2_df") reshapes the values into one
column per sensor.

== Calibration

// TODO: describe calibration factor spreadsheet and unit conversion.

== Stitching accelerometers

Each BlueDrop carries several accelerometers with different ranges
(2 g, 18 g, 50 g, 200 g, 250 g). #fn("pffpFile.stitch_accelerometers") builds a
single acceleration record by selecting, at every sample, the sensor with the
tightest range that still contains the largest reading magnitude, so negative
readings are handled too. If no sensor range contains it, every sensor is
saturated and the sensor with the largest range is used.

== Time alignment of the accelerometers

The 50g and 250g channels record events one sample (0.5 ms) after the 2g and 18g
channels. During an impact the deceleration rises by 1--2 g per sample, so
without a correction the stitched record steps back by half a millisecond where
it switches from the 18g to the 50g sensor (a 0.5--1 g step). The calibration
sheet stores a whole sample shift per sensor (`<date>_sample_shift`, +1 for the
50g and 250g sensors where it was measured) and the shifted channels are moved
one sample earlier when the data is calibrated. After the shift the overlapping
sensors agree to about 0.1 g. The shift is measured from impacts with
`tools/estimate_sensor_shifts.py`; it was the same for BlueDrop 2 and 3 in 2018
and 2021 but hasn't been measured for the other calibrations.

== Recordings and drops across files

Each file holds 60 s of data. The first column of every row is a sample counter
that carries on from one file to the next, so files written back to back can
be found from the counter (`find_recordings`). A drop's impact is detected in
the file that holds its peak, but its release can be in the previous file and
its impulse end in the next one, so each file is processed with its neighbours
as context. A drop in the Brazos River data that crosses a file boundary shows
a continuous impact pulse across it: the jump at the boundary is within the
sample-to-sample rise of normal impacts, so at most 1--2 samples ($<= 1$ ms)
could be missing and no gap is consistent with the data. Files of a recording
are treated as continuous.

== Drop detection

// TODO: describe find_drops, tolerances, release point and impact detection.

== Integration to velocity and depth

// TODO: describe integration of deceleration to velocity and penetration depth.
