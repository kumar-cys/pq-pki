# Architecture: PQ-PKI System

## System Overview

The PQ-PKI system is a microservices-based PKI infrastructure where each component is independently deployed via Docker (development) or Kubernetes (production). All inter-service communication uses HTTP REST APIs on a shared Docker network.

---

## Component Diagram

```mermaid
graph TB
    User(["👤 Citizen Browser"])
    Nginx["Nginx\nLoad Balancer :80"]
    Portal["Portal Service\n:8005"]
    CA["PQ-CA Service\n:8001"]
    OCSP1["OCSP-1 :8002"]
    OCSP2["OCSP-2 :8002"]
    OCSP3["OCSP-3 :8002"]
    CT["CT-Log Service\n:8003"]
    Mig["Migration Service\n:8004"]
    Redis[("Redis\n:6379")]
    DB[("SQLite / PostgreSQL")]

    User --> Nginx
    Nginx --> Portal
    Nginx --> OCSP1
    Nginx --> OCSP2
    Nginx --> OCSP3
    Nginx --> CA
    Nginx --> CT
    Nginx --> Mig
    Portal --> CA
    Portal --> CT
    Portal --> OCSP1
    OCSP1 --> CA
    OCSP2 --> CA
    OCSP3 --> CA
    OCSP1 --> Redis
    OCSP2 --> Redis
    OCSP3 --> Redis
    CA --> DB
    CT --> DB
    Portal --> DB
```

---

## Certificate Issuance Sequence

```mermaid
sequenceDiagram
    participant U as Citizen
    participant P as Portal
    participant CA as PQ-CA
    participant CT as CT-Log

    U->>P: POST /register {name, email, national_id}
    P->>P: Generate Dilithium3 keypair for user
    P->>CA: POST /issue-cert {subject, public_key, cert_type:"pq"}
    CA->>CA: Sign cert body with CA Dilithium3 private key
    CA-->>P: {serial_number, signature, ...}
    P->>CT: POST /ct/submit {certificate_json}
    CT->>CT: SHA-256 hash cert, add to Merkle tree
    CT-->>P: {leaf_index, root_hash}
    P-->>U: Certificate JSON + Private Key download
```

---

## OCSP Query Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant N as Nginx
    participant O as OCSP Responder
    participant R as Redis
    participant ML as ML Model
    participant CA as PQ-CA

    C->>N: GET /ocsp/{serial}
    N->>O: Proxy (with X-Forwarded-For)
    O->>R: INCR rate:{ip} → check limit
    alt Rate exceeded
        O-->>C: 429 Too Many Requests
    end
    O->>ML: predict_traffic(features)
    alt DDoS detected
        O-->>C: 429 Traffic Blocked
    end
    O->>CA: GET /get-cert/{serial}
    CA-->>O: {status: "VALID"|"REVOKED"}
    O->>O: Sign response with OCSP Dilithium3 key
    O-->>C: {serial, status, signature, produced_at}
```

---

## PQ-TLS 1.3 Handshake Simulation

```mermaid
sequenceDiagram
    participant Cli as Client
    participant Srv as Server

    Cli->>Srv: 1. ClientHello [Kyber768+Dilithium3]
    Srv->>Srv: Generate Kyber768 keypair
    Srv-->>Cli: 2. ServerHello [Kyber768 pub key selected]
    Srv-->>Cli: 3. ServerCertificate [Dilithium3 signed]
    Cli->>Cli: 4. KEM Encapsulation (client encrypts shared secret)
    Cli->>Srv: Ciphertext
    Srv->>Srv: 5. KEM Decapsulation (recover shared secret)
    Cli->>Cli: 6. Verify Dilithium3 server certificate signature
    Cli-->>Srv: 7. HandshakeComplete (both share session key)
```

---

## Database Schema

### CA — `certificates` table

| Column | Type | Notes |
|--------|------|-------|
| serial_number | VARCHAR(64) PK | UUIDv4 hex |
| subject | VARCHAR(256) | Distinguished Name |
| public_key | TEXT | Base64 encoded |
| algorithm | VARCHAR(64) | "Dilithium3" or "Hybrid" |
| signature | TEXT | Base64 CA signature |
| issued_at | DATETIME | UTC |
| expires_at | DATETIME | UTC |
| status | ENUM | VALID / REVOKED / EXPIRED |
| cert_type | VARCHAR(16) | "pq" or "hybrid" |

### CT Log — `ct_entries` table

| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER PK | auto |
| leaf_index | INTEGER UNIQUE | Merkle leaf position |
| leaf_hash | VARCHAR(64) | SHA-256 hex |
| cert_json | TEXT | Full cert JSON |
| logged_at | DATETIME | UTC |

### Portal — `users` table

| Column | Type | Notes |
|--------|------|-------|
| user_id | VARCHAR(64) PK | UUIDv4 hex |
| name / email / national_id | VARCHAR | Citizen identity |
| serial_number | VARCHAR(64) | FK to CA cert |
| cert_json | TEXT | Cached certificate |
| registered_at | DATETIME | UTC |

---

## API Reference

### CA (port 8001)
| Method | Path | Description |
|--------|------|-------------|
| POST | /issue-cert | Issue PQ or hybrid certificate |
| POST | /revoke-cert | Revoke by serial number |
| GET | /get-cert/{serial} | Fetch certificate JSON |
| GET | /verify-cert/{serial} | Verify Dilithium3 signature |
| GET | /health | Service health |

### OCSP (port 8002)
| Method | Path | Description |
|--------|------|-------------|
| GET | /ocsp/{serial} | Dilithium3-signed OCSP response |
| GET | /ocsp/status | Responder health + stats |
| POST | /ocsp/batch | Batch status lookup |

### CT Log (port 8003)
| Method | Path | Description |
|--------|------|-------------|
| POST | /ct/submit | Add cert to Merkle tree |
| GET | /ct/root | Current root hash + tree size |
| GET | /ct/proof/{index} | Inclusion proof for leaf |
| POST | /ct/verify | Client-side proof verification |
| GET | /ct/all | All logged certificates |

### Migration (port 8004)
| Method | Path | Description |
|--------|------|-------------|
| POST | /migrate/sign | Sign data (PQ or RSA fallback) |
| POST | /migrate/verify | Verify signature |
| POST | /tls/simulate | Run PQ-TLS 1.3 simulation |
| GET | /tls/visualize | Animated HTML TLS visualizer |
