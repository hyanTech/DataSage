"""Choix du fournisseur de LLM selon LLM_PROVIDER."""

from functools import lru_cache

from app.config import get_settings
from app.llm.base import LLMConfigurationError, LLMError, LLMProvider, LLMResult
from app.llm.groq import GroqProvider
from app.llm.mistral import MistralProvider
from app.llm.openai import OpenAIProvider

__all__ = ["LLMConfigurationError", "LLMError", "LLMProvider", "LLMResult", "get_llm"]


@lru_cache
def get_llm() -> LLMProvider:
    settings = get_settings()
    provider, key, model = {
        "groq": (GroqProvider, settings.groq_api_key, settings.groq_model),
        "mistral": (MistralProvider, settings.mistral_api_key, settings.mistral_model),
        "openai": (OpenAIProvider, settings.openai_api_key, settings.openai_model),
    }[settings.llm_provider]
    return provider(key.get_secret_value(), model, settings.llm_temperature)
