"""快速预览插件：在右侧侧边栏预览选中的文件。

只有一套界面，图片、文本、二进制、文件夹与压缩包摘要都在这里分派；
后续音视频（F7）与点 9（F12）的预览会在 `PreviewPane.show_file` 里加分支。
"""
from __future__ import annotations

from pathlib import Path

from core.plugin_base import AxxPlugin

from .preview_pane import PreviewPane, PreviewScheduler


class PreviewToolsPlugin(AxxPlugin):
    id = "preview_tools"
    name = "快速预览"
    version = "0.1.0"
    author = "Axxplore"
    description = "在右侧侧边栏预览图片、文本、二进制内容与文件夹摘要。"

    def __init__(self) -> None:
        super().__init__()
        self.pane: PreviewPane | None = None
        self.scheduler: PreviewScheduler | None = None
        self.dock = None

    def register(self, app):
        self.app = app
        self.pane = PreviewPane(app)
        self.dock = app.add_sidebar("预览", self.pane, side="right")
        self.dock.setMinimumWidth(260)
        self.scheduler = PreviewScheduler(self.pane)

        for panel in app.panels:
            panel.selectionChanged.connect(self._schedule_refresh)
            panel.contentsChanged.connect(self._schedule_refresh)

        app.add_shortcut("Ctrl+Space", self._toggle, description="快速预览：显示 / 隐藏预览面板")
        app.add_menu("工具/快速预览", "刷新预览", self._schedule_refresh,
                     tooltip="重新读取当前选中项")

        self._schedule_refresh()

    # ------------------------------------------------------------------
    # 刷新
    # ------------------------------------------------------------------
    def _schedule_refresh(self) -> None:
        if self.scheduler is None:
            return
        try:
            paths = self.app.get_selected_paths()
        except Exception:  # noqa: BLE001 - 面板尚未就绪时不要打断插件加载
            paths = []
        self.scheduler.schedule([Path(p) for p in paths])

    def _toggle(self) -> None:
        if self.dock is None:
            return
        self.dock.setVisible(not self.dock.isVisible())
        if self.dock.isVisible():
            self._schedule_refresh()

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def on_unload(self) -> None:
        if self.scheduler is not None:
            self.scheduler.stop()
        if self.pane is not None:
            self.pane.image_canvas.clear()
            self.pane.text_view.clear()
        self.pane = None
        self.scheduler = None
