from pathlib import Path


def test_script_entrypoint_adds_tradingagents_to_pythonpath() -> None:
    text = Path("scripts/autotrading").read_text(encoding="utf-8")

    assert "TradingAgents" in text
    assert "PYTHONPATH" in text
