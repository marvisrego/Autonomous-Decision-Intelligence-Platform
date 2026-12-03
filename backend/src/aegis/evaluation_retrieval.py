"""Public, frozen small-corpus retrieval evaluation; never ingests or changes an index.

Prepare mode checks the local canonical corpus only. Live mode measures the actual
Knowledge.search path, with one admitted, audited run per public question. Labels
are document-level topical relevance, not answer correctness or entailment labels.
"""

import argparse
import hashlib
import json
import re
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from aegis.config import Settings
from aegis.knowledge import Knowledge, checksum, corpus
from aegis.store import Store

SUITE_VERSION = "public-knowledge-v1"
CASES = (
    (
        "revenue-date",
        "When do successful refunds reduce net revenue?",
        "NovaMart revenue metric contract",
    ),
    (
        "revenue-scope",
        "Which countries and comparison windows does the revenue diagnostic support?",
        "NovaMart revenue metric contract",
    ),
    (
        "forecast-interval",
        "What does the forecast uncertainty interval mean and is coverage guaranteed?",
        "NovaMart forecasting interpretation guide",
    ),
    (
        "forecast-test",
        "How are forecast candidates selected separately from final performance measurement?",
        "NovaMart forecasting interpretation guide",
    ),
    (
        "customer-target",
        "Does an inactivity prediction mean a customer has permanently left?",
        "NovaMart customer inactivity and retention guide",
    ),
    (
        "customer-value",
        "Is risk times historical monetary value expected incremental retention profit?",
        "NovaMart customer inactivity and retention guide",
    ),
    (
        "policy-outage",
        "What happens to independent numerical evidence if optional document retrieval fails?",
        "NovaMart evidence and recommendation policy",
    ),
    (
        "policy-guard",
        "Can an LLM overrule database permissions or failed hard numerical checks?",
        "NovaMart evidence and recommendation policy",
    ),
)


def prepare(root: Path = Path("knowledge"), case_ids: list[str] | None = None) -> dict:
    digest, documents, chunks = corpus(root)
    by_title = {d["title"]: d for d in documents}
    if len(by_title) != len(documents) or any(title not in by_title for _, _, title in CASES):
        raise ValueError("RETRIEVAL_EVALUATION_CANONICAL_DOCUMENT_MISSING")
    if case_ids is not None and (not case_ids or set(case_ids) - {c[0] for c in CASES}):
        raise ValueError("RETRIEVAL_EVALUATION_UNKNOWN_CASE")
    selected = [c for c in CASES if case_ids is None or c[0] in case_ids]
    revision = (
        subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False
        ).stdout.strip()
        or None
    )
    return {
        "suite_version": SUITE_VERSION,
        "execution_type": "offline_preparation",
        "created_at": datetime.now(UTC).isoformat(),
        "corpus_checksum": digest,
        "document_count": len(documents),
        "chunk_count": len(chunks),
        "case_count": len(selected),
        "git_revision": revision,
        "evaluator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "lockfile_sha256": {
            str(path): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(Path("requirements").glob("*.lock"))
        },
        "frozen_questions_sha256": checksum(json.dumps(CASES)),
        "cases": [
            {
                "case_id": cid,
                "question": question,
                "relevant_document_ids": [by_title[title]["document_id"]],
            }
            for cid, question, title in selected
        ],
        "metrics": None,
        "limitations": [
            "Eight public questions over four fictional documents; no large-corpus generalization.",
            "Labels measure document-level topical relevance, not answer entailment or correctness.",
            "Preparation performs no retrieval or provider calls and measures no retrieval accuracy.",
            "Live retrieval uses the existing active index; no reindexing or corpus uploads occur.",
        ],
    }


