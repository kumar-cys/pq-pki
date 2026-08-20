"""
ct_log/merkle_tree.py — SHA-256 Merkle Tree for certificate transparency.

A Merkle tree is a binary hash tree where:
  - Each leaf node contains H(certificate_data)
  - Each internal node contains H(left_child || right_child)
  - The root hash cryptographically commits to all logged certificates

This enables efficient inclusion proofs: to prove that leaf L is included,
only O(log N) sibling hashes need to be provided instead of the full tree.
"""

import hashlib
import logging
from typing import List, Optional

logger = logging.getLogger(__name__)


def _sha256(data: bytes) -> str:
    """Return the hex SHA-256 digest of data."""
    return hashlib.sha256(data).hexdigest()


def _pair_hash(left: str, right: str) -> str:
    """
    Hash a pair of sibling nodes.
    The two hex digests are concatenated as bytes before hashing,
    following the standard Merkle tree definition.
    """
    combined = bytes.fromhex(left) + bytes.fromhex(right)
    return _sha256(combined)


class MerkleTree:
    """
    In-memory Merkle tree with SQLite-backed persistence.

    The tree is rebuilt from the leaf list each time the root is queried.
    This is acceptable for a transparency log (append-only, rarely > 10M entries).
    """

    def __init__(self) -> None:
        # Ordered list of leaf hashes (index = leaf position)
        self._leaves: List[str] = []
        self._root: Optional[str] = None

    # ── Public interface ──────────────────────────────────────────────────────

    def add_leaf(self, data: str) -> int:
        """
        Add a new leaf to the Merkle tree.

        The data (certificate JSON) is SHA-256 hashed.
        Returns the 0-based leaf index.
        """
        leaf_hash = _sha256(data.encode("utf-8"))
        self._leaves.append(leaf_hash)
        self._root = self._build_root(self._leaves)   # Recalculate root
        index = len(self._leaves) - 1
        logger.debug("Leaf added: index=%d hash=%s", index, leaf_hash[:16])
        return index

    def get_root_hash(self) -> str:
        """Return the current Merkle root as a hex string."""
        if not self._root:
            if not self._leaves:
                return ""
            self._root = self._build_root(self._leaves)
        return self._root

    def get_leaf_hash(self, index: int) -> str:
        """Return the hash of the leaf at the given index."""
        if index < 0 or index >= len(self._leaves):
            raise IndexError(f"Leaf index {index} out of range (tree has {len(self._leaves)} leaves)")
        return self._leaves[index]

    def get_inclusion_proof(self, leaf_index: int) -> List[str]:
        """
        Generate an inclusion proof for the leaf at leaf_index.

        Returns an ordered list of sibling hashes. The verifier must
        iteratively hash the target leaf with each sibling to reach the root.
        """
        if leaf_index < 0 or leaf_index >= len(self._leaves):
            raise IndexError(f"Leaf index {leaf_index} out of range")

        proof: List[str] = []
        leaves = list(self._leaves)  # copy to avoid mutation
        idx = leaf_index

        # Walk up the tree, collecting sibling hashes at each level
        while len(leaves) > 1:
            leaves = self._pad_to_even(leaves)    # Duplicate last leaf if odd
            sibling_idx = idx - 1 if idx % 2 == 1 else idx + 1

            if sibling_idx < len(leaves):
                proof.append(leaves[sibling_idx])

            # Build the next level
            leaves = [
                _pair_hash(leaves[i], leaves[i + 1])
                for i in range(0, len(leaves), 2)
            ]
            idx //= 2   # Move to parent index at next level

        return proof

    def verify_inclusion(self, leaf_data: str, proof: List[str], root_hash: str) -> bool:
        """
        Verify that leaf_data belongs to the tree with the given root_hash.

        The verifier re-computes the root by iteratively hashing the target
        leaf with the sibling hashes in the proof.
        """
        current = _sha256(leaf_data.encode("utf-8"))

        for sibling in proof:
            # Convention: smaller hash goes on the left to ensure determinism
            if current <= sibling:
                current = _pair_hash(current, sibling)
            else:
                current = _pair_hash(sibling, current)

        return current == root_hash

    def load_leaves(self, leaf_hashes: List[str]) -> None:
        """Restore tree from a list of pre-computed leaf hashes (used on startup)."""
        self._leaves = list(leaf_hashes)
        self._root = self._build_root(self._leaves) if self._leaves else None

    def size(self) -> int:
        """Return the number of leaves in the tree."""
        return len(self._leaves)

    # ── Internal helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _pad_to_even(leaves: List[str]) -> List[str]:
        """If the number of leaves is odd, duplicate the last leaf (standard CT approach)."""
        if len(leaves) % 2 == 1:
            return leaves + [leaves[-1]]
        return leaves

    def _build_root(self, leaves: List[str]) -> str:
        """Recursively build Merkle root from a flat list of leaf hashes."""
        if not leaves:
            return ""
        if len(leaves) == 1:
            return leaves[0]

        current_level = list(leaves)
        while len(current_level) > 1:
            current_level = self._pad_to_even(current_level)
            current_level = [
                _pair_hash(current_level[i], current_level[i + 1])
                for i in range(0, len(current_level), 2)
            ]
        return current_level[0]
