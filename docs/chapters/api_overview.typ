#import "../template.typ": *

= Library Structure

#table(
  columns: (auto, 1fr),
  stroke: none,
  table.hline(),
  [*Module*], [*Contents*],
  table.hline(stroke: 0.5pt),
  [`data_classes`], [`BinaryFile`, `pffpFile`, `pffpFolder`, `Drop`, and supporting classes],
  [`general_functions`], [Constants, array I/O, and helper functions],
  [`mechanics_functions`], [Bearing capacity, fluid forces, friction angle, relative density],
  [`pffp_functions`], [Tip geometry and soil contact area calculations],
  [`signal_processing`], [Drop detection, moving average, derivative checks],
  [`machine_learning`], [Random forest model],
  table.hline(),
)

The full function-level API reference is generated with Sphinx and hosted at
#link("https://bluedrop-analysis-lib.readthedocs.io")[Read the Docs].
