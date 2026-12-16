from __future__ import annotations

from ..utils.config import Settings, get_settings
from .base import LLMProvider, ProviderError
from .gemini import GeminiProvider
from .offline_sim import OfflineSimProvider

ENGINES = ("offline_sim", "gemini")


def make_provider(engine: str, agent_name: str, settings: Settings | None = None) -> LLMProvider:
    settings = settings or get_settings()
    if engine == "offline_sim":
        return OfflineSimProvider("basic" if agent_name == "baseline" else "careful")
    if engine == "gemini":
        if settings.toolscope_public_demo:
            raise ProviderError("BAD_REQUEST", "Live LLM calls are disabled in public-demo mode.", False)
        return GeminiProvider(settings)
    raise ProviderError("BAD_REQUEST", f"Unknown engine '{engine}'. Choose from {ENGINES}.", False)
