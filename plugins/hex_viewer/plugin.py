"""十六进制查看器插件。

功能：
    * 顶部菜单“工具 → 十六进制查看器 → 打开文件…”。
    * 工具栏“十六进制”按钮。
    * 文件右键菜单“插件 → 用十六进制查看器打开”，以及任意文件的“打开方式 → 十六进制查看器”。

查看器按页读取文件（默认每页 4 KiB），支持翻页、跳到指定十六进制偏移，
因此打开几百 MB 甚至更大的文件也不会卡住界面。窗口为非模态，可同时打开多个。
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

from core.plugin_base import AxxPlugin

from .hex_window import HexWindow


class HexViewerPlugin(AxxPlugin):
    id = "hex_viewer"
    name = "十六进制查看器"
    version = "1.1.0"
    author = "Axxplore"
    description = "以十六进制方式查看二进制文件内容，支持翻页与按偏移跳转。"

    def __init__(self) -> None:
        super().__init__()
        self._windows: list[HexWindow] = []

    def register(self, app):
        self.app = app
        app.add_menu("工具/十六进制查看器", "打开文件…", self.open_dialog,
                     tooltip="选择一个文件并以十六进制方式查看")
        app.add_tool("十六进制", self.open_dialog, tooltip="十六进制查看器")
        # priority=-10：只出现在右键“打开方式”中，不会劫持双击（双击仍用系统默认程序）
        app.add_file_handler(
            "*",
            self.open_file,
            name="十六进制查看器",
            description="以十六进制方式查看文件内容",
            priority=-10,
        )
        app.add_context_action(
            "用十六进制查看器打开",
            self._open_selected,
            predicate=lambda entries: len(entries) == 1 and not entries[0].is_dir,
            group="插件",
        )

    # ------------------------------------------------------------------
    # 入口
    # ------------------------------------------------------------------
    def open_dialog(self):
        """弹出文件选择框，选择要查看的文件。"""
        start_dir = ""
        try:
            active = self.app.get_active_path()
            if active is not None:
                path = Path(active)
                start_dir = str(path if path.is_dir() else path.parent)
        except Exception:  # noqa: BLE001 - 取不到当前目录时退回默认
            start_dir = ""
        selected, _filter = QFileDialog.getOpenFileName(self.app, "选择要查看的文件", start_dir, "所有文件 (*)")
        if selected:
            self.open_file(Path(selected))

    def _open_selected(self, entries):
        """右键菜单回调：entries 为选中的 FileEntry 列表。"""
        if entries:
            self.open_file(entries[0].path)

    def open_file(self, path):
        """打开（或复用）该文件的十六进制窗口。"""
        try:
            path = Path(path)
        except TypeError:
            return
        if not path.exists():
            self.app.notify(f"路径不存在：{path}", "error")
            return
        if path.is_dir():
            self.app.notify(f"这是一个文件夹，不是文件：{path.name}", "warning")
            return

        # 同一文件已经打开则复用已有窗口
        for window in list(self._windows):
            if window.path == path:
                window.show()
                window.raise_()
                window.activateWindow()
                window._refresh()  # 文件可能已在外部被修改
                return

        window = HexWindow(path, self.app)
        window.finished.connect(lambda _result, w=window: self._forget(w))
        self._windows.append(window)
        window.show()
        window.raise_()
        window.activateWindow()
        self.app.notify(f"已用十六进制查看器打开：{path.name}", "info")

    def _forget(self, window: HexWindow) -> None:
        if window in self._windows:
            self._windows.remove(window)

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def on_unload(self) -> None:
        """插件被禁用 / 重载 / 卸载或程序退出时关闭本插件打开的所有窗口。"""
        for window in list(self._windows):
            try:
                window.close()
            except RuntimeError:
                pass
        self._windows.clear()
