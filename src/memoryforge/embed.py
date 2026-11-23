from __future__ import annotations

import hashlib
import importlib.util
import math
import os
import re
import sys
import threading

# Relevance for hits that only the vector index found: (floor, window).
# floor: cosine below which the hit is noise. window: keep only hits within
# this distance of the best vector hit (0 = off). BGE-small scores unrelated
# text at 0.35-0.6, so without this every search returned every row. Measured
# on a small mixed English/German sample; unknown models get no cutoff.
# TODO: verify with real data (see README, "To verify with real data").
SIMILARITY = {
    "BAAI/bge-small-en-v1.5": (0.6, 0.08),
}
HASH_SIMILARITY = (0.35, 0.0)


class Embedder:
    name = "base"
    min_similarity = 0.0
    similarity_window = 0.0

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class HashEmbedder(Embedder):
    """Deterministic local vectors. Tests and the offline fallback use this."""

    name = "hash"
    dim = 64
    min_similarity, similarity_window = HASH_SIMILARITY

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [_hash_embed(text) for text in texts]


class FastEmbedder(Embedder):
    name = "fastembed"

    def __init__(self, model: str) -> None:
        self.model = model
        self.name = f"fastembed:{model}"
        self._model = None
        self._fallback: HashEmbedder | None = None
        self._lock = threading.Lock()

    @property
    def min_similarity(self) -> float:
        if self._fallback is not None:
            return self._fallback.min_similarity
        return SIMILARITY.get(self.model, (0.0, 0.0))[0]

    @property
    def similarity_window(self) -> float:
        if self._fallback is not None:
            return self._fallback.similarity_window
        return SIMILARITY.get(self.model, (0.0, 0.0))[1]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            if self._fallback is not None:
                return self._fallback.embed_many(texts)
            if self._model is None:
                try:
                    from fastembed import TextEmbedding

                    self._model = TextEmbedding(model_name=self.model)
                except Exception as exc:  # noqa: BLE001 — missing package or model download
                    self._warn(exc)
                    self._fallback = HashEmbedder()
                    self.name = "hash"
                    return self._fallback.embed_many(texts)
            try:
                vectors = list(self._model.embed(texts))
            except Exception as exc:  # noqa: BLE001 — a broken model must not kill search
                self._warn(exc)
                self._fallback = HashEmbedder()
                self.name = "hash"
                return self._fallback.embed_many(texts)
        return [[float(x) for x in vector] for vector in vectors]

    def _warn(self, exc: Exception) -> None:
        from memoryforge.cli_text import tr_message

        if isinstance(exc, ImportError):
            text = MISSING_NOTICE
        else:
            text = f"MemoryForge: fastembed konnte nicht laden ({exc.__class__.__name__}), die Suche nutzt den Hash-Fallback."
        print(tr_message(text), file=sys.stderr)


MISSING_NOTICE = (
    "MemoryForge: fastembed ist nicht installiert, die Suche nutzt den Hash-Fallback. "
    "Für semantische Suche: pip install 'memoryforge[embed]', danach memoryforge reembed."
)


def fastembed_installed() -> bool:
    """fastembed is the optional ``embed`` extra; the minimal install runs without it."""
    try:
        return importlib.util.find_spec("fastembed") is not None
    except (ImportError, ValueError):
        return False


def get_embedder(model: str) -> Embedder:
    """``MEMORYFORGE_EMBED=hash`` forces the hash embedder. Without fastembed it is the
    quiet default: a minimal install is a supported setup, ``doctor --check`` names it."""
    mode = os.environ.get("MEMORYFORGE_EMBED", "fastembed").strip().lower()
    if mode == "hash" or not fastembed_installed():
        return HashEmbedder()
    return FastEmbedder(model)


def _hash_embed(text: str) -> list[float]:
    tokens = re.findall(r"\w+", text.lower(), flags=re.UNICODE) or [text.lower()]
    vec = [0.0] * HashEmbedder.dim
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        for index, byte in enumerate(digest):
            vec[index % HashEmbedder.dim] += (byte - 128) / 128.0
    norm = math.sqrt(sum(value * value for value in vec)) or 1.0
    return [value / norm for value in vec]
