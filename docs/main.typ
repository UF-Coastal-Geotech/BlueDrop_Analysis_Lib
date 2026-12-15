#import "template.typ": *

#show: manual.with(
  title: "BlueDrop Analysis Library",
  subtitle: "User and Theory Manual",
  authors: ("UF Coastal Geotech",),
)

#include "chapters/introduction.typ"
#include "chapters/installation.typ"
#include "chapters/gui.typ"
#include "chapters/instrument_data.typ"
#include "chapters/data_processing.typ"
#include "chapters/bearing_capacity.typ"
#include "chapters/soil_properties.typ"
#include "chapters/validation.typ"
#include "chapters/known_issues.typ"
#include "chapters/detection.typ"
#include "chapters/api_overview.typ"

#bibliography("refs.bib", style: "american-society-of-civil-engineers")
