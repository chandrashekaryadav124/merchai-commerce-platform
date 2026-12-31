import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from dotenv import load_dotenv

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import Settings, settings
from app.services import shopping_agent_llm


def test_langgraph_and_chatgroq_imports():
    import langgraph  # noqa: F401
    from langgraph.graph import StateGraph  # noqa: F401
    from langchain_groq import ChatGroq  # noqa: F401

    assert StateGraph is not None
    assert ChatGroq is not None


def test_default_model_is_gpt_oss_20b_and_custom_override_works(monkeypatch):
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("SHOPPING_AGENT_ENABLED", raising=False)

    default_settings = Settings()
    assert default_settings.GROQ_MODEL == "openai/gpt-oss-20b"
    assert default_settings.GROQ_API_KEY == ""
    assert default_settings.SHOPPING_AGENT_ENABLED is False

    monkeypatch.setenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setenv("SHOPPING_AGENT_ENABLED", "true")
    custom_settings = Settings()
    assert custom_settings.GROQ_MODEL == "llama-3.3-70b-versatile"
    assert custom_settings.SHOPPING_AGENT_ENABLED is True


def test_backend_dotenv_loads_correctly_and_preserves_existing_env(monkeypatch, tmp_path):
    sample_env = tmp_path / ".env"
    sample_env.write_text(
        "MYSQL_DB=dotenv_fallback_db\n"
        "GROQ_API_KEY=\n"
        "GROQ_MODEL=openai/gpt-oss-20b\n"
        "SHOPPING_AGENT_ENABLED=false\n",
        encoding="utf-8",
    )

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.delenv("SHOPPING_AGENT_ENABLED", raising=False)
    monkeypatch.setenv("MYSQL_DB", "existing_preserved_db")

    load_dotenv(sample_env, override=False)
    loaded = Settings()

    assert loaded.GROQ_MODEL == "openai/gpt-oss-20b"
    assert loaded.GROQ_API_KEY == ""
    assert loaded.SHOPPING_AGENT_ENABLED is False
    assert os.getenv("MYSQL_DB") == "existing_preserved_db"


@pytest.mark.parametrize(
    "bad_key",
    ["", "   ", "your_groq_api_key_here", "your-groq-api-key", "replace_me", "mock_key", "changeme"],
)
def test_missing_empty_and_placeholder_keys_handled_safely(monkeypatch, bad_key):
    monkeypatch.setattr(settings, "GROQ_API_KEY", bad_key)
    assert shopping_agent_llm.is_groq_configured() is False

    with pytest.raises(RuntimeError, match="GROQ_API_KEY is not configured"):
        shopping_agent_llm.get_shopping_agent_llm()

    status = shopping_agent_llm.check_groq_connectivity()
    assert status["configured"] is False
    assert status["connected"] is False


def test_chatgroq_initializes_default_and_custom_models(monkeypatch):
    from langchain_groq import ChatGroq

    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_placeholder_key_for_unit_test")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")

    llm_default = shopping_agent_llm.get_shopping_agent_llm(temperature=0.1, max_tokens=32)
    assert isinstance(llm_default, ChatGroq)
    assert llm_default.model_name == "openai/gpt-oss-20b"
    assert llm_default.temperature == 0.1

    monkeypatch.setattr(settings, "GROQ_MODEL", "mixtral-8x7b-32768")
    llm_custom = shopping_agent_llm.get_shopping_agent_llm()
    assert llm_custom.model_name == "mixtral-8x7b-32768"


def test_mocked_connectivity_and_secret_redaction(monkeypatch, caplog):
    from langchain_groq import ChatGroq

    monkeypatch.setattr(settings, "GROQ_API_KEY", "gsk_test_secret_must_never_leak_12345")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-20b")

    captured = {}

    def fake_invoke(self, messages, **kwargs):
        captured["model"] = self.model_name
        captured["message_count"] = len(messages)
        return SimpleNamespace(content="OK")

    monkeypatch.setattr(ChatGroq, "invoke", fake_invoke)

    status = shopping_agent_llm.check_groq_connectivity("Reply with OK.")
    assert status["configured"] is True
    assert status["connected"] is True
    assert status["model"] == "openai/gpt-oss-20b"
    assert status["reply_preview"] == "OK"
    assert "gsk_test_secret_must_never_leak_12345" not in str(status)
    assert captured == {"model": "openai/gpt-oss-20b", "message_count": 1}

    def failing_invoke(self, messages, **kwargs):
        raise ConnectionError("Simulated failure mentioning gsk_test_secret_must_never_leak_12345")

    monkeypatch.setattr(ChatGroq, "invoke", failing_invoke)
    with caplog.at_level(logging.WARNING):
        err_status = shopping_agent_llm.check_groq_connectivity()

    assert err_status["configured"] is True
    assert err_status["connected"] is False
    assert err_status["model"] == "openai/gpt-oss-20b"
    assert "ConnectionError" in err_status["detail"]
    assert "gsk_test_secret_must_never_leak_12345" not in str(err_status)
    assert "gsk_test_secret_must_never_leak_12345" not in caplog.text
