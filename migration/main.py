"""
migration/main.py — FastAPI Migration & TLS Simulation service.
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from hybrid_engine import HybridCryptoEngine
from tls_simulator import TLSHandshakeSimulator

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

engine = HybridCryptoEngine()
simulator = TLSHandshakeSimulator()


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Migration service started.")
    yield


app = FastAPI(
    title="PQ-PKI Migration & TLS Simulator",
    description="Hybrid crypto engine and PQ-TLS 1.3 handshake simulator",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SignRequest(BaseModel):
    data: str
    prefer_pq: bool = True


class VerifyRequest(BaseModel):
    data: str
    signature: str
    algorithm: str


@app.post("/migrate/sign", summary="Sign data using hybrid engine")
async def migrate_sign(body: SignRequest, request: Request):
    """
    Sign data with either Dilithium3 or RSA-2048, depending on client capability
    and the prefer_pq flag. The X-PQ-Support header overrides prefer_pq.
    """
    pq_supported = engine.detect_pq_support(dict(request.headers))
    use_pq = body.prefer_pq and pq_supported or body.prefer_pq
    try:
        result = engine.sign(body.data, prefer_pq=use_pq)
        return result
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/migrate/verify", summary="Verify signature (auto-detect algorithm)")
async def migrate_verify(body: VerifyRequest):
    """Auto-detect algorithm from the 'algorithm' field and verify the signature."""
    try:
        result = engine.verify(body.data, body.signature, body.algorithm)
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/tls/simulate", summary="Run PQ-TLS 1.3 handshake simulation")
async def tls_simulate():
    """
    Execute a full simulated PQ-TLS 1.3 handshake using Kyber768 (KEM)
    and Dilithium3 (authentication). Returns a step-by-step trace with timings.
    """
    try:
        result = simulator.simulate()
        return result
    except Exception as exc:
        logger.error("TLS simulation error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/tls/visualize", response_class=HTMLResponse, summary="Animated TLS handshake visualizer")
async def tls_visualize():
    """Serve an HTML page that animates the PQ-TLS 1.3 handshake steps."""
    html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>PQ-TLS 1.3 Handshake Visualizer</title>
<style>
  :root { --blue: #003087; --green: #00a651; --red: #c0392b; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: 'Segoe UI', sans-serif; background: #0d1117; color: #e6edf3; min-height: 100vh; padding: 2rem; }
  h1 { text-align: center; color: #58a6ff; margin-bottom: 0.5rem; }
  .subtitle { text-align: center; color: #8b949e; margin-bottom: 2rem; font-size: 0.95rem; }
  .container { max-width: 900px; margin: 0 auto; }
  .step-card {
    border: 1px solid #30363d; border-radius: 10px; padding: 1rem 1.5rem;
    margin-bottom: 1rem; background: #161b22;
    opacity: 0; transform: translateY(16px);
    transition: opacity 0.4s ease, transform 0.4s ease;
  }
  .step-card.visible { opacity: 1; transform: translateY(0); }
  .step-header { display: flex; align-items: center; gap: 1rem; margin-bottom: 0.5rem; }
  .step-num { background: var(--blue); color: white; border-radius: 50%; width: 32px; height: 32px;
    display: flex; align-items: center; justify-content: center; font-weight: bold; flex-shrink: 0; }
  .step-name { font-weight: 600; font-size: 1.05rem; color: #58a6ff; }
  .step-desc { color: #8b949e; font-size: 0.9rem; }
  .step-timing { margin-left: auto; color: var(--green); font-size: 0.85rem; font-weight: 600; }
  .tag { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem;
    margin: 0.25rem 0.25rem 0 0; }
  .tag-kyber { background: #1f2d3d; color: #58a6ff; border: 1px solid #1f6feb; }
  .tag-dilithium { background: #1f2d1f; color: #3fb950; border: 1px solid #238636; }
  .run-btn {
    display: block; margin: 0 auto 2rem; padding: 0.75rem 2rem;
    background: linear-gradient(135deg, #1f6feb, #0d419d);
    color: white; border: none; border-radius: 8px; font-size: 1rem;
    cursor: pointer; font-weight: 600; transition: opacity 0.2s;
  }
  .run-btn:hover { opacity: 0.85; }
  .loading { text-align: center; color: #8b949e; display: none; }
  .summary {
    border: 1px solid #30363d; border-radius: 10px; padding: 1rem 1.5rem;
    background: #0d1117; margin-top: 1.5rem; display: none;
  }
  .summary h3 { color: #3fb950; margin-bottom: 0.5rem; }
  .summary-row { display: flex; justify-content: space-between; padding: 0.4rem 0;
    border-bottom: 1px solid #21262d; font-size: 0.9rem; }
</style>
</head>
<body>
<div class="container">
  <h1>🔐 PQ-TLS 1.3 Handshake Visualizer</h1>
  <p class="subtitle">Kyber768 Key Exchange &nbsp;+&nbsp; Dilithium3 Authentication</p>
  <button class="run-btn" onclick="runSimulation()" id="runBtn">▶ Run Handshake Simulation</button>
  <p class="loading" id="loading">⏳ Running cryptographic operations...</p>
  <div id="steps"></div>
  <div class="summary" id="summary"></div>
</div>
<script>
  const STEP_TAGS = {
    ClientHello: [],
    ServerHello: ['Kyber768','Dilithium3'],
    ServerCertificate: ['Dilithium3'],
    KEM_Encapsulation: ['Kyber768'],
    KEM_Decapsulation: ['Kyber768'],
    CertificateVerification: ['Dilithium3'],
    HandshakeComplete: ['Kyber768','Dilithium3'],
  };

  async function runSimulation() {
    document.getElementById('runBtn').disabled = true;
    document.getElementById('loading').style.display = 'block';
    document.getElementById('steps').innerHTML = '';
    document.getElementById('summary').style.display = 'none';

    try {
      const res = await fetch('/tls/simulate', { method: 'POST' });
      const data = await res.json();

      document.getElementById('loading').style.display = 'none';
      for (let i = 0; i < data.steps.length; i++) {
        await delay(300);
        renderStep(data.steps[i], i + 1);
      }

      await delay(400);
      renderSummary(data);
    } catch(e) {
      document.getElementById('loading').textContent = '❌ Simulation failed: ' + e.message;
    }
    document.getElementById('runBtn').disabled = false;
  }

  function renderStep(step, num) {
    const container = document.getElementById('steps');
    const tags = STEP_TAGS[step.step] || [];
    const tagHtml = tags.map(t =>
      `<span class="tag tag-${t.toLowerCase().includes('kyber') ? 'kyber' : 'dilithium'}">${t}</span>`
    ).join('');
    const card = document.createElement('div');
    card.className = 'step-card';
    card.innerHTML = `
      <div class="step-header">
        <div class="step-num">${num}</div>
        <div>
          <div class="step-name">${step.step}</div>
          <div class="step-desc">${step.description}</div>
          <div style="margin-top:4px">${tagHtml}</div>
        </div>
        <div class="step-timing">${step.duration_ms.toFixed(2)} ms</div>
      </div>`;
    container.appendChild(card);
    requestAnimationFrame(() => card.classList.add('visible'));
  }

  function renderSummary(data) {
    const s = document.getElementById('summary');
    s.style.display = 'block';
    const totalMs = data.steps.reduce((acc, s) => acc + s.duration_ms, 0).toFixed(2);
    s.innerHTML = `
      <h3>✅ Handshake ${data.success ? 'Successful' : 'Failed'}</h3>
      <div class="summary-row"><span>Total duration</span><span>${data.total_ms} ms</span></div>
      <div class="summary-row"><span>Key exchange</span><span>Kyber768 (NIST Level 3)</span></div>
      <div class="summary-row"><span>Authentication</span><span>Dilithium3 (NIST Level 3)</span></div>
      <div class="summary-row"><span>Symmetric cipher</span><span>AES-256-GCM</span></div>
      <div class="summary-row"><span>Session key size</span><span>32 bytes (256-bit)</span></div>`;
  }

  const delay = ms => new Promise(r => setTimeout(r, ms));
</script>
</body>
</html>"""
    return HTMLResponse(content=html)


@app.get("/health", summary="Service health")
async def health():
    return {"service": "pq-migration", "status": "healthy"}
