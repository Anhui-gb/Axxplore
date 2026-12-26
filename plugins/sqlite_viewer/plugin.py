"""SQLite 数据库查看器插件：只读浏览表结构与数据，需要时再切到可编辑模式。"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QFileDialog

from core.plugin_base import AxxPlugin

from .db_window import DbWindow

DB_EXTENSIONS = ["db", "sqlite", "sqlite3", "db3", "s3db", "sl3"]


class SqliteViewerPlugin(AxxPlugin):
    id = "sqlite_viewer"
    name = "SQLite 数据库查看器"
    version = "1.0.0"
    author = "Axxplore"
    description = "只读浏览 SQLite 数据库的表结构、分页数据，并按需切换为可编辑执行 SQL。"

    def __init__(self) -> None:
        super().__init__()
        self._windows: dict[Path, DbWindow] = {}

    def register(self, app):
        self.app = app
        app.add_menu("工具/SQLite 数据库查看器", "打开数据库…", self.open_dialog,
                     tooltip="选择一个 SQLite 数据库文件")
        app.add_tool("SQLite", self.open_dialog, tooltip="SQLite 数据库查看器")
        app.add_file_handler(
            DB_EXTENSIONS,
            self.open_file,
            name="SQLite 数据库查看器",
            description="浏览表结构与数据（默认只读）",
            priority=0,
        )
        app.add_context_action(
            "用 SQLite 查看器打开",
            self._open_entries,
            predicate=lambda entries: len(entries) == 1 and not entries[0].is_dir,
            group="插件",
        )

    # ------------------------------------------------------------------
    # 入口
    # ------------------------------------------------------------------
    def open_dialog(self) -> None:
        start_dir = ""
        try:
            active = Path(self.app.get_active_path())
            start_dir = str(active if active.is_dir() else active.parent)
        except Exception:  # noqa: BLE001
            start_dir = ""
        selected, _flt = QFileDialog.getOpenFileName(
            self.app, "选择 SQLite 数据库", start_dir,
            "SQLite 数据库 (*.db *.sqlite *.sqlite3 *.db3);;所有文件 (*)",
        )
        if selected:
            self.open_file(Path(selected))

    def _open_entries(self, entries) -> None:
        if entries:
            self.open_file(Path(entries[0].path))

    def open_file(self, path) -> None:
        try:
            path = Path(path)
        except TypeError:
            return
        if not path.exists():
            self.app.notify(f"路径不存在：{path}", "error")
            return
        if path.is_dir():
            self.app.notify(f"这是一个文件夹，不是数据库：{path.name}", "warning")
            return

        existing = self._windows.get(path)
        if existing is not None:
            existing.show()
            existing.raise_()
            existing.activateWindow()
            return

        window = DbWindow(path, self.app, on_closed=self._forget)
        if not window.loaded:
            window.deleteLater()
            return
        self._windows[path] = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _forget(self, window: DbWindow) -> None:
        for path, existing in list(self._windows.items()):
            if existing is window:
                self._windows.pop(path, None)
                break

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def on_unload(self) -> None:
        for window in list(self._windows.values()):
            try:
                window.close()
            except RuntimeError:
                pass
        self._windows.clear()
