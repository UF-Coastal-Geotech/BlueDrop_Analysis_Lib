"""
Processing a whole survey folder.

    import bluedrop as bd

    cfg = bd.SurveyConfig(data_dir="...", unit=3, calibration="Texas_2018", k_factors=[0.5, 1.0])
    result = bd.Survey(cfg).process()
    result.drops_table()          # one row per drop
    result.files_table()          # one row per file with its status and reasons
    result.needs_review()         # files to look at by hand
    result.save("outputs/brazos") # tables, per drop profiles and the config
"""
import glob
import os
import shutil

import numpy as np
import pandas as pd

from bluedrop.config import SurveyConfig
from bluedrop.general_functions.global_constants import GRAVITY_CONST, SAMPLE_RATE_HZ
from bluedrop.io import load_calibration, load_tip
from bluedrop.pipeline import NEEDS_REVIEW, PROCESSED, process_file
from bluedrop.processing.bearing import bearing_table


class Survey:
    """
    A survey folder and the settings to process it.

    Parameters
    ----------
    config : SurveyConfig
    """

    def __init__(self, config):
        self.config = config
        self.calibration = load_calibration(config.unit, config.calibration, config.calibration_file)
        self.tip = load_tip(config.unit, config.tip_type, config.tip_date, config.tip_file)

    @classmethod
    def load(cls, config_path):
        """Create a survey from a saved config.json."""
        return cls(SurveyConfig.load(config_path))

    def files(self):
        """Paths of the .bin files in the survey, sorted by name."""
        pattern = os.path.join(self.config.data_dir, "**" if self.config.recursive else "", "*.bin")
        paths = glob.glob(pattern, recursive=self.config.recursive)
        paths += glob.glob(pattern[:-3] + "BIN", recursive=self.config.recursive)
        return sorted(set(paths), key=lambda p: (os.path.basename(p).lower(), p))

    def process_file(self, path):
        """Process one file, including the bearing capacity of each processed drop."""
        cfg = self.config
        result = process_file(path, self.calibration, cfg.accelerometers, cfg.detection,
                              manual_drops=cfg.manual_drops_for(path))
        for drop in result.drops:
            drop.drop_type, drop.drop_type_source = cfg.drop_type_for(result.file, drop.index)
            if not drop.processed:
                continue
            for area in cfg.area_types:
                drop.bearing[area] = bearing_table(
                    drop.impulse, self.tip, drop.drop_type == "water", area, cfg.k_factors,
                    cfg.strain_rate_correction, cfg.ref_velocity, cfg.drag_coeff)
        return result

    def process(self, files=None, progress=None):
        """
        Process the survey.

        Parameters
        ----------
        files : list of str, optional
            Only process these files (names or paths), e.g. `result.needs_review()` after picking drops by hand.
        progress : callable, optional
            Called as progress(done, total, file_name) after each file, e.g. to drive a progress bar.

        Returns
        -------
        SurveyResult
        """
        paths = self.files()
        if files is not None:
            wanted = {os.path.basename(f) for f in files} | {os.path.basename(f) + ".bin" for f in files}
            paths = [p for p in paths if os.path.basename(p) in wanted]
        results = []
        for i, path in enumerate(paths, start=1):
            results.append(self.process_file(path))
            if progress is not None:
                progress(i, len(paths), os.path.basename(path))
        return SurveyResult(self.config, results)


def summary_stats(prefix, values, depth, decel, out):
    """
    Max, value at max deceleration, median over the loading phase (until max depth) and depth of the max.
    Values in Pa are reported in kPa.
    """
    loading = slice(0, int(np.nanargmax(depth)) + 1)
    i_max = int(np.nanargmax(values))
    out[f"{prefix}_max_kpa"] = values[i_max] / 1e3
    out[f"{prefix}_depth_of_max_m"] = depth[i_max]
    out[f"{prefix}_at_max_decel_kpa"] = values[int(np.nanargmax(decel))] / 1e3
    out[f"{prefix}_median_kpa"] = np.nanmedian(values[loading]) / 1e3


