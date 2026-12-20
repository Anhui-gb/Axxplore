"""日志初始化：写入用户配置目录的 logs/axxplore.log，并输出警告以上的控制台信息。"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_FILENAME = "axxplore.log"


def setup_logging(log_dir: str | Path, level: int = logging.INFO) -> logging.Logger:
    """配置名为 ``axxplore`` 的根日志对象，重复调用不会重复添加处理器。"""
    root = logging.getLogger("axxplore")
    root.setLevel(level)
    root.propagate = False
    if getattr(root, "_axxplore_configured", False):
        return root

    formatter = logging.Formatter(LOG_FORMAT, datefmt="%Y-%m-%d %H:%M:%S")

    try:
        directory = Path(log_dir)
        directory.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            directory / LOG_FILENAME, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)
    except OSError as exc:  # 日志写不了也不能阻止程序启动
        print(f"无法创建日志文件：{exc}", file=sys.stderr)

    console = logging.StreamHandler(stream=sys.stderr)
    console.setLevel(logging.WARNING)
    console.setFormatter(formatter)
    if hasattr(console.stream, "reconfigure"):
        try:
            console.stream.reconfigure(errors="backslashreplace")
        except (ValueError, OSError):
            pass
    root.addHandler(console)

    root._axxplore_configured = True  # type: ignore[attr-defined]
    return root
