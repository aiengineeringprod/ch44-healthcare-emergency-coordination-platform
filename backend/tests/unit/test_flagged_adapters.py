"""FEATURE_AZURE_OPENAI_EMBEDDINGS, FEATURE_AZURE_OPENAI_CHAT, FEATURE_OTEL_EXPORTER and FEATURE_SHARED_RATE_LIMIT:
OFF keeps the current behaviour, ON selects the new path. Every network call uses a mock transport."""

import httpx
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core import ratelimit
from app.core.config import Settings
from app.core.errors import AppError
from app.core.features import load_feature_flags
from app.core.security import Principal
from app.core.telemetry import build_tracer_provider, configure_otel_if_enabled
from app.embeddings.azure_openai import AzureOpenAIEmbedder, make_embedder
from app.embeddings.hashing import HashingEmbedder
from app.llm.azure_openai import AzureOpenAIChatClient
from app.llm.client import FakeLLMClient, make_llm_client

AZURE = {"azure_openai_endpoint": "https://synthetic.openai.azure.com", "azure_openai_api_key": "test-key"}


def cfg(features: dict[str, str] | None = None, **kwargs) -> Settings:
    return Settings(features=load_feature_flags(features or {}), **kwargs)


# ---------- Azure embeddings ----------

def test_embeddings_off_uses_hashing_even_with_azure_config():
    assert isinstance(make_embedder(cfg(**AZURE)), HashingEmbedder)


def test_embeddings_on_selects_azure_adapter():
    embedder = make_embedder(cfg({"FEATURE_AZURE_OPENAI_EMBEDDINGS": "true"}, **AZURE))
    assert isinstance(embedder, AzureOpenAIEmbedder)


async def test_azure_embedder_request_shape_and_order_with_mock_transport():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = request.read().decode()
        seen["key"] = request.headers.get("api-key")
        data = [{"index": 1, "embedding": [0.2] * 384}, {"index": 0, "embedding": [0.1] * 384}]
        return httpx.Response(200, json={"data": data})

    embedder = AzureOpenAIEmbedder(cfg(**AZURE), transport=httpx.MockTransport(handler))
    vectors = await embedder.embed_many(["first", "second"])
    assert "/openai/deployments/text-embedding-3-small/embeddings" in seen["url"]
    assert '"dimensions":384' in seen["body"].replace(" ", "")
    assert seen["key"] == "test-key"
    assert vectors[0][0] == pytest.approx(0.1)  # sorted by index


async def test_azure_embedder_http_error_surfaces():
    embedder = AzureOpenAIEmbedder(cfg(**AZURE), transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    with pytest.raises(httpx.HTTPStatusError):
        await embedder.embed_many(["x"])


# ---------- Azure chat ----------

def test_chat_off_uses_fake_client():
    assert isinstance(make_llm_client(cfg(**AZURE)), FakeLLMClient)


def test_chat_on_selects_azure_adapter():
    client = make_llm_client(cfg({"FEATURE_AZURE_OPENAI_CHAT": "true"}, **AZURE))
    assert isinstance(client, AzureOpenAIChatClient)


async def test_azure_chat_returns_text_with_mock_transport():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "/chat/completions" in str(request.url)
        return httpx.Response(200, json={"choices": [{"message": {"content": "summary text"}}]})

    client = AzureOpenAIChatClient(cfg(**AZURE), transport=httpx.MockTransport(handler))
    assert await client.complete(system="s", user="u") == "summary text"


# ---------- OpenTelemetry ----------

def test_otel_off_does_not_install_provider():
    assert configure_otel_if_enabled(cfg()) is False


def test_otel_spans_reach_in_memory_exporter():
    exporter = InMemorySpanExporter()
    provider = build_tracer_provider(cfg({"FEATURE_OTEL_EXPORTER": "true"},
                                         otel_exporter_otlp_endpoint="http://collector:4318"), exporter=exporter)
    with provider.get_tracer("test").start_as_current_span("coordination.node") as span:
        span.set_attribute("node", "situation_awareness")
    finished = exporter.get_finished_spans()
    assert [s.name for s in finished] == ["coordination.node"]
    assert finished[0].attributes["node"] == "situation_awareness"


# ---------- shared rate limit ----------

class FakeRedis:
    def __init__(self):
        self.counts: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    def incr(self, key):
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def expire(self, key, seconds):
        self.ttls[key] = seconds


@pytest.fixture
def principal():
    return Principal(subject="user-a", tenant_id="t", role="ed_coordinator", scopes=frozenset())


@pytest.fixture
def restore_store():
    yield
    ratelimit.set_store(None)
    ratelimit.reset_rate_limits()


def test_shared_store_off_uses_in_process_counter(principal, restore_store, monkeypatch):
    monkeypatch.setattr(ratelimit, "get_settings", lambda: cfg(rate_limit_per_minute=2))
    ratelimit.reset_rate_limits()
    ratelimit.check_rate_limit(principal, "write", now=60.0)
    ratelimit.check_rate_limit(principal, "write", now=61.0)
    with pytest.raises(AppError) as err:
        ratelimit.check_rate_limit(principal, "write", now=62.0)
    assert err.value.status == 429


def test_shared_store_on_counts_in_redis_and_limits(principal, restore_store, monkeypatch):
    fake = FakeRedis()
    ratelimit.set_store(ratelimit.RedisStore(fake))
    monkeypatch.setattr(ratelimit, "get_settings", lambda: cfg(rate_limit_per_minute=2))
    ratelimit.check_rate_limit(principal, "write", now=120.0)
    ratelimit.check_rate_limit(principal, "write", now=121.0)
    with pytest.raises(AppError):
        ratelimit.check_rate_limit(principal, "write", now=122.0)
    assert list(fake.counts.values()) == [3]
    assert all(ttl == 120 for ttl in fake.ttls.values())


def test_shared_store_is_shared_across_instances(principal, restore_store, monkeypatch):
    """Two 'replicas' (two store objects over one Redis) share the same window."""
    fake = FakeRedis()
    monkeypatch.setattr(ratelimit, "get_settings", lambda: cfg(rate_limit_per_minute=1))
    ratelimit.set_store(ratelimit.RedisStore(fake))
    ratelimit.check_rate_limit(principal, "write", now=200.0)
    ratelimit.set_store(ratelimit.RedisStore(fake))
    with pytest.raises(AppError):
        ratelimit.check_rate_limit(principal, "write", now=201.0)
