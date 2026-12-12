"""
End-to-end regression tests: the pipeline output on each sample dataset must match its stored baseline,
and the number of detected drops is checked against the field log where it's known.
"""
import numpy as np
import pytest

from tests.regression.pipeline import DATASETS, run_pipeline


@pytest.fixture(scope="module", params=list(DATASETS))
def dataset_results(request, tmp_path_factory):
    dataset = DATASETS[request.param]
    if not dataset.available():
        pytest.skip(f"{dataset.name} data not available at {dataset.data_dir}")
    folder, results = run_pipeline(dataset, str(tmp_path_factory.mktemp(dataset.name)))
    with np.load(dataset.baseline_path) as data:
        baseline = {k: data[k] for k in data.files}
    return dataset, folder, results, baseline


def test_same_keys(dataset_results):
    _, _, results, baseline = dataset_results
    assert sorted(results) == sorted(baseline)


def test_values_match(dataset_results):
    _, _, results, baseline = dataset_results
    mismatched = []
    for key, expected in baseline.items():
        actual = results.get(key)
        if actual is None:
            continue
        if expected.dtype.kind in "US":
            ok = np.array_equal(actual, expected)
        else:
            ok = actual.shape == expected.shape and np.allclose(actual, expected, rtol=1e-10, atol=1e-12,
                                                                 equal_nan=True)
        if not ok:
            mismatched.append(key)
    assert not mismatched, f"{len(mismatched)} arrays differ from baseline, first few: {mismatched[:10]}"


def test_drop_counts_match_field_log(dataset_results):
    """
    Reports every file where the detected drop count differs from the field log. Files sent to the
    funky folder count as 0 detected drops since they need manual processing.
    """
    dataset, folder, _, _ = dataset_results
    if not dataset.expected_drops:
        pytest.skip("No field log counts for this dataset")

    detected = {f.file_name: len(f.drops) for f in folder.pffp_drop_files}
    wrong = {name: (detected.get(name, 0), expected) for name, expected in dataset.expected_drops.items()
             if detected.get(name, 0) != expected}

    # Known detection failures, remove from here as the detection improves
    known = {"brazos": {"bLog059D.bin"}}.get(dataset.name, set())
    unexpected = {k: v for k, v in wrong.items() if k not in known}
    fixed = known - set(wrong)
    assert not unexpected, f"Detected vs field log drop counts (detected, expected): {unexpected}"
    assert not fixed, f"Files now detected correctly, remove from the known failures: {fixed}"
