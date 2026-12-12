"""Hybrid RAG with a fake embedding server (no network)."""
import math

import pytest

from sa import rag
from sa.embed import EmbedError, Embedder

# Each "concept" is one vector dimension; words from both languages map onto it.
CONCEPTS = [
    {"heuristic", "admissible", "overestimates", "التقديرية", "المقبولة", "تقدير"},
    {"gradient", "loss", "descent", "التعلم", "الخسارة"},
    {"tcp", "البروتوكول", "protocol", "packets", "بالترتيب"},
    {"memory", "studying", "final"},
]


class FakeEmbedder(Embedder):
    def __init__(self, cache_dir=None, fail=False):
        super().__init__("http://fake/v1", "fake", cache_dir=cache_dir)
        self.posts = 0
        self.fail = fail

    def _post(self, texts):
        self.posts += 1
        if self.fail:
            raise EmbedError("ConnectionError: server down")
        out = []
        for t in texts:
            words = set(rag.normalize(t).replace("|", " ").split())
            v = [float(len(words & {rag.normalize(x) for x in g})) for g in CONCEPTS]
            v += [0.1, 0.0] if t.startswith("title:") else [0.0, 0.1]  # unrelated texts: orthogonal
            n = math.sqrt(sum(x * x for x in v))
            out.append([x / n for x in v])
        return out


def test_arabic_question_finds_english_slide(vault):
    idx = rag.Index(vault, embedder=FakeEmbedder())
    query = "ما هي الدالة التقديرية المقبولة"          # "what is an admissible heuristic"
    assert rag.Index(vault).search(query) == []          # keywords alone: nothing in common
    top = idx.search(query, 3)[0][1]
    assert idx.last_mode == "hybrid" and idx.mode == "hybrid"
    assert top.path == "Courses/AI.md" and top.heading.endswith("Search")


def test_keyword_hits_still_rank_in_hybrid(vault):
    idx = rag.Index(vault, embedder=FakeEmbedder())
    assert idx.search("gradient descent", 2)[0][1].heading.endswith("Learning")
    assert idx.search("بروتوكول", 2)[0][1].path == "Courses/Networks.md"


def test_falls_back_to_bm25_when_server_down(vault):
    emb = FakeEmbedder(fail=True)
    idx = rag.Index(vault, embedder=emb, retry_after=3600)
    top = idx.search("admissible heuristic", 3)[0][1]
    assert top.path == "Courses/AI.md"
    assert idx.last_mode == "bm25" and idx.mode == "bm25" and "server down" in idx.dense_error
    calls = emb.posts
    idx.search("gradient")                               # no retry inside the back-off window
    assert emb.posts == calls


def test_embeddings_are_cached_on_disk(vault, tmp_path):
    first = FakeEmbedder(cache_dir=tmp_path)
    rag.Index(vault, embedder=first).search("heuristic")
    assert first.posts >= 1
    second = FakeEmbedder(cache_dir=tmp_path)
    idx = rag.Index(vault, embedder=second)
    idx.search("heuristic")                              # same query and chunks: all from the cache
    assert second.posts == 0 and idx.mode == "hybrid"


def test_min_sim_drops_unrelated_dense_hits(vault):
    idx = rag.Index(vault, embedder=FakeEmbedder(), min_sim=0.5)
    assert idx.search("kubernetes containers") == []    # no keyword match, nothing semantically close


def test_embedder_http_client(monkeypatch):
    seen = {}

    class R:
        status_code = 200
        text = ""

        def json(self):
            return {"data": [{"index": 1, "embedding": [0, 2]}, {"index": 0, "embedding": [3, 4]}]}

    def post(url, json, timeout, headers):
        seen.update(url=url, body=json)
        return R()

    monkeypatch.setattr("sa.embed.requests.post", post)
    e = Embedder("http://host:8082/v1/", "m")
    v = e.embed(["a", "b"])
    assert seen["url"] == "http://host:8082/v1/embeddings" and seen["body"] == {"model": "m", "input": ["a", "b"]}
    assert v == [[0.6, 0.8], [0.0, 1.0]]               # sorted by index and normalised

    class Bad(R):
        status_code = 500
        text = "boom"

    monkeypatch.setattr("sa.embed.requests.post", lambda *a, **k: Bad())
    with pytest.raises(EmbedError, match="HTTP 500"):
        Embedder("http://host/v1", "m").embed(["new text"])
