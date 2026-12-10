"""日志：标准输出交给 systemd 或启动器收集，同时在数据目录内保留滚动文件。"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
LOG_FILENAME = "mcp-service.log"
MAX_BYTES = 10 * 1024 * 1024
BACKUP_COUNT = 5
_configured = False


def configure_logging(level: str, logs_dir: Path) -> None:
    """Configure the root logger once; later calls only adjust the level."""
    global _configured
    root = logging.getLogger()
    root.setLevel(level.upper())
    if _configured:
        return
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(logging.Formatter(FORMAT))
    root.addHandler(stream_handler)
    try:
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            logs_dir / LOG_FILENAME, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8",
        )
        file_handler.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(file_handler)
    except OSError as error:
        logging.getLogger(__name__).warning("日志文件不可用，仅输出到标准输出：%s", error)
    _configured = True