class SurveyResult:
    """
    Results of processing a survey: one FileResult per file.
    """

    def __init__(self, config, files):
        self.config = config
        self.files = files

    def file(self, name):
        name = os.path.basename(name)
        for f in self.files:
            if f.file in (name, name + ".bin"):
                return f
        raise KeyError(name)

    def drop(self, file, index):
        """The DropResult of drop `index` (1 based) in `file`."""
        for d in self.file(file).drops:
            if d.index == index:
                return d
        raise KeyError(f"{file} has no drop {index}")

    def needs_review(self):
        """Names of the files that need to be looked at by hand."""
        return [f.file for f in self.files if f.status == NEEDS_REVIEW]

    def files_table(self):
        """One row per file: status, reasons, number of drops found and processed."""
        return pd.DataFrame([{"file": f.file, "status": f.status, "drops": len(f.drops),
                              "processed_drops": sum(d.processed for d in f.drops),
                              "reasons": "; ".join(f.reasons), "path": f.path} for f in self.files])

    def drops_table(self):
        """
        One row per drop with its window, drop type, impact values and bearing capacity summaries.

        Bearing summaries per area type and column: max, value at max deceleration, median over the loading
        phase and depth of the max. Note the max is often at the first impulse samples (see the manual).
        """
        rows = []
        for f in self.files:
            for d in f.drops:
                w = d.window
                row = {"file": f.file, "drop": d.index, "file_status": f.status, "processed": d.processed,
                       "manual": w.manual, "drop_type": d.drop_type, "drop_type_source": d.drop_type_source,
                       "release_index": w.release, "impulse_start_index": w.impulse_start,
                       "impulse_end_index": w.impulse_end, "peak_index": w.peak,
                       "problems": "; ".join(w.problems)}
                if d.processed:
                    imp = d.impulse
                    depth = imp["displacement"].to_numpy()
                    decel_g = imp["accel"].to_numpy() / GRAVITY_CONST + 1
                    row.update({"impact_time_s": w.impulse_start / SAMPLE_RATE_HZ,
                                "fall_time_s": (w.impulse_start - w.release) / SAMPLE_RATE_HZ,
                                "impulse_duration_s": (w.impulse_end - w.impulse_start) / SAMPLE_RATE_HZ,
                                "impact_velocity_m_s": imp["velocity"].iloc[0],
                                "max_decel_g": np.nanmax(decel_g),
                                "penetration_depth_m": np.nanmax(depth)})
                    for area, table in d.bearing.items():
                        for col in table.columns:
                            if col.startswith(("qDyn", "qsbc")):
                                summary_stats(col, table[col].to_numpy(), depth, decel_g, row)
                rows.append(row)
        return pd.DataFrame(rows)

    def drop_profile(self, file, index):
        """Impulse profile of one drop with the bearing columns of every area type, indexed by sample."""
        d = self.drop(file, index)
        if not d.processed:
            raise ValueError(f"Drop {index} in {file} wasn't processed")
        tables = [d.impulse.rename(columns={"accel": "accel_m_s2", "velocity": "velocity_m_s",
                                            "displacement": "depth_m", "Time": "time_s"})]
        tables += [t.drop(columns=[c for c in t.columns if c in tables[0].columns]) for t in d.bearing.values()]
        return pd.concat(tables, axis=1)

    def save(self, output_dir):
        """
        Save config.json, files.csv, drops.csv and one profile CSV per processed drop in `drops/`.
        Nothing is written to the data folder.
        """
        os.makedirs(os.path.join(output_dir, "drops"), exist_ok=True)
        self.config.save(os.path.join(output_dir, "config.json"))
        self.files_table().to_csv(os.path.join(output_dir, "files.csv"), index=False)
        self.drops_table().to_csv(os.path.join(output_dir, "drops.csv"), index=False)
        for f in self.files:
            for d in f.drops:
                if d.processed:
                    stem = os.path.splitext(f.file)[0]
                    self.drop_profile(f.file, d.index).to_csv(
                        os.path.join(output_dir, "drops", f"{stem}_drop{d.index}.csv"), index_label="sample")
        return output_dir

    def export_review_folder(self, folder):
        """Copy the files that need review into `folder` (the data folder isn't changed)."""
        os.makedirs(folder, exist_ok=True)
        for f in self.files:
            if f.status == NEEDS_REVIEW:
                shutil.copy2(f.path, folder)
        return folder
