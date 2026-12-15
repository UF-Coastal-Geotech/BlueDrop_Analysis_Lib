"""
Survey config, drop type overrides, manual drops and saving results.
"""
import json
import os

import numpy as np
import pytest

import bluedrop as bd
from bluedrop.config import SurveyConfig
from tests.regression.pipeline import DATASETS

MOUTH = DATASETS["mouth_1"]
needs_mouth = pytest.mark.skipif(not MOUTH.available(), reason="Mouth_1 data not available")


def make_config(**kwargs):
    return SurveyConfig(data_dir=MOUTH.data_dir, unit=3, calibration="Sequim_2021", **kwargs)


def test_config_round_trip(tmp_path):
    cfg = make_config(k_factors=[0.2, 0.5])
    cfg.set_drop_type("air", files=["bLog0D2F"])
    cfg.set_drop_type("water", file="bLog0D2F.bin", drop=1)
    cfg.add_manual_drop("bLog0D30", 100, 200, 300)
    cfg.detection.min_peak_g = 2.5
    cfg.save(tmp_path / "config.json")
    loaded = SurveyConfig.load(tmp_path / "config.json")
    assert loaded == cfg
    assert loaded.name == "Mouth_1"


def test_config_rejects_unknown_keys(tmp_path):
    data = make_config().to_dict()
    data["k_factor"] = 0.5  # typo
    (tmp_path / "config.json").write_text(json.dumps(data))
    with pytest.raises(ValueError, match="k_factor"):
        SurveyConfig.load(tmp_path / "config.json")


def test_drop_type_precedence():
    cfg = make_config(drop_type="water")
    cfg.set_drop_type("air", files=["bLog0D2F"])
    cfg.set_drop_type("water", file="bLog0D2F", drop=2)
    assert cfg.drop_type_for("bLog0D2F.bin", 1) == ("air", "file override")
    assert cfg.drop_type_for("bLog0D2F.bin", 2) == ("water", "drop override")
    assert cfg.drop_type_for("bLog0D30.bin", 1) == ("water", "survey")
    with pytest.raises(ValueError):
        cfg.set_drop_type("mud")


def test_manual_drop_indices_checked():
    with pytest.raises(ValueError):
        make_config().add_manual_drop("bLog0D2F", 300, 200, 100)


@needs_mouth
def test_survey_process_and_save(tmp_path):
    cfg = make_config(k_factors=[0.5])
    cfg.set_drop_type("air", files=["bLog0D30"])
    result = bd.Survey(cfg).process(files=["bLog0D2F", "bLog0D30"])
    files = result.files_table()
    assert list(files["status"]) == [bd.PROCESSED, bd.PROCESSED]

    drops = result.drops_table()
    assert list(drops["drop_type"]) == ["water", "air"]
    assert {"impact_velocity_m_s", "penetration_depth_m", "qsbc_mant_0.5_at_max_decel_kpa", "qDyn_projected_median_kpa",
            "qsbc_proj_0.5_max_kpa", "qDyn_mantle_depth_of_max_m"} <= set(drops.columns)
    # Air drops have no buoyancy so q_dyn is larger than the same drop processed as a water drop
    water = bd.Survey(make_config()).process(files=["bLog0D30"]).drop("bLog0D30", 1)
    air = result.drop("bLog0D30", 1)
    assert (air.bearing["mantle"]["qDyn_mantle"] > water.bearing["mantle"]["qDyn_mantle"]).all()

    out = result.save(tmp_path / "out")
    assert sorted(os.listdir(out)) == ["config.json", "detections.json", "drops", "drops.csv", "files.csv", "result.json"]
    assert sorted(os.listdir(tmp_path / "out" / "drops")) == ["bLog0D2F_drop1.csv", "bLog0D30_drop1.csv"]
    assert SurveyConfig.load(tmp_path / "out" / "config.json") == cfg


@needs_mouth
def test_manual_drop_replaces_detection():
    detected = bd.Survey(make_config()).process(files=["bLog0D2F"]).drop("bLog0D2F", 1).window
    cfg = make_config()
    cfg.add_manual_drop("bLog0D2F", detected.release, detected.impulse_start, detected.impulse_end)
    result = bd.Survey(cfg).process(files=["bLog0D2F"])
    drop = result.drop("bLog0D2F", 1)
    assert drop.window.manual and result.file("bLog0D2F").status == bd.PROCESSED
    auto = bd.Survey(make_config()).process(files=["bLog0D2F"]).drop("bLog0D2F", 1)
    np.testing.assert_allclose(drop.impulse["velocity"], auto.impulse["velocity"])


@needs_mouth
def test_progress_callback_and_review_export(tmp_path):
    before = sorted(os.listdir(MOUTH.data_dir))
    calls = []
    result = bd.Survey(make_config()).process(progress=lambda done, total, name: calls.append((done, total, name)))
    assert calls[-1][0] == calls[-1][1] == len(result.files)
    review = result.needs_review()
    result.export_review_folder(tmp_path / "review")
    assert sorted(os.listdir(tmp_path / "review")) == sorted(review)
    # The data folder is never changed
    assert sorted(os.listdir(MOUTH.data_dir)) == before


def test_sensor_check_leaves_out_a_sensor_that_does_not_fit():
    """A 250g sensor 0.5 g off its calibration is left out with a warning; impacts beyond the 50g range are then
    flagged as clipped."""
    import warnings
    import pytest
    cfg = bd.SurveyConfig(data_dir=MOUTH.data_dir, unit=3, calibration="Sequim_2021", files=["bLog0D2F", "bLog0D30"])
    survey = bd.Survey(cfg)
    survey.calibration.offsets["250g_accel"] += 0.5 * survey.calibration.scales["250g_accel"]
    with pytest.warns(UserWarning, match="250g_accel left out"):
        result = survey.process()
    assert result.accelerometers == ["2g_accel", "18g_accel", "50g_accel"]
    assert any("250g-2g" in c for c in result.sensor_check["off"])
    # Only the 2g (1.7 g range): every impact is beyond it, so it's clipped and the file goes to review
    clipped = bd.Survey(bd.SurveyConfig(data_dir=MOUTH.data_dir, unit=3, calibration="Sequim_2021",
                                        files=["bLog0D2F"], accelerometers=["2g_accel"]))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        f = clipped.process().file("bLog0D2F")
    assert f.status == bd.NEEDS_REVIEW and any("clipped" in r for r in f.reasons)
