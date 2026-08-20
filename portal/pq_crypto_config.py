"""
portal/pq_crypto_config.py — Central Post-Quantum Cryptography Configuration.

Provides configurable PQ security profiles (COMPACT, BALANCED, HIGH_SECURITY)
and benchmark utilities that measure actual values from the installed library.

IMPORTANT:
  - Never truncate keys or signatures
  - Never invent custom PQ algorithms
  - Use only standardized parameter sets supported by the installed library
"""

import base64
import json
import logging
import os
import time
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)

# ── Profile Configuration ────────────────────────────────────────────────────

PQ_PROFILE = os.getenv("PQ_PROFILE", "BALANCED").upper()

PROFILES = {
    "COMPACT": {
        "name": "Compact",
        "signature_algorithm": "Dilithium2",
        "kem_algorithm": "Kyber512",
        "ml_dsa_name": "ML-DSA-44",
        "ml_kem_name": "ML-KEM-512",
        "security_level": 2,
        "description": "Smaller keys and signatures. Lower bandwidth. NIST Security Level 2.",
    },
    "BALANCED": {
        "name": "Balanced",
        "signature_algorithm": "Dilithium3",
        "kem_algorithm": "Kyber768",
        "ml_dsa_name": "ML-DSA-65",
        "ml_kem_name": "ML-KEM-768",
        "security_level": 3,
        "description": "Default profile. Compatible with existing project. NIST Security Level 3.",
    },
    "HIGH_SECURITY": {
        "name": "High Security",
        "signature_algorithm": "Dilithium5",
        "kem_algorithm": "Kyber1024",
        "ml_dsa_name": "ML-DSA-87",
        "ml_kem_name": "ML-KEM-1024",
        "security_level": 5,
        "description": "Strongest standardized parameters. Largest keys. NIST Security Level 5.",
    },
}


def get_current_profile() -> dict:
    """Return the active PQ profile configuration."""
    return PROFILES.get(PQ_PROFILE, PROFILES["BALANCED"])


def get_signature_algorithm() -> str:
    """Return the signature algorithm name for the current profile."""
    return get_current_profile()["signature_algorithm"]


def get_kem_algorithm() -> str:
    """Return the KEM algorithm name for the current profile."""
    return get_current_profile()["kem_algorithm"]


# ── Benchmark Utilities ──────────────────────────────────────────────────────

def _probe_available_algorithms():
    """Probe which PQ algorithms are available in the installed oqs library."""
    available = {"sig": [], "kem": []}
    try:
        import oqs
        available["sig"] = oqs.get_enabled_sig_mechanisms()
        available["kem"] = oqs.get_enabled_kem_mechanisms()
    except Exception as e:
        logger.warning("Could not probe oqs algorithms: %s", e)
    return available


def benchmark_signature(algorithm: str, iterations: int = 5) -> Optional[dict]:
    """
    Benchmark a signature algorithm using ACTUAL measurements.
    Returns None if the algorithm is not available.
    """
    try:
        import oqs
    except ImportError:
        return None

    available = oqs.get_enabled_sig_mechanisms()
    if algorithm not in available:
        logger.warning("Signature algorithm %s not available", algorithm)
        return None

    # Key generation
    kg_times = []
    pub_key_size = 0
    priv_key_size = 0
    sig_size = 0

    for _ in range(iterations):
        t0 = time.perf_counter()
        with oqs.Signature(algorithm) as sig:
            pub = sig.generate_keypair()
            priv = sig.export_secret_key()
        kg_times.append((time.perf_counter() - t0) * 1000)
        pub_key_size = len(pub)
        priv_key_size = len(priv)

    # Signing + Verification
    sign_times = []
    verify_times = []
    test_message = b"PQ-PKI benchmark test payload for size measurement"

    with oqs.Signature(algorithm) as sig:
        pub = sig.generate_keypair()
        priv = sig.export_secret_key()
        pub_key_size = len(pub)
        priv_key_size = len(priv)

    for _ in range(iterations):
        # Sign
        with oqs.Signature(algorithm, priv) as signer:
            t0 = time.perf_counter()
            signature = signer.sign(test_message)
            sign_times.append((time.perf_counter() - t0) * 1000)
            sig_size = len(signature)

        # Verify
        with oqs.Signature(algorithm) as verifier:
            t0 = time.perf_counter()
            verifier.verify(test_message, signature, pub)
            verify_times.append((time.perf_counter() - t0) * 1000)

    return {
        "algorithm": algorithm,
        "type": "signature",
        "public_key_bytes": pub_key_size,
        "private_key_bytes": priv_key_size,
        "signature_bytes": sig_size,
        "keygen_ms": round(sum(kg_times) / len(kg_times), 3),
        "sign_ms": round(sum(sign_times) / len(sign_times), 3),
        "verify_ms": round(sum(verify_times) / len(verify_times), 3),
        "iterations": iterations,
    }


