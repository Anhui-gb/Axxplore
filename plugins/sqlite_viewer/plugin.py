"""SQLite 数据库查看器插件（第一阶段占位）。

后续版本将在此实现表结构浏览、数据分页查看与 SQL 执行。
目前仅完成插件框架接入：已注册顶部菜单、工具栏按钮与 .db/.sqlite/.sqlite3 文件打开方式占位。
使用标准库 sqlite3，不需要额外依赖。
"""
from __future__ import annotations

from core.plugin_base import AxxPlugin


class SqliteViewerPlugin(AxxPlugin):
    id = "sqlite_viewer"
    name = "SQLite 数据库查看器"
    version = "1.0.0"
    author = "Axxplore"
    description = "打开 SQLite 数据库文件并查看表结构与数据。"

    def register(self, app):
        self.app = app
        app.add_menu("工具/SQLite 数据库查看器", "打开数据库…", self.open_dialog, tooltip="选择 SQLite 数据库文件")
        app.add_tool("SQLite", self.open_dialog, tooltip="SQLite 数据库查看器")
        app.add_file_handler(
            ["db", "sqlite", "sqlite3", "db3"],
            self.open_file,
            name="SQLite 数据库查看器",
            description="查看 SQLite 数据库（占位）",
            priority=-10,
        )

    def open_dialog(self):
        """占位实现：后续版本在这里选择数据库文件并打开查看窗口。"""
        self.app.notify("SQLite 数据库查看器插件已加载，查看功能将在后续版本中提供。", "info")

    def open_file(self, path):
        """文件打开方式回调（占位）。"""
        self.app.notify(f"SQLite 数据库查看器将在后续版本中打开：{path}", "info")
