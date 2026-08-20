# Security Analysis: PQ-PKI System

## 1. Threat Model (STRIDE Framework)

| STRIDE Category | Threat Description | Mitigation in PQ-PKI |
|----------------|-------------------|----------------------|
| **Spoofing** | Adversary forges a CA signature to impersonate a server or citizen. | **Dilithium3 Signatures**: Immune to Shor's algorithm (quantum signature forgery). CA private keys are never exposed via API and mounted with `0600` permissions. |
| **Tampering** | Adversary alters a certificate after issuance. | **Merkle Tree CT Log**: Any tampering breaks the signature. Even if the CA is compromised and issues a rogue cert, it cannot alter historical CT Log proofs without changing the publicly auditable Root Hash. |
| **Repudiation** | A citizen denies having registered their identity. | **CT Log Auditing**: The append-only Merkle tree provides cryptographic proof of the exact time and content of the issuance. |
| **Information Disclosure** | Adversary intercepts the TLS handshake to steal session keys (Harvest Now, Decrypt Later). | **Kyber768 KEM**: The simulated TLS 1.3 handshake uses lattice-based key encapsulation, effectively mitigating "Store now, decrypt later" attacks by quantum adversaries. |
| **Denial of Service** | Botnet floods the OCSP responder to force fail-open behaviour in clients. | **ML Anomaly Detection**: Isolation Forest classifier blocks DDoS traffic before it reaches the CA database. Redis sliding-window blocks IPs >100 req/min. |
| **Elevation of Privilege** | Adversary attempts to use a revoked certificate. | **Real-time OCSP**: The Portal and client systems query the OCSP responder (`status: REVOKED`) which is backed by a highly available 3-node cluster and HPA scaling. |

---

## 2. Post-Quantum Algorithms Analysed

### CRYSTALS-Dilithium (ML-DSA)
**Role**: Authentication (Signatures).  
**Security Level**: Dilithium3 targets NIST Level 3 (~AES-192 equivalent).  
**Mechanism**: Based on the Fiat-Shamir with Aborts paradigm over module lattices. The primary difficulty is the Module Shortest Vector Problem (Module-SVP), for which no known classical or quantum algorithm exists that can solve it efficiently.

### CRYSTALS-Kyber (ML-KEM)
**Role**: Key Exchange (Confidentiality).  
**Security Level**: Kyber768 targets NIST Level 3.  
**Mechanism**: Based on the Module Learning with Errors (Module-LWE) problem. In the PQ-TLS simulator, it is used to safely encapsulate a shared symmetric secret over an insecure channel. Even if an adversary records the ciphertext today and builds a CRQC (Cryptographically Relevant Quantum Computer) in 10 years, they cannot recover the session key.

---

## 3. Hybrid Certificate Security Considerations

The `HybridCertificate` engine implements a transitional strategy: dual-signing payload data with both RSA-2048 and Dilithium3.

**Strengths**:
- **Layered Defense**: If Dilithium3 contains an undiscovered mathematical flaw, the RSA-2048 signature still protects against classical attackers.
- **Migration Path**: Legacy systems that do not parse large PQ keys ignore the Dilithium bytes and verify only the RSA signature.

**Weaknesses / Risks**:
- **Protocol Downgrade**: If an active MITM attacker strips the `X-PQ-Support` header, the migration engine will fall back to RSA-2048. To mitigate this risk, PQ-PKI enforces strict auditing (logging all fallbacks to `fallback_log.txt`) allowing administrators to detect anomaly spikes indicative of downgrade attacks.

---

## 4. Dos/DDoS Mitigation Effectiveness

The OCSP responder is typically the most vulnerable component of a PKI because it must rapidly handle unauthenticated, anonymous HTTP requests from anywhere on the internet.

PQ-PKI's layered defense:
1. **Nginx Rate Limiting**: `limit_req` drops malformed floods before they reach backend logic.
2. **Redis IP Limiter**: Fixed sliding window (100 req/min) catches aggressive single-IP scrapers.
3. **ML Isolation Forest**: The Scikit-learn model examines 6 traffic features (reqs/s, unique IPs, latency, payload size, bursts, time-of-day). Unlike static rate limits, the IF model detects distributed botnets (high aggregate reqs/s but low per-IP rate) and flags them with a `confidence > 0.75` for immediate blocking.
4. **HPA + K8s**: If legitimate traffic spikes abruptly but passes the ML check, the Horizontal Pod Autoscaler dynamically provisions up to 10 OCSP pods to handle the load.

---

## 5. Limitations & Future Work

1. **Hardware Security Modules (HSMs)**: Currently, the CA keys are stored as `0600` files on a Docker volume. A production deployment must integrate with PQ-capable HSMs (e.g., Thales, Entrust) via PKCS#11 once vendors finalize ML-DSA support.
2. **Certificate Serialisation**: The current implementation uses canonical JSON for simplicity. Production systems must serialize PQ keys into standard ASN.1 / X.509v3 format (RFC 5280) with specific OIDs for ML-DSA and ML-KEM.
