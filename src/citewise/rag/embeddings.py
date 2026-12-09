"""Embedding models. Vectors are L2-normalised so a dot product is cosine similarity."""

from __future__ import annotations

import hashlib
import time
from typing import Literal, Protocol

import numpy as np

from citewise.rag.bm25 import tokenize

Kind = Literal["document", "query"]


def _normalise(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return (m / np.where(norms == 0, 1, norms)).astype(np.float32)


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray: ...


class RateLimiter:
    """Sliding-window limiter: at most `limit` items per `window` seconds."""

    def __init__(self, limit: int, window: float = 60.0, clock=time.monotonic,
                 sleep=time.sleep) -> None:
        self.limit, self.window, self.clock, self.sleep = limit, window, clock, sleep
        self.sent: list[tuple[float, int]] = []

    def acquire(self, n: int) -> None:
        n = min(n, self.limit)
        while True:
            now = self.clock()
            self.sent = [(t, k) for t, k in self.sent if now - t < self.window]
            used = sum(k for _, k in self.sent)
            if used + n <= self.limit:
                self.sent.append((now, n))
                return
            self.sleep(self.sent[0][0] + self.window - now + 0.5)


class GeminiEmbedder:
    """Gemini embeddings (free tier available). Uses 768 dims to keep the index small.

    gemini-embedding-2 ranked best in our tests. Every text counts as one request against
    the free-tier limit (100 per minute), so batches are paced by a rate limiter.
    """

    def __init__(
        self, model: str = "gemini-embedding-2", dim: int = 768, batch_size: int = 50,
        per_minute: int = 95, client=None, progress=None,
    ) -> None:
        from google import genai

        self.model, self.dim, self.batch_size = model, dim, batch_size
        self.name = f"gemini:{model}:{dim}"
        self.client = client or genai.Client()
        self.limiter = RateLimiter(per_minute)
        self.progress = progress

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        from google.genai import errors, types

        task = "RETRIEVAL_QUERY" if kind == "query" else "RETRIEVAL_DOCUMENT"
        config = types.EmbedContentConfig(task_type=task, output_dimensionality=self.dim)
        rows: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            # One Content per text: a plain list of strings would be embedded as ONE text
            # by gemini-embedding-2.
            contents = [types.Content(parts=[types.Part(text=t)]) for t in batch]
            for attempt in range(6):
                self.limiter.acquire(len(batch))
                try:
                    r = self.client.models.embed_content(
                        model=self.model, contents=contents, config=config
                    )
                    break
                except errors.ClientError as e:
                    if e.code != 429 or attempt == 5:
                        raise
                    time.sleep(min(65, 10 * 2**attempt))  # quota shared with other usage
            if self.progress and len(texts) > self.batch_size:
                self.progress(f"embedded {min(i + self.batch_size, len(texts))}/{len(texts)}")
            if len(r.embeddings) != len(batch):
                raise RuntimeError(f"{self.model} returned {len(r.embeddings)} vectors "
                                   f"for {len(batch)} texts")
            rows.extend(e.values for e in r.embeddings)
        return _normalise(np.asarray(rows, dtype=np.float32).reshape(len(texts), self.dim))


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder: no network. For tests and offline demos."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim
        self.name = f"hash:{dim}"

    def embed(self, texts: list[str], kind: Kind) -> np.ndarray:
        m = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for tok in tokenize(text):
                h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=4).digest(), "big")
                m[row, h % self.dim] += 1.0
        return _normalise(m)


def get_embedder(name: str) -> Embedder | None:
    """'gemini', 'hash' or 'none' (keyword search only). Also accepts saved index names."""
    if name in ("none", ""):
        return None
    if name == "gemini" or name.startswith("gemini:"):
        parts = name.split(":")
        if len(parts) == 3:
            return GeminiEmbedder(model=parts[1], dim=int(parts[2]))
        return GeminiEmbedder()
    if name == "hash" or name.startswith("hash:"):
        parts = name.split(":")
        return HashEmbedder(int(parts[1])) if len(parts) == 2 else HashEmbedder()
    raise ValueError(f"unknown embedder {name!r} (use gemini, hash or none)")
