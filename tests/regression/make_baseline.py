"""
Regenerate the regression baselines. Only run this when a change to the results is intended.

    python -m tests.regression.make_baseline            # all datasets that are available
    python -m tests.regression.make_baseline brazos     # one dataset
"""
import sys
import tempfile

import numpy as np

from tests.regression.pipeline import DATASETS, run_pipeline

if __name__ == "__main__":
    names = sys.argv[1:] or list(DATASETS)
    for name in names:
        dataset = DATASETS[name]
        if not dataset.available():
            print(f"Skipping {name}, data not found at {dataset.data_dir}")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            _, results = run_pipeline(dataset, tmp)
        np.savez_compressed(dataset.baseline_path, **results)
        print(f"Saved {len(results)} arrays to {dataset.baseline_path}")
