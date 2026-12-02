"""NVIDIA embeddings/reranking share the same durable quota ledger as chat."""

import json
import math
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx

from aegis.config import Settings
from aegis.nvidia import retry_delay
from aegis.provider_usage import ProviderError, ProviderUsage


class NvidiaRetrieval:
    def __init__(
        self, settings: Settings, usage: ProviderUsage, transport: httpx.BaseTransport | None = None
    ):
        self.settings = settings
        self.usage = usage
        self.transport = transport

    def request(self, rid: str, role: str, model: str, url: str, payload: dict) -> dict:
        expected = (
            "https://integrate.api.nvidia.com/v1/embeddings"
            if role == "embedding"
            else "https://ai.api.nvidia.com/v1/retrieval/" + model + "/reranking"
        )
        parts = urlsplit(url)
        if (
            url.rstrip("/") != expected
            or parts.username
            or parts.password
            or not self.settings.nvidia_api_key.get_secret_value()
        ):
            raise ProviderError("RETRIEVAL_ENDPOINT_INVALID")
        encoded = json.dumps(payload, ensure_ascii=False).encode()
        if len(encoded) > 16000:
            raise ProviderError("RETRIEVAL_INPUT_LIMIT")
        deadline = time.monotonic() + self.settings.provider_timeout_seconds
        with httpx.Client(
            transport=self.transport, trust_env=False, follow_redirects=False
        ) as client:
            for attempt in range(3):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ProviderError("PROVIDER_DEADLINE_EXCEEDED")
                reservation = self.usage.reserve(rid, "nvidia", role, model, len(encoded) + 128)
                try:
                    with client.stream(
                        "POST",
                        url,
                        json=payload,
                        headers={
                            "Authorization": "Bearer "
                            + self.settings.nvidia_api_key.get_secret_value()
                        },
                        timeout=remaining,
                    ) as response:
                        if response.status_code != 200:
                            self.usage.finish(reservation, "rejected")
                            if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                                delay = retry_delay(response.headers.get("retry-after"), attempt)
                            else:
                                raise ProviderError("RETRIEVAL_HTTP_FAILURE")
                        else:
                            raw = bytearray()
                            for chunk in response.iter_bytes(chunk_size=65536):
                                raw.extend(chunk)
                                if len(raw) > 2_000_000 or time.monotonic() >= deadline:
                                    raise ProviderError("RETRIEVAL_RESPONSE_LIMIT")
                            try:
                                body = json.loads(raw)
                                if not isinstance(body, dict):
                                    raise ValueError
                                tokens = body.get("usage", {}).get("total_tokens")
                                if tokens is not None and (
                                    type(tokens) is not int or not 0 <= tokens <= 2147483647
                                ):
                                    raise ValueError
                            except (ValueError, TypeError, AttributeError):
                                raise ProviderError("RETRIEVAL_RESPONSE_INVALID") from None
                            self.usage.finish(reservation, "completed", tokens)
                            return body
                except httpx.HTTPError:
                    self.usage.finish(reservation, "uncertain")
                    if attempt == 2:
                        raise ProviderError("RETRIEVAL_TRANSPORT_FAILURE") from None
                    delay = retry_delay(None, attempt)
                except ProviderError:
                    self.usage.finish(reservation, "invalid_response")
                    raise
                if delay >= deadline - time.monotonic():
                    raise ProviderError("PROVIDER_DEADLINE_EXCEEDED")
                time.sleep(delay)
        raise ProviderError("PROVIDER_ATTEMPTS_EXHAUSTED")

    def embed(
        self, rid: str, texts: list[str], input_type: Literal["passage", "query"]
    ) -> list[list[float]]:
        if (
            not 1 <= len(texts) <= 8
            or any(not text.strip() for text in texts)
            or input_type not in {"passage", "query"}
        ):
            raise ProviderError("EMBEDDING_INPUT_INVALID")
        body = self.request(
            rid,
            "embedding",
            self.settings.embedding_model,
            self.settings.nvidia_embedding_url,
            {
                "model": self.settings.embedding_model,
                "input": texts,
                "input_type": input_type,
                "encoding_format": "float",
                "truncate": "NONE",
            },
        )
        try:
            data = body["data"]
            if len(data) != len(texts) or {item["index"] for item in data} != set(
                range(len(texts))
            ):
                raise ValueError
            vectors = [item["embedding"] for item in sorted(data, key=lambda x: x["index"])]
            if any(
                len(vector) != 2048
                or not all(type(v) in {int, float} and math.isfinite(v) for v in vector)
                or sum(v * v for v in vector) == 0
                for vector in vectors
            ):
                raise ValueError
            return vectors
        except (ValueError, TypeError, KeyError):
            raise ProviderError("EMBEDDING_VECTOR_INVALID") from None

    def rerank(self, rid: str, query: str, passages: list[str]) -> list[tuple[int, float]]:
        if not query.strip() or not 1 <= len(passages) <= 8:
            raise ProviderError("RERANK_INPUT_INVALID")
        body = self.request(
            rid,
            "reranking",
            self.settings.reranking_model,
            self.settings.nvidia_reranking_url,
            {
                "model": self.settings.reranking_model,
                "query": {"text": query},
                "passages": [{"text": text} for text in passages],
            },
        )
        try:
            ranked = [(item["index"], item["logit"]) for item in body["rankings"]]
            if (
                len(ranked) != len(passages)
                or {i for i, _ in ranked} != set(range(len(passages)))
                or any(
                    type(i) is not int
                    or type(score) not in {int, float}
                    or not math.isfinite(score)
                    for i, score in ranked
                )
            ):
                raise ValueError
            return sorted(ranked, key=lambda pair: pair[1], reverse=True)
        except (ValueError, KeyError, TypeError):
            raise ProviderError("RERANK_OUTPUT_INVALID") from None
