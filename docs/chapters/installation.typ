#import "../template.typ": *

= Installation

+ Clone the repository:
  ```bash
  git clone https://github.com/UF-Coastal-Geotech/BlueDrop_Analysis_Lib.git
  ```
+ Create the conda environment from the repository root.

  Linux:
  ```bash
  conda env create --file environment_linux.yml
  ```
  Windows:
  ```bash
  conda env create --file environment_win.yml --name PFFP_Analysis
  ```
+ Activate it with `conda activate PFFP_Analysis` and install the package from
  the repository root:
  ```bash
  pip install -e .
  ```
+ Open `Examples/walkthrough.ipynb`, or process a survey from the command line:
  ```bash
  bluedrop process --data-dir path/to/bin/files --unit 3 \
      --calibration Texas_2018 --out outputs/my_survey --workers 4
  bluedrop review outputs/my_survey
  ```
