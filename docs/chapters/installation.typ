#import "../template.typ": *

= Installation

To use the library:
```bash
pip install git+https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib
```

With the desktop app (PySide6 and pyqtgraph):
```bash
pip install "bluedrop[gui] @ git+https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib"
```

To work on it:
```bash
git clone https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib.git
cd BlueDrop_Analysis_Lib
conda env create --file environment.yml   # installs bluedrop in editable mode
conda activate PFFP_Analysis
pytest
```

Python 3.10 or newer is needed. The calibration and tip spreadsheets ship with the
package (`bluedrop/data/`); other files can be passed to `load_calibration`,
`load_tip` and `SurveyConfig`.

Process a survey from Python (`Examples/walkthrough.ipynb`) or the command line:
```bash
bluedrop process --data-dir path/to/bin/files --unit 3 \
    --calibration Texas_2018 --out outputs/my_survey --workers 4
bluedrop review outputs/my_survey
bluedrop identify-calibration path/to/bin/files
```

== Versions

Versions come from git tags (`vX.Y.Z`) through setuptools-scm, so the version
always matches the code: `bluedrop.__version__` gives it, and every saved
`config.json` records the version that produced the results. Development on a
`feature/...` branch after `v0.1.0` is `0.2.0.devN`.
