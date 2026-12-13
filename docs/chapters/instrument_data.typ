#import "../template.typ": *

= Instrument and Data

== The BlueDrop

The BlueDrop (BlueCDesigns) is 63.1 cm long and 8.75 cm in diameter and weighs
about 7.7 kg with the 60° cone tip @albatal2018. It records continuously at
2 kHz:

- five vertical accelerometers with ranges of 2, 18, 50, 200 and 250 g (the 2g
  sensor saturates at about 2.0 g and is used up to 1.7 g),
- a dual axis 55 g accelerometer (x and y tilt),
- a pore pressure transducer behind the tip (up to about 2 MPa).

It is deployed in free fall from a boat on a rope, or by hand on beaches.

== Raw files

Each `bLogXXXX.bin` file (XXXX is a hexadecimal file number) holds 60 s of data:
120,000 rows of 10 values, each a 3-byte big-endian signed integer:

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Column*], [*Content*],
  table.hline(stroke: 0.5pt),
  [0], [Sample counter, +1 per row, carries on across files, 24-bit (wraps at $2^24$)],
  [1], [Unknown, constant `0xC00000`],
  [2--4], [2g, 18g and 50g accelerometers],
  [5], [Pore pressure],
  [6], [200g accelerometer],
  [7--8], [55g x and y tilt],
  [9], [250g accelerometer],
  table.hline(),
)

#fn("bluedrop.io.read_raw") decodes a file with NumPy. Bytes at the end of a
file that don't make up a full row (the logger stopped mid write) are ignored and
reported; a file without a complete row raises `UnreadableFileError` and is
marked `unreadable`.

== Calibration

Counts convert to engineering units with

$ "value" = ("raw" + "offset") / "scale" $

giving g for the accelerometers and psi for the pressure (converted to kPa with
6.89476). The factors are in `bluedrop/data/BlueDrop_Calibration_Factors.xlsx`,
one sheet per unit (`bluedrop_<id>`) with `<date>_offset`, `<date>_scale` and
`<date>_sample_shift` columns. MATLAB processing scripts write the conversion as
$("raw" - c) \/ "scale"$, so $"offset" = -c$.

#table(
  columns: (auto, auto, 1fr),
  stroke: none,
  table.hline(),
  [*Unit*], [*Calibrations*], [*Source*],
  table.hline(stroke: 0.5pt),
  [1], [March_2023, Duck_2019, Duck_2021], [Duck from the DUNEX MATLAB scripts (Brilli et al.)],
  [2], [March_2023, Texas_2018, Duck_2021], [Texas_2018 from the PRJ-2661 MATLAB script, Duck_2021 from DUNEX],
  [3], [Sequim_2021, Texas_2018], [Texas_2018 from the PRJ-2661 MATLAB script],
  [9], [October_2023], [],
  table.hline(),
)

Calibrations carry over between years. For data without a known calibration,
each available calibration can be scored with two checks (`bluedrop identify-calibration FOLDER`,
`bluedrop.io.identify_calibration`) that don't depend on
the orientation of the probe: inside their ranges the five vertical
accelerometers must agree, and at rest the magnitude of the axial and the two
tilt readings must be 1 g. On the three datasets where the calibration is known
the check ranks it first by a wide margin (badness 0.3--0.6 against 4.7 or more
for the next best). On the Virginia Tech FRF data (2015--2016) it identified
BlueDrop 2 with the Texas_2018 calibration. On the DUNEX 2021 data, whose folders
are labelled by unit, it picks the labelled unit for every folder.

Every calibration gets a verdict: *fits* (badness below 1), *check* (1--3) or
*no fit* (above 3); on all 8 folders with a known unit the right calibration
scores below about 0.7. `sensors_off` names the checks outside their tolerance
(offsets against the 2g sensor: 18g 0.05 g, 50g 0.1 g, 250g 0.3 g, 200g 1 g;
impact ratios 10 %; magnitude at rest 0.1 g), so a partial fit shows which
sensors to trust: Herschel Island and the VT Cannon Beach data fit BlueDrop 1
Duck_2019 except for the 250g sensor (about $-0.4$ g). The ranking always has a
best calibration, even when none fits: `bluedrop.best_calibration(folder)` returns
it with the verdict and warns for *check* and *no fit* (`strict=True` raises
instead). The pore pressure isn't part of these checks; a pressure calibration
that doesn't fit shows after processing (pressure response, see Processing
Workflow). The rest periods are found once from the raw counts and every check
uses the same rows for every calibration, so the calibrations are compared on
the same samples.

The pore pressure reads about 6--12 kPa in air and the offset drifts during a
survey (see Known Issues).

== Tip properties

`bluedrop/data/BlueDrop_Cone_Values.xlsx` holds the mass, tip height,
base radius, tip radius, parabola coefficient and volume of each tip (cone,
parabola, blunt) per unit, in cm, kg and m³. #fn("bluedrop.io.load_tip") converts
them to SI. For the parabola tip the radius at depth $d$ is
$r = sqrt(r_c d)$; $r_c = 2.4184$ cm is exactly the value that makes the
parabola reach the base radius (4.375 cm) at the tip height (7.915 cm).

#note[The cone tip height cell is a formula (`=8.48-0.93`). Saving the workbook
with openpyxl drops the cached value and pandas then reads NaN; edit it in a
spreadsheet program.]
