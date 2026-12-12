"""Embeddings client for the dense half of the RAG: any OpenAI-compatible /v1/embeddings endpoint
(llama.cpp, vLLM, LM Studio, ...). Vectors are L2-normalised and cached on disk by text hash, so a
chunk is embedded once, not on every restart.

EmbeddingGemma expects task prefixes; other models simply see a few extra words.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from pathlib import Path

import requests

QUERY_PREFIX = "task: search result | query: "
DOC_PREFIX = "title: {title} | text: "


class EmbedError(RuntimeError):
    pass


def _unit(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class Embedder:
    def __init__(self, url: str, model: str = "embedding", *, api_key: str = "none", timeout: float = 30,
                 batch: int = 16, max_chars: int = 2000, cache_dir: Path | None = None):
        self.url = url.rstrip("/")
        if not self.url.endswith("/embeddings"):
            self.url += "/embeddings"
        self.model, self.api_key, self.timeout = model, api_key, timeout
        self.batch, self.max_chars = batch, max_chars
        self.cache: dict[str, list[float]] = {}
        self.cache_file: Path | None = None
        if cache_dir:
            tag = hashlib.sha1(f"{self.url}|{model}".encode()).hexdigest()[:12]
            self.cache_file = Path(cache_dir) / f"embeddings_{tag}.jsonl"
            self._load_cache()

    # ------------------------------------------------------------ cache

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha1(text.encode("utf-8")).hexdigest()

    def _load_cache(self) -> None:
        if not (self.cache_file and self.cache_file.exists()):
            return
        for line in self.cache_file.read_text(encoding="utf-8").splitlines():
            try:
                k, v = json.loads(line)
                self.cache[k] = v
            except (ValueError, TypeError):
                continue  # a half-written line from a crash: skip it

    def _save(self, items: list[tuple[str, list[float]]]) -> None:
        if not self.cache_file:
            return
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        with self.cache_file.open("a", encoding="utf-8") as f:
            for k, v in items:
                f.write(json.dumps([k, [round(x, 6) for x in v]]) + "\n")

    # ------------------------------------------------------------ requests

    def _post(self, texts: list[str]) -> list[list[float]]:
        try:
            r = requests.post(self.url, json={"model": self.model, "input": texts}, timeout=self.timeout,
                              headers={"Authorization": f"Bearer {self.api_key}"})
        except requests.RequestException as e:
            raise EmbedError(f"{type(e).__name__}: {e}") from e
        if r.status_code != 200:
            raise EmbedError(f"HTTP {r.status_code}: {r.text[:200]}")
        try:
            data = sorted(r.json()["data"], key=lambda d: d.get("index", 0))
            vecs = [d["embedding"] for d in data]
        except (ValueError, KeyError, TypeError) as e:
            raise EmbedError(f"unexpected response: {r.text[:200]}") from e
        if len(vecs) != len(texts):
            raise EmbedError(f"asked for {len(texts)} vectors, got {len(vecs)}")
        return [_unit(v) for v in vecs]

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Vectors for `texts` (already prefixed), from the cache where possible. Raises EmbedError."""
        texts = [t[: self.max_chars] for t in texts]
        keys = [self._key(t) for t in texts]
        todo, seen = [], set()
        for i, k in enumerate(keys):
            if k not in self.cache and k not in seen:
                seen.add(k)
                todo.append(i)
        for s in range(0, len(todo), self.batch):
            idx = todo[s: s + self.batch]
            vecs = self._post([texts[i] for i in idx])
            new = [(keys[i], v) for i, v in zip(idx, vecs)]
            self.cache.update(new)
            self._save(new)
        return [self.cache[k] for k in keys]

    def query(self, text: str) -> list[float]:
        return self.embed([QUERY_PREFIX + text])[0]

    def documents(self, items: list[tuple[str, str]]) -> list[list[float]]:
        """items: (title, text) pairs."""
        return self.embed([DOC_PREFIX.format(title=t or "none") + x for t, x in items])

    def ping(self) -> float:
        t = time.perf_counter()
        self._post(["ping"])
        return time.perf_counter() - t
