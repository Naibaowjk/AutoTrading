from autotrading.reporting import write_daily_review
from autotrading.store.repository import TradingStore


def test_daily_review_mentions_trades_agent_and_pnl(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    review = write_daily_review(
        store=store,
        report_dir=tmp_path / "reports",
        trading_day="20260515",
        instrument_id="UR609",
        run_id="run-test",
    )

    assert review.markdown_path.exists()
    text = review.markdown_path.read_text(encoding="utf-8")
    assert "每日复盘" in text
    assert "UR609" in text
    assert "账户和PnL" in text
    assert store.list_reports()[0]["report_type"] == "review"
