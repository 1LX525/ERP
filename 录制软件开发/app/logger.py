"""按天滚动日志，保留 30 天。"""
from __future__ import annotations

import logging
import os
from logging.handlers import TimedRotatingFileHandler

from app.paths import base_dir

_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_LOG_DATE = "%Y-%m-%d %H:%M:%S"

_ROOT_NAME = "recorder"
_initialized = False


def get_logger(name: str = _ROOT_NAME) -> logging.Logger:
    """获取（并惰性初始化）一个命名日志器。"""
    setup_logging()
    return logging.getLogger(name)


def setup_logging(log_dir: str | None = None, level: int = logging.INFO) -> logging.Logger:
    """初始化根日志器：按天滚动 + 保留 30 天。

    ``log_dir`` 默认为数据根目录下的 ``logs/``。重复调用幂等。
    """
    global _initialized

    root = logging.getLogger(_ROOT_NAME)
    if _initialized:
        return root

    if log_dir is None:
        log_dir = os.path.join(base_dir(), "logs")

    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "recorder.log")

    handler = TimedRotatingFileHandler(
        log_path, when="midnight", interval=1, backupCount=30, encoding="utf-8"
    )
    handler.suffix = "%Y-%m-%d"
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, _LOG_DATE))

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter(_LOG_FORMAT, _LOG_DATE))

    root.setLevel(level)
    root.addHandler(handler)
    root.addHandler(console)
    root.propagate = False

    _initialized = True
    return root
