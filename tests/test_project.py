"""Project: process, review decisions that reprocess one file, save and reopen."""
import warnings

import numpy as np
import pytest

import bluedrop as bd
from tests.regression.pipeline import DATASETS

MOUTH = DATASETS["mouth_1"]
pytestmark = pytest.mark.skipif(not MOUTH.available(), reason="Mouth_1 data not available")


@pytest.fixture
def project(tmp_path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        p = bd.Project.new(MOUTH.data_dir, str(tmp_path), unit=3, calibration="Sequim_2021")
        p.process()
    return p


def test_decide_reprocesses_one_file_and_survives_reopening(project, tmp_path):
    before = {f.file: f for f in project.result.files}
    drop = project.result.file("bLog0D30").drops[0]
    f = project.decide("bLog0D30", drop.window.peak, "not a drop")
    assert f.status == bd.NO_DROP and project.result.file("bLog0D30") is f
    assert all(project.result.file(n) is before[n] for n in before if n != "bLog0D30.bin")
    project.save()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        again = bd.Project.open(str(tmp_path))
        again.load_results()
    assert again.result.file("bLog0D30").status == bd.NO_DROP
    f = again.undecide("bLog0D30", drop.window.peak)          # back to the stored detection
    assert f.status == bd.PROCESSED and f.drops[0].window.release == drop.window.release


def test_signals_have_context_and_file_time(project):
    s = project.signals("bLog0D30")
    drop = project.result.file("bLog0D30").drops[0]
    i = int(np.argmin(np.abs(s["time"] - drop.window.peak / 2000)))
    assert s["accel"][i] == pytest.approx(s["accel"].max(), rel=0.5) and s["time"][0] <= 0
    assert len(s["accel"]) == len(s["pressure"]) == len(s["time"])