def benchmark_kem(algorithm: str, iterations: int = 5) -> Optional[dict]:
    """
    Benchmark a KEM algorithm using ACTUAL measurements.
    Returns None if the algorithm is not available.
    """
    try:
        import oqs
    except ImportError:
        return None

    available = oqs.get_enabled_kem_mechanisms()
    if algorithm not in available:
        logger.warning("KEM algorithm %s not available", algorithm)
        return None

    kg_times = []
    encap_times = []
    decap_times = []
    pub_key_size = 0
    priv_key_size = 0
    ciphertext_size = 0
    shared_secret_size = 0

    for _ in range(iterations):
        # Key generation
        t0 = time.perf_counter()
        with oqs.KeyEncapsulation(algorithm) as kem:
            pub = kem.generate_keypair()
            priv = kem.export_secret_key()
        kg_times.append((time.perf_counter() - t0) * 1000)
        pub_key_size = len(pub)
        priv_key_size = len(priv)

        # Encapsulation
        with oqs.KeyEncapsulation(algorithm) as kem_enc:
            t0 = time.perf_counter()
            ciphertext, shared_secret_enc = kem_enc.encap_secret(pub)
            encap_times.append((time.perf_counter() - t0) * 1000)
            ciphertext_size = len(ciphertext)
            shared_secret_size = len(shared_secret_enc)

        # Decapsulation
        with oqs.KeyEncapsulation(algorithm, priv) as kem_dec:
            t0 = time.perf_counter()
            shared_secret_dec = kem_dec.decap_secret(ciphertext)
            decap_times.append((time.perf_counter() - t0) * 1000)

        # Verify shared secrets match
        assert shared_secret_enc == shared_secret_dec, "Shared secret mismatch!"

    return {
        "algorithm": algorithm,
        "type": "kem",
        "public_key_bytes": pub_key_size,
        "private_key_bytes": priv_key_size,
        "ciphertext_bytes": ciphertext_size,
        "shared_secret_bytes": shared_secret_size,
        "keygen_ms": round(sum(kg_times) / len(kg_times), 3),
        "encap_ms": round(sum(encap_times) / len(encap_times), 3),
        "decap_ms": round(sum(decap_times) / len(decap_times), 3),
        "iterations": iterations,
    }


def run_full_benchmark() -> dict:
    """Run benchmarks for all configured profiles. Returns actual measured data."""
    results = {"profiles": {}, "available_algorithms": _probe_available_algorithms(),
               "timestamp": datetime.utcnow().isoformat()}

    for profile_name, profile_config in PROFILES.items():
        sig_algo = profile_config["signature_algorithm"]
        kem_algo = profile_config["kem_algorithm"]

        sig_bench = benchmark_signature(sig_algo)
        kem_bench = benchmark_kem(kem_algo)

        results["profiles"][profile_name] = {
            "config": profile_config,
            "signature_benchmark": sig_bench,
            "kem_benchmark": kem_bench,
        }

    # Size reduction calculations (COMPACT vs BALANCED)
    balanced_sig = results["profiles"].get("BALANCED", {}).get("signature_benchmark")
    compact_sig = results["profiles"].get("COMPACT", {}).get("signature_benchmark")
    balanced_kem = results["profiles"].get("BALANCED", {}).get("kem_benchmark")
    compact_kem = results["profiles"].get("COMPACT", {}).get("kem_benchmark")

    reductions = {}
    if balanced_sig and compact_sig:
        for key in ["public_key_bytes", "signature_bytes"]:
            orig = balanced_sig[key]
            opt = compact_sig[key]
            reductions[f"sig_{key}_reduction_pct"] = round(
                ((orig - opt) / orig) * 100, 1) if orig > 0 else 0

    if balanced_kem and compact_kem:
        for key in ["public_key_bytes", "ciphertext_bytes"]:
            orig = balanced_kem[key]
            opt = compact_kem[key]
            reductions[f"kem_{key}_reduction_pct"] = round(
                ((orig - opt) / orig) * 100, 1) if orig > 0 else 0

    results["size_reductions"] = reductions
    results["current_profile"] = PQ_PROFILE

    return results


def get_profile_summary() -> dict:
    """Return a quick summary of the current PQ profile without running benchmarks."""
    profile = get_current_profile()
    return {
        "profile_name": PQ_PROFILE,
        "signature_algorithm": profile["signature_algorithm"],
        "kem_algorithm": profile["kem_algorithm"],
        "ml_dsa_name": profile["ml_dsa_name"],
        "ml_kem_name": profile["ml_kem_name"],
        "security_level": profile["security_level"],
        "description": profile["description"],
    }
