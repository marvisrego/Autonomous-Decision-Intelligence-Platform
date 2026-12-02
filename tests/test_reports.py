from aegis.reports import html_report


def test_only_judge_accepted_briefings_are_exported_and_model_text_is_escaped():
    run = {
        "question": "Explain revenue",
        "status": "completed",
        "execution_type": "real_provider",
        "result": {
            "results": {},
            "report": {
                "claims": [
                    {
                        "task_id": "research",
                        "text": "<script>alert('untrusted')</script>",
                        "citation_chunk_ids": ["source"],
                    }
                ],
                "limitations": ["Fictional source."],
            },
            "judge": {"decision": "PASS"},
        },
    }
    accepted = html_report(run)
    assert "Validated analyst briefing" in accepted and "&lt;script&gt;" in accepted
    assert "<script>" not in accepted
    run["result"]["judge"]["decision"] = "FAIL"
    rejected = html_report(run)
    assert "Validated analyst briefing" not in rejected and "alert" not in rejected
