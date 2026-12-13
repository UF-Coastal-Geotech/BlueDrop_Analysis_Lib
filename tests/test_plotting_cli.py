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
    assert sorted(os.listdir(out)) == ["config.json", "detections.json", "drops", "drops.csv", "files.csv"]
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
