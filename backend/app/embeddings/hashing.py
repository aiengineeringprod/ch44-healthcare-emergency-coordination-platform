"""Deterministic local embedder (signed feature hashing, L2-normalised). Default for tests and demos.
Uses hashlib, not Python's randomised hash(), so vectors are identical across processes."""

from __future__ import annotations

import hashlib
import itertools
import math
import re

_TOKEN = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    name = "hashing-v1"

    def __init__(self, dimensions: int = 384):
        self.dimensions = dimensions

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        tokens = _TOKEN.findall(text.lower())
        grams = tokens + [a + "_" + b for a, b in itertools.pairwise(tokens)]
        for gram in grams:
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[index] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    async def embed_many(self, texts: list[str]) -> list[list[float]]:
        return [self.embed(t) for t in texts]
