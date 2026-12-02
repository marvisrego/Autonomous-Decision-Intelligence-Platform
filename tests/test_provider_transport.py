import json

import httpx
import pytest
from aegis import provider_probe
from aegis.config import Settings
from aegis.contracts import Plan
from aegis.nvidia import Completion, NvidiaChat, retry_delay
from aegis.provider_usage import ProviderError
from pydantic import SecretStr


class MemoryUsage:
    def __init__(self):
        self.reservations = []
        self.outcomes = {}

    def reserve(self, *args):
        self.reservations.append(args)
        return str(len(self.reservations))

    def finish(self, reservation, outcome, tokens=None):
        self.outcomes.setdefault(reservation, (outcome, tokens))


@pytest.fixture
def setup():
    settings = Settings(
        _env_file=None,
        nvidia_api_key="private-test-sentinel",
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
        classifier_model="test-classifier",
        planner_model="test-planner",
        sql_model="test-sql",
        worker_model="test-worker",
        judge_model="test-judge",
    )
    return settings, MemoryUsage()


def response(model="test-planner", content='{"tasks":[{"task_id":"r","capability":"revenue"}]}'):
    return {
        "model": model,
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {"total_tokens": 85},
    }


MESSAGES = [{"role": "user", "content": "Plan revenue analysis"}]


def test_transport_routes_roles_and_validates_json_without_storing_reasoning(setup):
    settings, usage = setup
    seen = []

    def serve(request):
        seen.append(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer private-test-sentinel"
        body = response()
        body["choices"][0]["message"]["reasoning_content"] = "private-reasoning-sentinel"
        return httpx.Response(200, json=body)

    client = NvidiaChat(settings, usage, httpx.MockTransport(serve))
    plan = client.complete_json("run", "planner", MESSAGES, Plan, reasoning=None)
    assert plan.tasks[0].capability == "revenue"
    assert seen == [
        {"model": "test-planner", "messages": MESSAGES, "max_tokens": 2048, "stream": False}
    ]
    assert usage.outcomes == {"1": ("completed", 85)}
    assert "private-reasoning-sentinel" not in repr(usage.__dict__)


@pytest.mark.parametrize(
    "role,model",
    [
        ("classifier", "test-classifier"),
        ("sql", "test-sql"),
        ("judge", "test-judge"),
        ("forecast", "test-worker"),
        ("reporting", "test-worker"),
    ],
)
def test_role_models_and_provider_default_are_explicit(setup, role, model):
    settings, usage = setup
    client = NvidiaChat(
        settings, usage, httpx.MockTransport(lambda r: httpx.Response(200, json=response(model)))
    )
    completion = client.complete("run", role, MESSAGES, reasoning=None, max_tokens=128)
    assert completion.model == model
    assert completion.reasoning_applied == "provider_default_unverified"
    assert usage.reservations[0][1:4] == ("nvidia", role, model)


@pytest.mark.parametrize("effort", ["off", "low", "high"])
def test_unverified_reasoning_never_dispatches(setup, effort):
    settings, usage = setup
    with pytest.raises(ProviderError, match="REASONING_UNVERIFIED"):
        NvidiaChat(settings, usage).complete("run", "planner", MESSAGES, reasoning=effort)
    assert not usage.reservations


def test_retries_reserve_each_attempt_and_obey_retry_after(setup):
    settings, usage = setup
    requests = []
    delays = []

    def serve(request):
        requests.append(request)
        if len(requests) < 3:
            return httpx.Response(429, headers={"retry-after": "0"}, text="secret-provider-body")
        return httpx.Response(200, json=response())

    client = NvidiaChat(settings, usage, httpx.MockTransport(serve), sleep=delays.append)
    client.complete("run", "planner", MESSAGES, reasoning=None)
    assert len(requests) == len(usage.reservations) == 3
    assert delays == [0, 0]
    assert usage.outcomes == {
        "1": ("rejected", None),
        "2": ("rejected", None),
        "3": ("completed", 85),
    }


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.DecodingError])
def test_unknown_consumption_remains_accounted_and_exceptions_are_safe(setup, error):
    settings, usage = setup

    def serve(request):
        raise error("private-test-sentinel", request=request)

    client = NvidiaChat(settings, usage, httpx.MockTransport(serve), sleep=lambda _: None)
    with pytest.raises(ProviderError, match="PROVIDER_TRANSPORT_FAILURE") as exc:
        client.complete("run", "planner", MESSAGES, reasoning=None)
    assert "private-test-sentinel" not in str(exc.value)
    assert len(usage.reservations) == 3
    assert all(outcome == ("uncertain", None) for outcome in usage.outcomes.values())