def score(result: dict, relevant_ids: list[str], chunks: list[dict], documents: list[dict]) -> dict:
    """Validate every citation against local canonical identity/text before scoring."""
    canonical = {c["chunk_id"]: c for c in chunks}
    titles = {d["document_id"]: d["title"] for d in documents}
    citations = result.get("citations")
    if not isinstance(citations, list) or not citations:
        raise ValueError("RETRIEVAL_EVALUATION_EMPTY_CITATIONS")
    if len(citations) > 4:
        raise ValueError("RETRIEVAL_EVALUATION_CITATION_LIMIT")
    seen = set()
    for citation in citations:
        if not isinstance(citation, dict):
            raise ValueError("RETRIEVAL_EVALUATION_CITATION_INTEGRITY")
        chunk = canonical.get(citation.get("chunk_id"))
        if (
            chunk is None
            or chunk["chunk_id"] in seen
            or citation.get("document_id") != chunk["document_id"]
            or citation.get("version") != chunk["document_version"]
            or citation.get("title") != titles[chunk["document_id"]]
            or citation.get("text") != chunk["text"]
            or citation.get("checksum") != chunk["checksum"]
            or checksum(citation["text"]) != chunk["checksum"]
        ):
            raise ValueError("RETRIEVAL_EVALUATION_CITATION_INTEGRITY")
        seen.add(chunk["chunk_id"])
    relevant = set(relevant_ids)
    flags = [c["document_id"] in relevant for c in citations]
    found = {c["document_id"] for c in citations} & relevant
    first = next((i + 1 for i, flag in enumerate(flags) if flag), None)
    return {
        "citation_integrity": True,
        "citation_count": len(citations),
        "precision_at_4": sum(flags) / 4,
        "precision_returned": sum(flags) / len(citations),
        "document_recall_at_4": len(found) / len(relevant),
        "hit_at_1": int(flags[0]),
        "reciprocal_rank_at_4": 1 / first if first else 0.0,
        "chunk_ids": [c["chunk_id"] for c in citations],
        "document_ids": [c["document_id"] for c in citations],
    }


def evaluate(
    search: Callable[[str], dict], root: Path = Path("knowledge"), case_ids: list[str] | None = None
) -> dict:
    """Run an injected search implementation; caller explicitly labels its execution type."""
    report = prepare(root, case_ids)
    _, documents, chunks = corpus(root)
    rows = []
    for case in report["cases"]:
        started = perf_counter()
        row = dict(case)
        try:
            result = search(case["question"])
            row.update(score(result, case["relevant_document_ids"], chunks, documents))
            row["namespace"] = result.get("namespace")
            row["status"] = "completed"
        except Exception as error:
            # Raw upstream/database exception strings may contain credentials.
            code = str(error)
            row.update(
                status="failed",
                error_type=type(error).__name__,
                error_code=code
                if re.fullmatch(r"[A-Z][A-Z0-9_]{1,100}", code)
                else "RETRIEVAL_EVALUATION_SEARCH_FAILED",
            )
        row["latency_seconds"] = perf_counter() - started
        rows.append(row)
    success = [r for r in rows if r["status"] == "completed"]
    metrics = {
        name: sum(r.get(name, 0) for r in rows) / len(rows)
        for name in ("precision_at_4", "document_recall_at_4", "hit_at_1", "reciprocal_rank_at_4")
    }
    metrics.update(attempted=len(rows), completed=len(success), failed=len(rows) - len(success))
    report.update(
        execution_type="injected_search_evaluation",
        cases=rows,
        metrics=metrics,
        metric_denominator="All attempted cases in this selected subset; failed retrievals contribute zero relevance credit.",
        integrity_denominator="Completed cases have all returned citations independently checked; failed cases are retained, never scored as valid citations.",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Explicitly call configured embedding/Qdrant/PostgreSQL/reranker; writes run/usage records only",
    )
    parser.add_argument("--profile", choices=["local", "cloud"], default="cloud")
    parser.add_argument("--dataset-version", help="Required for live admitted run records")
    parser.add_argument(
        "--case-id",
        action="append",
        choices=[c[0] for c in CASES],
        help="Repeat to select cases; default is all eight",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(
            "Use a new output filename; prior evaluation evidence is never overwritten"
        )
    if args.live:
        if not args.dataset_version:
            parser.error("--dataset-version is required with --live")
        settings = Settings.from_profile(args.profile)
        settings.execution_mode = "real_provider"
        store = Store(settings)
        runs = []
        _, documents, chunks = corpus()
        relevant = {
            case["question"]: case["relevant_document_ids"]
            for case in prepare(case_ids=args.case_id)["cases"]
        }

        def search(question: str) -> dict:
            rid = store.create("retrieval-evaluation", question, args.dataset_version, "none")
            runs.append(rid)
            try:
                store.status(rid, "running")
                result = Knowledge(settings).search(rid, question)
                score(result, relevant[question], chunks, documents)
            except Exception:
                store.status(rid, "failed", error="RETRIEVAL_EVALUATION_SEARCH_FAILED")
                raise
            store.status(rid, "completed", result=result)
            return result

        report = evaluate(search, case_ids=args.case_id)
        report.update(
            execution_type="real_provider",
            run_ids=runs,
            profile=args.profile,
            embedding_model=settings.embedding_model,
            reranking_model=settings.reranking_model,
        )
    else:
        report = prepare(case_ids=args.case_id)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"execution_type": report["execution_type"], "metrics": report["metrics"]}))


if __name__ == "__main__":
    main()
