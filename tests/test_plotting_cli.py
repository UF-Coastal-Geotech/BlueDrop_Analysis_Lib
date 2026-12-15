"""
Smoke tests for the plots and the command line interface.
"""
import os

import matplotlib
matplotlib.use("Agg")
import pytest

import bluedrop as bd
from bluedrop.cli import main
from bluedrop.plotting import plot_bearing, plot_drop, plot_file
from tests.regression.pipeline import DATASETS

MOUTH = DATASETS["mouth_1"]
pytestmark = pytest.mark.skipif(not MOUTH.available(), reason="Mouth_1 data not available")


@pytest.fixture(scope="module")
def processed():
    cfg = bd.SurveyConfig(data_dir=MOUTH.data_dir, unit=3, calibration="Sequim_2021", files=["bLog0D2F"])
    survey = bd.Survey(cfg)
    return survey, survey.process()


def test_plots(processed):
    survey, result = processed
    sensors = survey.load_signals("bLog0D2F")
    drops = result.file("bLog0D2F").drops
    for x in ("sample", "time"):
        assert len(plot_file(sensors, drops, x=x).axes) == 3
    assert len(plot_file(sensors, drops, interactive=True).data) == 8
    assert len(plot_drop(drops[0]).axes) == 2
    assert len(plot_bearing(drops[0], "mantle").axes[0].lines) == 2  # q_dyn and qsbc for k = 0.5


def test_cli_process_and_review(tmp_path, capsys):
    out = tmp_path / "out"
    main(["process", "--data-dir", MOUTH.data_dir, "--unit", "3", "--calibration", "Sequim_2021",
          "--out", str(out), "--quiet"])
    assert sorted(os.listdir(out)) == ["config.json", "detections.json", "drops", "drops.csv", "files.csv", "result.json"]
    main(["process", "--config", str(out / "config.json"), "--out", str(tmp_path / "again"), "--quiet"])
    assert (tmp_path / "again" / "drops.csv").read_text() == (out / "drops.csv").read_text()
    main(["review", str(out)])
    assert "need review" in capsys.readouterr().out


def test_identify_calibration(capsys):
    from bluedrop.io import identify_calibration
    table = identify_calibration(MOUTH.data_dir)
    assert table.index[0] == "BD3 Sequim_2021"
    assert table["badness"].iloc[0] < 1 < table["badness"].iloc[1]
    main(["identify-calibration", MOUTH.data_dir, "--top", "1"])
    assert "BD3 Sequim_2021" in capsys.readouterr().out



def test_calibration_verdict_and_sensors_off(monkeypatch):
    import warnings
    import pandas as pd
    import bluedrop.io.identify as identify
    assert [identify.verdict(b) for b in (0.4, 1.7, 11)] == ["fits", "check", "no fit"]
    row = pd.Series({"18g-2g": 0.01, "50g-2g": -0.02, "250g-2g": -0.4, "200g-2g": 1.14, "50g/18g": 1.0,
                     "250g/18g": float("nan"), "g_at_rest": 1.05})
    assert identify.sensors_off(row) == ["200g-2g +1.14", "250g-2g -0.40"]
    # Best calibration only partly fits: a warning, or an error with strict
    table = pd.DataFrame([{**row, "badness": 1.7, "verdict": "check", "sensors_off": "250g-2g -0.40"}],
                         index=pd.Index(["BD1 Duck_2019"], name="calibration"))
    monkeypatch.setattr(identify, "identify_calibration", lambda *args, **kwargs: table)
    with pytest.warns(UserWarning, match="needs checking.*250g"):
        unit, calibration, fit, _ = identify.best_calibration("some folder")
    assert (unit, calibration, fit) == (1, "Duck_2019", "check")
    with pytest.raises(ValueError, match="needs checking"):
        identify.best_calibration("some folder", strict=True)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        table.loc["BD1 Duck_2019", ["badness", "verdict"]] = [0.4, "fits"]
        assert identify.best_calibration("some folder")[2] == "fits"
