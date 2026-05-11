import logging

from autotrading.logging_utils import configure_daily_file_logger


def test_configure_daily_file_logger_writes_to_daily_log(tmp_path):
    logger = configure_daily_file_logger(
        log_dir=tmp_path,
        trading_day="2026-05-12",
        logger_name="autotrading.test.daily",
    )

    logger.info("daily analysis started")

    log_path = tmp_path / "2026-05-12.log"
    assert log_path.exists()
    text = log_path.read_text(encoding="utf-8")
    assert "daily analysis started" in text
    assert "autotrading.test.daily" in text
    assert logger.level == logging.INFO


def test_configure_daily_file_logger_is_idempotent(tmp_path):
    logger = configure_daily_file_logger(
        log_dir=tmp_path,
        trading_day="2026-05-12",
        logger_name="autotrading.test.idempotent",
    )
    same_logger = configure_daily_file_logger(
        log_dir=tmp_path,
        trading_day="2026-05-12",
        logger_name="autotrading.test.idempotent",
    )

    same_logger.info("only once")

    text = (tmp_path / "2026-05-12.log").read_text(encoding="utf-8")
    assert text.count("only once") == 1
    assert logger is same_logger
