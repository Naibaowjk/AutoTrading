from pathlib import Path

import pytest

from autotrading.config import load_llm_config


def test_load_llm_config_supports_google_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "llm.yml"
    path.write_text(
        "\n".join(
            [
                "provider: google",
                "deep_model: gemini-2.5-pro",
                "quick_model: gemini-2.5-flash",
                "api_key_env: GOOGLE_API_KEY",
                "base_url: null",
                "reasoning_effort: high",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GOOGLE_API_KEY", "local-test-key")

    config = load_llm_config(path)

    assert config.provider == "google"
    assert config.resolve_api_key() == "local-test-key"
    assert config.deep_model == "gemini-2.5-pro"


def test_llm_config_raises_clear_error_when_env_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "llm.yml"
    path.write_text(
        "\n".join(
            [
                "provider: google",
                "deep_model: gemini-2.5-pro",
                "quick_model: gemini-2.5-flash",
                "api_key_env: GOOGLE_API_KEY",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    config = load_llm_config(path)

    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        config.resolve_api_key()