@pytest.mark.parametrize("status", [301, 400, 401, 403, 404])
def test_permanent_rejections_do_not_retry_follow_redirects_or_fallback(setup, status):
    settings, usage = setup
    client = NvidiaChat(
        settings,
        usage,
        httpx.MockTransport(
            lambda r: httpx.Response(
                status,
                headers={"location": "https://example.invalid"},
                text="private-test-sentinel",
            )
        ),
    )
    with pytest.raises(ProviderError, match="HTTP_FAILURE"):
        client.complete("run", "planner", MESSAGES, reasoning=None)
    assert len(usage.reservations) == 1


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"choices": []},
        {"choices": [None]},
        response(model="wrong-model"),
        {**response(), "usage": {"total_tokens": -1}},
        {**response(), "usage": {"total_tokens": True}},
        {
            **response(),
            "choices": [{"message": {"content": "truncated"}, "finish_reason": "length"}],
        },
        response(content=""),
    ],
)
def test_malformed_refused_or_truncated_output_is_not_accepted(setup, body):
    settings, usage = setup
    client = NvidiaChat(
        settings, usage, httpx.MockTransport(lambda r: httpx.Response(200, json=body))
    )
    with pytest.raises(ProviderError, match="RESPONSE_INVALID|OUTPUT_TRUNCATED"):
        client.complete("run", "planner", MESSAGES, reasoning=None)
    assert usage.outcomes == {"1": ("invalid_response", None)}


def test_semantically_invalid_json_does_not_trigger_paid_or_mock_fallback(setup):
    settings, usage = setup
    client = NvidiaChat(
        settings,
        usage,
        httpx.MockTransport(lambda r: httpx.Response(200, json=response(content='{"tasks":[]}'))),
    )
    with pytest.raises(ProviderError, match="STRUCTURED_OUTPUT_INVALID"):
        client.complete_json("run", "planner", MESSAGES, Plan, reasoning=None)
    assert len(usage.reservations) == 1


def test_input_output_and_response_size_are_bounded(setup):
    settings, usage = setup
    client = NvidiaChat(
        settings,
        usage,
        httpx.MockTransport(lambda r: httpx.Response(200, content=b"x" * (1024 * 1024 + 1))),
    )
    with pytest.raises(ProviderError, match="INPUT_LIMIT"):
        client.complete(
            "run", "planner", [{"role": "user", "content": "😀" * 5000}], reasoning=None
        )
    with pytest.raises(ProviderError, match="OUTPUT_LIMIT"):
        client.complete("run", "classifier", MESSAGES, reasoning=None, max_tokens=2048)
    assert not usage.reservations
    with pytest.raises(ProviderError, match="RESPONSE_TOO_LARGE"):
        client.complete("run", "planner", MESSAGES, reasoning=None)


@pytest.mark.parametrize(
    "url",
    [
        "http://integrate.api.nvidia.com/v1",
        "https://other.invalid/v1",
        "https://integrate.api.nvidia.com/v1?key=secret",
        "https://user@integrate.api.nvidia.com/v1",
    ],
)
def test_credentials_are_sent_only_to_the_expected_https_endpoint(setup, url):
    settings, usage = setup
    settings.nvidia_base_url = url
    with pytest.raises(ProviderError, match="CONFIGURATION_INVALID"):
        NvidiaChat(settings, usage).complete("run", "planner", MESSAGES, reasoning=None)
    assert not usage.reservations


def test_explicit_chat_endpoint_takes_precedence_and_uses_shared_key(setup):
    settings, usage = setup
    settings.nvidia_chat_url = "https://integrate.api.nvidia.com/v1/chat/completions"
    settings.nvidia_base_url = "https://legacy.invalid/v1"
    settings.nvidia_embedding_url = "https://embedding.invalid/v1/embeddings"
    settings.nvidia_reranking_url = "https://reranking.invalid/v1/ranking"

    def serve(request):
        assert str(request.url) == settings.nvidia_chat_url
        assert request.headers["authorization"] == "Bearer private-test-sentinel"
        return httpx.Response(200, json=response())

    NvidiaChat(settings, usage, httpx.MockTransport(serve)).complete(
        "run", "planner", MESSAGES, reasoning=None
    )
    assert len(usage.reservations) == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://integrate.api.nvidia.com/v1/embeddings",
        "https://other.invalid/v1/chat/completions",
        "https://integrate.api.nvidia.com/v1/chat/completions?key=secret",
    ],
)
def test_explicit_chat_endpoint_is_validated_before_sending_credentials(setup, url):
    settings, usage = setup
    settings.nvidia_chat_url = url
    with pytest.raises(ProviderError, match="CONFIGURATION_INVALID"):
        NvidiaChat(settings, usage).complete("run", "planner", MESSAGES, reasoning=None)
    assert not usage.reservations


