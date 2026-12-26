"""文本编辑器插件：双击文本文件（或右键“用文本编辑器编辑”）打开内置编辑器。"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QFileDialog

from core.plugin_base import AxxPlugin

from .editor_window import EditorWindow

#: 注册为默认打开方式的文本类扩展名
TEXT_EXTENSIONS = [
    "txt", "md", "markdown", "log", "json", "xml", "ini", "cfg", "conf", "yaml", "yml",
    "toml", "csv", "tsv", "py", "js", "ts", "html", "htm", "css", "sql", "bat", "cmd",
    "ps1", "sh", "c", "h", "cpp", "hpp", "java", "kt", "go", "rs", "properties", "gradle",
    "gitignore", "env", "regex", "pro", "patch", "diff",
]


class TextEditorPlugin(AxxPlugin):
    id = "text_editor"
    name = "文本编辑器"
    version = "0.1.0"
    author = "Axxplore"
    description = "查看并编辑 TXT/JSON/XML/INI/YAML 等文本文件，支持编码识别与备份保存。"

    def __init__(self) -> None:
        super().__init__()
        self._windows: dict[Path, EditorWindow] = {}

    def register(self, app):
        self.app = app
        app.add_menu("工具/文本编辑器", "打开文本文件…", self.open_dialog,
                     tooltip="选择一个文本文件并用内置编辑器打开")
        app.add_file_handler(
            TEXT_EXTENSIONS,
            self.open_file,
            name="文本编辑器",
            description="查看并编辑文本文件（只读打开，解锁后才能保存）",
            priority=0,
        )
        app.add_context_action(
            "用文本编辑器编辑",
            self._open_entries,
            predicate=lambda entries: len(entries) == 1 and not entries[0].is_dir,
            group="插件",
        )
        app.add_shortcut("Ctrl+Alt+E", self._open_active, description="文本编辑器：编辑当前选中文件")

    # ------------------------------------------------------------------
    # 入口
    # ------------------------------------------------------------------
    def open_dialog(self) -> None:
        start_dir = ""
        try:
            active = self.app.get_active_path()
            if active is not None:
                start_dir = str(active if Path(active).is_dir() else Path(active).parent)
        except Exception:  # noqa: BLE001 - 取不到目录就用默认目录
            start_dir = ""
        selected, _flt = QFileDialog.getOpenFileName(
            self.app, "选择文本文件", start_dir, "文本文件 (*.txt *.md *.json *.xml *.ini *.yaml *.log);;所有文件 (*)"
        )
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
            self.app.notify(f"这是一个文件夹，不是文本文件：{path.name}", "warning")
            return

        existing = self._windows.get(path)
        if existing is not None:
            existing.show()
            existing.raise_()
            existing.activateWindow()
            return

        window = EditorWindow(path, self.app, on_closed=self._forget)
        if not window.loaded:
            window.deleteLater()
            return
        self._windows[path] = window
        window.show()
        window.raise_()
        window.activateWindow()
        self.app.notify(f"已打开：{path.name}（默认只读，解锁后可编辑）", "info")

    def _forget(self, window: EditorWindow) -> None:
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
                window.editor.document().setModified(False)
                window.close()
            except RuntimeError:
                pass
        self._windows.clear()
