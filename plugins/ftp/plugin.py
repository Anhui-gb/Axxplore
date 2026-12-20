"""FTP 远程管理插件（第一阶段占位）。

后续版本将在此实现 FTP/SFTP 连接、远程目录浏览、上传与下载。
目前仅完成插件框架接入：主程序启动后可在工具栏和菜单中看到入口，
点击后提示功能尚未实现。依赖 paramiko 的代码必须放在方法内部按需导入，
避免未安装依赖时导致插件加载失败。
"""
from __future__ import annotations

from core.plugin_base import AxxPlugin


class FtpPlugin(AxxPlugin):
    id = "ftp"
    name = "FTP 远程管理"
    version = "1.0.0"
    author = "Axxplore"
    description = "连接 FTP 服务器并进行远程文件管理。"

    def register(self, app):
        self.app = app
        app.add_menu("工具/FTP 远程管理", "打开 FTP 面板", self.open_panel, tooltip="连接 FTP 服务器")
        app.add_tool("FTP", self.open_panel, tooltip="FTP 远程管理")

    def open_panel(self):
        """占位实现：后续版本在这里打开 FTP 远程面板。"""
        self.app.notify("FTP 插件已加载，远程文件管理功能将在后续版本中提供。", "info")
