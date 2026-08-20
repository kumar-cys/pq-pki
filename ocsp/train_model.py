"""
ocsp/train_model.py — Train Isolation Forest DoS detection model.

Generates 10,000 synthetic traffic samples and trains an Isolation Forest
(unsupervised anomaly detection) plus a Naive Bayes classifier as a fallback.
The trained model artifacts are saved to /app/data/model.pkl.

Traffic classes:
  0 = Normal   (routine OCSP queries)
  1 = Suspicious (elevated rate, possibly scripted)
  2 = DDoS     (high-volume flood from many IPs)
"""

import logging
import os
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.naive_bayes import GaussianNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MODEL_PATH = Path(os.getenv("MODEL_PATH", "/app/data/model.pkl"))
RANDOM_SEED = 42
N_SAMPLES = 10_000


def generate_dataset():
    """
    Generate a synthetic dataset of OCSP traffic features with labels.

    Features:
      0 - requests_per_second  (float)   : req/s observed from this source
      1 - unique_ips           (int)     : distinct IPs seen in last 60 s
      2 - avg_latency_ms       (float)   : average response time in ms
      3 - payload_size_bytes   (int)     : size of request payload
      4 - burst_flag           (0/1)     : 1 if req rate spiked > 3x in 5 s
      5 - time_of_day          (0-23)    : hour of day (UTC)

    Labels:
      0 = Normal, 1 = Suspicious, 2 = DDoS
    """
    rng = np.random.default_rng(RANDOM_SEED)
    features, labels = [], []

    # ── Normal traffic (7000 samples) ─────────────────────────────────────────
    n_normal = 7000
    features.append(np.column_stack([
        rng.uniform(0.1, 5.0, n_normal),           # req/s: low
        rng.integers(1, 50, n_normal),              # unique IPs: few
        rng.uniform(1.0, 8.0, n_normal),            # latency ms: within SLA
        rng.integers(100, 512, n_normal),           # payload: small
        rng.integers(0, 2, n_normal),               # burst: rare
        rng.integers(0, 24, n_normal),              # time of day: distributed
    ]))
    labels.extend([0] * n_normal)

    # ── Suspicious traffic (2000 samples) ────────────────────────────────────
    n_susp = 2000
    features.append(np.column_stack([
        rng.uniform(10.0, 50.0, n_susp),            # req/s: moderate spike
        rng.integers(1, 10, n_susp),                # unique IPs: few (scripted)
        rng.uniform(8.0, 20.0, n_susp),             # latency: slightly elevated
        rng.integers(512, 2048, n_susp),            # payload: larger
        rng.integers(1, 2, n_susp),                 # burst: frequent
        rng.integers(0, 24, n_susp),
    ]))
    labels.extend([1] * n_susp)

    # ── DDoS traffic (1000 samples) ───────────────────────────────────────────
    n_ddos = 1000
    features.append(np.column_stack([
        rng.uniform(100.0, 1000.0, n_ddos),         # req/s: extreme
        rng.integers(100, 10000, n_ddos),           # unique IPs: botnet
        rng.uniform(50.0, 500.0, n_ddos),           # latency: saturated
        rng.integers(1024, 8192, n_ddos),           # payload: large floods
        np.ones(n_ddos),                            # burst: always
        rng.integers(0, 24, n_ddos),
    ]))
    labels.extend([2] * n_ddos)

    X = np.vstack(features)
    y = np.array(labels)
    return X, y


def train_and_save():
    """Train Isolation Forest + Naive Bayes and persist to disk."""
    logger.info("Generating synthetic dataset (%d samples)...", N_SAMPLES)
    X, y = generate_dataset()

    # ── Isolation Forest (unsupervised anomaly detector) ──────────────────────
    # contamination=0.15 matches our 15% anomaly rate (3000 / 10000 samples)
    iso_forest = IsolationForest(
        n_estimators=200,
        contamination=0.15,
        random_state=RANDOM_SEED,
        n_jobs=-1,
    )
    iso_forest.fit(X)
    logger.info("Isolation Forest trained.")

    # ── Naive Bayes classifier (supervised fallback / label-aware) ────────────
    nb_pipeline = Pipeline([
        ("scaler", StandardScaler()),   # NB is sensitive to feature scale
        ("nb", GaussianNB()),
    ])
    nb_pipeline.fit(X, y)
    logger.info("Naive Bayes classifier trained.")

    # Persist both models together
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"iso_forest": iso_forest, "nb_pipeline": nb_pipeline}, MODEL_PATH)
    logger.info("Model saved to %s", MODEL_PATH)


if __name__ == "__main__":
    train_and_save()
