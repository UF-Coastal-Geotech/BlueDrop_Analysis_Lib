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

== Drop detection

// TODO: describe find_drops, tolerances, release point and impact detection.

== Integration to velocity and depth

// TODO: describe integration of deceleration to velocity and penetration depth.
