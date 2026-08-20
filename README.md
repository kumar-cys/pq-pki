# 🔐 PQ-PKI Secure E-Service & Learning Management System

## 1. PROJECT OVERVIEW

The **PQ-PKI (Post-Quantum Public Key Infrastructure)** is a fully functional, containerized microservices architecture designed to protect digital identities and communications against future quantum computing threats. This project combines a secure Post-Quantum PKI backbone with a unified **Secure E-Service Portal** and a full-fledged **Learning Management System (LMS)**.

The system issues identity certificates using lattice-based cryptography (ML-DSA / Dilithium3) and implements a zero-knowledge Challenge-Response authentication mechanism where the user's private key is never stored on the server. Furthermore, students can enroll in courses, complete them, and automatically receive PQ-signed educational certificates that are verifiable through a Certificate Transparency Log. 

**System Workflow:**
```text
User
 ↓
PQ Authentication (ML-DSA / Dilithium3)
 ↓
Unified E-Service Portal
 ↓
LMS (Course Catalog & Enrollment)
 ↓
Course Completion
 ↓
PQ-Signed Certificate Issuance
 ↓
CA (Post-Quantum Certificate Authority)
 ↓
OCSP (Highly Available Revocation Checking)
 ↓
Certificate Transparency (CT Log)
 ↓
Merkle Verification
```

---

## 2. SYSTEM ARCHITECTURE & SERVICES

The project is orchestrated using `docker-compose.yml` and consists of several specialized microservices. All Python services are built on **FastAPI** running via **Uvicorn** and utilize **liboqs** (Open Quantum Safe) for post-quantum cryptographic primitives.

### Core Services
- **Portal & LMS (`pq-portal`)**: Exposes the user-facing Jinja2 UI and API routes for authentication, role-based access control, and the Learning Management System. Uses SQLite for portal data. (Internal Port: 8005)
- **Post-Quantum CA (`pq-ca`)**: Serves as the Root Certificate Authority. Generates, issues, and revokes digital certificates signed using Dilithium3. (Internal Port: 8001)
- **OCSP Responders (`ocsp-1`, `ocsp-2`, `ocsp-3`)**: A 3-node highly available cluster providing real-time certificate revocation status. (Internal Port: 8002)
- **Certificate Transparency Log (`ct-log`)**: Maintains an append-only cryptographic Merkle Tree to log all issued certificates for public auditability. (Internal Port: 8003)
- **Migration & TLS Simulator (`pq-migration`)**: Demonstrates backward compatibility by issuing hybrid certificates (RSA-2048 + Dilithium3) and simulates a PQ-TLS 1.3 handshake (Kyber768 KEM + Dilithium3). (Internal Port: 8004)

### Infrastructure Components
- **Nginx Load Balancer (`pq-nginx`)**: Acts as the main reverse proxy and load balancer. Enforces rate limits (e.g., 100 req/min for OCSP) before traffic reaches the backend. Exposed on **Port 80**.
- **PostgreSQL (`pq-postgres`)**: Stores persistent CA records, revoked certificates, and OCSP statuses. (Port 5432)
- **Redis (`pq-redis`)**: Distributed caching and rate-limiting backend used by Nginx and OCSP responders. (Port 6379)

---

## 3. FEATURES

### 🔒 PQ Authentication & Identity
- **Zero-Knowledge Architecture**: Users are issued a Dilithium3 keypair upon registration. The private key is retained solely by the user.
- **Challenge-Response**: Login is securely performed by signing a cryptographic nonce (challenge) locally. The server verifies the ML-DSA signature against the public key stored on file.
- **RBAC**: Enforced Role-Based Access Control distinguishing `STUDENT`, `INSTRUCTOR`, and `ADMIN` permissions via decorators (`require_role()`).

### 🎓 Learning Management System (LMS)
- Instructors can create rich courses with descriptions.
- Students can browse the catalog and enroll in courses.
- **Automated PQ Certificates**: Upon marking a course as "Completed," the system calls the CA to mint an educational PQ certificate (e.g., `Course=Cryptography 101,Role=GRADUATE`) and logs it to the CT Log.

### 🛡 Cryptographic Engine
- Compiled from source `liboqs` (v0.10.0) in the Dockerfiles to enable advanced quantum-resistant algorithms.
- **ML-DSA (Dilithium3)** is used extensively for digital signatures.
- **ML-KEM (Kyber768)** is used in the TLS 1.3 simulation endpoint.

---

## 4. GETTING STARTED

### Prerequisites
- Docker & Docker Compose
- Windows PowerShell (for startup scripts) or Bash

### Running the Project
The easiest way to boot the entire ecosystem is by using the provided startup scripts, which rebuild the containers and spin up the Docker network.

**For Windows (PowerShell):**
```powershell
./startup.ps1
```
*(Alternatively, you can run `./start.ps1`)*

**For Linux/macOS:**
```bash
bash startup.sh
```

**Manual Docker Commands:**
```bash
docker compose build
docker compose up -d
```

### Accessing the System
Once the containers are healthy, Nginx will expose the platform on your local machine:
- **Main Portal & LMS**: [http://localhost](http://localhost)
- **Registration**: [http://localhost/register](http://localhost/register)
- **Live Demo / Architecture Verification**: [http://localhost/demo](http://localhost/demo)

---

## 5. ENVIRONMENT VARIABLES & CONFIGURATION

The project utilizes environment variables (configured inside `docker-compose.yml`) to orchestrate service discovery:

- `CA_API_URL=http://pq-ca:8001`
- `OCSP_API_URL=http://ocsp-1:8002` (Round-robin handled via Nginx upstreams)
- `CT_API_URL=http://ct-log:8003`
- `MIG_API_URL=http://pq-migration:8004`
- `POSTGRES_USER=pqpki`, `POSTGRES_PASSWORD=pqpki_secret`, `POSTGRES_DB=pqpki`
- `PORTAL_DB_URL=sqlite:////app/data/portal.db`
- `CT_DATABASE_URL=sqlite:////app/data/ct.db`

---

## 6. END-TO-END TESTING

The repository includes a standalone Python script designed to test the full lifecycle of the LMS and PQ Certificates without requiring browser interaction.

To run the integration tests:
1. Ensure the Docker containers are running.
2. Ensure you have the `requests` library installed (`pip install requests`).
3. Run the test script:
   ```bash
   python scratch/test_phase235.py
   ```
This script will automatically simulate an instructor creating a course, a student registering via PQ-Auth, enrolling in the course, and finally completing it to receive their logged PQ Educational Certificate.
