"""
ocsp/ml_model.py — ML-based DoS/DDoS traffic detection at inference time.

Loads the pre-trained Isolation Forest + Naive Bayes models from disk
and exposes two functions:
  predict_traffic(features_dict) → (classification_label, confidence)
  log_attack(ip, classification, timestamp) → writes to dos_log.txt
"""

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Tuple

import joblib
import numpy as np

logger = logging.getLogger(__name__)

MODEL_PATH = Path(os.getenv("MODEL_PATH", "/app/data/model.pkl"))
DOS_LOG_PATH = Path(os.getenv("DOS_LOG_PATH", "/app/logs/dos_log.txt"))

CLASS_LABELS = {0: "Normal", 1: "Suspicious", 2: "DDoS"}

# --- Lazy-loaded model cache ---
_models: dict | None = None


def _load_models() -> dict:
    """Load models from disk. Train if not present."""
    global _models
    if _models is not None:
        return _models

    if not MODEL_PATH.exists():
        logger.warning("Model not found at %s — training now...", MODEL_PATH)
        try:
            from train_model import train_and_save  # local import
            train_and_save()
        except Exception as exc:
            logger.error("Model training failed: %s", exc)
            raise RuntimeError("Could not load or train ML model") from exc

    _models = joblib.load(MODEL_PATH)
    logger.info("ML models loaded from %s", MODEL_PATH)
    return _models


def _features_to_array(features_dict: dict) -> np.ndarray:
    """
    Convert a feature dictionary to a numpy array in the expected column order:
      [requests_per_second, unique_ips, avg_latency_ms,
       payload_size_bytes, burst_flag, time_of_day]
    Missing values default to 0.
    """
    return np.array([[
        float(features_dict.get("requests_per_second", 0.0)),
        int(features_dict.get("unique_ips", 1)),
        float(features_dict.get("avg_latency_ms", 5.0)),
        int(features_dict.get("payload_size_bytes", 256)),
        int(features_dict.get("burst_flag", 0)),
        int(features_dict.get("time_of_day", datetime.utcnow().hour)),
    ]])


def predict_traffic(features_dict: dict) -> Tuple[str, float]:
    """
    Classify incoming traffic as Normal / Suspicious / DDoS.

    Strategy:
      1. Isolation Forest produces a score (-1=anomaly, 1=normal).
         If flagged as anomaly, we route to Naive Bayes for a label with confidence.
      2. If IF says normal, we return "Normal" with high confidence.

    Args:
        features_dict: dict with keys matching the 6 training features.

    Returns:
        (classification: str, confidence: float)  e.g. ("DDoS", 0.92)
    """
    models = _load_models()
    iso: object = models["iso_forest"]
    nb = models["nb_pipeline"]

    X = _features_to_array(features_dict)

    # Isolation Forest prediction: -1 → anomaly, 1 → normal
    if_pred = iso.predict(X)[0]

    if if_pred == 1:
        # Isolation Forest says normal — return early with high confidence
        return CLASS_LABELS[0], 0.95

    # Anomaly detected — use NB to get a specific label and probability
    try:
        label_idx = nb.predict(X)[0]
        proba = nb.predict_proba(X)[0]
        confidence = float(proba[label_idx])
        return CLASS_LABELS[int(label_idx)], confidence
    except Exception as exc:
        logger.error("NB prediction error: %s", exc)
        return "Suspicious", 0.50


def log_attack(ip: str, classification: str, timestamp: str | None = None) -> None:
    """
    Append an attack event line to dos_log.txt.

    Format: <timestamp>  IP=<ip>  CLASS=<classification>
    """
    DOS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    ts = timestamp or datetime.utcnow().isoformat()
    line = f"{ts}  IP={ip}  CLASS={classification}\n"
    try:
        with open(DOS_LOG_PATH, "a") as f:
            f.write(line)
    except OSError as exc:
        logger.error("Failed to write dos_log: %s", exc)
