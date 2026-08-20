"""
migration/tls_simulator.py — Simulated PQ-TLS 1.3 handshake using Kyber768 + Dilithium3.

This module walks through all 7 steps of a Post-Quantum TLS 1.3 handshake in
software, recording timing for each phase. It does NOT establish a real network
connection — it simulates the cryptographic operations so their latencies can be
measured and visualised.

PQ cipher suite simulated:
  Key Exchange : Kyber768 (CRYSTALS-Kyber, NIST Level 3 KEM)
  Authentication: Dilithium3 (CRYSTALS-Dilithium, NIST Level 3 signature)
"""

import base64
import logging
import time
from datetime import datetime, timezone

import oqs  # type: ignore

logger = logging.getLogger(__name__)


class TLSHandshakeSimulator:
    """
    Simulates a full PQ-TLS 1.3 handshake between a virtual client and server.

    Steps:
      1. ClientHello  — Advertise supported PQ cipher suites
      2. ServerHello  — Server selects Kyber768 + Dilithium3
      3. Certificate  — Server sends Dilithium3-signed PQ certificate
      4. KEM Encap    — Client encapsulates shared secret using Kyber768
      5. KEM Decap    — Server decapsulates shared secret
      6. Auth Verify  — Client verifies Dilithium3 server certificate
      7. Complete     — Handshake done; session key available
    """

    def simulate(self, server_cert: dict | None = None) -> dict:
        """
        Run the full simulated handshake and return a step-by-step trace.

        Args:
            server_cert: Optional pre-issued PQ certificate dict.
                         If None, a stub certificate is used.

        Returns:
            {
              "success": bool,
              "session_key_b64": str,     # simulated symmetric key
              "steps": list[StepTrace],
              "total_ms": float,
            }
        """
        steps = []
        t_total_start = time.perf_counter()

        # ── Step 1: ClientHello ────────────────────────────────────────────────
        t0 = time.perf_counter()
        client_hello = {
            "type": "ClientHello",
            "supported_cipher_suites": [
                "TLS_KYBER768_DILITHIUM3_AES256GCM_SHA384",
                "TLS_KYBER512_DILITHIUM2_AES128GCM_SHA256",
            ],
            "client_random": base64.b64encode(b"\xAB" * 32).decode(),
            "tls_version": "1.3",
        }
        steps.append(self._step("ClientHello", "Client advertises PQ cipher suites",
                                client_hello, t0))

        # ── Step 2: ServerHello ────────────────────────────────────────────────
        t1 = time.perf_counter()
        # Server pre-generates its Kyber768 KEM keypair here
        with oqs.KeyEncapsulation("Kyber768") as kem_server:
            server_kem_pub = kem_server.generate_keypair()
            # Save private key for Step 5 decapsulation
            server_kem_priv = kem_server.export_secret_key()

        server_hello = {
            "type": "ServerHello",
            "selected_cipher_suite": "TLS_KYBER768_DILITHIUM3_AES256GCM_SHA384",
            "server_random": base64.b64encode(b"\xCD" * 32).decode(),
            "server_kem_public_key": base64.b64encode(server_kem_pub).decode(),
            "key_exchange": "Kyber768",
            "authentication": "Dilithium3",
        }
        steps.append(self._step("ServerHello", "Server selects Kyber768+Dilithium3, sends KEM public key",
                                server_hello, t1))

        # ── Step 3: Server Certificate ────────────────────────────────────────
        t2 = time.perf_counter()
        # Generate a Dilithium3 keypair to represent the server's identity
        with oqs.Signature("Dilithium3") as sig_server:
            server_dil_pub = sig_server.generate_keypair()
            server_dil_priv = sig_server.export_secret_key()

        cert_payload = f"CN=pq-server.gov,O=National Digital Identity Portal,algo=Dilithium3".encode()
        with oqs.Signature("Dilithium3", server_dil_priv) as sig_server:
            cert_sig = sig_server.sign(cert_payload)   # CA-like self-sign for simulation

        server_cert_obj = {
            "subject": "CN=pq-server.gov",
            "dilithium_pub_key": base64.b64encode(server_dil_pub).decode(),
            "algorithm": "Dilithium3",
            "signature": base64.b64encode(cert_sig).decode(),
        }
        steps.append(self._step("ServerCertificate", "Server sends Dilithium3-signed PQ certificate",
                                server_cert_obj, t2))

        # ── Step 4: KEM Encapsulation (Client side) ───────────────────────────
        t3 = time.perf_counter()
        # Client encapsulates a shared secret using the server's Kyber768 public key.
        # encap_secret is the plaintext shared secret; ciphertext is sent to server.
        with oqs.KeyEncapsulation("Kyber768") as kem_client:
            ciphertext, encap_secret = kem_client.encap_secret(server_kem_pub)

        kem_step = {
            "type": "KEM_Encapsulation",
            "algorithm": "Kyber768",
            "ciphertext_size_bytes": len(ciphertext),
            "shared_secret_preview": base64.b64encode(encap_secret[:8]).decode() + "...",
        }
        steps.append(self._step("KEM_Encapsulation",
                                "Client encapsulates shared secret with server's Kyber768 public key",
                                kem_step, t3))

        # ── Step 5: KEM Decapsulation (Server side) ───────────────────────────
        t4 = time.perf_counter()
        # Server decapsulates the ciphertext using its private key to recover the same secret.
        with oqs.KeyEncapsulation("Kyber768", server_kem_priv) as kem_server2:
            decap_secret = kem_server2.decap_secret(ciphertext)

        secrets_match = encap_secret == decap_secret
        decap_step = {
            "type": "KEM_Decapsulation",
            "algorithm": "Kyber768",
            "secrets_match": secrets_match,
            "shared_secret_preview": base64.b64encode(decap_secret[:8]).decode() + "...",
        }
        steps.append(self._step("KEM_Decapsulation",
                                "Server decapsulates ciphertext; shared secret established",
                                decap_step, t4))

        # ── Step 6: Dilithium3 Certificate Verification (Client) ──────────────
        t5 = time.perf_counter()
        with oqs.Signature("Dilithium3") as verifier:
            sig_valid = verifier.verify(cert_payload, cert_sig, server_dil_pub)

        verify_step = {
            "type": "CertificateVerification",
            "algorithm": "Dilithium3",
            "signature_valid": sig_valid,
        }
        steps.append(self._step("CertificateVerification",
                                "Client verifies Dilithium3 signature on server certificate",
                                verify_step, t5))

        # ── Step 7: Handshake Complete ────────────────────────────────────────
        t6 = time.perf_counter()
        # In a real TLS stack the session key is derived via HKDF from the shared secret.
        # Here we use the raw shared secret as a stand-in for the session key.
        session_key_b64 = base64.b64encode(decap_secret).decode()
        complete_step = {
            "type": "HandshakeComplete",
            "session_key_length_bytes": len(decap_secret),
            "cipher": "AES-256-GCM",
            "secrets_match": secrets_match,
            "cert_verified": sig_valid,
        }
        steps.append(self._step("HandshakeComplete",
                                "PQ-TLS 1.3 handshake complete — session key established",
                                complete_step, t6))

        total_ms = (time.perf_counter() - t_total_start) * 1000
        return {
            "success": secrets_match and sig_valid,
            "session_key_b64": session_key_b64,
            "total_ms": round(total_ms, 3),
            "steps": steps,
        }

    @staticmethod
    def _step(name: str, description: str, data: dict, t_start: float) -> dict:
        """Build a step trace entry with timing."""
        elapsed_ms = (time.perf_counter() - t_start) * 1000
        return {
            "step": name,
            "description": description,
            "data": data,
            "duration_ms": round(elapsed_ms, 3),
        }
