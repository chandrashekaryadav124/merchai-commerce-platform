import logging
import time
from typing import Any, Dict, Optional

from langchain_core.messages import HumanMessage
from langchain_groq import ChatGroq

from app.core.config import settings

logger = logging.getLogger(__name__)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"

_PLACEHOLDER_GROQ_KEYS = {
    "",
    "your_groq_api_key_here",
    "your-groq-api-key",
    "replace_me",
    "mock_key",
    "changeme",
}


def get_configured_groq_model() -> str:
    """Returns the configured Groq model ID, defaulting to openai/gpt-oss-20b."""
    return (settings.GROQ_MODEL or "").strip() or DEFAULT_GROQ_MODEL


def is_groq_configured() -> bool:
    """Returns True when a non-placeholder GROQ_API_KEY is present in settings."""
    key = (settings.GROQ_API_KEY or "").strip()
    return bool(key) and key.lower() not in _PLACEHOLDER_GROQ_KEYS


def get_shopping_agent_llm(
    temperature: float = 0.2,
    max_tokens: Optional[int] = None,
) -> ChatGroq:
    """
    Creates a configured ChatGroq client for the Phase 1 LangGraph AI Shopping Agent.
    Never logs or exposes GROQ_API_KEY.
    """
    if not is_groq_configured():
        raise RuntimeError(
            "GROQ_API_KEY is not configured. Set a valid GROQ_API_KEY in environment variables."
        )

    model_name = get_configured_groq_model()
    kwargs: Dict[str, Any] = {
        "model": model_name,
        "api_key": (settings.GROQ_API_KEY or "").strip(),
        "temperature": temperature,
        "timeout": min(float(settings.PHASE2_RAG_TIMEOUT_SECONDS), 30.0),
        "max_retries": 2,
    }
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens

    return ChatGroq(**kwargs)


def check_groq_connectivity(prompt: str = "Reply with OK.") -> Dict[str, Any]:
    """
    Runs an isolated connectivity ping against Groq via ChatGroq.
    Returns structured status without exposing API credentials.
    """
    model_name = get_configured_groq_model()
    if not is_groq_configured():
        return {
            "configured": False,
            "connected": False,
            "model": model_name,
            "shopping_agent_enabled": settings.SHOPPING_AGENT_ENABLED,
            "detail": "GROQ_API_KEY is missing or using a placeholder value.",
        }

    started = time.perf_counter()
    try:
        llm = get_shopping_agent_llm(temperature=0.0, max_tokens=256)
        response = llm.invoke([HumanMessage(content=prompt)])
        latency_ms = round((time.perf_counter() - started) * 1000, 2)
        content = getattr(response, "content", "")
        if isinstance(content, list):
            content = " ".join(str(part) for part in content)
        return {
            "configured": True,
            "connected": True,
            "model": model_name,
            "shopping_agent_enabled": settings.SHOPPING_AGENT_ENABLED,
            "reply_preview": str(content).strip()[:80],
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        logger.warning("Groq connectivity check failed (%s).", type(exc).__name__)
        return {
            "configured": True,
            "connected": False,
            "model": model_name,
            "shopping_agent_enabled": settings.SHOPPING_AGENT_ENABLED,
            "detail": f"Groq request failed ({type(exc).__name__}).",
        }
