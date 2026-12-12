"""
Runs the full analysis pipeline on sample datasets and summarizes the results so they can be compared
against stored baselines.

The raw .bin files aren't tracked by git. Each dataset's folder can be overridden with an environment
variable (see DATASETS), otherwise the default location inside the repo is used.
"""
import os
import shutil
from dataclasses import dataclass, field

import numpy as np

from bluedrop.data_classes.pffpFolder import pffpDataFolder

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


def run_folder(dataset, work_dir):
    """
    Copy the data to work_dir (the analysis moves files around) and run drop detection and processing.
    """
    data_copy = os.path.join(work_dir, dataset.name)
    os.makedirs(data_copy)
    names = dataset.files or [f for f in os.listdir(dataset.data_dir) if f.endswith(".bin")]
    for name in names:
        shutil.copy2(os.path.join(dataset.data_dir, name), data_copy)

    folder = pffpDataFolder(data_copy, pffp_id=dataset.pffp_id, calibration_factor_dir=CALIBRATION_DIR,
                            survey_name=dataset.name)
    folder.read_calibration_excel_sheet()
    folder.get_sensor_calibration_params(dataset.calibration_date)
    folder.store_pffp_files(recursive=False)
    folder.analyze_all_files(store_df=True, use_pore_pressure=True, select_accel=SELECT_ACCEL, debug=False)
    folder.process_drop_files()
    return folder


def run_pipeline(dataset, work_dir):
    """
    Run the full pipeline and return (folder, dict of arrays keyed by "<file>/<quantity>").
    """
    folder = run_folder(dataset, work_dir)

    out = {}
    for kind in ["drop", "no_drop", "funky"]:
        files = getattr(folder, f"pffp_{kind}_files")
        out[f"{kind}_files"] = np.array(sorted(f.file_name for f in files), dtype=str)

    for file in sorted(folder.pffp_drop_files, key=lambda f: f.file_name):
        name = file.file_name
        for col in file.df.columns:
            summarize(f"{name}/df/{col}", file.df[col], out)
        summarize(f"{name}/concat_accel", file.concat_accel, out)
        out[f"{name}/num_drops"] = np.array(len(file.drops))

        for drop in file.drops:
            key = f"{name}/drop{drop.file_drop_index}"
            out[f"{key}/peak_index"] = np.array(drop.peak_index)
            out[f"{key}/drop_indices"] = np.array([np.nan if v is None else v
                                                   for _, v in sorted(drop.drop_indices.items())], dtype=float)
            for col in drop.impulse_df.columns:
                out[f"{key}/impulse/{col}"] = drop.impulse_df[col].to_numpy(dtype=float)
            for col in drop.release_df.columns:
                summarize(f"{key}/release/{col}", drop.release_df[col], out)

            drop.get_pffp_tip_values(pffp_id=dataset.pffp_id, tip_type="cone", date_string=dataset.tip_date,
                                     file_dir=TIP_DIR)
            drop.water_drop = dataset.water_drop
            drop.convert_tip_vals()
            for area_type in ["mantle", "projected"]:
                drop.calc_drop_contact_area(area_type=area_type)
                drop.calc_drop_dynamic_bearing(area_type=area_type, drag_coeff=0.0)
                for k in K_FACTORS:
                    drop.calc_drop_qs_bearing(k_factor=k, area_type=area_type)
                df = drop.bearing_dfs[area_type]
                for col in df.columns:
                    out[f"{key}/bearing/{area_type}/{col}"] = df[col].to_numpy(dtype=float)

    return folder, out
