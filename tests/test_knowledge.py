from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from aegis import knowledge
from aegis.config import Settings
from aegis.knowledge import Knowledge, checksum, corpus, sparse
from aegis.provider_usage import ProviderError
from aegis.retrieval_provider import NvidiaRetrieval
from qdrant_client import QdrantClient, models


class Usage:
    def __init__(self):
        self.calls = []
        self.finished = []

    def reserve(self, *args):
        self.calls.append(args)
        return str(len(self.calls))

    def finish(self, *args):
        self.finished.append(args)


def settings():
    return Settings(
        _env_file=None,
        nvidia_api_key="test-sentinel",
        embedding_model="test-embedding",
        reranking_model="test-reranker",
        nvidia_embedding_url="https://integrate.api.nvidia.com/v1/embeddings",
        nvidia_reranking_url="https://ai.api.nvidia.com/v1/retrieval/test-reranker/reranking",
        qdrant_url="https://test.invalid",
        qdrant_collection="test",
    )


def test_corpus_is_deterministic_and_excludes_adjacent_evaluator_files(tmp_path):
    source = tmp_path / "knowledge"
    source.mkdir()
    (source / "policy.md").write_text(
        "# Policy\nRefunds occur on the refund date.", encoding="utf-8"
    )
    (tmp_path / "hidden-oracle.json").write_text('{"cause":"evaluator-only"}', encoding="utf-8")
    first = corpus(source)
    assert first == corpus(source)
    assert len(first[1]) == len(first[2]) == 1
    assert "evaluator-only" not in str(first)
    (source / "policy.md").write_text("# Policy\nA new version.", encoding="utf-8")
    changed = corpus(source)
    assert first[0] != changed[0] and first[1][0]["document_id"] != changed[1][0]["document_id"]


def test_sparse_tokens_are_stable_unicode_aware_and_length_normalized():
    assert sparse("Revenue REFUNDS دبي") == sparse("revenue refunds دبي")
    query = sparse("revenue revenue")
    assert query.values == [1.0]
    assert (
        sparse("revenue revenue", average_length=10).values[0]
        > sparse("revenue revenue", average_length=1).values[0]
    )
    with pytest.raises(ValueError, match="NO_TOKENS"):
        sparse("!!!")


def test_embedding_uses_passage_mode_and_reorders_batch_indices():
    usage = Usage()
    vectors = [[1.0] + [0.0] * 2047, [0.0, 1.0] + [0.0] * 2046]

    def serve(request):
        import json

        body = json.loads(request.content)
        assert body["input_type"] == "passage" and body["truncate"] == "NONE"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": vectors[1]},
                    {"index": 0, "embedding": vectors[0]},
                ],
                "usage": {"total_tokens": 20},
            },
        )

    result = NvidiaRetrieval(settings(), usage, httpx.MockTransport(serve)).embed(
        "run", ["first", "second"], "passage"
    )
    assert result == vectors and usage.calls[0][2] == "embedding"
    assert usage.finished[-1][1:] == ("completed", 20)


@pytest.mark.parametrize(
    "vector", [[1.0] * 1024, [0.0] * 2048, [True] * 2048, [float("nan")] * 2048]
)
def test_invalid_embedding_vectors_are_rejected(vector):
    # NaN is deliberately encoded as raw JSON to exercise response validation.
    import json

    transport = httpx.MockTransport(
        lambda _: httpx.Response(
            200, content=json.dumps({"data": [{"index": 0, "embedding": vector}]})
        )
    )
    with pytest.raises(ProviderError, match="VECTOR_INVALID"):
        NvidiaRetrieval(settings(), Usage(), transport).embed("run", ["test"], "query")


def test_embedding_endpoint_is_checked_before_reserving_or_sending_key():
    config = settings()
    config.nvidia_embedding_url = "https://untrusted.invalid/embeddings"
    usage = Usage()
    with pytest.raises(ProviderError, match="ENDPOINT_INVALID"):
        NvidiaRetrieval(config, usage).embed("run", ["text"], "query")
    assert not usage.calls


@pytest.mark.parametrize(
    "rankings",
    [
        [{"index": 0, "logit": 2.0}, {"index": 0, "logit": 1.0}],
        [{"index": 0, "logit": 2.0}],
        [{"index": 0, "logit": "bad"}, {"index": 1, "logit": 1.0}],
    ],
)
def test_reranking_rejects_missing_duplicate_or_nonfinite_indices(rankings):
    provider = NvidiaRetrieval(
        settings(),
        Usage(),
        httpx.MockTransport(lambda _: httpx.Response(200, json={"rankings": rankings})),
    )
    with pytest.raises(ProviderError, match="OUTPUT_INVALID"):
        provider.rerank("run", "query", ["first", "second"])


@pytest.mark.parametrize("tamper", [False, True])
def test_hybrid_search_filters_namespace_and_checks_canonical_citations(monkeypatch, tamper):
    config = settings()
    client = QdrantClient(":memory:")
    client.create_collection(
        "test",
        vectors_config={"dense": models.VectorParams(size=2048, distance=models.Distance.COSINE)},
        sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    cid = str(uuid4())
    text = "Revenue refunds reduce sales on the refund date."
    vector = [1.0] + [0.0] * 2047
    client.upsert(
        "test",
        [
            models.PointStruct(
                id=cid,
                vector={"dense": vector, "bm25": sparse(text, 10)},
                payload={
                    "namespace": "active",
                    "checksum": "tampered" if tamper else checksum(text),
                },
            ),
            models.PointStruct(
                id=str(uuid4()),
                vector={"dense": vector, "bm25": sparse("revenue refunds", 10)},
                payload={"namespace": "another-owner", "checksum": "wrong"},
            ),
        ],
    )
    row = {
        "chunk_id": cid,
        "document_id": str(uuid4()),
        "document_version": 1,
        "title": "Revenue policy",
        "text": text,
        "checksum": checksum(text),
    }

    class Result:
        def fetchone(self):
            return {
                "namespace": "active",
                "embedding_model": config.embedding_model,
                "dimensions": 2048,
            }

        def fetchall(self):
            return [row]

    class Connection:
        def execute(self, *args):
            return Result()

    @contextmanager
    def connect(_):
        yield Connection()

    class Provider:
        def __init__(self, *args):
            pass

        def embed(self, *args):
            return [vector]

        def rerank(self, rid, query, passages):
            assert passages == [text]
            return [(0, 2.0)]

    monkeypatch.setattr(knowledge, "connection", connect)
    monkeypatch.setattr(knowledge, "NvidiaRetrieval", Provider)
    monkeypatch.setattr(Knowledge, "client", lambda _: client)
    if tamper:
        with pytest.raises(ValueError, match="CITATION_INTEGRITY_FAILED"):
            Knowledge(config).search("run", "revenue refunds")
    else:
        result = Knowledge(config).search("run", "revenue refunds")
        assert result["citations"][0]["chunk_id"] == cid
        assert result["retrieval"] == "dense_bm25_rrf_nvidia_rerank"
        assert all(result["checks"].values())
