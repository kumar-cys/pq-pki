# Setup Guide: PQ-PKI System

## Prerequisites
- **Git**
- **Docker Engine** (v24.0 or newer)
- **Docker Compose** (v2.0 or newer)
- Ensure ports `80`, `8001`, `8002`, `8003`, `8004`, and `8005` are available.

---

## 1. Quick Start (Docker Compose)

The provided startup script automates the entire local deployment.

```bash
# 1. Clone the repository (if you haven't already)
git clone https://github.com/your-org/pq-pki.git
cd pq-pki

# 2. Make the script executable
chmod +x startup.sh

# 3. Run the complete stack
./startup.sh
```

When finished, the script will output a table of all available services.

**To stop all services and clear the databases:**
```bash
make clean
```

---

## 2. Using the Services

### E-Service Portal (Citizen UI)
- Open **http://localhost** in your browser.
- Click **Register** to generate a PQ certificate. You will be prompted to download the certificate JSON and your private key.
- Go to **Login** and drag-and-drop the saved `certificate_*.json` file to authenticate. The portal will show real-time verification steps (CA, OCSP, CT Log).

### PQ-TLS Handshake Visualizer
- Open **http://localhost:8004/tls/visualize**
- Click "Run Handshake Simulation" to see a step-by-step animation of Kyber768 key encapsulation and Dilithium3 signature verification, including latency timings in milliseconds.

---

## 3. Manual API Testing (cURL Examples)

**Check OCSP Status for a Certificate (using an existing serial number):**
```bash
curl "http://localhost:8002/ocsp/YOUR_SERIAL_HERE"
```

**Check the current CT Log Merkle Root:**
```bash
curl "http://localhost:8003/ct/root"
```

**View all logged certificates:**
```bash
curl "http://localhost:8003/ct/all"
```

**Run a manual TLS 1.3 Simulation:**
```bash
curl -X POST "http://localhost:8004/tls/simulate"
```

---

## 4. Automated Testing

To run the complete End-to-End integration test suite:
```bash
make test
```
*Note: This script assumes the Docker Compose stack is already running. It issues a cert, checks OCSP, verifies CT inclusion, runs the TLS sim, and executes a 100-request load test, outputting a summary table.*

To run the Locust load test (requires Python 3.11+ locally):
```bash
make load-test
```

---

## 5. Kubernetes Deployment

To deploy the system to a local Kubernetes cluster (like Minikube or Docker Desktop K8s):

1. **Build the images** locally so K8s can access them:
   ```bash
   make build
   ```

2. **Apply manifests:**
   ```bash
   make k8s-deploy
   ```

3. **Verify running pods:**
   ```bash
   kubectl get pods
   kubectl get svc
   ```

The OCSP responder will scale automatically via HPA if CPU utilization exceeds 70%.
To remove the K8s deployment:
```bash
make k8s-delete
```

---

## 6. Troubleshooting

- **Redis Connection Error in OCSP logs:**
  - Ensure the stack is fully started. The OCSP Dockerfile specifies a `depends_on` rule with a health check, but sometimes Redis takes an extra moment on slow disks. The Python `rate_limiter.py` script is designed to fail open (allow requests) if Redis is unavailable.
- **Port Conflicts:**
  - If Nginx fails to bind to port 80, ensure no other web server (e.g., Apache, IIS, or another Nginx service) is running on your host machine.
- **Empty CT Log / Missing Roots:**
  - The CT Log is built dynamically on startup. If you restart the container, it attempts to load all existing SQLite records and rebuild the Merkle tree. If `ct.db` becomes corrupted, run `make clean` to drop the volumes and recreate everything fresh.
