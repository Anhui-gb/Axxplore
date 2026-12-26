"""十六进制编辑器插件：查看并直接修改字节。

与旧的“十六进制查看器”并存：查看器按页只读、适合超大文件；
本插件增加编辑能力（单字节覆盖、撤销、查找、备份保存）。
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QFileDialog

from core.plugin_base import AxxPlugin

from .hex_window import HexEditorWindow


class HexEditorPlugin(AxxPlugin):
    id = "hex_editor"
    name = "十六进制编辑器"
    version = "0.1.0"
    author = "Axxplore"
    description = "十六进制查看与单字节编辑，支持撤销、查找、备份保存。"

    def __init__(self) -> None:
        super().__init__()
        self._windows: dict[Path, HexEditorWindow] = {}

    def register(self, app):
        self.app = app
        app.add_menu("工具/十六进制编辑器", "打开文件…", self.open_dialog,
                     tooltip="选择一个文件并以十六进制方式查看、编辑")
        app.add_tool("HEX 编辑", self.open_dialog, tooltip="十六进制编辑器（可编辑字节）")
        # priority=-10：只出现在右键“打开方式”，不劫持双击
        app.add_file_handler(
            "*",
            self.open_file,
            name="十六进制编辑器",
            description="以十六进制方式查看并修改字节",
            priority=-10,
        )
        app.add_context_action(
            "用十六进制编辑器打开",
            self._open_entries,
            predicate=lambda entries: len(entries) == 1 and not entries[0].is_dir,
            group="插件",
        )
        app.add_shortcut("Ctrl+Alt+H", self._open_active, description="十六进制编辑器：编辑当前选中文件")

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
        selected, _flt = QFileDialog.getOpenFileName(self.app, "选择要编辑的文件", start_dir, "所有文件 (*)")
        if selected:
            self.open_file(Path(selected))

    def _open_active(self) -> None:
        paths = self.app.get_selected_paths()
        if len(paths) == 1:
            self.open_file(Path(paths[0]))
        else:
            self.app.notify("请先选中一个文件。", "info")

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
            self.app.notify(f"这是一个文件夹，不是文件：{path.name}", "warning")
            return

        existing = self._windows.get(path)
        if existing is not None:
            existing.show()
            existing.raise_()
            existing.activateWindow()
            return

        window = HexEditorWindow(path, self.app, on_closed=self._forget)
        if not window.loaded:
            window.deleteLater()
            return
        self._windows[path] = window
        window.show()
        window.raise_()
        window.activateWindow()
        self.app.notify(f"已打开：{path.name}（只读，按 Ctrl+E 解锁编辑）", "info")

    def _forget(self, window: HexEditorWindow) -> None:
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
                window.force_close()
            except RuntimeError:
                pass
        self._windows.clear()
