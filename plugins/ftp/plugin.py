"""FTP 远程管理插件：连接服务器，浏览、上传、下载、新建、重命名、删除。

只使用标准库 ``ftplib``（普通 FTP，支持 UTF-8 / GBK 文件名），
不依赖 paramiko，因此打包时无需额外依赖。SFTP 留待后续版本。
"""
from __future__ import annotations

from core.plugin_base import AxxPlugin

from .ftp_window import FtpWindow


class FtpPlugin(AxxPlugin):
    id = "ftp"
    name = "FTP 远程管理"
    version = "0.2.0"
    author = "Axxplore"
    description = "连接 FTP 服务器，浏览远程目录并上传、下载、重命名、删除文件。"

    def __init__(self) -> None:
        super().__init__()
        self._window: FtpWindow | None = None

    def register(self, app):
        self.app = app
        app.add_menu("工具/FTP 远程管理", "打开 FTP 面板…", self.open_panel,
                     tooltip="连接 FTP 服务器并管理远程文件")
        app.add_tool("FTP", self.open_panel, tooltip="FTP 远程管理")

    # ------------------------------------------------------------------
    # 入口
    # ------------------------------------------------------------------
    def open_panel(self):
        """打开（或复用）FTP 窗口。"""
        if self._window is None:
            self._window = FtpWindow(self.app, on_closed=self._forget)
        window = self._window
        window.show()
        window.raise_()
        window.activateWindow()
        window.host_edit.setFocus()
        if not window.session.connected:
            self.app.notify("填写服务器地址、端口和账号后点击“连接”。", "info")

    def _forget(self, _window) -> None:
        # 窗口只是隐藏，保留连接状态，下次打开还能继续用
        pass

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def on_unload(self) -> None:
        if self._window is not None:
            try:
                self._window.close()
                self._window.deleteLater()
            except RuntimeError:
                pass
            self._window = None
