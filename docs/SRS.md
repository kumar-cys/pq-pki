# Software Requirements Specification (SRS)
## PQ-PKI: Post-Quantum Public Key Infrastructure for E-Services

**Version:** 1.0  **Date:** 2025  **Classification:** Public

---

## 1. Project Overview

PQ-PKI is a government-grade Post-Quantum Public Key Infrastructure system that replaces classical RSA/ECC cryptography with NIST-standardised post-quantum algorithms (Dilithium3 and Kyber768). It provides:

- Quantum-resistant digital certificate issuance and verification
- Real-time OCSP revocation checking with ML-based DoS protection
- Certificate Transparency (CT) Logging via Merkle trees
- Hybrid RSA + PQ certificates for backward compatibility during migration
- A citizen-facing e-service registration and authentication portal

---

## 2. Functional Requirements

| ID | Requirement |
|----|-------------|
| FR-01 | The CA MUST generate Dilithium3 keypairs for itself and sign all issued certificates |
| FR-02 | The CA MUST issue PQ certificates containing: serial_number, subject, issuer, public_key, algorithm, signature, issued_at, expires_at, status, cert_type |
| FR-03 | The CA MUST issue hybrid certificates with both RSA-2048 and Dilithium3 signatures |
| FR-04 | The CA MUST support certificate revocation via serial number |
| FR-05 | The CA MUST expose REST APIs for: issuing, revoking, retrieving, and verifying certificates |
| FR-06 | The OCSP responder MUST query the CA for certificate status (GOOD/REVOKED/UNKNOWN) |
| FR-07 | The OCSP responder MUST sign all responses with Dilithium3 |
| FR-08 | The OCSP responder MUST enforce Redis-based rate limiting at 100 req/min per IP |
| FR-09 | The OCSP responder MUST use ML Isolation Forest to detect and block DDoS traffic |
| FR-10 | The OCSP responder MUST support batch status queries for up to 100 serials |
| FR-11 | The CT Log MUST store every issued certificate in a SHA-256 Merkle tree |
| FR-12 | The CT Log MUST provide inclusion proof (sibling hash list) for any leaf by index |
| FR-13 | The CT Log MUST support client-side proof verification |
| FR-14 | The migration layer MUST sign data with Dilithium3 by default and fall back to RSA-2048 |
| FR-15 | The migration layer MUST detect PQ client support via X-PQ-Support HTTP header |
| FR-16 | The migration layer MUST simulate a complete PQ-TLS 1.3 handshake with step timings |
| FR-17 | The portal MUST generate a Dilithium3 keypair per user during registration |
| FR-18 | The portal MUST call the CA API to issue a PQ certificate for each registered user |
| FR-19 | The portal MUST submit every issued certificate to the CT Log |
| FR-20 | The portal MUST verify certificates against CA signature, OCSP status, and CT proof during login |
| FR-21 | The portal MUST display OCSP status, CT inclusion, and certificate metadata on the dashboard |
| FR-22 | Nginx MUST load-balance OCSP traffic across 3 responder instances |
| FR-23 | Docker Compose MUST orchestrate all 10 services with health checks |
| FR-24 | Kubernetes manifests MUST support HPA for OCSP (3–10 pods at 70% CPU) |
| FR-25 | The system MUST log all fallback events (PQ → RSA) to fallback_log.txt |

---

## 3. Non-Functional Requirements

| Category | Requirement |
|----------|-------------|
| **Latency** | Certificate verification MUST complete in < 10ms (p99) under normal load |
| **Availability** | OCSP service MUST maintain 99.9% uptime with 3 replicas + HPA |
| **Scalability** | System MUST handle 1,000,000 registered users with horizontal scaling |
| **DoS Resistance** | ML model MUST block DDoS classification (confidence > 0.75) before it reaches the OCSP responder |
| **Security** | All cryptographic keys MUST be stored with mode 0600 permissions |
| **Auditability** | Every certificate issuance MUST be logged in the CT Log Merkle tree |
| **Backward Compatibility** | Hybrid certificates MUST be verifiable by RSA-only clients |
| **Portability** | All services MUST run on any platform with Docker Engine ≥ 24.0 |

---

## 4. System Constraints and Assumptions

- `liboqs-python` 0.10+ is required for Dilithium3 and Kyber768
- SQLite is used in development; PostgreSQL is the production database
- Redis 7+ is required for rate limiting
- The CA private key never leaves the container volume (`ca_keys`)
- Hybrid certificate issuance generates a temporary RSA keypair server-side (not returned to client)
- The CT Log is append-only; deletion is not supported

---

## 5. Glossary

| Term | Definition |
|------|------------|
| **PQC** | Post-Quantum Cryptography — algorithms resistant to quantum computer attacks |
| **Dilithium3** | CRYSTALS-Dilithium NIST Level 3 lattice-based digital signature |
| **Kyber768** | CRYSTALS-Kyber NIST Level 3 lattice-based Key Encapsulation Mechanism |
| **KEM** | Key Encapsulation Mechanism — allows two parties to agree on a shared secret |
| **OCSP** | Online Certificate Status Protocol — real-time revocation checking |
| **CT Log** | Certificate Transparency Log — public append-only audit log of certificates |
| **Merkle Tree** | Binary hash tree enabling O(log N) inclusion proofs |
| **HPA** | Horizontal Pod Autoscaler — Kubernetes auto-scaling based on CPU/memory |
| **Hybrid Cert** | Certificate signed by both RSA and Dilithium3 for transitional security |
