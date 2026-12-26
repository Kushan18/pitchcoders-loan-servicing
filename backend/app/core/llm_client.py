from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

from backend.app.core.config import get_settings

_FORBIDDEN_DECISION_PATTERNS = re.compile(
    r"\b(your request is approved|i hereby approve|i approve your|your request is rejected|i hereby reject|i reject your|final decision:\s*(approved|rejected))\b",
    re.IGNORECASE,
)


def validate_narrative_summary(text: Optional[str], max_length: int = 800) -> Optional[str]:
    """Validate optional LLM narrative text so AI never claims final decision authority."""
    if not isinstance(text, str):
        return None
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip() + "..."
    if _FORBIDDEN_DECISION_PATTERNS.search(cleaned):
        return None
    return cleaned


class FreeLLMAPIClient:
    """Thin wrapper around the FreeLLMAPI local gateway for optional narrative summaries.

    Deterministic workflow steps, financial calculations, Policy RAG, and human approvals
    never depend on this gateway being online.
    """

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings["freellmapi_base_url"]
        self.model = settings["freellmapi_model"]
        self.api_key = settings["freellmapi_api_key"]

    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        timeout: float = 10.0,
        max_retries: int = 1,
    ) -> str:
        """Send a low-temperature chat completion request with bounded retry."""
        import requests

        url = f"{self.base_url.rstrip('/')}/v1/chat/completions"
        headers: Dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.1,
        }

        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            try:
                response = requests.post(url, json=payload, headers=headers, timeout=timeout)
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                if not isinstance(content, str):
                    raise ValueError("LLM gateway returned non-text content")
                return content
            except Exception as exc:
                last_exc = exc
                if attempt < max_retries:
                    time.sleep(0.1 * (attempt + 1))

        raise ConnectionError(f"FreeLLMAPI gateway unavailable: {last_exc}") from last_exc

    def embed(self, texts: List[str]) -> List[List[float]]:
        """Embedding generation is handled exclusively by ONNXMiniLM_L6_V2 in app.rag.vector_store."""
        raise NotImplementedError(
            "Embedding generation is handled by backend.app.rag.vector_store (ONNXMiniLM_L6_V2)."
        )


_free_llm_client: Optional[FreeLLMAPIClient] = None


def get_llm_client() -> FreeLLMAPIClient:
    """Get the singleton FreeLLMAPI client instance."""
    global _free_llm_client
    if _free_llm_client is None:
        _free_llm_client = FreeLLMAPIClient()
    return _free_llm_client
