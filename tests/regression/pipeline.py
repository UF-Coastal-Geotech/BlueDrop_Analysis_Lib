"""
Runs the full analysis pipeline on sample datasets and summarizes the results so they can be compared
against stored baselines.

The raw .bin files aren't tracked by git. Each dataset's folder can be overridden with an environment
variable (see DATASETS), otherwise the default location inside the repo is used.
"""
import os
from dataclasses import dataclass, field

import numpy as np

from bluedrop.io import load_calibration, load_tip
from bluedrop.pipeline import process_file, PROCESSED, NO_DROP, NEEDS_REVIEW
from bluedrop.processing.bearing import bearing_table

REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BASELINE_DIR = os.path.dirname(os.path.abspath(__file__))
CALIBRATION_DIR = os.path.join(REPO_DIR, "calibration_factors", "BlueDrop_Calibration_Factors.xlsx")
TIP_DIR = os.path.join(REPO_DIR, "calibration_factors", "BluedDrop_Cone_Values.xlsx")

SELECT_ACCEL = ["2g_accel", "18g_accel", "50g_accel", "250g_accel"]
K_FACTORS = [0.2, 0.5, 0.9, 1.2, 1.5]

# Keep every Nth sample of long arrays, the stats below catch changes between the kept samples
SAMPLE_STEP = 100


@dataclass
class Dataset:
    name: str
    env_var: str
    default_dir: str
    pffp_id: int
    calibration_date: str
    tip_date: str = "April_2024"
    water_drop: bool = True
    # Number of drops per file from the field log, only for files where it's known
    expected_drops: dict = field(default_factory=dict)
    # Only use these files from the folder, all .bin files when empty
    files: tuple = ()

    @property
    def data_dir(self):
        return os.environ.get(self.env_var, self.default_dir)

    @property
    def baseline_path(self):
        return os.path.join(BASELINE_DIR, f"baseline_{self.name}.npz")

    def available(self):
        if not os.path.isdir(self.data_dir):
            return False
        present = set(os.listdir(self.data_dir))
        if self.files:
            return all(f in present for f in self.files)
        return any(f.endswith(".bin") for f in present)


DATASETS = {
    # VIMS Mouth 1, settings from Examples/Example_PFFP_walkthrough.ipynb
    "mouth_1": Dataset("mouth_1", "BLUEDROP_TEST_DATA", os.path.join(REPO_DIR, "Mouth_1"),
                       pffp_id=3, calibration_date="Sequim_2021"),
    # DesignSafe PRJ-2661 Brazos River, BlueDrop 3, see test_data/PRJ-2661/SOURCE.md
    "brazos": Dataset("brazos", "BLUEDROP_BRAZOS_DATA",
                      os.path.join(REPO_DIR, "test_data", "PRJ-2661", "Brazos River", "Field measurements",
                                   "Raw data", "Bluedrop", "BD 3 Brazos River July 19 bin files"),
                      pffp_id=3, calibration_date="Texas_2018",
                      # Rope deployments from the field log. The boat ramp files (04FC-0500) were in ankle to
                      # knee deep water with bad drops logged, so their counts aren't reliable ground truth
                      expected_drops={"bLog0594.bin": 1, "bLog0595.bin": 3, "bLog0596.bin": 2, "bLog0597.bin": 2,
                                      "bLog0598.bin": 2, "bLog0599.bin": 2, "bLog059A.bin": 2, "bLog059B.bin": 2,
                                      "bLog059C.bin": 3, "bLog059D.bin": 1, "bLog059E.bin": 4, "bLog059F.bin": 2},
                      # The files listed in the field log, the folder holds the whole survey
                      files=("bLog04FC.bin", "bLog04FD.bin", "bLog04FE.bin", "bLog04FF.bin", "bLog0500.bin",
                             "bLog0594.bin", "bLog0595.bin", "bLog0596.bin", "bLog0597.bin", "bLog0598.bin",
                             "bLog0599.bin", "bLog059A.bin", "bLog059B.bin", "bLog059C.bin", "bLog059D.bin",
                             "bLog059E.bin", "bLog059F.bin")),
}


def summarize(prefix, arr, out):
    """
    Store a sampled copy of arr plus stats that are sensitive to every value.
    """
    arr = np.asarray(arr, dtype=float)
    out[f"{prefix}/sample"] = arr[::SAMPLE_STEP]
    out[f"{prefix}/stats"] = np.array([arr.size, np.nansum(arr), np.nansum(arr**2), np.nanmin(arr),
                                       np.nanmax(arr), np.nanargmax(arr), np.isnan(arr).sum()])


def run_pipeline(dataset):
    """
    Process every file of the dataset and return (file results, dict of arrays keyed by "<file>/<quantity>").
    Only drops that were processed are included, also from files that need review.
    """

    calibration = load_calibration(dataset.pffp_id, dataset.calibration_date, CALIBRATION_DIR)
    tip = load_tip(dataset.pffp_id, "cone", dataset.tip_date, TIP_DIR)
    names = dataset.files or sorted(f for f in os.listdir(dataset.data_dir) if f.endswith(".bin"))
    results = [process_file(os.path.join(dataset.data_dir, n), calibration, SELECT_ACCEL) for n in names]

    out = {}
    for kind, status in [("processed", PROCESSED), ("no_drop", NO_DROP), ("needs_review", NEEDS_REVIEW)]:
        out[f"{kind}_files"] = np.array(sorted(r.file for r in results if r.status == status), dtype=str)

    for r in sorted(results, key=lambda r: r.file):
        if not any(d.processed for d in r.drops):
            continue
        name = r.file
        for col in r.sensors.columns:
            summarize(f"{name}/sensors/{col}", r.sensors[col], out)
        summarize(f"{name}/accel", r.accel, out)
        out[f"{name}/num_drops"] = np.array(len(r.drops))

        for drop in r.drops:
            if not drop.processed:
                continue
            key = f"{name}/drop{drop.index}"
            w = drop.window
            out[f"{key}/peak_index"] = np.array(w.peak)
            out[f"{key}/window"] = np.array([w.release, w.impulse_start, w.impulse_end], dtype=float)
            for col in drop.impulse.columns:
                out[f"{key}/impulse/{col}"] = drop.impulse[col].to_numpy(dtype=float)
            for col in drop.release.columns:
                summarize(f"{key}/release/{col}", drop.release[col], out)
            for area_type in ["mantle", "projected"]:
                table = bearing_table(drop.impulse, tip, dataset.water_drop, area_type, K_FACTORS)
                for col in table.columns:
                    out[f"{key}/bearing/{area_type}/{col}"] = table[col].to_numpy(dtype=float)
    return results, out
