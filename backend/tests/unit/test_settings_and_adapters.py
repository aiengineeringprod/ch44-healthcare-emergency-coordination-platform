import httpx
import pytest

from app.core.config import Settings
from app.embeddings.azure_openai import AzureOpenAIEmbedder
from app.llm.azure_openai import AzureOpenAIChatClient


def cfg(**kw):
    return Settings(app_env="development", azure_openai_endpoint="https://example.openai.azure.com",
                    azure_openai_api_key="test-key-not-real", **kw)


@pytest.mark.asyncio
async def test_azure_embedding_adapter_sends_dimensions_and_orders_results():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = request.read().decode()
        seen["key"] = request.headers.get("api-key")
        return httpx.Response(200, json={"data": [{"index": 1, "embedding": [0.2]}, {"index": 0, "embedding": [0.1]}]})

    emb = AzureOpenAIEmbedder(cfg(embedding_dimensions=384), transport=httpx.MockTransport(handler))
    vectors = await emb.embed_many(["a", "b"])
    assert vectors == [[0.1], [0.2]]
    assert "text-embedding-3-small/embeddings" in seen["url"] and '"dimensions":384' in seen["body"].replace(" ", "")
    assert seen["key"] == "test-key-not-real"


@pytest.mark.asyncio
async def test_azure_chat_adapter_parses_first_choice():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "Summary."}}]})

    chat = AzureOpenAIChatClient(cfg(), transport=httpx.MockTransport(handler))
    assert await chat.complete(system="s", user="u") == "Summary."
