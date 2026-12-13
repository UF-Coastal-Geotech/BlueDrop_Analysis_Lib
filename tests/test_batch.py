"""
Processing a tree of survey folders: summary, results per folder, resume, redo and failing folders.
"""
import os
import shutil

import pytest

import bluedrop as bd
from tests.regression.pipeline import DATASETS

MOUTH = DATASETS["mouth_1"]
pytestmark = pytest.mark.skipif(not MOUTH.available(), reason="Mouth_1 data not available")


def test_process_tree(tmp_path):
    root = tmp_path / "data"
    names = sorted(os.listdir(MOUTH.data_dir))
    for sub, files in [("day1/BD3", names[:3]), ("day2", names[3:5])]:
        os.makedirs(root / sub)
        for n in files:
            shutil.copy(os.path.join(MOUTH.data_dir, n), root / sub / n)
    os.makedirs(root / "broken")
    (root / "broken" / "bLog0001.bin").write_bytes(b"\0" * 60)          # no full size file to identify from
    out = tmp_path / "out"
    lines = []
    summary = bd.process_tree(str(root), str(out), progress=lines.append)
    assert sorted(summary["folder"]) == ["broken", "day1/BD3", "day2"]
    ok = summary.set_index("folder")
    assert ok.loc["day1/BD3", "calibration"] == "Sequim_2021" and ok.loc["day1/BD3", "drops"] == 3
    assert ok.loc["day2", "drops"] == 2
    assert "No full size" in ok.loc["broken", "error"] and (out / "broken" / "error.txt").exists()
    assert (out / "day1" / "BD3" / "drops.csv").exists() and (out / "day1" / "BD3" / "detections.json").exists()
    assert len(lines) == 4                                               # header + one line per folder
    # Resume: nothing left to do
    lines.clear()
    again = bd.process_tree(str(root), str(out), progress=lines.append)
    assert len(again) == 3 and len(lines) == 1 and "0 to do" in lines[0]
    # Redo: everything again
    assert len(bd.process_tree(str(root), str(out), redo=True, progress=None)) == 3
