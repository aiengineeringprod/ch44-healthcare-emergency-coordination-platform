"""Optional Azure OpenAI embedding adapter (text-embedding-3-small, requested at 384 dimensions to match
the pgvector column). Never required; covered by unit tests with a mock transport."""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.embeddings.hashing import HashingEmbedder


class AzureOpenAIEmbedder:
    name = "azure-openai-text-embedding-3-small"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport

    async def embed_many(self, texts: list[str]) -> list[list[float]]:
        s = self._settings
        url = (
            f"{s.azure_openai_endpoint.rstrip('/')}/openai/deployments/"
            f"{s.azure_openai_embedding_deployment}/embeddings?api-version={s.azure_openai_api_version}"
        )
        payload = {"input": texts, "dimensions": s.embedding_dimensions}
        async with httpx.AsyncClient(transport=self._transport, timeout=30.0) as client:
            resp = await client.post(url, json=payload, headers={"api-key": s.azure_openai_api_key or ""})
            resp.raise_for_status()
            data = sorted(resp.json()["data"], key=lambda d: d["index"])
            return [item["embedding"] for item in data]


def make_embedder(settings: Settings) -> AzureOpenAIEmbedder | HashingEmbedder:
    # FEATURE_AZURE_OPENAI_EMBEDDINGS selects the adapter; EMBEDDING_PROVIDER=azure_openai remains the legacy switch.
    wanted = settings.features.azure_openai_embeddings or settings.embedding_provider == "azure_openai"
    if wanted and settings.azure_openai_configured:
        return AzureOpenAIEmbedder(settings)
    return HashingEmbedder(settings.embedding_dimensions)
