from __future__ import annotations

import os
from functools import lru_cache
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# FreeLLMAPI gateway configuration
# ---------------------------------------------------------------------------

@lru_cache
def get_settings() -> dict:
    """Load and validate settings from environment variables.

    Returns a dict with the following keys:
    - freellmapi_base_url: FreeLLMAPI gateway base URL
    - freellmapi_model: Model alias (never assume this implies a specific provider)
    - freellmapi_api_key: Read from env (never hardcoded in source)
    - chroma_db_path: Path for persistent ChromaDB
    """
    load_dotenv()

    # FreeLLMAPI gateway configuration
    base_url = os.getenv("FREEllmAPI_BASE_URL", "http://127.0.0.1:31415")
    
    # Model alias – read from env; do NOT assume this represents the actual provider/model
    model = os.getenv("FREEllmAPI_MODEL", "claude-sonnet-4")
    
    # API key – read from env only; never hardcode
    api_key = os.getenv("FREEllmAPI_API_KEY", "")
    
    # ChromaDB persistence path
    chroma_db_path = os.getenv("CHROMA_DB_PATH", "./chroma_db")
    
    # Validate base URL
    if not base_url.startswith("http"):
        raise ValueError("FREEllmAPI_BASE_URL must be a valid HTTP URL")
    
    return {
        "freellmapi_base_url": base_url,
        "freellmapi_model": model,
        "freellmapi_api_key": api_key,
        "chroma_db_path": chroma_db_path,
    }


# Convenience accessor (call get_settings() each time for fresh env values)
def FREEllmAPI_BASE_URL() -> str:
    return get_settings()["freellmapi_base_url"]

def FREEllmAPI_MODEL() -> str:
    return get_settings()["freellmapi_model"]

def FREEllmAPI_CHROMA_DB_PATH() -> str:
    return get_settings()["chroma_db_path"]
