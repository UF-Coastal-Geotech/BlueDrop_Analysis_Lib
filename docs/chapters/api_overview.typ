#import "../template.typ": *

= Library Structure

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Module*], [*Contents*],
  table.hline(stroke: 0.5pt),
  [`pipeline`], [`process_file`: one file from raw counts to drop profiles, with a status and reasons],
  [`io`], [Raw file reading, calibration factors, tip properties],
  [`detection`], [Drop windows; the original detection algorithm in `detection.legacy`],
  [`processing`], [Accelerometer stitching, integration, contact area and bearing capacity],
  [`mechanics_functions`], [Bearing capacity, fluid forces, friction angle, relative density],
  [`pffp_functions`], [Tip geometry and soil contact area calculations],
  [`general_functions`], [Constants and unit conversions],
  [`machine_learning`], [Random forest sediment classifier],
  table.hline(),
)

```python
from bluedrop.io import load_calibration, load_tip
from bluedrop.pipeline import process_file
from bluedrop.processing.bearing import bearing_table

calibration = load_calibration(3, "Texas_2018")
tip = load_tip(3, "cone", "April_2024")
result = process_file("bLog0595.bin", calibration)
result.status, result.reasons
drop = result.drops[0]
bearing = bearing_table(drop.impulse, tip, water_drop=True, area_type="mantle",
                        k_factors=[0.5, 1.0])
```

The full function-level API reference is generated with Sphinx and hosted at
#link("https://bluedrop-analysis-lib.readthedocs.io")[Read the Docs].
