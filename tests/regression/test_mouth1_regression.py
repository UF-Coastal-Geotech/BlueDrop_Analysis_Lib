"""
End-to-end regression test: the pipeline output on the Mouth_1 data must match the stored baseline.
"""
import numpy as np
import pytest

from tests.regression.pipeline import BASELINE_PATH, data_available, run_pipeline

pytestmark = pytest.mark.skipif(not data_available(), reason="Mouth_1 .bin data not available")


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    return run_pipeline(str(tmp_path_factory.mktemp("regression")))


@pytest.fixture(scope="module")
def baseline():
    with np.load(BASELINE_PATH) as data:
        return {k: data[k] for k in data.files}


def test_same_keys(results, baseline):
    assert sorted(results) == sorted(baseline)


def test_values_match(results, baseline):
    mismatched = []
    for key, expected in baseline.items():
        actual = results[key]
        if expected.dtype.kind in "US":
            ok = np.array_equal(actual, expected)
        else:
            ok = actual.shape == expected.shape and np.allclose(actual, expected, rtol=1e-10, atol=1e-12,
                                                                 equal_nan=True)
        if not ok:
            mismatched.append(key)
    assert not mismatched, f"{len(mismatched)} arrays differ from baseline, first few: {mismatched[:10]}"
