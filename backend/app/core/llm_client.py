from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from backend.app.core.config import get_settings

# ---------------------------------------------------------------------------
# FreeLLMAPI client wrapper
# ---------------------------------------------------------------------------

class FreeLLMAPIClient:
    """Thin wrapper around the FreeLLMAPI local gateway for chat completion.
    
    Responsibilities:
    - Send prompts to the FreeLLMAPI gateway at the configured base URL
    - Return the model's response text
    - Provide a stub/placeholder implementation when the gateway is unavailable
    - Never hardcode API keys – all configuration via environment variables
    
    The chat model and embedding model are CONCEPTUALLY SEPARATE – this client
    only handles chat completion. Embedding generation is finalized in Phase 2
    (RAG module).
    """
    
    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = settings["freellmapi_base_url"]
        self.model = settings["freellmapi_model"]
        self.api_key = settings["freellmapi_api_key"]
    
    def generate(self, prompt: str, system: Optional[str] = None, timeout: float = 30.0) -> str:
        """Send a chat completion request to the FreeLLMAPI gateway.
        
        Args:
            prompt: The user prompt
            system: Optional system prompt
            timeout: Request timeout in seconds
            
        Returns:
            The model's response text
            
        Raises:
            ConnectionError: If the gateway is unavailable (propagated from requests)
        """
        import requests
        
        url = f"{self.base_url.rstrip('/')}/v1/chat/completions"
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.7,
        }
        
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=timeout)
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            # Re-raise as connection error for upper-layer handling
            raise ConnectionError(f"FreeLLMAPI gateway unavailable: {e}") from e
    
    def embed(self, texts: List[str]) -> List[List[float]]:
        """Generate embeddings for the given texts.
        
        NOTE: Embedding generation is conceptually separate from chat completion.
        In Phase 1, this is a stub that raises NotImplementedError.  The embedding
        provider will be configured during the RAG phase (Phase 2).
        
        Args:
            texts: List of text strings to embed
            
        Raises:
            NotImplementedError: Always in Phase 1 – embedding provider finalized in Phase 2
        """
        raise NotImplementedError(
            "Embedding generation is not available in Phase 1. "
            "The embedding provider will be configured during the RAG phase (Phase 2)."
        )


# Singleton instance for convenience
_free_llm_client: Optional[FreeLLMAPIClient] = None

def get_llm_client() -> FreeLLMAPIClient:
    """Get the singleton FreeLLMAPI client instance."""
    global _free_llm_client
    if _free_llm_client is None:
        _free_llm_client = FreeLLMAPIClient()
    return _free_llm_client
