"""Offline evaluator checks and actual Knowledge.search failure-path regression tests."""

from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace

import pytest
from aegis import knowledge
from aegis.config import Settings
from aegis.evaluation_retrieval import CASES, evaluate, prepare, score
from aegis.knowledge import Knowledge, corpus, point_id
from aegis.provider_usage import ProviderError


def citation(chunk, documents):
    return {
        **chunk,
        "version": chunk["document_version"],
        "title": next(d["title"] for d in documents if d["document_id"] == chunk["document_id"]),
    }


def test_preparation_is_repeatable_and_makes_no_provider_calls(monkeypatch):
    monkeypatch.setattr(
        Knowledge, "search", lambda *args: pytest.fail("No live calls in preparation")
    )
    result = prepare()
    repeated = prepare()
    assert result["cases"] == repeated["cases"]
    assert result["corpus_checksum"] == repeated["corpus_checksum"]
    assert result["metrics"] is None
    assert result["execution_type"] == "offline_preparation"
    assert result["case_count"] == 8


def test_cli_refuses_to_overwrite_evidence_before_live_calls(monkeypatch, tmp_path):
    from aegis import evaluation_retrieval

    output = tmp_path / "existing.json"
    output.write_text("preserved", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["evaluation_retrieval", "--live", "--output", str(output)])
    monkeypatch.setattr(
        evaluation_retrieval.Settings,
        "from_profile",
        lambda *_: pytest.fail("Unexpected live setup"),
    )
    with pytest.raises(SystemExit, match="never overwritten"):
        evaluation_retrieval.main()
    assert output.read_text(encoding="utf-8") == "preserved"


def test_missing_canonical_document_rejects_evaluation(tmp_path):
    (tmp_path / "other.md").write_text("# Unrelated\nNo benchmark knowledge.", encoding="utf-8")
    with pytest.raises(ValueError, match="CANONICAL_DOCUMENT_MISSING"):
        prepare(tmp_path)


def test_document_relevance_uses_returned_rank_and_fixed_denominator():
    _, documents, chunks = corpus()
    wanted = documents[0]["document_id"]
    yes = next(c for c in chunks if c["document_id"] == wanted)
    no = next(c for c in chunks if c["document_id"] != wanted)
    result = score(
        {"citations": [citation(no, documents), citation(yes, documents)]},
        [wanted],
        chunks,
        documents,
    )
    assert result["precision_at_4"] == 0.25
    assert result["precision_returned"] == 0.5
    assert result["reciprocal_rank_at_4"] == 0.5
    assert result["document_recall_at_4"] == 1
    assert result["hit_at_1"] == 0


@pytest.mark.parametrize(
    "field", ["document_id", "version", "title", "text", "checksum", "chunk_id"]
)
def test_evaluator_independently_rejects_tampered_citation(field):
    _, documents, chunks = corpus()
    changed = citation(chunks[0], documents)
    changed[field] = "tampered"
    with pytest.raises(ValueError, match="CITATION_INTEGRITY"):
        score({"citations": [changed]}, [documents[0]["document_id"]], chunks, documents)


def test_empty_and_duplicate_citations_are_not_valid_evidence():
    _, documents, chunks = corpus()
    with pytest.raises(ValueError, match="EMPTY_CITATIONS"):
        score({"citations": []}, [documents[0]["document_id"]], chunks, documents)
    item = citation(chunks[0], documents)
    with pytest.raises(ValueError, match="CITATION_INTEGRITY"):
        score({"citations": [item, item]}, [documents[0]["document_id"]], chunks, documents)


def test_evaluation_preserves_failures_and_scrubs_upstream_secrets():
    def fail(question):
        raise RuntimeError("postgres://password@secret-host")

    report = evaluate(fail)
    assert report["metrics"]["failed"] == len(CASES)
    assert report["metrics"]["document_recall_at_4"] == 0
    assert "password" not in str(report) and "secret-host" not in str(report)
    assert all(c["error_type"] == "RuntimeError" for c in report["cases"])


@pytest.mark.parametrize("fault", ["embedding", "qdrant", "rerank", "empty", "missing", "tampered"])
def test_real_search_path_rejects_outages_empty_and_invalid_canonical(monkeypatch, fault):
    _, documents, chunks = corpus()
    canonical = deepcopy(chunks[0])
    canonical["title"] = documents[0]["title"]
    namespace = "legacy-evaluation-index"
    config = Settings(_env_file=None, embedding_model="test")
    calls = []

    class Result:
        def fetchone(self):
            return {"namespace": namespace, "embedding_model": "test", "dimensions": 2048}

        def fetchall(self):
            if fault == "missing":
                return []
            if fault == "tampered":
                canonical["text"] += " altered"
            return [canonical]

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
            calls.append("embedding")
            if fault == "embedding":
                raise ProviderError("PROVIDER_UNAVAILABLE")
            return [[1.0] + [0.0] * 2047]

        def rerank(self, *args):
            calls.append("rerank")
            if fault == "rerank":
                raise ProviderError("PROVIDER_UNAVAILABLE")
            return [(0, 1.0)]

    class Client:
        def query_points(self, *args, **kwargs):
            if fault == "qdrant":
                raise TimeoutError("private upstream detail")
            hits = (
                []
                if fault == "empty"
                else [
                    SimpleNamespace(
                        id=point_id(namespace, canonical["chunk_id"]),
                        payload={
                            "namespace": namespace,
                            "embedding_model": "test",
                            "chunk_id": canonical["chunk_id"],
                            "checksum": canonical["checksum"],
                        },
                    )
                ]
            )
            return SimpleNamespace(points=hits)

        def close(self):
            calls.append("closed")

    monkeypatch.setattr(knowledge, "connection", connect)
    monkeypatch.setattr(knowledge, "NvidiaRetrieval", Provider)
    monkeypatch.setattr(Knowledge, "client", lambda _: Client())
    expected = {
        "embedding": "PROVIDER_UNAVAILABLE",
        "rerank": "PROVIDER_UNAVAILABLE",
        "qdrant": "private upstream detail",
        "empty": "KNOWLEDGE_NO_MATCHES",
        "missing": "KNOWLEDGE_CITATION_INTEGRITY_FAILED",
        "tampered": "KNOWLEDGE_CITATION_INTEGRITY_FAILED",
    }[fault]
    with pytest.raises((ProviderError, TimeoutError, ValueError), match=expected):
        Knowledge(config).search("offline-test", "refunds")
    if fault != "embedding":
        assert "closed" in calls
    if fault in {"empty", "missing", "tampered", "qdrant"}:
        assert "rerank" not in calls
