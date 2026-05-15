from pathlib import Path


def test_readme_documents_daemon_workflow() -> None:
    text = Path("README.md").read_text(encoding="utf-8")

    assert "./scripts/autotrading daemon start" in text
    assert "./scripts/autotrading daemon status" in text
    assert "实时交易看板" in text
    assert "涨红跌绿" in text
    assert "SimNow" in text
