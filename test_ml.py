import numpy as np

from app import ml


def test_evaluation_is_deterministic_and_complete():
    ev = ml.evaluate()
    names = [d["name"] for d in ev["detectors"]]
    assert len(names) == 3 and any("Isolation Forest" in n for n in names)
    for d in ev["detectors"]:
        assert set(d["recall_by_type"]) == set(ml.ANOMALY_TYPES)
        assert 0 <= d["precision"] <= 1 and 0 <= d["recall"] <= 1
        assert d["tp"] + d["fn"] == ev["setup"]["test_anomalies"]
        assert d["fp"] + d["tn"] == ev["setup"]["test_normal"]


def test_false_positive_rate_close_to_target_for_all_detectors():
    for d in ml.evaluate()["detectors"]:
        assert d["fpr"] <= 0.03, d["name"]   # target is 1%, allow sampling noise


def test_documented_evaluation_findings():
    """Pins the (deterministic) findings reported to the user, including the unflattering ones."""
    ds = {x["name"]: x for x in ml.evaluate()["detectors"]}
    iforest = ds["Isolation Forest"]
    zscore = ds["Z-score threshold (baseline)"]
    maha = ds["Mahalanobis distance (baseline)"]
    # Isolation Forest ranks anomalies better than the z-score rule overall ...
    assert iforest["auc"] > zscore["auc"]
    # ... and is better on drift (all sensors shifted together) ...
    assert iforest["recall_by_type"]["drift"] > zscore["recall_by_type"]["drift"]
    # ... but at a strict 1% false-alarm target it MISSES most single-sensor spikes,
    # while the correlation-aware Mahalanobis baseline wins overall on this correlated-Gaussian data.
    assert iforest["recall_by_type"]["spike"] < 0.5
    assert maha["f1"] > iforest["f1"]
    assert maha["recall_by_type"]["correlation_break"] > 0.9


def test_multisensor_fault_reading_is_flagged_but_normal_mean_is_not():
    fault = ml.MEAN + np.array([3.5, 1.0, 4.0, 3.0]) * ml.STD   # the demo fault used in the seed data
    assert ml.score_reading(fault)[1] is True
    assert ml.score_reading(ml.MEAN)[1] is False


def test_score_reading_normal_vs_extreme():
    _, normal_flag = ml.score_reading(ml.MEAN)           # the exact mean is the most normal reading
    _, extreme_flag = ml.score_reading(ml.MEAN + 8 * ml.STD)
    assert normal_flag is False
    assert extreme_flag is True


def test_generators_shapes_and_kinds():
    rng = np.random.default_rng(0)
    assert ml.generate_normal(10, rng).shape == (10, 4)
    X, kinds = ml.generate_anomalies(9, rng)
    assert X.shape == (9, 4) and set(kinds) == set(ml.ANOMALY_TYPES)
