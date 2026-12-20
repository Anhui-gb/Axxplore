"""HTTP 远程管理插件（第一阶段占位）。

后续版本将在此实现 HTTP/HTTPS 目录浏览与下载，以及可选的本地 HTTP 服务（flask）。
目前仅完成插件框架接入。requests / flask 依赖必须放在方法内部按需导入。
"""
from __future__ import annotations

from core.plugin_base import AxxPlugin


class HttpPlugin(AxxPlugin):
    id = "http"
    name = "HTTP 远程管理"
    version = "1.0.0"
    author = "Axxplore"
    description = "浏览 HTTP 服务器目录并进行文件下载。"

    def register(self, app):
        self.app = app
        app.add_menu("工具/HTTP 远程管理", "打开 HTTP 面板", self.open_panel, tooltip="连接 HTTP 服务器")
        app.add_tool("HTTP", self.open_panel, tooltip="HTTP 远程管理")

    def open_panel(self):
        """占位实现：后续版本在这里打开 HTTP 远程面板。"""
        self.app.notify("HTTP 插件已加载，HTTP 远程管理功能将在后续版本中提供。", "info")
