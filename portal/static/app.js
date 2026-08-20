/* portal/static/app.js — Portal frontend logic */
'use strict';

// ── Registration page ──────────────────────────────────────────────────────────
function handleRegister(event) {
    const btn = document.getElementById('submitBtn');
    const text = document.getElementById('submitText');
    const spinner = document.getElementById('submitSpinner');
    if (!btn) return;

    btn.disabled = true;
    text.style.display = 'none';
    spinner.style.display = 'inline-block';

    // Allow form to submit naturally (server-side render on POST)
}

// Download certificate JSON
function downloadCert() {
    if (typeof certData === 'undefined') return;
    const blob = new Blob([JSON.stringify(certData, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `certificate_${certData.serial_number?.slice(0, 12) || 'pq'}.json`;
    a.click();
    URL.revokeObjectURL(url);
}

// Download private key
function downloadKey() {
    if (typeof privateKey === 'undefined') return;
    const content = `-----BEGIN DILITHIUM3 PRIVATE KEY-----\n${privateKey}\n-----END DILITHIUM3 PRIVATE KEY-----\n`;
    const blob = new Blob([content], { type: 'text/plain' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'private_key.pem';
    a.click();
    URL.revokeObjectURL(url);
}

// ── Login page ─────────────────────────────────────────────────────────────────
let parsedCert = null;

function triggerFileInput() {
    document.getElementById('certFileInput')?.click();
}

function handleFileSelect(event) {
    const file = event.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (e) => {
        try {
            parsedCert = JSON.parse(e.target.result);
            showCertPreview(file.name, parsedCert);
        } catch {
            showAlert('Invalid JSON file. Please upload a valid certificate.');
        }
    };
    reader.readAsText(file);
}

function showCertPreview(filename, cert) {
    const previewEl = document.getElementById('certPreview');
    const nameEl = document.getElementById('certFileName');
    const displayEl = document.getElementById('certDisplayPreview');
    const loginBtn = document.getElementById('loginBtn');

    if (previewEl) previewEl.style.display = 'block';
    if (nameEl) nameEl.textContent = filename;
    if (displayEl && cert) {
        displayEl.innerHTML = `
      <div class="cert-row"><span class="cert-label">Serial</span><span class="cert-value mono">${(cert.serial_number || '').slice(0, 20)}...</span></div>
      <div class="cert-row"><span class="cert-label">Subject</span><span class="cert-value">${cert.subject || '—'}</span></div>
      <div class="cert-row"><span class="cert-label">Algorithm</span><span class="cert-value"><span class="badge-pq">${cert.algorithm || 'Dilithium3'}</span></span></div>
      <div class="cert-row"><span class="cert-label">Expires</span><span class="cert-value">${(cert.expires_at || '—').slice(0, 10)}</span></div>
    `;
    }
    if (loginBtn) {
        loginBtn.disabled = false;
    }
}

function clearCertFile() {
    parsedCert = null;
    const previewEl = document.getElementById('certPreview');
    const loginBtn = document.getElementById('loginBtn');
    if (previewEl) previewEl.style.display = 'none';
    if (loginBtn) loginBtn.disabled = true;
    const input = document.getElementById('certFileInput');
    if (input) input.value = '';
}

async function handleLogin(event) {
    event.preventDefault();
    if (!parsedCert) { showAlert('Please upload your certificate JSON file.'); return; }

    const btn = document.getElementById('loginBtn');
    const text = document.getElementById('loginText');
    const spinner = document.getElementById('loginSpinner');
    const progress = document.getElementById('authProgress');

    btn.disabled = true;
    text.style.display = 'none';
    spinner.style.display = 'inline-block';
    if (progress) progress.style.display = 'block';

    // Animate steps
    const steps = ['ca', 'ocsp', 'ct'];
    for (const step of steps) {
        setStep(step, 'running');
        await delay(400);
    }

    try {
        const resp = await fetch('/api/authenticate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ certificate: parsedCert }),
        });
        const result = await resp.json();

        // Update step indicators based on result
        setStep('ca', result.authenticated || result.cert_details ? 'done' : 'error');
        setStep('ocsp', result.ocsp_status === 'GOOD' || result.ocsp_status === 'VALID' ? 'done' :
            result.ocsp_status === 'REVOKED' ? 'error' : 'done');
        setStep('ct', result.ct_proof?.proof ? 'done' : 'done');

        await delay(600);

        if (result.authenticated) {
            // Submit form with cert JSON for server-side template render
            document.getElementById('cert_json').value = JSON.stringify(parsedCert);
            document.getElementById('loginForm').submit();
        } else {
            showAlert(result.reason || 'Authentication failed.');
            btn.disabled = false;
            text.style.display = '';
            spinner.style.display = 'none';
        }
    } catch (err) {
        steps.forEach(s => setStep(s, 'error'));
        showAlert('Network error: ' + err.message);
        btn.disabled = false;
        text.style.display = '';
        spinner.style.display = 'none';
    }
}

function setStep(id, state) {
    const el = document.getElementById(`ind-${id}`);
    if (!el) return;
    el.className = `step-indicator ${state}`;
}

// ── Drag-and-drop on upload zone ──────────────────────────────────────────────
const uploadZone = document.getElementById('uploadZone');
if (uploadZone) {
    uploadZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        uploadZone.classList.add('drag-over');
    });
    uploadZone.addEventListener('dragleave', () => uploadZone.classList.remove('drag-over'));
    uploadZone.addEventListener('drop', (e) => {
        e.preventDefault();
        uploadZone.classList.remove('drag-over');
        const file = e.dataTransfer.files[0];
        if (!file) return;
        const input = document.getElementById('certFileInput');
        if (input) {
            // create a DataTransfer to set files on input
            try {
                const dt = new DataTransfer();
                dt.items.add(file);
                input.files = dt.files;
            } catch { /* ignore in browsers that don't support DataTransfer */ }
        }
        const reader = new FileReader();
        reader.onload = (ev) => {
            try {
                parsedCert = JSON.parse(ev.target.result);
                showCertPreview(file.name, parsedCert);
            } catch {
                showAlert('Invalid JSON file.');
            }
        };
        reader.readAsText(file);
    });
}

// ── Utilities ─────────────────────────────────────────────────────────────────
function showAlert(msg) {
    let alert = document.getElementById('dynamicAlert');
    if (!alert) {
        alert = document.createElement('div');
        alert.id = 'dynamicAlert';
        alert.className = 'alert alert-error';
        const form = document.querySelector('form');
        if (form) form.before(alert);
    }
    alert.textContent = '❌ ' + msg;
    alert.style.display = 'block';
}

const delay = ms => new Promise(r => setTimeout(r, ms));
