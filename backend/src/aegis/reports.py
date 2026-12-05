import csv
import html
import io
import json


def html_report(run: dict) -> str:
    result = run.get("result") or {}
    parts = [
        "<!doctype html><html lang='en'><meta charset='utf-8'><title>AegisAI report</title>",
        "<style>body{font:16px Georgia,serif;max-width:960px;margin:48px auto;padding:24px;color:#202622}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f2ed;padding:20px}h1,h2{font-family:Arial,sans-serif}p{line-height:1.6}</style>",
        "<h1>AegisAI | NovaMart analysis</h1>",
        f"<p>{html.escape(run['question'])}</p>",
        f"<p>Status: {html.escape(run['status'])}. Execution: {html.escape(run['execution_type'])}. All business data is synthetic.</p>",
    ]
    if run.get("is_example"):
        parts.append(
            "<p><strong>Recorded example.</strong> This is a previously executed synthetic-data analysis, not a newly trained or live result.</p>"
        )
    briefing = result.get("report")
    if (result.get("judge") or {}).get("decision") == "EVIDENCE_ONLY":
        parts.append(
            "<h2>Verified tool results</h2><p>The automated briefing could not be "
            "validated. The results below passed the tool checks; no unreviewed "
            "narrative or recommendations are included.</p>"
        )
    if (
        briefing
        and (result.get("judge") or {}).get("decision") == "PASS"
        and run["status"] in {"completed", "partial"}
    ):
        parts.append("<h2>Validated analyst briefing</h2>")
        for claim in briefing.get("claims", []):
            parts.append(
                "<p>"
                + html.escape(claim["text"])
                + "</p><small>Evidence task: "
                + html.escape(claim["task_id"])
                + "; citations: "
                + html.escape(", ".join(claim.get("citation_chunk_ids", [])))
                + "</small>"
            )
        parts.append("<p>" + html.escape(" ".join(briefing.get("limitations", []))) + "</p>")
    for name, value in result.get("results", {}).items():
        parts.extend(
            [
                f"<h2>{html.escape(name.title())}</h2>",
                "<pre>" + html.escape(json.dumps(value, indent=2, default=str)) + "</pre>",
            ]
        )
    parts.append(
        "<h2>Limitations and incomplete work</h2><pre>"
        + html.escape(
            json.dumps(
                {
                    "limitations": result.get("limitations", []),
                    "failures": result.get("failures", {}),
                },
                indent=2,
            )
        )
        + "</pre></html>"
    )
    return "".join(parts)


def csv_report(run: dict) -> str:
    results = (run.get("result") or {}).get("results", {})
    rows = results.get("revenue", {}).get("contributions", [])
    fields = ["country", "category", "current", "previous", "delta"]
    if not rows and results.get("customers"):
        rows = results["customers"].get("top_customers", [])
        fields = [
            "customer_id",
            "country_code",
            "recency",
            "frequency",
            "monetary",
            "inactivity_probability",
            "priority",
        ]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()
