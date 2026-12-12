"""
Runs the full analysis pipeline on the Mouth_1 sample data and summarizes the results so they can
be compared against a stored baseline.

The raw .bin files aren't tracked by git. Set the BLUEDROP_TEST_DATA environment variable to a folder
containing the Mouth_1 .bin files, otherwise <repo>/Mouth_1 is used.
"""
import os
import shutil

import numpy as np

from lib.data_classes.pffpFolder import pffpDataFolder

REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.environ.get("BLUEDROP_TEST_DATA", os.path.join(REPO_DIR, "Mouth_1"))
CALIBRATION_DIR = os.path.join(REPO_DIR, "calibration_factors", "BlueDrop_Calibration_Factors.xlsx")
TIP_DIR = os.path.join(REPO_DIR, "calibration_factors", "BluedDrop_Cone_Values.xlsx")
BASELINE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "baseline_mouth1.npz")

# Settings from Examples/Example_PFFP_walkthrough.ipynb
PFFP_ID = 3
CALIBRATION_DATE = "Sequim_2021"
TIP_DATE = "April_2024"
SELECT_ACCEL = ["2g_accel", "18g_accel", "50g_accel", "250g_accel"]
K_FACTORS = [0.2, 0.5, 0.9, 1.2, 1.5]

# Keep every Nth sample of long arrays, the stats below catch changes between the kept samples
SAMPLE_STEP = 100


def data_available():
    return os.path.isdir(DATA_DIR) and any(f.endswith(".bin") for f in os.listdir(DATA_DIR))


def summarize(prefix, arr, out):
    """
    Store a sampled copy of arr plus stats that are sensitive to every value.
    """
    arr = np.asarray(arr, dtype=float)
    out[f"{prefix}/sample"] = arr[::SAMPLE_STEP]
    out[f"{prefix}/stats"] = np.array([arr.size, np.nansum(arr), np.nansum(arr**2), np.nanmin(arr),
                                       np.nanmax(arr), np.nanargmax(arr), np.isnan(arr).sum()])


def run_pipeline(work_dir):
    """
    Copy the data to work_dir (the analysis moves files around), run the pipeline, and return a dict
    of arrays keyed by "<file>/<quantity>".
    """
    data_copy = os.path.join(work_dir, "Mouth_1")
    shutil.copytree(DATA_DIR, data_copy, ignore=shutil.ignore_patterns("*.md"))

    folder = pffpDataFolder(data_copy, pffp_id=PFFP_ID, calibration_factor_dir=CALIBRATION_DIR,
                            survey_name="VIM_Mouth_1")
    folder.read_calibration_excel_sheet()
    folder.get_sensor_calibration_params(CALIBRATION_DATE)
    folder.store_pffp_files(recursive=False)
    folder.analyze_all_files(store_df=True, use_pore_pressure=True, select_accel=SELECT_ACCEL, debug=False)
    folder.process_drop_files()

    out = {"drop_files": np.array(sorted(f.file_name for f in folder.pffp_drop_files))}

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

            drop.get_pffp_tip_values(pffp_id=PFFP_ID, tip_type="cone", date_string=TIP_DATE, file_dir=TIP_DIR)
            drop.water_drop = True
            drop.convert_tip_vals()
            for area_type in ["mantle", "projected"]:
                drop.calc_drop_contact_area(area_type=area_type)
                drop.calc_drop_dynamic_bearing(area_type=area_type, drag_coeff=0.0)
                for k in K_FACTORS:
                    drop.calc_drop_qs_bearing(k_factor=k, area_type=area_type)
                df = drop.bearing_dfs[area_type]
                for col in df.columns:
                    out[f"{key}/bearing/{area_type}/{col}"] = df[col].to_numpy(dtype=float)

    return out
