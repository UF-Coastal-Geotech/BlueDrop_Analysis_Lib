"""
Detected impact windows against hand picked ones: the Duck NC beach drops of Zenodo 22920058 (Stark, Hsu, Hubler)
come with the sample ranges picked when they were processed (test_data/Zenodo-22920058, not in the repository).
"""
import os

import numpy as np
import pandas as pd
import pytest

import bluedrop as bd
from bluedrop.detection import phases
from bluedrop.pipeline import load_accel

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(REPO, "test_data", "Zenodo-22920058")
pytestmark = pytest.mark.skipif(not os.path.isdir(DATA), reason="Zenodo 22920058 data not available")


def picked_windows():
    """(file, impact start, impact end, published max deceleration) for the drops whose file is in the dataset."""
    table = pd.read_csv(os.path.join(DATA, "PFFP-Mar8-TransectQ.csv"))
    out = []
    for _, row in table.iterrows():
        name = f"bLog{str(row['File']).zfill(4)}.bin"
        if not os.path.exists(os.path.join(DATA, name)):
            continue
        coarse = [int(x) for x in str(row["Data excerpt 1"]).split("-")]
        fine = [int(x) for x in str(row["Data excerpt 2"]).split("-")]
        out.append((name, coarse[0] + fine[0], coarse[0] + fine[1], float(row["Deceleration (g)"]), coarse))
    return out


@pytest.fixture(scope="module")
def survey():
    cfg = bd.SurveyConfig(data_dir=DATA, unit=2, calibration="March_2023", drop_type="air")
    s = bd.Survey(cfg)
    return s, s.process()


def test_impact_matches_hand_picks(survey):
    s, result = survey
    picks = picked_windows()
    assert len(picks) == 7
    for name, start, end, decel, coarse in picks:
        drop = next(d for d in result.file(name).drops if coarse[0] <= d.window.peak <= coarse[1])
        accel = load_accel(os.path.join(DATA, name), s.calibration, s.config.accelerometers)
        phase, info = phases.find_window(accel, drop.window.peak)
        # Impact start within 3 samples (1.5 ms) of the hand pick for both detectors
        assert abs(drop.window.impulse_start - start) <= 3, name
        assert abs(phase.impulse_start - start) <= 3, name
        # The end rule (back below 1.05 g) ends up to ~8 ms before the hand picked end
        assert -16 <= phase.impulse_end - end <= 0, name
        # Peak deceleration as published (BlueDrop 2 March_2023 calibration), beach drops are in air
        assert accel[drop.window.peak] == pytest.approx(decel, abs=1.0), name
        assert info.drop_type == "air"
