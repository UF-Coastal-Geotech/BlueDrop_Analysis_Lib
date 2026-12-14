"""
Review decisions in the config (accept, reject, pick a window, add a missed drop, mark a file reviewed), applied
every time a file is processed.
"""
import warnings

import pytest

import bluedrop as bd
from tests.regression.pipeline import DATASETS

MOUTH = DATASETS["mouth_1"]
pytestmark = pytest.mark.skipif(not MOUTH.available(), reason="Mouth_1 data not available")


def run(cfg, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return bd.Survey(cfg).process(**kwargs)


def config(**kwargs):
    return bd.SurveyConfig(data_dir=MOUTH.data_dir, unit=3, calibration="Sequim_2021", **kwargs)


def test_reject_a_detected_drop():
    cfg = config(files=["bLog0D2F"])
    drop = run(cfg).file("bLog0D2F").drops[0]
    cfg.decide("bLog0D2F", drop.window.peak + 100, "not a drop", note="test")    # matched within 0.5 s
    f = run(cfg).file("bLog0D2F")
    assert f.status == bd.NO_DROP and not f.drops[0].processed
    assert f.drops[0].rejected == "reviewed: not a drop" and f.drops[0].evidence["reviewed"] == "not a drop"


def test_accept_a_rejected_candidate_with_and_without_a_window():
    cfg = config(files=["bLog0D39"])
    first = run(cfg).file("bLog0D39")
    knock = next(d for d in first.drops if d.rejected)
    good = next(d for d in first.drops if d.processed)
    cfg.decide("bLog0D39", knock.window.peak, "drop")
    f = run(cfg).file("bLog0D39")
    accepted = next(d for d in f.drops if abs(d.window.peak - knock.window.peak) < 10)
    assert accepted.rejected is None and accepted.evidence["tier"] == "drop"
    if not accepted.window.complete:                       # no release: the reviewer has to pick the window
        assert f.status == bd.NEEDS_REVIEW
    w = good.window                                        # pick a window (here the good drop's, shifted)
    cfg.decide("bLog0D39", knock.window.peak, "drop", knock.window.peak - 600, knock.window.peak - 20,
               knock.window.peak + 200)
    f = run(cfg).file("bLog0D39")
    picked = next(d for d in f.drops if abs(d.window.peak - knock.window.peak) < 10)
    assert picked.processed and picked.window.manual and picked.evidence["reviewed"] == "drop (window picked)"
    assert any(d.processed and d.window.peak == w.peak for d in f.drops)   # the other drop is untouched


def test_add_a_missed_drop_and_round_trip():
    cfg = config(files=["bLog0D2F"])
    before = run(cfg).file("bLog0D2F")
    w = before.drops[0].window
    cfg.decide("bLog0D2F", 5000, "drop", 4000, 4900, 5100, note="missed")        # no candidate near 5000
    cfg = bd.SurveyConfig.from_dict(cfg.to_dict())                              # saved with the config
    assert cfg.decisions_for("bLog0D2F")[0].note == "missed"
    f = run(cfg).file("bLog0D2F")
    assert len(f.drops) == len(before.drops) + 1
    added = f.drops[-1]
    assert added.processed and added.evidence["reviewed"] == "added"
    assert f.drops[0].window.peak == w.peak


def test_mark_reviewed_and_reuse(tmp_path):
    cfg = config()
    first = run(cfg)
    review = first.needs_review()
    first.save(tmp_path)
    if review:
        cfg.mark_reviewed(review[0], note="checked by hand")
    drop = first.file("bLog0D30").drops[0]
    cfg.decide("bLog0D30", drop.window.peak, "not a drop")
    again = run(cfg, reuse=str(tmp_path))                  # decisions apply to stored detections too
    assert again.file("bLog0D30").status == bd.NO_DROP
    if review:
        f = again.file(review[0])
        assert f.status != bd.NEEDS_REVIEW and "reviewed: checked by hand" in f.reasons


def test_mark_reviewed_clears_the_review_status():
    # Only the 2g sensor: every impact is clipped, so the file needs review
    cfg = config(files=["bLog0D2F"], accelerometers=["2g_accel"])
    assert run(cfg).file("bLog0D2F").status == bd.NEEDS_REVIEW
    cfg.mark_reviewed("bLog0D2F", note="clipping checked")
    f = run(cfg).file("bLog0D2F")
    assert f.status == bd.PROCESSED and f.reasons[-1] == "reviewed: clipping checked"
    assert any("clipped" in r for r in f.reasons)             # the reasons stay
    cfg.unmark_reviewed("bLog0D2F")
    assert run(cfg).file("bLog0D2F").status == bd.NEEDS_REVIEW
