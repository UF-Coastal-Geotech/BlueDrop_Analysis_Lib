# Note
The library is under development (0.2, see `CHANGELOG.md`).

# General Info
Library to process, format, and analyze BlueDrop accelerometer data. The package is `bluedrop`.

[![Documentation Status](https://readthedocs.org/projects/bluedrop-analysis-lib/badge/?version=latest)](https://bluedrop-analysis-lib.readthedocs.io/en/latest/?badge=latest)
[![Tests](https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib/actions/workflows/tests.yml/badge.svg)](https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib/actions/workflows/tests.yml)

# Quick start

```python
import bluedrop as bd

cfg = bd.SurveyConfig(data_dir="path/to/bin/files", unit=3, calibration="Texas_2018", k_factors=[0.5, 1.0])
result = bd.Survey(cfg).process(workers=4)
result.files_table()     # status of every file: processed, no_drop, needs_review, unreadable
result.drops_table()     # one row per drop: impact velocity, penetration depth, bearing capacity
result.save("outputs/my_survey")
```

or from the command line:

```
bluedrop process --data-dir path/to/bin/files --unit 3 --calibration Texas_2018 --out outputs/my_survey --workers 4
bluedrop review outputs/my_survey
```

or in the desktop app, for day to day projects (set up, process, review the files that need it, look at the
results), after `pip install "bluedrop[gui] @ git+https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib"`:

```
bluedrop gui                     # or: bluedrop gui outputs/my_survey  to open a project
```

All three (code, command line, app) use the same project files: an output folder with `config.json` and the
results. Review decisions made in the app are saved in `config.json` and apply when processing from code.

See `Examples/walkthrough.ipynb` for the whole workflow and `docs/main.pdf` (build with `make pdf`) for the theory.

# Installing

To use the library:

```
pip install git+https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib
```

To work on it, clone the repository and create the conda environment, which installs the package in editable
mode with the test and documentation tools:

```
git clone https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib.git
cd BlueDrop_Analysis_Lib
conda env create --file environment.yml
conda activate PFFP_Analysis
pytest
```

Then open `Examples/walkthrough.ipynb` (in VS Code choose the `PFFP_Analysis` kernel). Python 3.10 or newer is
needed.

# Versions

Versions come from git tags (`vX.Y.Z`, setuptools-scm); `bluedrop.__version__` gives the installed one and every
saved `config.json` records the version that produced the results. Changes are listed in `CHANGELOG.md`, open work
in `ROADMAP.md`.
