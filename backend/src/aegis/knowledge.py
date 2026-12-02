"""Versioned canonical text in PostgreSQL, namespaced dense/BM25 retrieval in Qdrant."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import psycopg
from qdrant_client import QdrantClient, models

from aegis.config import Settings
from aegis.database import connection
from aegis.provider_usage import ProviderUsage
from aegis.retrieval_provider import NvidiaRetrieval


def checksum(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def index_namespace(corpus_checksum: str, embedding_model: str) -> str:
    identity = json.dumps([corpus_checksum, embedding_model, 2048], separators=(",", ":"))
    return "aegis-knowledge-v2-" + checksum(identity)


def point_id(namespace: str, chunk_id: str) -> str:
    # Canonical chunk IDs identify source text; vector IDs identify one index's
    # representation of that text. Existing legacy indexes remain readable.
    if not namespace.startswith("aegis-knowledge-v2-"):
        return chunk_id
    return str(uuid5(NAMESPACE_URL, "aegis/vector/" + namespace + "/" + chunk_id))


def corpus(root: Path = Path("knowledge")) -> tuple[str, list[dict], list[dict]]:
    documents: list[dict] = []
    chunks: list[dict] = []
    paths = sorted(root.glob("*.md"))
    if not 1 <= len(paths) <= 20:
        raise ValueError("KNOWLEDGE_CORPUS_LIMIT")
    for path in paths:
        text = path.read_text(encoding="utf-8").strip()
        if not text or len(text.encode()) > 8000:
            raise ValueError("KNOWLEDGE_DOCUMENT_LIMIT")
        digest = checksum(text)
        did = str(uuid5(NAMESPACE_URL, "aegis/knowledge/" + path.name + "/" + digest))
        documents.append(
            {
                "document_id": did,
                "version": 1,
                "title": text.splitlines()[0].lstrip("# "),
                "text": text,
                "checksum": digest,
            }
        )
        # Bounded text chunks preserve headings. This reads only the explicit
        # knowledge directory, never evaluation fixtures or arbitrary repo files.
        pieces = [text[i : i + 900] for i in range(0, len(text), 900)]
        for ordinal, piece in enumerate(pieces):
            chunk_text = documents[-1]["title"] + "\n" + piece
            chunk_digest = checksum(chunk_text)
            chunks.append(
                {
                    "chunk_id": str(uuid5(NAMESPACE_URL, did + "/" + str(ordinal))),
                    "document_id": did,
                    "document_version": 1,
                    "ordinal": ordinal,
                    "text": chunk_text,
                    "checksum": chunk_digest,
                }
            )
    digest = checksum(json.dumps([(d["document_id"], d["checksum"]) for d in documents]))
    return digest, documents, chunks


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold(), flags=re.UNICODE)


def sparse(text: str, average_length: float | None = None) -> models.SparseVector:
    words = tokens(text)
    if not words:
        raise ValueError("KNOWLEDGE_QUERY_HAS_NO_TOKENS")
    values: dict[int, float] = {}
    for word, count in Counter(words).items():
        index = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=4).digest(), "little")
        # BM25 document TF/length component; Qdrant supplies collection IDF.
        value = (
            count * 2.2 / (count + 1.2 * (0.25 + 0.75 * len(words) / average_length))
            if average_length
            else 1.0
        )
        values[index] = values.get(index, 0.0) + value
    indices = sorted(values)
    return models.SparseVector(indices=indices, values=[values[i] for i in indices])


class Knowledge:
    def __init__(self, settings: Settings):
        self.settings = settings

    def client(self) -> QdrantClient:
        if (
            not self.settings.qdrant_url.startswith("https://")
            or not self.settings.qdrant_collection
        ):
            raise ValueError("QDRANT_NOT_CONFIGURED")
        return QdrantClient(
            url=self.settings.qdrant_url,
            api_key=self.settings.qdrant_api_key.get_secret_value(),
            timeout=20,
        )

    def validate_collection(self, client: QdrantClient) -> None:
        params = client.get_collection(self.settings.qdrant_collection).config.params
        if (
            not isinstance(params.vectors, dict)
            or "dense" not in params.vectors
            or params.vectors["dense"].size != 2048
            or params.vectors["dense"].distance != models.Distance.COSINE
        ):
            raise ValueError("QDRANT_DENSE_SCHEMA_MISMATCH")
        if (
            not params.sparse_vectors
            or "bm25" not in params.sparse_vectors
            or params.sparse_vectors["bm25"].modifier != models.Modifier.IDF
        ):
            raise ValueError("QDRANT_SPARSE_SCHEMA_MISMATCH")

    def ingest(self, rid: str, admin_url: str, root: Path = Path("knowledge")) -> dict:
        digest, documents, chunks = corpus(root)
        namespace = index_namespace(digest, self.settings.embedding_model)
        client = self.client()
        try:
            self.validate_collection(client)
            with psycopg.connect(admin_url, connect_timeout=10, sslmode="require") as conn:
                for doc in documents:
                    conn.execute(
                        "INSERT INTO knowledge.documents(document_id,version,title,text,checksum,synthetic) VALUES(%s,%s,%s,%s,%s,true) ON CONFLICT(document_id,version) DO NOTHING",
                        tuple(
                            doc[k] for k in ["document_id", "version", "title", "text", "checksum"]
                        ),
                    )
                for chunk in chunks:
                    conn.execute(
                        "INSERT INTO knowledge.chunks(chunk_id,document_id,document_version,ordinal,text,checksum) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(chunk_id) DO NOTHING",
                        tuple(
                            chunk[k]
                            for k in [
                                "chunk_id",
                                "document_id",
                                "document_version",
                                "ordinal",
                                "text",
                                "checksum",
                            ]
                        ),
                    )
            # Filter indexes support Qdrant Cloud strict mode. No collection,
            # existing vectors or unrelated payloads are recreated/deleted.
            client.create_payload_index(
                self.settings.qdrant_collection,
                "namespace",
                models.PayloadSchemaType.KEYWORD,
                wait=True,
            )
            indexed = client.retrieve(
                self.settings.qdrant_collection,
                [point_id(namespace, c["chunk_id"]) for c in chunks],
                with_payload=True,
                with_vectors=False,
            )
            present = {str(p.id): p.payload for p in indexed}
            missing = []
            for chunk in chunks:
                existing = present.get(point_id(namespace, chunk["chunk_id"]))
                if existing is not None:
                    if (
                        existing.get("namespace") != namespace
                        or existing.get("chunk_id") != chunk["chunk_id"]
                        or existing.get("checksum") != chunk["checksum"]
                        or existing.get("embedding_model") != self.settings.embedding_model
                    ):
                        raise ValueError("QDRANT_POINT_COLLISION")
                else:
                    missing.append(chunk)
            average = sum(len(tokens(c["text"])) for c in chunks) / len(chunks)
            provider = NvidiaRetrieval(self.settings, ProviderUsage(self.settings))
            for start in range(0, len(missing), 8):
                batch = missing[start : start + 8]
                dense = provider.embed(rid, [c["text"] for c in batch], "passage")
                client.upsert(
                    self.settings.qdrant_collection,
                    points=[
                        models.PointStruct(
                            id=point_id(namespace, chunk["chunk_id"]),
                            vector={"dense": vector, "bm25": sparse(chunk["text"], average)},
                            payload={
                                "namespace": namespace,
                                "chunk_id": chunk["chunk_id"],
                                "checksum": chunk["checksum"],
                                "embedding_model": self.settings.embedding_model,
                            },
                        )
                        for chunk, vector in zip(batch, dense, strict=True)
                    ],
                    wait=True,
                )
            count = client.count(
                self.settings.qdrant_collection,
                count_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="namespace", match=models.MatchValue(value=namespace)
                        )
                    ]
                ),
                exact=True,
            ).count
            if count != len(chunks):
                raise ValueError("QDRANT_UPLOAD_COUNT_MISMATCH")
            with connection(self.settings) as conn:
                conn.execute(
                    "INSERT INTO app.knowledge_indexes(namespace,corpus_checksum,embedding_model,dimensions,chunk_count) VALUES(%s,%s,%s,2048,%s) ON CONFLICT(namespace) DO UPDATE SET updated_at=now()",
                    (namespace, digest, self.settings.embedding_model, len(chunks)),
                )
            return {
                "namespace": namespace,
                "documents": len(documents),
                "chunks": len(chunks),
                "new_embeddings": len(missing),
                "corpus_checksum": digest,
            }
        finally:
            client.close()

    def search(self, rid: str, query: str) -> dict:
        if not 1 <= len(query) <= 2000:
            raise ValueError("KNOWLEDGE_QUERY_LIMIT")
        with connection(self.settings) as conn:
            index = conn.execute(
                "SELECT * FROM app.knowledge_indexes WHERE embedding_model=%s AND dimensions=2048 ORDER BY updated_at DESC LIMIT 1",
                (self.settings.embedding_model,),
            ).fetchone()
        if (
            not index
            or index["embedding_model"] != self.settings.embedding_model
            or index["dimensions"] != 2048
        ):
            raise ValueError("KNOWLEDGE_INDEX_NOT_READY")
        provider = NvidiaRetrieval(self.settings, ProviderUsage(self.settings))
        vector = provider.embed(rid, [query], "query")[0]
        client = self.client()
        try:
            scope = models.Filter(
                must=[
                    models.FieldCondition(
                        key="namespace", match=models.MatchValue(value=index["namespace"])
                    )
                ]
            )
            hits = client.query_points(
                self.settings.qdrant_collection,
                prefetch=[
                    models.Prefetch(query=vector, using="dense", filter=scope, limit=8),
                    models.Prefetch(query=sparse(query), using="bm25", filter=scope, limit=8),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                query_filter=scope,
                limit=8,
                with_payload=True,
            ).points
        finally:
            client.close()
        if not hits:
            raise ValueError("KNOWLEDGE_NO_MATCHES")
        ids = []
        for hit in hits:
            payload = hit.payload or {}
            cid = payload.get("chunk_id")
            if (
                not isinstance(cid, str)
                or payload.get("namespace") != index["namespace"]
                or payload.get("embedding_model") != index["embedding_model"]
                or str(hit.id) != point_id(index["namespace"], cid)
            ):
                raise ValueError("KNOWLEDGE_CITATION_INTEGRITY_FAILED")
            try:
                UUID(cid)
            except ValueError:
                raise ValueError("KNOWLEDGE_CITATION_INTEGRITY_FAILED") from None
            ids.append(cid)
        with connection(self.settings) as conn:
            rows = conn.execute(
                "SELECT c.*,d.title FROM knowledge.chunks c JOIN knowledge.documents d ON d.document_id=c.document_id AND d.version=c.document_version WHERE c.chunk_id=ANY(%s::uuid[])",
                (ids,),
            ).fetchall()
        canonical = {str(row["chunk_id"]): row for row in rows}
        ordered = []
        for hit, cid in zip(hits, ids, strict=True):
            row = canonical.get(cid)
            if (
                not row
                or not hit.payload
                or row["checksum"] != hit.payload.get("checksum")
                or checksum(row["text"]) != row["checksum"]
            ):
                raise ValueError("KNOWLEDGE_CITATION_INTEGRITY_FAILED")
            ordered.append(row)
        reranked = provider.rerank(rid, query, [r["text"] for r in ordered])
        citations = [
            {
                "chunk_id": str(ordered[i]["chunk_id"]),
                "document_id": str(ordered[i]["document_id"]),
                "version": ordered[i]["document_version"],
                "title": ordered[i]["title"],
                "text": ordered[i]["text"],
                "checksum": ordered[i]["checksum"],
                "rerank_score": float(score),
            }
            for i, score in reranked[:4]
        ]
        return {
            "kind": "research",
            "retrieval": "dense_bm25_rrf_nvidia_rerank",
            "namespace": index["namespace"],
            "citations": citations,
            "findings": [c["text"] for c in citations],
            "checks": {"canonical_checksums_match": True, "citations_present": bool(citations)},
            "lineage": [
                {
                    "source": "knowledge.documents + knowledge.chunks",
                    "namespace": index["namespace"],
                    "chunk_ids": [c["chunk_id"] for c in citations],
                }
            ],
            "limitations": [
                "Fictional internal documents; retrieval relevance is not proof of causal effects.",
                "BM25 uses deterministic hashed lexical tokens and server-side IDF; no fuzzy matching is claimed.",
            ],
        }
