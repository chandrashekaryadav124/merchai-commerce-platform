from dataclasses import dataclass

from app.core.config import settings
from app.services.shopping_agent_llm import (
    DEFAULT_GROQ_MODEL,
    get_configured_groq_model,
    get_shopping_agent_llm,
    is_groq_configured,
)


@dataclass(frozen=True)
class ShoppingAgentConfig:
    enabled: bool
    groq_model: str
    groq_configured: bool
    timeout_seconds: float
    max_search_results: int = 8
    max_compare_products: int = 4
    max_review_samples: int = 25
    max_message_length: int = 2000


def get_shopping_agent_config() -> ShoppingAgentConfig:
    """Returns live configuration snapshot for the Phase 1 AI Shopping Agent."""
    return ShoppingAgentConfig(
        enabled=bool(settings.SHOPPING_AGENT_ENABLED),
        groq_model=get_configured_groq_model() or DEFAULT_GROQ_MODEL,
        groq_configured=is_groq_configured(),
        timeout_seconds=float(settings.PHASE2_RAG_TIMEOUT_SECONDS),
    )


__all__ = [
    "ShoppingAgentConfig",
    "get_shopping_agent_config",
    "get_shopping_agent_llm",
    "is_groq_configured",
    "get_configured_groq_model",
]
