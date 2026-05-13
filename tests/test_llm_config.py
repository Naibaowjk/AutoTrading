from pathlib import Path

import pytest

from autotrading.config import load_llm_config, load_local_env_file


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
                "timeout_seconds: 30",
                "max_retries: 1",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GOOGLE_API_KEY", "local-test-key")

    config = load_llm_config(path)

    assert config.provider == "google"
    assert config.resolve_api_key() == "local-test-key"
    assert config.deep_model == "gemini-2.5-pro"
    assert config.timeout_seconds == 30
    assert config.max_retries == 1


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


def test_load_local_env_file_sets_missing_values_without_overriding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / ".env.local"
    path.write_text(
        "\n".join(
            [
                "# local secrets",
                "ZHIPU_API_KEY=from-file",
                "GOOGLE_API_KEY=from-file",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("ZHIPU_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "already-set")

    loaded = load_local_env_file(path)

    assert loaded == {"ZHIPU_API_KEY": "from-file"}
    assert "from-file" == load_llm_config(
        _write_llm_config(tmp_path / "llm.yml", api_key_env="ZHIPU_API_KEY")
    ).resolve_api_key()
    assert "already-set" == load_llm_config(
        _write_llm_config(tmp_path / "google.yml", api_key_env="GOOGLE_API_KEY")
    ).resolve_api_key()


def _write_llm_config(path: Path, *, api_key_env: str) -> Path:
    path.write_text(
        "\n".join(
            [
                "provider: google",
                "deep_model: gemini-2.5-pro",
                "quick_model: gemini-2.5-flash",
                f"api_key_env: {api_key_env}",
            ]
        ),
        encoding="utf-8",
    )
    return path
