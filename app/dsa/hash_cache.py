"""DSA Component 1: SHA-256 Content-Addressable Hash Map / Cache.

Implements a separate-chaining Hash Table backed by SHA-256 digests and an
explicit LRU doubly-linked eviction tracking order (using a sentinel-free
custom linked list or ordered node map) without relying on `functools.lru_cache`.

Complexity:
  - Lookup (`get`): O(1) average time
  - Insert (`put`): O(1) amortized time (O(n) on rare load-factor resize)
  - Space: O(capacity)
"""

from __future__ import annotations

import copy
import hashlib
import threading
from dataclasses import dataclass
from typing import Any


def compute_sha256(media_bytes: bytes = b"", claim_text: str = "") -> str:
    """Compute deterministic SHA-256 digest over media bytes and normalized claim."""
    normalized_claim = " ".join(claim_text.strip().lower().split())
    hasher = hashlib.sha256()
    hasher.update(b"signallens:v1:")
    hasher.update(str(len(media_bytes)).encode("ascii"))
    hasher.update(b":")
    hasher.update(media_bytes)
    hasher.update(b":")
    hasher.update(normalized_claim.encode("utf-8"))
    return hasher.hexdigest()


@dataclass
class _ChainNode:
    """Node stored inside hash table collision chains and doubly-linked LRU order."""

    key: str
    value: dict[str, Any]
    prev: _ChainNode | None = None
    next: _ChainNode | None = None


class SHA256HashCache:
    """Separate-chaining hash map with bounded LRU capacity for deduplication."""

    def __init__(self, capacity: int = 256, initial_buckets: int = 32) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        if initial_buckets <= 0:
            raise ValueError("initial_buckets must be positive")

        self.capacity = capacity
        self._bucket_count = initial_buckets
        self._buckets: list[list[_ChainNode]] = [[] for _ in range(self._bucket_count)]
        self._size = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._collisions = 0

        # Explicit doubly-linked list pointers for O(1) LRU promotion/eviction
        self._head: _ChainNode | None = None  # Most recently used
        self._tail: _ChainNode | None = None  # Least recently used
        self._lock = threading.RLock()

    def _bucket_index(self, key: str, bucket_count: int | None = None) -> int:
        """Map a SHA-256 hex digest (or string key) to a bucket index."""
        count = bucket_count or self._bucket_count
        # Use first 16 hex chars when valid hex, else deterministic SHA-256 fold
        try:
            digest_int = int(key[:16], 16)
        except ValueError:
            digest_int = int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:16], 16)
        return digest_int % count

    def _move_to_front(self, node: _ChainNode) -> None:
        """Move an existing node to the MRU head in O(1)."""
        if node is self._head:
            return
        # Unlink from current position
        if node.prev is not None:
            node.prev.next = node.next
        if node.next is not None:
            node.next.prev = node.prev
        if node is self._tail:
            self._tail = node.prev

        # Link at head
        node.prev = None
        node.next = self._head
        if self._head is not None:
            self._head.prev = node
        self._head = node
        if self._tail is None:
            self._tail = node

    def _remove_lru_node(self, node: _ChainNode) -> None:
        """Unlink a node from the doubly-linked LRU list in O(1)."""
        if node.prev is not None:
            node.prev.next = node.next
        else:
            self._head = node.next
        if node.next is not None:
            node.next.prev = node.prev
        else:
            self._tail = node.prev
        node.prev = None
        node.next = None

    def _rehash(self, new_bucket_count: int) -> None:
        """Resize the bucket array when load factor exceeds 0.75."""
        new_buckets: list[list[_ChainNode]] = [[] for _ in range(new_bucket_count)]
        for bucket in self._buckets:
            for node in bucket:
                idx = self._bucket_index(node.key, new_bucket_count)
                new_buckets[idx].append(node)
        self._buckets = new_buckets
        self._bucket_count = new_bucket_count

    def get(self, key: str) -> dict[str, Any] | None:
        """Retrieve a cached analysis payload by SHA-256 key, updating LRU order."""
        with self._lock:
            idx = self._bucket_index(key)
            for node in self._buckets[idx]:
                if node.key == key:
                    self._hits += 1
                    self._move_to_front(node)
                    return copy.deepcopy(node.value)
            self._misses += 1
            return None

    def contains(self, key: str) -> bool:
        """Return True if key exists in hash table without changing stats."""
        with self._lock:
            idx = self._bucket_index(key)
            return any(node.key == key for node in self._buckets[idx])

    def put(self, key: str, value: dict[str, Any]) -> None:
        """Insert or update a cached analysis payload under `key`."""
        with self._lock:
            idx = self._bucket_index(key)
            bucket = self._buckets[idx]
            for node in bucket:
                if node.key == key:
                    node.value = copy.deepcopy(value)
                    self._move_to_front(node)
                    return

            if self._size >= self.capacity and self._tail is not None:
                lru = self._tail
                self.delete(lru.key)
                self._evictions += 1
                idx = self._bucket_index(key)
                bucket = self._buckets[idx]

            if len(bucket) > 0:
                self._collisions += 1

            new_node = _ChainNode(key=key, value=copy.deepcopy(value))
            bucket.append(new_node)
            self._size += 1
            self._move_to_front(new_node)

            if self._size / self._bucket_count > 0.75:
                self._rehash(self._bucket_count * 2)

    def delete(self, key: str) -> bool:
        """Delete an entry by key if present."""
        with self._lock:
            idx = self._bucket_index(key)
            bucket = self._buckets[idx]
            for i, node in enumerate(bucket):
                if node.key == key:
                    bucket.pop(i)
                    self._remove_lru_node(node)
                    self._size -= 1
                    return True
            return False

    def clear(self) -> None:
        """Clear all entries and reset linked list."""
        with self._lock:
            self._buckets = [[] for _ in range(self._bucket_count)]
            self._size = 0
            self._head = None
            self._tail = None

    def stats(self) -> dict[str, Any]:
        """Return hash table performance and occupancy telemetry."""
        with self._lock:
            total = self._hits + self._misses
            hit_rate = round(self._hits / total, 4) if total > 0 else 0.0
            non_empty = sum(1 for b in self._buckets if b)
            max_chain = max((len(b) for b in self._buckets), default=0)
            return {
                "size": self._size,
                "capacity": self.capacity,
                "bucket_count": self._bucket_count,
                "non_empty_buckets": non_empty,
                "max_chain_length": max_chain,
                "load_factor": round(self._size / self._bucket_count, 4),
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate": hit_rate,
                "evictions": self._evictions,
                "collisions": self._collisions,
            }

    def __len__(self) -> int:
        with self._lock:
            return self._size
