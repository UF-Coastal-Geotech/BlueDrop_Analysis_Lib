"""
Regenerate the regression baseline. Only run this when a change to the results is intended.

    python -m tests.regression.make_baseline
"""
import tempfile

import numpy as np

from tests.regression.pipeline import BASELINE_PATH, run_pipeline

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        results = run_pipeline(tmp)
    np.savez_compressed(BASELINE_PATH, **results)
    print(f"Saved {len(results)} arrays to {BASELINE_PATH}")
