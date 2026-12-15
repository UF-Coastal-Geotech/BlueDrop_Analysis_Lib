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


def test_open_loads_saved_results_without_processing(project, tmp_path, monkeypatch):
    import os

    import pandas as pd

    from bluedrop import survey as sv
    table = project.result.drops_table()
    drop = project.result.file("bLog0D31").drops[0]
    project.config.decide("bLog0D31", drop.window.peak, "not a drop")     # decided, results not saved
    project.save_config()
    calls = []
    monkeypatch.setattr(sv, "check_sensors", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(sv, "_SENSOR_CHECKS", {})
    reprocessed = []
    original = sv.Survey.process_file
    monkeypatch.setattr(sv.Survey, "process_file", lambda self, path, *a, **k: reprocessed.append(
        os.path.basename(path)) or original(self, path, *a, **k))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        again = bd.Project.open(str(tmp_path))
        again.load_results()
    assert reprocessed == ["bLog0D31.bin"] and not calls          # only the decided file; saved sensor check
    assert again.result.file("bLog0D31").status == bd.NO_DROP and again.unsaved
    assert any("again" in n for n in again.notes)
    other = again.result.drops_table()
    other = other[other.file != "bLog0D31.bin"].reset_index(drop=True)
    pd.testing.assert_frame_equal(table[table.file != "bLog0D31.bin"].reset_index(drop=True), other,
                                  check_dtype=False)


def test_results_without_result_json_are_processed_again(project, tmp_path):
    import os
    os.remove(tmp_path / "result.json")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        again = bd.Project.open(str(tmp_path))
        again.load_results()
    assert len(again.result.files) == 8 and again.unsaved and "older version" in again.notes[0]
