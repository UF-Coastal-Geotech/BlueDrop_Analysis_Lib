"""
BlueDrop portable free fall penetrometer (PFFP) analysis.

    import bluedrop as bd

    cfg = bd.SurveyConfig(data_dir="path/to/bin/files", unit=3, calibration="Texas_2018")
    result = bd.Survey(cfg).process(workers=4)
    result.drops_table()

Lower level pieces: `bd.read_raw`, `bd.load_calibration`, `bd.identify_calibration`, `bd.best_calibration`, `bd.load_tip`,
`bd.process_file`. Plots are in `bluedrop.plotting` (imported on its own so matplotlib isn't loaded otherwise).
"""
try:
    from bluedrop._version import version as __version__
except ImportError:  # running from a source tree that was never installed
    __version__ = "0+unknown"

from bluedrop.config import SurveyConfig
from bluedrop.batch import process_tree
from bluedrop.io import best_calibration, identify_calibration, load_calibration, load_tip, read_raw
from bluedrop.pipeline import NEEDS_REVIEW, NO_DROP, PROCESSED, UNREADABLE, process_file
from bluedrop.survey import Survey, SurveyResult
from bluedrop.project import Project

__all__ = ["__version__", "SurveyConfig", "Survey", "SurveyResult", "Project", "process_file", "read_raw", "load_calibration",
           "load_tip", "identify_calibration", "best_calibration", "process_tree", "PROCESSED", "NO_DROP", "NEEDS_REVIEW", "UNREADABLE"]
