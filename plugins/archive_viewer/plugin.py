"""压缩包预览插件：浏览 ZIP / JAR / APK / TAR 内容并安全提取。"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QFileDialog

from core.plugin_base import AxxPlugin

from .archive_window import ArchiveWindow

#: 双击默认用压缩包预览打开的扩展名
PRIMARY_EXTENSIONS = ["zip", "jar", "apk", "whl", "xpi", "tar", "tgz", "tbz2", "txz"]
#: 只出现在“打开方式”里的扩展名（单独 .gz/.xz 未必是 tar，避免劫持双击）
SECONDARY_EXTENSIONS = ["gz", "bz2", "xz"]


class ArchiveViewerPlugin(AxxPlugin):
    id = "archive_viewer"
    name = "压缩包预览"
    version = "0.1.0"
    author = "Axxplore"
    description = "浏览 ZIP / JAR / APK / TAR 压缩包内容，预览并安全提取其中的文件。"

    def __init__(self) -> None:
        super().__init__()
        self._windows: dict[Path, ArchiveWindow] = {}

    def register(self, app):
        self.app = app
        app.add_menu("工具/压缩包预览", "打开压缩包…", self.open_dialog,
                     tooltip="选择一个压缩包并浏览其中的文件")
        app.add_file_handler(
            PRIMARY_EXTENSIONS,
            self.open_file,
            name="压缩包预览",
            description="浏览压缩包内容并提取文件",
            priority=0,
        )
        app.add_file_handler(
            SECONDARY_EXTENSIONS,
            self.open_file,
            name="压缩包预览（TAR 系列）",
            description="尝试按 TAR 格式打开（仅当它确实是 tar 压缩包）",
            priority=-10,
        )
        app.add_context_action(
            "用压缩包预览打开",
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
            self.app, "选择压缩包", start_dir,
            "压缩包 (*.zip *.jar *.apk *.tar *.tgz *.tar.gz);;所有文件 (*)",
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
            self.app.notify(f"这是一个文件夹，不是压缩包：{path.name}", "warning")
            return

        existing = self._windows.get(path)
        if existing is not None:
            existing.show()
            existing.raise_()
            existing.activateWindow()
            return

        window = ArchiveWindow(path, self.app, on_closed=self._forget)
        if not getattr(window, "loaded", False):
            window.deleteLater()
            return
        self._windows[path] = window
        window.show()
        window.raise_()
        window.activateWindow()

    def _forget(self, window: ArchiveWindow) -> None:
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
