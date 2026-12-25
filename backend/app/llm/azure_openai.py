"""Optional Azure OpenAI chat adapter. Never required; configured only through environment variables
(endpoint, key from Key Vault or App settings). Covered by unit tests with a mock transport."""

from __future__ import annotations

import httpx

from app.core.config import Settings


class AzureOpenAIChatClient:
    name = "azure-openai-chat"

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None):
        self._settings = settings
        self._transport = transport

    async def complete(self, *, system: str, user: str) -> str:
        s = self._settings
        url = (
            f"{s.azure_openai_endpoint.rstrip('/')}/openai/deployments/"
            f"{s.azure_openai_chat_deployment}/chat/completions?api-version={s.azure_openai_api_version}"
        )
        payload = {
            "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        async with httpx.AsyncClient(transport=self._transport, timeout=20.0) as client:
            resp = await client.post(url, json=payload, headers={"api-key": s.azure_openai_api_key or ""})
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
