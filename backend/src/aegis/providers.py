"""Mock orchestration is explicit; real mode never silently becomes a mock."""

import re

from aegis.contracts import Plan, Task


class ClarificationRequired(ValueError):
    pass


class MockPlanner:
    execution_type = "mock"

    def plan(self, question: str) -> Plan:
        text = question.lower()
        if any(word in text for word in ["delete ", "drop table", "password", "fraud", "upload"]):
            raise ClarificationRequired(
                "This request is outside the supported read-only analytical scope"
            )
        tasks = []
        if any(word in text for word in ["revenue", "sales", "declin", "diagnos", "performance"]):
            tasks.append(Task(task_id="revenue", capability="revenue"))
        if any(word in text for word in ["forecast", "predict sales", "next quarter", "demand"]):
            tasks.append(Task(task_id="forecast", capability="forecast"))
        if any(
            word in text for word in ["customer", "retention", "inactive", "inactivity", "churn"]
        ):
            tasks.append(Task(task_id="customers", capability="customers"))
        if any(word in text for word in ["policy", "policies", "knowledge"]):
            tasks.append(Task(task_id="research", capability="research", mandatory=False))
        if not tasks:
            raise ClarificationRequired(
                "Ask about revenue changes, a 30/60/90-day forecast, or customer inactivity"
            )
        horizon_match = re.search(r"\b(30|60|90)\s*(?:-\s*)?days?\b", text)
        country = None
        for code, terms in [
            ("AE", ["uae", "united arab emirates"]),
            ("SA", ["saudi", "ksa"]),
            ("GB", ["uk", "united kingdom", "britain"]),
        ]:
            if any(re.search(r"\b" + re.escape(term) + r"\b", text) for term in terms):
                if country:
                    raise ClarificationRequired("Choose one country or ask for all countries")
                country = code
        # Explicitly disclose that this planner uses bounded deterministic routing.
        return Plan.model_validate(
            {
                "tasks": tasks,
                "horizon": int(horizon_match.group(1)) if horizon_match else 90,
                "country": country,
            }
        )
