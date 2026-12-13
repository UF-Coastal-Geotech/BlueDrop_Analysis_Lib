"""
Reusing stored detections (detections.json) instead of detecting again.
"""
import json
import os
import shutil

import numpy as np
import pytest

import bluedrop as bd
from bluedrop.detection.legacy import LegacyDetectionConfig

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MOUTH_1 = os.path.join(REPO_DIR, "Mouth_1")

pytestmark = pytest.mark.skipif(not os.path.isdir(MOUTH_1), reason="Mouth_1 data not available")


def config(data_dir=MOUTH_1, **kwargs):
    return bd.SurveyConfig(data_dir=data_dir, unit=3, calibration="Sequim_2021", **kwargs)


def same_results(a, b):
    assert a.files_table().drop(columns="detection").equals(b.files_table().drop(columns="detection"))
    ta, tb = a.drops_table(), b.drops_table()
    assert list(ta.columns) == list(tb.columns)
    for col in ta.columns:
        if ta[col].dtype.kind == "f":
            np.testing.assert_allclose(ta[col], tb[col], equal_nan=True)
        else:
            assert ta[col].equals(tb[col]), col


def test_saved_detections_reproduce_the_results(tmp_path):
    first = bd.Survey(config()).process()
    first.save(tmp_path)
    data = json.load(open(tmp_path / "detections.json"))
    assert set(data["files"]) == {f.file for f in first.files}
    again = bd.Survey(config()).process(reuse=str(tmp_path), workers=2)
    assert set(again.files_table()["detection"]) == {"stored"}
    same_results(first, again)
    # From memory too
    same_results(first, bd.Survey(config()).process(reuse=first))


def test_processing_settings_change_without_detecting_again(tmp_path):
    first = bd.Survey(config()).process()
    changed = bd.Survey(config(k_factors=[1.0], drag_coeff=0.5)).process(reuse=first)
    assert set(changed.files_table()["detection"]) == {"stored"}
    assert [d.window for f in changed.files for d in f.drops] == [d.window for f in first.files for d in f.drops]


def test_changed_detection_settings_warn(tmp_path):
    first = bd.Survey(config()).process()
    cfg = config(detection=LegacyDetectionConfig(min_peak_g=3.0))
    with pytest.warns(UserWarning, match="different settings"):
        bd.Survey(cfg).process(reuse=first)
    assert set(bd.Survey(cfg).process(reuse=first, redetect=True).files_table()["detection"]) == {"detected"}


def test_changed_file_is_detected_again(tmp_path):
    data_dir = tmp_path / "data"
    shutil.copytree(MOUTH_1, data_dir)
    first = bd.Survey(config(str(data_dir))).process()
    changed = sorted(os.listdir(data_dir))[0]
    with open(data_dir / changed, "ab") as f:
        f.write(b"\0" * 30)                         # one more row: size and last counter change
    table = bd.Survey(config(str(data_dir))).process(reuse=first).files_table().set_index("file")
    assert table.loc[changed, "detection"] == "detected"
    assert (table.drop(index=changed)["detection"] == "stored").all()


def test_manual_drops_win_over_stored(tmp_path):
    first = bd.Survey(config()).process()
    name = first.files[0].file
    w = first.files[0].drops[0].window
    cfg = config()
    cfg.add_manual_drop(name, w.release, w.impulse_start, w.impulse_end + 10)
    result = bd.Survey(cfg).process(reuse=first)
    assert result.file(name).detection_source == "manual"


def test_stored_file_without_drops_is_not_read(tmp_path, monkeypatch):
    """A file whose stored detection found no drop comes back from the record alone."""
    data_dir = tmp_path / "data"
    shutil.copytree(MOUTH_1, data_dir)
    first = bd.Survey(config(str(data_dir))).process()
    name = first.files[0].file
    record = dict(first.files[0].detection, drops=[], problems=[], reasons=["checked"], no_drop=True)
    stored = {"format": 1, "settings": {}, "files": {name: record}}
    with open(tmp_path / "detections.json", "w") as f:
        json.dump(stored, f)

    import bluedrop.survey
    def fail(*args, **kwargs):
        raise AssertionError("file was read")
    monkeypatch.setattr(bluedrop.survey, "process_file", fail)
    monkeypatch.setattr(bluedrop.survey, "load_sensors", fail)
    with pytest.warns(UserWarning):
        result = bd.Survey(config(str(data_dir))).process(files=[name], reuse=str(tmp_path / "detections.json"))
    f = result.file(name)
    assert (f.status, f.detection_source, f.drops) == (bd.NO_DROP, "stored", [])
    assert f.num_samples == first.files[0].num_samples and "checked" in f.reasons
