"""Anomaly detection on synthetic telemetry.

Three detectors are implemented so that Isolation Forest can be compared against
simple baselines on the same data:

* ZScoreDetector       - largest per-feature |z| (classic threshold rule)
* MahalanobisDetector  - distance that accounts for feature correlations
* IsolationForestDetector - scikit-learn Isolation Forest (used by the app)

All thresholds are calibrated on the same held-out set of normal readings so that
every detector targets the same false-positive rate (1%). This makes the comparison fair.

IMPORTANT: all data here is synthetic. Results describe behaviour on simulated
telemetry only; an anomaly flag does not prove that equipment is failing.
"""
from functools import lru_cache

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score

FEATURES = ["temperature", "pressure", "vibration", "energy"]
UNITS = {"temperature": "°C", "pressure": "bar", "vibration": "mm/s", "energy": "kW"}

MEAN = np.array([60.0, 5.0, 2.0, 120.0])
STD = np.array([4.0, 0.4, 0.3, 10.0])
# Correlation between features under normal operation (temp~vibration, pressure~energy).
CORR = np.array(
    [
        [1.0, 0.2, 0.6, 0.3],
        [0.2, 1.0, 0.1, 0.7],
        [0.6, 0.1, 1.0, 0.4],
        [0.3, 0.7, 0.4, 1.0],
    ]
)
TARGET_FPR = 0.01
ANOMALY_TYPES = ["spike", "correlation_break", "drift"]
SEED = 42


# ---------------------------------------------------------------- data generation
def _z_normal(n: int, rng: np.random.Generator) -> np.ndarray:
    return rng.multivariate_normal(np.zeros(len(FEATURES)), CORR, size=n)


def _to_units(z: np.ndarray) -> np.ndarray:
    return MEAN + z * STD


def generate_normal(n: int, rng: np.random.Generator) -> np.ndarray:
    """Normal operating readings, shape (n, 4)."""
    return _to_units(_z_normal(n, rng))


def generate_anomalies(n: int, rng: np.random.Generator, kind: str | None = None):
    """Synthetic anomalies. Returns (X, kinds).

    spike              - one sensor far outside its range (4-6 sd)
    correlation_break  - two normally-correlated sensors move in opposite directions,
                         each still inside its normal range (hard for per-feature rules)
    drift              - all sensors shifted upwards together (1.6-2.4 sd)
    """
    z = _z_normal(n, rng)
    kinds = []
    for i in range(n):
        k = kind or ANOMALY_TYPES[i % len(ANOMALY_TYPES)]
        kinds.append(k)
        sign = rng.choice([-1.0, 1.0])
        if k == "spike":
            z[i, rng.integers(len(FEATURES))] = sign * rng.uniform(4.0, 6.0)
        elif k == "correlation_break":
            a, b = [(0, 2), (1, 3)][rng.integers(2)]
            z[i, a] = sign * rng.uniform(1.5, 2.2)
            z[i, b] = -sign * rng.uniform(1.5, 2.2)
        elif k == "drift":
            z[i] = 0.5 * z[i] + sign * rng.uniform(1.6, 2.4)
        else:
            raise ValueError(f"unknown anomaly kind: {k}")
    return _to_units(z), kinds


# ---------------------------------------------------------------- detectors
class _Detector:
    name = "base"

    def fit(self, train: np.ndarray, calib: np.ndarray, target_fpr: float = TARGET_FPR):
        self._fit(train)
        self.threshold = float(np.quantile(self.score(calib), 1.0 - target_fpr))
        return self

    def predict(self, X: np.ndarray) -> np.ndarray:
        return self.score(X) > self.threshold


class ZScoreDetector(_Detector):
    name = "Z-score threshold (baseline)"

    def _fit(self, X):
        self.mu, self.sd = X.mean(axis=0), X.std(axis=0)

    def score(self, X):
        return np.abs((np.atleast_2d(X) - self.mu) / self.sd).max(axis=1)


class MahalanobisDetector(_Detector):
    name = "Mahalanobis distance (baseline)"

    def _fit(self, X):
        self.mu = X.mean(axis=0)
        self.inv = np.linalg.pinv(np.cov(X, rowvar=False))

    def score(self, X):
        d = np.atleast_2d(X) - self.mu
        return np.sqrt(np.einsum("ij,jk,ik->i", d, self.inv, d))


class IsolationForestDetector(_Detector):
    name = "Isolation Forest"

    def _fit(self, X):
        self.model = IsolationForest(n_estimators=200, random_state=SEED).fit(X)

    def score(self, X):
        # Higher = more anomalous (sklearn's score_samples is the opposite).
        return -self.model.score_samples(np.atleast_2d(X))


def _datasets():
    rng = np.random.default_rng(SEED)
    train = generate_normal(3000, rng)
    calib = generate_normal(1500, rng)
    test_normal = generate_normal(1800, rng)
    test_anom, kinds = generate_anomalies(200, rng)
    return train, calib, test_normal, test_anom, kinds


# ---------------------------------------------------------------- app-facing helpers
@lru_cache(maxsize=1)
def get_model() -> IsolationForestDetector:
    train, calib, _, _, _ = _datasets()
    return IsolationForestDetector().fit(train, calib)


def score_reading(values) -> tuple[float, bool]:
    """Score one reading [temperature, pressure, vibration, energy]."""
    model = get_model()
    s = float(model.score(np.array(values, dtype=float))[0])
    return s, bool(s > model.threshold)


# ---------------------------------------------------------------- evaluation
def _metrics(y_true, y_pred) -> dict:
    tp = int(((y_pred == 1) & (y_true == 1)).sum())
    fp = int(((y_pred == 1) & (y_true == 0)).sum())
    fn = int(((y_pred == 0) & (y_true == 1)).sum())
    tn = int(((y_pred == 0) & (y_true == 0)).sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "precision": round(precision, 4), "recall": round(recall, 4),
        "f1": round(f1, 4), "fpr": round(fpr, 4),
    }


@lru_cache(maxsize=1)
def evaluate() -> dict:
    """Compare the detectors on a labelled synthetic test set (deterministic)."""
    train, calib, test_normal, test_anom, kinds = _datasets()
    X = np.vstack([test_normal, test_anom])
    y = np.array([0] * len(test_normal) + [1] * len(test_anom))
    kinds_arr = np.array(["normal"] * len(test_normal) + kinds)

    results = []
    for det in (ZScoreDetector(), MahalanobisDetector(), IsolationForestDetector()):
        det.fit(train, calib)
        pred = det.predict(X).astype(int)
        m = _metrics(y, pred)
        m["auc"] = round(float(roc_auc_score(y, det.score(X))), 4)
        m["recall_by_type"] = {
            k: round(float(pred[kinds_arr == k].mean()), 4) for k in ANOMALY_TYPES
        }
        m["name"] = det.name
        m["threshold"] = round(det.threshold, 4)
        results.append(m)

    return {
        "setup": {
            "train_normal": len(train),
            "calibration_normal": len(calib),
            "test_normal": len(test_normal),
            "test_anomalies": len(test_anom),
            "target_fpr": TARGET_FPR,
            "features": FEATURES,
            "anomaly_types": ANOMALY_TYPES,
            "seed": SEED,
        },
        "detectors": results,
        "note": (
            "Synthetic data only. Thresholds are calibrated on held-out normal readings "
            "to a 1% false-positive target for every detector, so the comparison is fair."
        ),
    }
