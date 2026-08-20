"""
tests/locustfile.py — Locust load test for OCSP responder with 1000 concurrent users.
"""

import random
from locust import HttpUser, between, task

# A pool of fake serials to mix in with real lookups
FAKE_SERIALS = [f"dead{i:028x}" for i in range(100)]


class OCSPUser(HttpUser):
    """Simulates a single concurrent OCSP client."""

    # Wait 0.1 to 0.5 seconds between requests (simulates real client pacing)
    wait_time = between(0.1, 0.5)

    @task(8)
    def ocsp_random_serial(self):
        """Query OCSP for a random (likely unknown) serial — the dominant load pattern."""
        serial = random.choice(FAKE_SERIALS)
        with self.client.get(
            f"/ocsp/{serial}",
            name="/ocsp/[serial]",
            catch_response=True,
        ) as resp:
            if resp.status_code in (200, 404):
                resp.success()
            elif resp.status_code == 429:
                resp.success()   # Rate limiting is expected behaviour, not a failure
            else:
                resp.failure(f"Unexpected status {resp.status_code}")

    @task(2)
    def ocsp_status(self):
        """Poll the OCSP health endpoint to check responder availability."""
        self.client.get("/ocsp/status", name="/ocsp/status")

    @task(1)
    def ocsp_batch(self):
        """Submit a batch of 10 serial lookups."""
        serials = random.choices(FAKE_SERIALS, k=10)
        self.client.post(
            "/ocsp/batch",
            json={"serials": serials},
            name="/ocsp/batch",
        )
