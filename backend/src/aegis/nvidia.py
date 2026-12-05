"""Bounded NVIDIA compatibility transport; not yet an enabled analysis backend.

No verified reasoning mapping or free same-model fallback is registered. Callers
must explicitly request provider defaults for compatibility probes. Model text and
private reasoning are never persisted by this module.
"""

import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal, TypeVar
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from aegis.config import Settings
from aegis.provider_usage import ProviderError, ProviderStructuredOutputError, ProviderUsage

Role = Literal[
    "classifier",
    "guide",
    "planner",
    "sql",
    "analytics",
    "forecast",
    "customers",
    "research",
    "judge",
    "reporting",
]
ROLE_MODELS = {
    "classifier": "classifier_model",
    "guide": "classifier_model",
    "planner": "planner_model",
    "sql": "sql_model",
    "analytics": "worker_model",
    "forecast": "worker_model",
    "customers": "worker_model",
    "research": "worker_model",
    "judge": "judge_model",
    "reporting": "worker_model",
}
ROLE_OUTPUT_CAPS = {"classifier": 256, "guide": 400, "planner": 2048, "sql": 2048, "judge": 8192}
# NVIDIA's hosted Super VL endpoint returns this internal model identifier.
# Keep the allowlist tied to the requested model, rather than accepting arbitrary IDs.
RESPONSE_MODEL_ALIASES = {
    "nvidia/nemotron-3.5-super-vl-120b-a12b": {"private/nvidia/nemotron-3.5-super-120b-a12b"}
}
T = TypeVar("T", bound=BaseModel)


def reasoning_parameters(model: str, reasoning: str | None) -> dict:
    if reasoning is None:
        return {}
    if model == "nvidia/nemotron-3.5-super-vl-120b-a12b" and reasoning in {"off", "low", "high"}:
        # Native controls documented by NVIDIA, not an invented token-budget mapping.
        return {"reasoning_effort": "none" if reasoning == "off" else reasoning}
    if (
        model in {"nvidia/nemotron-3.5-bolt-e4b", "nvidia/nemotron-3.5-lightning-30b-a3b"}
        and reasoning == "off"
    ):
        return {"chat_template_kwargs": {"enable_thinking": False}}
    raise ProviderError("PROVIDER_REASONING_UNVERIFIED")


@dataclass(frozen=True)
class Completion:
    content: str
    model: str
    reservation_id: str
    tokens: int | None
    reasoning_applied: str = "provider_default_unverified"


def retry_delay(header: str | None, attempt: int) -> float:
    if header:
        try:
            seconds = float(header)
            if 0 <= seconds <= 60:
                return seconds
        except ValueError:
            try:
                seconds = (parsedate_to_datetime(header) - datetime.now(UTC)).total_seconds()
                if 0 <= seconds <= 60:
                    return seconds
            except (TypeError, ValueError, OverflowError):
                pass
        # Never shorten a long/invalid provider backoff and retry sooner.
        raise ProviderError("PROVIDER_RETRY_AFTER_EXCEEDS_BUDGET")
    return min(2**attempt + random.uniform(0, 0.5), 8)