def test_endpoint_settings_load_from_env_file_with_legacy_reranking_alias(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "NVIDIA_API_KEY=shared-test-key\n"
        "NVIDIA_CHAT_URL=https://integrate.api.nvidia.com/v1/chat/completions\n"
        "NVIDIA_EMBEDDING_URL=https://embedding.invalid/v1/embeddings\n"
        "RERANKING_URL=https://reranking.invalid/v1/ranking\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file)
    assert settings.nvidia_api_key.get_secret_value() == "shared-test-key"
    assert settings.chat_url == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert settings.nvidia_embedding_url == "https://embedding.invalid/v1/embeddings"
    assert settings.nvidia_reranking_url == "https://reranking.invalid/v1/ranking"


def test_hosted_super_vl_response_alias_is_scoped_to_requested_model():
    body = json.dumps(response(model="private/nvidia/nemotron-3.5-super-120b-a12b")).encode()
    completion = NvidiaChat._parse(body, "nvidia/nemotron-3.5-super-vl-120b-a12b", "probe")
    assert completion.model == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    with pytest.raises(ProviderError, match="RESPONSE_INVALID"):
        NvidiaChat._parse(body, "nvidia/nemotron-3.5-lightning-30b-a3b", "probe")


def test_openrouter_fallback_is_disabled_by_default():
    assert Settings(_env_file=None).max_openrouter_daily_calls == 0


def test_retry_after_never_silently_shortens_provider_backoff():
    assert retry_delay("0", 0) == 0
    for value in ["600", "not-a-date", "NaN", "-5"]:
        with pytest.raises(ProviderError, match="RETRY_AFTER_EXCEEDS_BUDGET"):
            retry_delay(value, 0)


def test_retry_cannot_extend_total_deadline(setup):
    settings, usage = setup
    settings.provider_timeout_seconds = 1
    client = NvidiaChat(
        settings,
        usage,
        httpx.MockTransport(lambda r: httpx.Response(429, headers={"retry-after": "2"})),
        sleep=lambda _: pytest.fail("Must not wait beyond deadline"),
    )
    with pytest.raises(ProviderError, match="DEADLINE_EXCEEDED"):
        client.complete("run", "planner", MESSAGES, reasoning=None)
    assert len(usage.reservations) == 1


def test_probe_records_only_safe_compatibility_metadata(setup, monkeypatch):
    settings, _ = setup
    settings.execution_mode = "real_provider"
    settings.application_database_url = SecretStr("postgresql://127.0.0.1/aegis")
    settings.business_database_readonly_url = SecretStr("postgresql://127.0.0.1/aegis")
    statuses = []

    class ProbeStore:
        def __init__(self, settings):
            pass

        def create(self, *args):
            assert args[0] == "provider-probe"
            return "probe-run"

        def status(self, *args, **kwargs):
            statuses.append((args, kwargs))

    class ProbeClient:
        def __init__(self, *args):
            pass

        def complete(self, *args, **kwargs):
            assert kwargs == {"reasoning": None, "max_tokens": 256}
            return Completion('{"ok":true}', "test-classifier", "reservation", 20)

    monkeypatch.setattr(provider_probe, "active_dataset", lambda _: {"dataset_version": "dataset"})
    monkeypatch.setattr(provider_probe, "Store", ProbeStore)
    monkeypatch.setattr(provider_probe, "NvidiaChat", ProbeClient)
    result = provider_probe.probe(settings, "classifier")
    assert result["scope"] == "compatibility_probe"
    assert result["reasoning_applied"] == "provider_default_unverified"
    assert result["real_analysis_enabled"] is False
    assert statuses[-1][0] == ("probe-run", "completed")
    assert "private-test-sentinel" not in repr(statuses)


def test_probe_refuses_remote_database_before_connecting(setup, monkeypatch):
    settings, _ = setup
    settings.application_database_url = SecretStr("postgresql://remote.invalid/aegis")
    monkeypatch.setattr(provider_probe, "active_dataset", lambda _: pytest.fail("Must not connect"))
    with pytest.raises(ValueError, match="separate approval"):
        provider_probe.probe(settings, "classifier")


def test_probe_cli_configuration_errors_never_print_settings(monkeypatch):
    monkeypatch.setattr("sys.argv", ["provider_probe"])

    def fail(**kwargs):
        raise ValueError("private-test-sentinel")

    monkeypatch.setattr(provider_probe, "Settings", fail)
    with pytest.raises(
        SystemExit, match="PROVIDER_PROBE_CONFIGURATION_OR_DATABASE_UNAVAILABLE"
    ) as exc:
        provider_probe.main()
    assert "private-test-sentinel" not in str(exc.value)
