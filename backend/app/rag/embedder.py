"""Embedders. FastEmbed is imported lazily so tests never download a model."""
from __future__ import annotations

import hashlib
import re
from collections import OrderedDict
from pathlib import Path
from typing import Protocol

import numpy as np

from app.config import REPO_ROOT, Settings

SAVED_VECTORS = REPO_ROOT / "data" / "vectors.npz"

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray: ...


def _l2_normalise(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype(np.float32)


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder for tests and offline runs."""

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in _TOKEN_RE.findall(text.lower()):
                idx = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim
                out[row, idx] += 1.0
        return _l2_normalise(out)


class FastEmbedEmbedder:
    """BAAI/bge-small-en-v1.5 through fastembed. The model loads on the first text it has no vector for.

    Vectors are remembered: the help articles' come from a file made by `python -m app.rag.precompute`
    (the Docker build runs it), because embedding them all at startup needs more than 512 MB.
    """

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5", saved: Path = SAVED_VECTORS) -> None:
        self.model_name = model_name
        self.dim = 384
        self._model = None
        self._saved: dict[str, np.ndarray] = {}
        self._recent: OrderedDict[str, np.ndarray] = OrderedDict()
        if saved.exists():
            with np.load(saved) as data:
                self._saved = dict(zip(data["texts"].tolist(), data["vectors"]))

    def _compute(self, texts: list[str]) -> np.ndarray:
        if self._model is None:
            from fastembed import TextEmbedding

            # One thread: on a shared CPU, extra threads only fight each other.
            self._model = TextEmbedding(model_name=self.model_name, threads=1)
        return _l2_normalise(np.array(list(self._model.embed(texts, batch_size=8)), dtype=np.float32))

    def embed(self, texts: list[str]) -> np.ndarray:
        known = {t: v for t in texts if (v := self._saved.get(t, self._recent.get(t))) is not None}
        missing = [t for t in dict.fromkeys(texts) if t not in known]
        if missing:
            fresh = dict(zip(missing, self._compute(missing)))
            known.update(fresh)
            self._recent.update(fresh)              # one message is searched several times
            while len(self._recent) > 512:
                self._recent.popitem(last=False)
        return np.array([known[t] for t in texts], dtype=np.float32).reshape(len(texts), self.dim)


def make_embedder(settings: Settings) -> Embedder:
    if settings.embedder == "hash":
        return HashEmbedder()
    return FastEmbedEmbedder()