class NvidiaChat:
    def __init__(
        self,
        settings: Settings,
        usage: ProviderUsage,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.settings = settings
        self.usage = usage
        self.transport = transport
        self.sleep = sleep

    def complete(
        self,
        rid: str | None,
        role: Role,
        messages: list[dict[str, str]],
        *,
        reasoning: Literal["off", "low", "high"] | None,
        max_tokens: int = 2048,
        response_schema: dict | None = None,
    ) -> Completion:
        # None is deliberate provider-default probing, never a claimed off/low/high mapping.
        if role not in ROLE_MODELS:
            raise ProviderError("PROVIDER_ROLE_UNSUPPORTED")
        model = getattr(self.settings, ROLE_MODELS[role])
        reasoning_options = reasoning_parameters(model, reasoning)
        key = self.settings.nvidia_api_key.get_secret_value()
        try:
            endpoint = urlsplit(self.settings.chat_url)
            port = endpoint.port
        except ValueError:
            raise ProviderError("PROVIDER_CONFIGURATION_INVALID") from None
        if (
            endpoint.scheme != "https"
            or endpoint.hostname != "integrate.api.nvidia.com"
            or endpoint.path.rstrip("/") != "/v1/chat/completions"
            or port not in {None, 443}
            or endpoint.username
            or endpoint.password
            or endpoint.query
            or endpoint.fragment
            or not key
            or not model
        ):
            raise ProviderError("PROVIDER_CONFIGURATION_INVALID")
        cap = ROLE_OUTPUT_CAPS.get(role, 4096)
        if type(max_tokens) is not int or not 1 <= max_tokens <= cap:
            raise ProviderError("PROVIDER_OUTPUT_LIMIT")
        if (
            not messages
            or len(messages) > 32
            or any(
                set(message) != {"role", "content"}
                or message["role"] not in {"system", "user", "assistant"}
                or not isinstance(message["content"], str)
                for message in messages
            )
        ):
            raise ProviderError("PROVIDER_MESSAGES_INVALID")
        input_bytes = sum(len(m["content"].encode("utf-8")) + 64 for m in messages)
        if input_bytes > 16000:
            raise ProviderError("PROVIDER_INPUT_LIMIT")
        # Byte-based conservative estimate, not a verified model tokenizer count.
        reserved_tokens = input_bytes + max_tokens
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": False,
            **reasoning_options,
        }
        if response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "aegis_response",
                    "schema": response_schema,
                    "strict": True,
                },
            }
        if role == "classifier" and model == "nvidia/nemotron-3.5-bolt-e4b":
            payload["temperature"] = 0
        url = self.settings.chat_url
        deadline = time.monotonic() + self.settings.provider_timeout_seconds
        with httpx.Client(
            timeout=self.settings.provider_timeout_seconds,
            follow_redirects=False,
            trust_env=False,
            transport=self.transport,
        ) as client:
            attempts = 1 if role == "guide" else 3
            for attempt in range(attempts):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ProviderError("PROVIDER_DEADLINE_EXCEEDED")
                reservation = self.usage.reserve(rid, "nvidia", role, model, reserved_tokens)
                try:
                    with client.stream(
                        "POST",
                        url,
                        headers={"Authorization": "Bearer " + key},
                        json=payload,
                        timeout=remaining,
                    ) as response:
                        status = response.status_code
                        if status != 200:
                            self.usage.finish(reservation, "rejected")
                            if status in {429, 500, 502, 503, 504} and attempt + 1 < attempts:
                                delay = retry_delay(response.headers.get("retry-after"), attempt)
                            else:
                                raise ProviderError(
                                    "PROVIDER_RATE_LIMITED"
                                    if status == 429
                                    else "PROVIDER_HTTP_FAILURE"
                                )
                        else:
                            data = bytearray()
                            for chunk in response.iter_bytes(chunk_size=65536):
                                if time.monotonic() >= deadline:
                                    raise ProviderError("PROVIDER_DEADLINE_EXCEEDED")
                                data.extend(chunk)
                                if len(data) > 1024 * 1024:
                                    raise ProviderError("PROVIDER_RESPONSE_TOO_LARGE")
                            completion = self._parse(bytes(data), model, reservation)
                            self.usage.finish(reservation, "completed", completion.tokens)
                            return replace(
                                completion,
                                reasoning_applied=reasoning or "provider_default_unverified",
                            )
                except httpx.HTTPError:
                    self.usage.finish(reservation, "uncertain")
                    if attempt + 1 == attempts:
                        raise ProviderError("PROVIDER_TRANSPORT_FAILURE") from None
                    delay = retry_delay(None, attempt)
                except ProviderError:
                    self.usage.finish(reservation, "invalid_response")
                    raise
                if delay >= deadline - time.monotonic():
                    raise ProviderError("PROVIDER_DEADLINE_EXCEEDED")
                self.sleep(delay)
        raise ProviderError("PROVIDER_ATTEMPTS_EXHAUSTED")

    @staticmethod
    def _parse(data: bytes, model: str, reservation: str) -> Completion:
        try:
            body = json.loads(data)
            choice = body["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") == "length":
                raise ProviderError("PROVIDER_OUTPUT_TRUNCATED")
            if (
                body.get("model") not in {model, *RESPONSE_MODEL_ALIASES.get(model, set())}
                or choice.get("finish_reason") != "stop"
                or choice["message"].get("refusal")
                or not isinstance(content, str)
                or not content.strip()
            ):
                raise ValueError
            usage = body.get("usage")
            tokens = usage.get("total_tokens") if isinstance(usage, dict) else None
            if tokens is not None and (type(tokens) is not int or not 0 <= tokens <= 2147483647):
                raise ValueError
            return Completion(content, model, reservation, tokens)
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise ProviderError("PROVIDER_RESPONSE_INVALID") from None

    def complete_json(
        self,
        rid: str,
        role: Role,
        messages: list[dict[str, str]],
        schema: type[T],
        *,
        reasoning: Literal["off", "low", "high"] | None,
        max_tokens: int = 2048,
    ) -> T:
        native_schema = (
            schema.model_json_schema()
            if getattr(self.settings, ROLE_MODELS.get(role, "planner_model"))
            in {"nvidia/nemotron-3.5-bolt-e4b", "nvidia/nemotron-3.5-super-vl-120b-a12b"}
            else None
        )
        completion = self.complete(
            rid,
            role,
            messages,
            reasoning=reasoning,
            max_tokens=max_tokens,
            response_schema=native_schema,
        )
        try:
            return schema.model_validate_json(completion.content, strict=True)
        except ValidationError as exc:
            raise ProviderStructuredOutputError(
                [dict(error) for error in exc.errors(include_input=False, include_url=False)]
            ) from None
