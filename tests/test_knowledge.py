from contextlib import contextmanager
from uuid import uuid4

import httpx
import pytest
from aegis import knowledge
from aegis.config import Settings
from aegis.knowledge import Knowledge, checksum, corpus, index_namespace, point_id, sparse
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


def test_vector_ids_separate_corpus_and_model_versions_from_canonical_chunks():
    cid = str(uuid4())
    first = index_namespace("corpus-one", "model-one")
    changed_corpus = index_namespace("corpus-two", "model-one")
    changed_model = index_namespace("corpus-one", "model-two")
    assert first == index_namespace("corpus-one", "model-one")
    assert len({point_id(ns, cid) for ns in [first, changed_corpus, changed_model]}) == 3
    assert point_id(first, cid) != cid
    assert point_id(first, cid) == point_id(first, cid)
    assert point_id("aegis-knowledge-legacy", cid) == cid


def test_reindexing_is_idempotent_and_preserves_other_corpus_and_model_points(
    monkeypatch, tmp_path
):
    config = settings()
    source = tmp_path / "knowledge"
    source.mkdir()
    (source / "first.md").write_text("# Revenue\nRefunds reduce revenue.", encoding="utf-8")
    (source / "second.md").write_text("# Customers\nRisk is a prediction.", encoding="utf-8")
    client = QdrantClient(":memory:")
    client.create_collection(
        "test",
        vectors_config={"dense": models.VectorParams(size=2048, distance=models.Distance.COSINE)},
        sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    # Keep the in-memory collection across independently constructed indexers.
    monkeypatch.setattr(client, "close", lambda: None)
    monkeypatch.setattr(client, "create_payload_index", lambda *args, **kwargs: None)
    monkeypatch.setattr(Knowledge, "client", lambda _: client)

    class Connection:
        def execute(self, *args):
            pass

    @contextmanager
    def connect(*args, **kwargs):
        yield Connection()

    calls = []

    class Provider:
        def __init__(self, *args):
            pass

        def embed(self, rid, texts, mode):
            calls.extend(texts)
            assert mode == "passage"
            return [[1.0] + [0.0] * 2047 for _ in texts]

    monkeypatch.setattr(knowledge.psycopg, "connect", connect)
    monkeypatch.setattr(knowledge, "connection", connect)
    monkeypatch.setattr(knowledge, "NvidiaRetrieval", Provider)
    first = Knowledge(config).ingest("run", "unused", source)
    assert first["new_embeddings"] == 2
    assert Knowledge(config).ingest("run", "unused", source)["new_embeddings"] == 0
    config.embedding_model = "second-embedding-model"
    second = Knowledge(config).ingest("run", "unused", source)
    (source / "first.md").write_text("# Revenue\nAn updated policy.", encoding="utf-8")
    third = Knowledge(config).ingest("run", "unused", source)
    assert len({r["namespace"] for r in [first, second, third]}) == 3
    assert len(calls) == 6
    assert client.count("test", exact=True).count == 6
    # The unchanged customer chunk is present in each independent namespace.
    for result in [first, second, third]:
        assert (
            client.count(
                "test",
                count_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="namespace", match=models.MatchValue(value=result["namespace"])
                        )
                    ]
                ),
                exact=True,
            ).count
            == 2
        )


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


@pytest.mark.parametrize("tamper", [False, True, "chunk", "model", "point"])
@pytest.mark.parametrize("versioned", [False, True])
def test_hybrid_search_filters_namespace_and_checks_canonical_citations(
    monkeypatch, tamper, versioned
):
    config = settings()
    client = QdrantClient(":memory:")
    client.create_collection(
        "test",
        vectors_config={"dense": models.VectorParams(size=2048, distance=models.Distance.COSINE)},
        sparse_vectors_config={"bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)},
    )
    cid = str(uuid4())
    namespace = index_namespace("corpus-one", config.embedding_model) if versioned else "active"
    text = "Revenue refunds reduce sales on the refund date."
    vector = [1.0] + [0.0] * 2047
    client.upsert(
        "test",
        [
            models.PointStruct(
                id=str(uuid4()) if tamper == "point" else point_id(namespace, cid),
                vector={"dense": vector, "bm25": sparse(text, 10)},
                payload={
                    "namespace": namespace,
                    "chunk_id": str(uuid4()) if tamper == "chunk" else cid,
                    "embedding_model": "wrong-model"
                    if tamper == "model"
                    else config.embedding_model,
                    "checksum": "tampered" if tamper is True else checksum(text),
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
                "namespace": namespace,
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
