"""Axxplore —— 双面板文件管理器入口。

用法::

    python main.py                     # 正常启动
    python main.py --no-plugins        # 不加载插件
    python main.py --config-dir D:\\cfg # 指定配置目录（config.json 与日志）
    python main.py --plugins-dir D:\\ext # 指定额外的插件目录
"""
from __future__ import annotations

import argparse
import logging
import sys
import traceback
from pathlib import Path

# 保证以 `python main.py` 或打包后的可执行文件启动时都能导入项目内模块
APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="Axxplore", description="Axxplore 双面板文件管理器")
    parser.add_argument("--config-dir", default=None, help="配置与日志目录（默认使用用户目录）")
    parser.add_argument("--plugins-dir", default=None, help="插件目录（默认为程序所在目录下的 plugins）")
    parser.add_argument("--no-plugins", action="store_true", help="本次启动不加载任何插件")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"], help="日志级别")
    # 兼容可能从打包环境传入的参数
    return parser.parse_known_args(argv)[0]


def resolve_plugins_dir(value: str | None) -> Path:
    if value:
        return Path(value).expanduser().resolve()
    # 打包后（PyInstaller）资源在 _MEIPASS 中，源码运行时在 main.py 同目录
    bundled = getattr(sys, "_MEIPASS", None)
    if bundled:
        candidate = Path(bundled) / "plugins"
        if candidate.is_dir():
            return candidate
    return APP_DIR / "plugins"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    # Qt6 默认启用高 DPI 缩放；这里让小数缩放取整策略更平滑
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QGuiApplication

        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    except Exception:  # pragma: no cover - 极端环境下忽略
        pass

    from PyQt6.QtWidgets import QApplication, QMessageBox

    app = QApplication(sys.argv)
    app.setApplicationName("Axxplore")
    app.setOrganizationName("Axxplore")
    app.setApplicationDisplayName("Axxplore")

    from core.config_manager import ConfigManager
    from core.logging_utils import setup_logging
    from ui import styles

    config = ConfigManager(config_dir=args.config_dir)
    config.load()
    logger = setup_logging(config.log_dir, getattr(logging, args.log_level, logging.INFO))
    logger.info("Axxplore 启动，配置文件：%s", config.path)

    styles.apply_theme(app)

    plugins_dir = resolve_plugins_dir(args.plugins_dir)
    logger.info("插件目录：%s", plugins_dir)

    from ui.main_window import MainWindow

    window = MainWindow(config, logger, plugins_dir, plugins_enabled=not args.no_plugins)
    window.show()
    code = app.exec()
    logger.info("Axxplore 退出，返回码 %s", code)
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:  # 启动阶段致命错误：尽量用对话框告知用户
        detail = traceback.format_exc()
        sys.stderr.write(detail)
        try:
            from PyQt6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is None:
                _app = QApplication(sys.argv)
            QMessageBox.critical(None, "Axxplore 启动失败", f"程序启动时发生错误：\n\n{detail[-2000:]}")
        except Exception:
            pass
        raise SystemExit(1)
