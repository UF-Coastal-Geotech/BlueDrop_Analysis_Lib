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
+ Activate it with `conda activate PFFP_Analysis` and open
  `Examples/Example_PFFP_walkthrough.ipynb`.
