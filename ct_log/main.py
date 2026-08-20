"""
ct_log/main.py — FastAPI Certificate Transparency Log service.

Provides an append-only, Merkle-tree-backed log for all issued certificates.
Every certificate added can be audited via cryptographic inclusion proofs.
"""

import json
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ct_database import (
    CTEntry,
    get_all_entries,
    get_ct_db,
    get_entry_by_index,
    init_ct_db,
    save_ct_entry,
)
from merkle_tree import MerkleTree

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Singleton Merkle tree (rebuilt from DB at startup)
tree = MerkleTree()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise DB tables and restore tree state from persisted entries."""
    init_ct_db()
    # Rebuild tree from all stored leaf hashes so the root stays consistent
    from ct_database import SessionLocal
    db = SessionLocal()
    try:
        entries = get_all_entries(db)
        leaf_hashes = [e.leaf_hash for e in sorted(entries, key=lambda x: x.leaf_index)]
        tree.load_leaves(leaf_hashes)
        logger.info("CT tree restored: %d leaves, root=%s", tree.size(), tree.get_root_hash()[:16] or "empty")
    finally:
        db.close()
    yield


app = FastAPI(
    title="PQ-PKI Certificate Transparency Log",
    description="Append-only Merkle-tree CT log for PQ certificates",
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


# ── Request / Response schemas ─────────────────────────────────────────────────

class SubmitRequest(BaseModel):
    certificate_json: Any   # Accepts dict or raw JSON string


class VerifyRequest(BaseModel):
    cert: Any
    proof: list[str]
    root_hash: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.post("/ct/submit", summary="Submit certificate to CT log")
def ct_submit(body: SubmitRequest, db: Session = Depends(get_ct_db)):
    """
    Add a certificate to the Merkle tree and persist it.

    Returns the leaf index and the updated root hash.
    """
    try:
        # Normalise cert to a canonical JSON string for consistent hashing
        if isinstance(body.certificate_json, dict):
            cert_str = json.dumps(body.certificate_json, sort_keys=True)
        else:
            # If already a string, parse and re-serialise to ensure sort-key consistency
            cert_str = json.dumps(json.loads(str(body.certificate_json)), sort_keys=True)

        leaf_index = tree.add_leaf(cert_str)
        leaf_hash = tree.get_leaf_hash(leaf_index)
        root_hash = tree.get_root_hash()

        save_ct_entry(db, leaf_index, leaf_hash, cert_str)

        logger.info("CT submit: index=%d root=%s", leaf_index, root_hash[:16])
        return {
            "leaf_index": leaf_index,
            "leaf_hash": leaf_hash,
            "root_hash": root_hash,
            "tree_size": tree.size(),
        }
    except Exception as exc:
        logger.error("CT submit error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/ct/root", summary="Get current Merkle root")
def ct_root():
    """Return the current Merkle root hash, tree size, and timestamp."""
    return {
        "root_hash": tree.get_root_hash(),
        "tree_size": tree.size(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/ct/proof/{index}", summary="Get inclusion proof for a leaf")
def ct_proof(index: int):
    """
    Return the Merkle inclusion proof (list of sibling hashes) for the leaf at index.
    The client can use these to recompute the root and verify inclusion.
    """
    if index < 0 or index >= tree.size():
        raise HTTPException(status_code=404, detail=f"Leaf index {index} not found")
    try:
        proof = tree.get_inclusion_proof(index)
        leaf_hash = tree.get_leaf_hash(index)
        return {
            "leaf_index": index,
            "leaf_hash": leaf_hash,
            "proof": proof,
            "root_hash": tree.get_root_hash(),
            "tree_size": tree.size(),
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/ct/verify", summary="Verify Merkle inclusion proof")
def ct_verify(body: VerifyRequest):
    """
    Verify that a certificate is included in the CT log.
    The client supplies the certificate JSON, the proof, and the expected root hash.
    """
    try:
        if isinstance(body.cert, dict):
            cert_str = json.dumps(body.cert, sort_keys=True)
        else:
            cert_str = json.dumps(json.loads(str(body.cert)), sort_keys=True)

        valid = tree.verify_inclusion(cert_str, body.proof, body.root_hash)
        return {"valid": valid, "root_hash": body.root_hash}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/ct/all", summary="List all logged certificate summaries")
def ct_all(db: Session = Depends(get_ct_db)):
    """Return a summary of every certificate currently in the CT log."""
    entries: list[CTEntry] = get_all_entries(db)
    return {
        "total": len(entries),
        "root_hash": tree.get_root_hash(),
        "entries": [
            {
                "leaf_index": e.leaf_index,
                "leaf_hash": e.leaf_hash,
                "logged_at": e.logged_at.isoformat() if e.logged_at else None,
                "cert_summary": _summarise_cert(e.cert_json),
            }
            for e in entries
        ],
    }


def _summarise_cert(cert_json: str) -> dict:
    """Extract a brief summary dict from the raw certificate JSON string."""
    try:
        data = json.loads(cert_json)
        return {
            "serial_number": data.get("serial_number"),
            "subject": data.get("subject"),
            "algorithm": data.get("algorithm"),
            "status": data.get("status"),
        }
    except Exception:
        return {"raw": cert_json[:80]}
