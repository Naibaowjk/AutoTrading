from pathlib import Path
import json


def test_script_entrypoint_adds_tradingagents_to_pythonpath() -> None:
    text = Path("scripts/autotrading").read_text(encoding="utf-8")

    assert "TradingAgents" in text
    assert "PYTHONPATH" in text


def test_script_entrypoint_preflights_langchain_dependency() -> None:
    text = Path("scripts/autotrading").read_text(encoding="utf-8")

    assert "import langchain_core" in text
    assert "./scripts/bootstrap-conda.sh" in text


def test_bootstrap_reinstalls_editable_project_and_tradingagents_dependencies() -> None:
    text = Path("scripts/bootstrap-conda.sh").read_text(encoding="utf-8")

    assert 'python -m pip install -e "$ROOT_DIR[dev,ctp]" -e "$ROOT_DIR/TradingAgents"' in text


def test_workspace_python_settings_use_conda_autotrading_environment() -> None:
    settings = json.loads(Path(".vscode/settings.json").read_text(encoding="utf-8"))

    assert settings["python.defaultInterpreterPath"] == "/opt/miniconda3/envs/autotrading/bin/python"
    assert settings["python.terminal.activateEnvironment"] is True
    assert ".venv" not in json.dumps(settings)
