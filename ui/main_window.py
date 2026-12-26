"""Axxplore 主窗口。

除了组织双面板界面，主窗口还充当插件宿主（插件 register(app) 中的 app）。
插件可用的注册与查询接口见 ``core/plugin_base.py`` 的模块说明。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QRect, Qt, QTimer, QUrl
from PyQt6.QtGui import QAction, QDesktopServices, QGuiApplication, QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSplitter,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.config_manager import ConfigManager
from core.file_operations import (
    FileEntry,
    FileOperationError,
    build_copy_plan,
    create_folder,
    delete_paths,
    execute_copy_plan,
    execute_move_plan,
    get_free_space,
    rename_path,
)
from core.path_utils import default_start_path, human_size
from core.runtime_info import is_running_as_admin
from core.plugin_manager import STATE_DISABLED, STATE_ERROR, STATE_INCOMPLETE, PluginManager
from core.task_manager import STATUS_CANCELLED, STATUS_FAILED, TaskManager
from ui import icons, styles
from ui.about_dialog import AboutDialog
from ui.file_panel import FilePanel
from ui.plugin_dialog import PluginManagerDialog
from ui.status_bar import StatusBar, TaskListDialog
from ui.toolbar import MainToolBar

APP_TITLE = "Axxplore"
APP_TAGLINE = "双面板文件管理器"


@dataclass
class FileHandler:
    """插件注册的文件打开方式。"""

    id: str
    name: str
    description: str
    extensions: set[str]
    callback: Callable[[Path], Any]
    priority: int
    order: int


@dataclass
class ContextAction:
    """插件注册的文件右键菜单动作。"""

    text: str
    callback: Callable[[list[FileEntry]], Any]
    predicate: Callable[[list[FileEntry]], bool] | None
    group: str
    order: int


class MainWindow(QMainWindow):
    def __init__(
        self,
        config: ConfigManager,
        logger: logging.Logger,
        plugins_dir: str | Path,
        plugins_enabled: bool = True,
        parent=None,
    ):
        super().__init__(parent)
        self.config = config
        self.logger = logger
        self.plugins_dir = Path(plugins_dir)
        self.plugins: PluginManager | None = None

        self.tasks = TaskManager(self)
        self._clipboard_mode = ""
        self._clipboard_paths: list[Path] = []
        self._active_index = int(config.get("active_panel", 0) or 0)
        self._file_handlers: list[FileHandler] = []
        self._handlers_by_id: dict[str, FileHandler] = {}
        self._context_actions: list[ContextAction] = []
        self._plugin_sequence = 0
        self._sidebar_docks: list[QDockWidget] = []
        self._sidebar_toggle_actions: list[QAction] = []
        self._sidebar_separator: QAction | None = None
        self._shown_once = False
        self._is_admin = is_running_as_admin()

        self.setWindowTitle(f"{APP_TITLE} — {APP_TAGLINE}")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(980, 620)

        self._build_ui()
        self._build_toolbar()
        self._build_menus()
        self._build_statusbar()
        self._connect_tasks()
        self._create_shortcuts()
        self._setup_plugins(plugins_enabled)
        self._restore_state()

    # ==================================================================
    # 界面搭建
    # ==================================================================
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("centralRoot")
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.admin_banner = self._build_admin_banner(central)
        layout.addWidget(self.admin_banner)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, central)
        self.splitter.setObjectName("mainSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)

        self.panels: list[FilePanel] = []
        for index, label in enumerate(("左侧", "右侧")):
            state = self.config.panel_state(index)
            panel = FilePanel(
                self.tasks,
                side_label=label,
                sort_by=state.get("sort_by", "name"),
                sort_desc=bool(state.get("sort_desc", False)),
                show_hidden=bool(state.get("show_hidden", False)),
                parent=self.splitter,
            )
            self.splitter.addWidget(panel)
            self.panels.append(panel)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        layout.addWidget(self.splitter)
        self.setCentralWidget(central)

        for index, panel in enumerate(self.panels):
            self._connect_panel(panel, index)

    def _build_admin_banner(self, parent: QWidget) -> QWidget:
        """管理员权限提示条：只在本次以管理员启动时出现，可手动关闭。"""
        banner = QFrame(parent)
        banner.setObjectName("adminBanner")
        banner.setFixedHeight(34)
        banner.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        banner.setStyleSheet(
            "QFrame#adminBanner {"
            " background-color: rgba(77, 163, 255, 0.14);"
            f" border-bottom: 1px solid {styles.BORDER};"
            "}"
        )
        row = QHBoxLayout(banner)
        row.setContentsMargins(12, 6, 8, 6)
        row.setSpacing(8)

        icon = QLabel(banner)
        icon.setPixmap(icons.get_icon("info").pixmap(16, 16))
        icon.setFixedSize(18, 18)
        row.addWidget(icon)

        text = QLabel("已使用管理员权限运行 Axxplore，现在可以访问更多系统位置", banner)
        text.setStyleSheet(f"color: {styles.TEXT}; font-size: 9pt;")
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(text, 1)

        close = QToolButton(banner)
        close.setText("✕")
        close.setToolTip("关闭提示")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setAutoRaise(True)
        close.setFixedSize(24, 22)
        close.clicked.connect(banner.hide)
        row.addWidget(close)

        banner.setVisible(self._is_admin)
        if self._is_admin:
            self.logger.info("检测到管理员权限启动，已显示权限提示条")
        return banner

    def _connect_panel(self, panel: FilePanel, index: int) -> None:
        panel.activated.connect(lambda i=index: self.set_active_panel(i))
        panel.directoryChanged.connect(lambda path, i=index: self._on_panel_directory_changed(i, path))
        panel.sortChanged.connect(lambda field, desc, i=index: self._on_panel_sort_changed(i, field, desc))
        panel.contentsChanged.connect(self._on_panel_contents_changed)
        panel.selectionChanged.connect(self._on_panel_contents_changed)
        panel.errorOccurred.connect(self._show_error)
        panel.openFileRequested.connect(self._open_file)
        panel.openWithRequested.connect(self._open_with)
        panel.copyRequested.connect(self._cmd_copy)
        panel.cutRequested.connect(self._cmd_cut)
        panel.pasteRequested.connect(self._cmd_paste)
        panel.deleteRequested.connect(self._cmd_delete)
        panel.renameRequested.connect(self._cmd_rename)
        panel.newFolderRequested.connect(self._cmd_new_folder)
        panel.copyPathRequested.connect(self._cmd_copy_path)
        panel.copyToOtherRequested.connect(self._cmd_transfer_to_other)
        panel.refreshRequested.connect(self._cmd_refresh)
        panel.dropRequested.connect(self._on_drop)
        panel.contextMenuAboutToShow.connect(self._extend_context_menu)
        panel.set_clipboard_provider(self._clipboard_info)
        panel.set_open_handlers_provider(self._open_handler_choices)

    def _tool_action(self, icon_name: str, tooltip: str, slot: Callable, text: str = "") -> QAction:
        action = QAction(icons.get_icon(icon_name), text, self)
        action.setToolTip(tooltip)
        action.setStatusTip(tooltip)
        action.triggered.connect(lambda _checked=False, s=slot: s())
        return action

    def _build_toolbar(self) -> None:
        self.toolbar = MainToolBar(self)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)

        self.toolbar.add_action(self._tool_action("new_folder", "新建文件夹 (Ctrl+Shift+N)", self._cmd_new_folder))
        self.toolbar.add_action(self._tool_action("copy", "复制 (Ctrl+C)", self._cmd_copy))
        self.toolbar.add_action(self._tool_action("cut", "剪切 (Ctrl+X)", self._cmd_cut))
        self.toolbar.add_action(self._tool_action("paste", "粘贴 (Ctrl+V)", self._cmd_paste))
        self.toolbar.add_action(self._tool_action("delete", "删除 (Delete)", self._cmd_delete))
        self.toolbar.add_separator()
        self.toolbar.add_action(
            self._tool_action("copy_to", "把选中项目复制到另一面板 (F6)", lambda: self._cmd_transfer_to_other(False), "复制到另一面板"),
            text_beside=True,
        )
        self.toolbar.add_action(
            self._tool_action("move_to", "把选中项目移动到另一面板 (Shift+F6)", lambda: self._cmd_transfer_to_other(True), "移动到另一面板"),
            text_beside=True,
        )
        self.toolbar.add_separator()
        self.toolbar.add_action(self._tool_action("refresh", "刷新两个面板 (F5)", self._cmd_refresh))
        self.toolbar.add_action(self._tool_action("search", "搜索当前文件夹 (Ctrl+F)", self._cmd_search))
        self.act_hidden = self._tool_action("eye", "显示 / 隐藏隐藏文件 (Ctrl+H)", self._cmd_toggle_hidden)
        self.act_hidden.setCheckable(True)
        self.toolbar.add_action(self.act_hidden)
        self.toolbar.add_separator()
        self.act_plugins = self._tool_action("plugins", "插件管理 (Ctrl+Shift+P)", self._cmd_plugins, "插件")
        self.toolbar.add_action(self.act_plugins, text_beside=True)

    def _menu_action(self, menu: QMenu, text: str, slot: Callable, icon_name: str | None = None,
                     hint: str | None = None, checkable: bool = False) -> QAction:
        label = f"{text}\t{hint}" if hint else text
        action = QAction(icons.get_icon(icon_name) if icon_name else QIcon(), label, self)
        action.setCheckable(checkable)
        if checkable:
            action.triggered.connect(lambda checked=False, s=slot: s(checked))
        else:
            action.triggered.connect(lambda _checked=False, s=slot: s())
        menu.addAction(action)
        return action

    def _build_menus(self) -> None:
        bar = self.menuBar()

        # ---- 文件 ----
        self.menu_file = bar.addMenu("文件(&F)")
        self._menu_action(self.menu_file, "新建文件夹", self._cmd_new_folder, "new_folder", "Ctrl+Shift+N")
        self._menu_action(self.menu_file, "复制完整路径", self._cmd_copy_path, None, "Ctrl+Shift+C")
        self.menu_file.addSeparator()
        self._menu_action(self.menu_file, "退出", self.close, None, "Ctrl+Q")

        # ---- 编辑 ----
        self.menu_edit = bar.addMenu("编辑(&E)")
        self._menu_action(self.menu_edit, "复制", self._cmd_copy, "copy", "Ctrl+C")
        self._menu_action(self.menu_edit, "剪切", self._cmd_cut, "cut", "Ctrl+X")
        self._menu_action(self.menu_edit, "粘贴到当前面板", self._cmd_paste, "paste", "Ctrl+V")
        self.menu_edit.addSeparator()
        self._menu_action(self.menu_edit, "复制到另一面板", lambda: self._cmd_transfer_to_other(False), "copy_to", "F6")
        self._menu_action(self.menu_edit, "移动到另一面板", lambda: self._cmd_transfer_to_other(True), "move_to", "Shift+F6")
        self.menu_edit.addSeparator()
        self._menu_action(self.menu_edit, "重命名", self._cmd_rename, "rename", "F2")
        self._menu_action(self.menu_edit, "删除", self._cmd_delete, "delete", "Delete")
        self.menu_edit.addSeparator()
        self._menu_action(self.menu_edit, "搜索当前文件夹", self._cmd_search, "search", "Ctrl+F")
        self._menu_action(self.menu_edit, "全选", self._cmd_select_all, None, "Ctrl+A")

        # ---- 查看 ----
        self.menu_view = bar.addMenu("查看(&V)")
        self._menu_action(self.menu_view, "后退", self._cmd_back, "back", "Alt+←")
        self._menu_action(self.menu_view, "前进", self._cmd_forward, "forward", "Alt+→")
        self._menu_action(self.menu_view, "上级目录", self._cmd_up, "up", "Alt+↑")
        self._menu_action(self.menu_view, "此电脑（磁盘列表）", self._cmd_drives, "drives", "Alt+Home")
        self._menu_action(self.menu_view, "刷新", self._cmd_refresh, "refresh", "F5")
        self.menu_view.addSeparator()
        self.menu_act_hidden = self._menu_action(self.menu_view, "显示隐藏文件", self._cmd_toggle_hidden, "eye", "Ctrl+H", checkable=True)
        self._menu_action(self.menu_view, "切换活动面板", self._cmd_switch_panel, None, "Tab")
        self.menu_view.addSeparator()
        self._view_plugins_anchor = self.menu_view.addSeparator()

        # ---- 工具 ----
        self.menu_tools = bar.addMenu("工具(&T)")
        self._menu_action(self.menu_tools, "后台任务…", self._cmd_tasks, "tasks", None)
        self.menu_tools.addSeparator()
        self._menu_action(self.menu_tools, "插件管理…", self._cmd_plugins, "plugins", "Ctrl+Shift+P")

        # ---- 插件 ----
        self.menu_plugins = bar.addMenu("插件(&P)")
        self._menu_action(self.menu_plugins, "插件管理…", self._cmd_plugins, "plugins", "Ctrl+Shift+P")
        self._menu_action(self.menu_plugins, "重新加载全部插件", self._cmd_reload_plugins, "refresh")
        self.menu_plugins.addSeparator()

        # ---- 帮助 ----
        self.menu_help = bar.addMenu("帮助(&H)")
        self._menu_action(self.menu_help, "快捷键说明", self._cmd_shortcuts_help, "info", None)
        self._menu_action(self.menu_help, "关于 Axxplore", self._cmd_about, "info", None)

    def _build_statusbar(self) -> None:
        self.status = StatusBar(self)
        self.setStatusBar(self.status)
        self.status.cancelRequested.connect(self.tasks.cancel)
        self.status.tasksDialogRequested.connect(self._cmd_tasks)

    def _connect_tasks(self) -> None:
        self.tasks.taskAdded.connect(self._refresh_task_indicator)
        self.tasks.taskProgress.connect(self._refresh_task_indicator)
        self.tasks.taskFinished.connect(self._on_task_finished)
        self.tasks.tasksChanged.connect(self._refresh_task_indicator)

    def _create_shortcuts(self) -> None:
        bindings: list[tuple[str, Callable]] = [
            ("F5", self._cmd_refresh),
            ("Ctrl+F", self._cmd_search),
            ("Ctrl+H", self._cmd_toggle_hidden),
            ("F6", lambda: self._cmd_transfer_to_other(False)),
            ("Shift+F6", lambda: self._cmd_transfer_to_other(True)),
            ("Ctrl+Shift+N", self._cmd_new_folder),
            ("Ctrl+Shift+P", self._cmd_plugins),
            ("Ctrl+Shift+C", self._cmd_copy_path),
            ("Alt+Left", self._cmd_back),
            ("Alt+Right", self._cmd_forward),
            ("Alt+Up", self._cmd_up),
            ("Alt+Home", self._cmd_drives),
            ("Tab", self._cmd_switch_panel),
            ("Ctrl+Q", self.close),
        ]
        self._shortcuts: list[QShortcut] = []
        for key, callback in bindings:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(callback)
            shortcut.activatedAmbiguously.connect(lambda k=key: self.logger.warning("快捷键冲突：%s", k))
            self._shortcuts.append(shortcut)

    # ==================================================================
    # 状态恢复与保存
    # ==================================================================
    def _restore_state(self) -> None:
        window = self.config.window_state()
        width = int(window.get("width") or 1280)
        height = int(window.get("height") or 820)
        self.resize(max(980, width), max(620, height))
        self._start_maximized = bool(window.get("maximized", False))
        x, y = window.get("x"), window.get("y")
        if isinstance(x, int) and isinstance(y, int):
            rect = QRect(x, y, width, height)
            screens = QGuiApplication.screens()
            if any(screen.availableGeometry().intersects(rect) for screen in screens):
                self.move(x, y)

        sizes = window.get("splitter") or [1, 1]
        try:
            self.splitter.setSizes([max(1, int(v)) for v in sizes][:2])
        except (TypeError, ValueError):
            self.splitter.setSizes([1, 1])

        for index, panel in enumerate(self.panels):
            state = self.config.panel_state(index)
            panel.apply_sort(state.get("sort_by", "name"), bool(state.get("sort_desc", False)), notify=False)
            if index == 0:
                # 左侧面板始终从「此电脑」开始，不恢复上次浏览的目录
                panel.show_drives(emit_signal=False)
                continue
            path = state.get("path") or str(default_start_path())
            if not Path(path).is_dir():
                path = default_start_path()
            panel.set_path(path, add_history=True, emit_signal=False)

        if self._is_admin:
            self.notify("已使用管理员权限运行 Axxplore，现在可以访问更多系统位置", "info")

        self._active_index = int(self.config.get("active_panel", 0) or 0)
        if self._active_index not in (0, 1):
            self._active_index = 0
        self.set_active_panel(self._active_index, save=False)

        show_hidden = any(panel.show_hidden() for panel in self.panels)
        for action in (self.act_hidden, getattr(self, "menu_act_hidden", None)):
            if action is not None:
                action.blockSignals(True)
                action.setChecked(show_hidden)
                action.blockSignals(False)

    def _save_state(self) -> None:
        cfg = self.config
        if self.isMaximized() or self.isFullScreen():
            geometry = self.normalGeometry()
        else:
            geometry = self.geometry()
        cfg.set_window_state(
            width=geometry.width(),
            height=geometry.height(),
            x=geometry.x(),
            y=geometry.y(),
            maximized=self.isMaximized(),
            splitter=[int(v) for v in self.splitter.sizes()],
        )
        for index, panel in enumerate(self.panels):
            field, desc = panel.sort_state()
            cfg.set_panel_state(
                index,
                path=str(panel.current_path()),
                sort_by=field,
                sort_desc=desc,
                show_hidden=panel.show_hidden(),
            )
        cfg.set("active_panel", self._active_index)
        if cfg.save():
            self.logger.info("配置已保存：%s", cfg.path)
        else:
            self.logger.warning("配置保存失败：%s", cfg.path)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._shown_once:
            self._shown_once = True
            if getattr(self, "_start_maximized", False):
                QTimer.singleShot(0, self.showMaximized)

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            self._save_state()
        except Exception:  # noqa: BLE001
            self.logger.exception("保存配置时出错")
        if self.plugins is not None:
            try:
                self.plugins.unload_all()
            except Exception:  # noqa: BLE001
                self.logger.exception("卸载插件时出错")
        if self.tasks.has_running_tasks():
            self.tasks.cancel_all()
            if not self.tasks.shutdown(3000):
                self.logger.warning("仍有后台任务未在 3 秒内结束，程序将退出。")
        self.logger.info("Axxplore 已退出")
        super().closeEvent(event)

    # ==================================================================
    # 面板辅助
    # ==================================================================
    def get_panel(self, index: int) -> FilePanel:
        return self.panels[0 if index <= 0 else 1]

    def get_active_panel(self) -> FilePanel:
        return self.panels[self._active_index]

    def get_inactive_panel(self) -> FilePanel:
        return self.panels[1 - self._active_index]

    def get_active_path(self) -> Path:
        """当前活动面板正在显示的目录。"""
        return self.get_active_panel().current_path()

    def get_selected_paths(self) -> list[Path]:
        """当前活动面板中选中的路径（文件选择结果）。"""
        return self.get_active_panel().selected_paths()

    def set_active_panel(self, index: int, focus: bool = False, save: bool = True) -> None:
        index = 0 if index <= 0 else 1
        self._active_index = index
        for i, panel in enumerate(self.panels):
            panel.set_active_visual(i == index)
        if focus:
            self.panels[index].view.setFocus()
        if save:
            self.config.set("active_panel", index)
        self._refresh_status()

    def refresh_panels(self) -> None:
        for panel in self.panels:
            panel.refresh()

    def _on_panel_directory_changed(self, index: int, path: str) -> None:
        self.config.set_panel_state(index, path=path)
        if index == self._active_index:
            self._refresh_status()

    def _on_panel_sort_changed(self, index: int, field: str, desc: bool) -> None:
        self.config.set_panel_state(index, sort_by=field, sort_desc=desc)

    def _on_panel_contents_changed(self) -> None:
        sender = self.sender()
        if sender is None or sender is self.get_active_panel():
            self._refresh_status()

    def _refresh_status(self) -> None:
        if not hasattr(self, "status"):
            return
        panel = self.get_active_panel()
        self.status.set_panel_info(panel.contents_summary())
        self.status.set_selection_info(panel.selection_summary())
        self.status.set_free_space(get_free_space(panel.current_path()))

    def _refresh_task_indicator(self, *_args) -> None:
        if not hasattr(self, "status"):
            return
        visible = self.tasks.visible_active_tasks()
        all_active = self.tasks.active_tasks()
        self.status.update_task(visible[0] if visible else None, len(visible))
        self.status.set_task_summary(len(all_active), len(self.tasks.all_tasks()))

    def _on_task_finished(self, task_id: str, ok: bool) -> None:
        task = self.tasks.get(task_id)
        if task is None or task.silent:
            return
        if task.status == STATUS_CANCELLED:
            self.status.flash_message(f"已取消：{task.title}", "warning")
        elif task.status == STATUS_FAILED:
            self.status.flash_message(f"{task.title} 失败：{task.error}", "error", 8000)

    def _show_error(self, message: str) -> None:
        self.logger.warning(message)
        self.status.flash_message(message, "error", 8000)
        QMessageBox.warning(self, "无法完成操作", message)

    def _flash(self, message: str, level: str = "info") -> None:
        self.status.flash_message(message, level, 5000)

    # ==================================================================
    # 命令：导航 / 选择
    # ==================================================================
    def _cmd_refresh(self, *_args) -> None:
        self.refresh_panels()
        self._flash("已刷新", "info")

    def _cmd_back(self, *_args) -> None:
        self.get_active_panel().go_back()

    def _cmd_forward(self, *_args) -> None:
        self.get_active_panel().go_forward()

    def _cmd_up(self, *_args) -> None:
        self.get_active_panel().go_up()

    def _cmd_drives(self, *_args) -> None:
        self.get_active_panel().show_drives()
        self._flash("已切换到「此电脑」", "info")

    def _cmd_search(self, *_args) -> None:
        self.get_active_panel().focus_search()

    def _cmd_switch_panel(self, *_args) -> None:
        self.set_active_panel(1 - self._active_index, focus=True)

    def _cmd_select_all(self, *_args) -> None:
        self.get_active_panel().view.selectAll()

    def _cmd_toggle_hidden(self, checked=None) -> None:
        if checked is None:
            checked = not any(panel.show_hidden() for panel in self.panels)
        checked = bool(checked)
        for index, panel in enumerate(self.panels):
            panel.set_show_hidden(checked)
            self.config.set_panel_state(index, show_hidden=checked)
        for action in (self.act_hidden, getattr(self, "menu_act_hidden", None)):
            if action is not None and action.isChecked() != checked:
                action.blockSignals(True)
                action.setChecked(checked)
                action.blockSignals(False)
        self._flash("已显示隐藏文件" if checked else "已隐藏隐藏文件")

    # ==================================================================
    # 剪贴板
    # ==================================================================
    def _clipboard_info(self) -> tuple[str, list[str]]:
        return self._clipboard_mode, [str(p) for p in self._clipboard_paths]

    def _set_clipboard(self, mode: str, paths: list[Path]) -> None:
        self._clipboard_mode = mode
        self._clipboard_paths = list(paths)

    def _clear_clipboard(self) -> None:
        self._clipboard_mode = ""
        self._clipboard_paths = []

    def _cmd_copy(self, *_args) -> None:
        panel = self.get_active_panel()
        paths = panel.selected_paths()
        if not paths:
            self._flash("请先选择要复制的文件或文件夹", "warning")
            return
        self._set_clipboard("copy", paths)
        self._flash(f"已复制 {len(paths)} 个项目，可在任一面板粘贴（Ctrl+V）")

    def _cmd_cut(self, *_args) -> None:
        panel = self.get_active_panel()
        paths = panel.selected_paths()
        if not paths:
            self._flash("请先选择要剪切的文件或文件夹", "warning")
            return
        self._set_clipboard("cut", paths)
        self._flash(f"已剪切 {len(paths)} 个项目，粘贴后将移动到目标文件夹（Ctrl+V）")

    def _panel_directory(self, panel: FilePanel) -> Path | None:
        """返回面板当前目录；面板停留在「此电脑」时给出提示并返回 None。"""
        if panel.is_drives_mode():
            self._flash("「此电脑」视图不能作为操作目标，请先进入一个磁盘", "warning")
            return None
        return panel.current_path()

    def _cmd_paste(self, *_args) -> None:
        if not self._clipboard_paths:
            self._flash("剪贴板中没有文件，请先复制或剪切", "warning")
            return
        panel = self.get_active_panel()
        dest = self._panel_directory(panel)
        if dest is None:
            return
        if not dest.is_dir():
            self._flash(f"目标文件夹不存在：{dest}", "error")
            return
        sources = list(self._clipboard_paths)
        move = self._clipboard_mode == "cut"
        missing = [p for p in sources if not p.exists() and not p.is_symlink()]
        if missing:
            self._flash(f"源文件已不存在：{missing[0].name}", "error")
            self._clear_clipboard()
            return
        if move and all(p.parent == dest for p in sources):
            self._flash("源和目标位于同一文件夹，无需移动", "warning")
            return
        self._start_transfer(sources, dest, move=move, clear_clipboard_after=move)

    def _cmd_copy_path(self, *_args) -> None:
        paths = self.get_active_panel().selected_paths()
        if not paths:
            self._flash("请先选择项目", "warning")
            return
        QApplication.clipboard().setText("\n".join(str(p) for p in paths))
        self._flash(f"已复制 {len(paths)} 个路径到剪贴板", "success")

    # ==================================================================
    # 文件操作
    # ==================================================================
    @staticmethod
    def _preview_names(items: list, limit: int = 5) -> str:
        names = [getattr(item, "name", None) or Path(str(item)).name for item in items]
        text = "、".join(names[:limit])
        if len(names) > limit:
            text += f" 等共 {len(names)} 项"
        return text

    def _start_transfer(self, sources: list[Path], dest: Path, *, move: bool, clear_clipboard_after: bool = False) -> None:
        verb = "移动" if move else "复制"
        title = f"{verb} {len(sources)} 个项目"
        sources = [Path(s) for s in sources]
        dest = Path(dest)
        self.logger.info("%s：%s → %s", title, self._preview_names(sources), dest)

        def job(progress, cancel):
            plan = build_copy_plan(sources, dest, move=move)
            if move:
                execute_move_plan(plan, progress, cancel)
            else:
                execute_copy_plan(plan, progress, cancel)
            return plan

        def finished(task, ok: bool) -> None:
            if ok:
                plan = task.result
                count = len(plan.items) if plan is not None else len(sources)
                self._flash(f"已{verb} {count} 个项目到 “{dest}”", "success")
                if clear_clipboard_after and self._clipboard_mode == "cut":
                    self._clear_clipboard()
            elif task.status == STATUS_CANCELLED:
                self._flash(f"已取消{title}", "warning")
            else:
                QMessageBox.warning(self, f"{title}失败", task.error or "发生未知错误，详情请查看日志。")
            self.refresh_panels()

        self.tasks.submit(title, job, on_finished=finished)

    def _cmd_transfer_to_other(self, move: bool = False) -> None:
        source_panel = self.get_active_panel()
        other_panel = self.get_inactive_panel()
        paths = source_panel.selected_paths()
        if not paths:
            self._flash("请先在当前面板选择要" + ("移动" if move else "复制") + "的项目", "warning")
            return
        dest = self._panel_directory(other_panel)
        if dest is None:
            return
        if not dest.is_dir():
            self._flash(f"目标文件夹不存在：{dest}", "error")
            return
        if move and all(p.parent == dest for p in paths):
            self._flash("对侧面板正位于同一文件夹，无需移动", "warning")
            return
        if source_panel.is_searching():
            self._flash("搜索结果的来源目录可能不同，已按路径复制到对侧面板当前文件夹")
        self._start_transfer(paths, dest, move=move)

    def _on_drop(self, paths: list, target_dir: str, move: bool) -> None:
        dest = Path(target_dir)
        sources = [Path(p) for p in paths]
        if not sources:
            return
        if not dest.is_dir():
            self._flash(f"目标文件夹不存在：{dest}", "error")
            return
        if move and all(p.parent == dest for p in sources):
            self._flash("源和目标位于同一文件夹，无需移动", "warning")
            return
        self._start_transfer(sources, dest, move=move)

    def _cmd_delete(self, *_args) -> None:
        panel = self.get_active_panel()
        entries = panel.selected_entries()
        if not entries:
            self._flash("请先选择要删除的项目", "warning")
            return
        paths = [entry.path for entry in entries]
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("确认删除")
        box.setText(f"确定要永久删除选中的 {len(paths)} 个项目吗？")
        box.setInformativeText("删除后无法从回收站恢复。\n\n" + self._preview_names(entries, 6))
        delete_button = box.addButton("永久删除", QMessageBox.ButtonRole.DestructiveRole)
        cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_button)
        box.setEscapeButton(cancel_button)
        box.exec()
        if box.clickedButton() is not delete_button:
            return

        def job(progress, cancel):
            return delete_paths(paths, progress=progress, cancel=cancel)

        def finished(task, ok: bool) -> None:
            if ok:
                errors = task.result or []
                deleted = len(paths) - len(errors)
                if errors:
                    shown = "\n".join(f"· {e}" for e in errors[:8])
                    more = f"\n…… 另有 {len(errors) - 8} 项" if len(errors) > 8 else ""
                    QMessageBox.warning(
                        self,
                        "部分项目未能删除",
                        f"已删除 {deleted} 项，以下 {len(errors)} 项未能删除：\n\n{shown}{more}",
                    )
                else:
                    self._flash(f"已删除 {deleted} 个项目", "success")
            elif task.status == STATUS_CANCELLED:
                self._flash("已取消删除（已删除的项目不会恢复）", "warning")
            else:
                QMessageBox.warning(self, "删除失败", task.error or "发生未知错误，详情请查看日志。")
            self.refresh_panels()

        self.tasks.submit(f"删除 {len(paths)} 个项目", job, on_finished=finished)

    def _cmd_rename(self, *_args) -> None:
        panel = self.get_active_panel()
        entries = panel.selected_entries()
        if len(entries) != 1:
            self._flash("请选择一个项目后再重命名", "warning")
            return
        entry = entries[0]
        new_name, ok = QInputDialog.getText(
            self, "重命名", f"为 “{entry.name}” 输入新名称：", QLineEdit.EchoMode.Normal, entry.name
        )
        if not ok:
            return
        new_name = (new_name or "").strip()
        if not new_name or new_name == entry.name:
            return
        try:
            new_path = rename_path(entry.path, new_name)
        except FileOperationError as exc:
            QMessageBox.warning(self, "重命名失败", exc.message)
            return
        panel.select_after_refresh(new_path)
        self._flash(f"已重命名为 “{new_path.name}”", "success")

    def _cmd_new_folder(self, *_args) -> None:
        panel = self.get_active_panel()
        parent = self._panel_directory(panel)
        if parent is None:
            return
        if not parent.is_dir():
            self._flash(f"当前文件夹不存在：{parent}", "error")
            return
        name, ok = QInputDialog.getText(self, "新建文件夹", "请输入文件夹名称：", QLineEdit.EchoMode.Normal, "新建文件夹")
        if not ok:
            return
        name = (name or "").strip()
        if not name:
            return
        try:
            folder = create_folder(parent, name)
        except FileOperationError as exc:
            QMessageBox.warning(self, "新建文件夹失败", exc.message)
            return
        if panel.is_searching():
            panel.clear_search()
        panel.select_after_refresh(folder)
        self._flash(f"已新建文件夹 “{folder.name}”", "success")

    # ==================================================================
    # 打开文件
    # ==================================================================
    def _handlers_for(self, path: Path) -> list[FileHandler]:
        suffix = path.suffix.lower()
        candidates = [h for h in self._file_handlers if "*" in h.extensions or suffix in h.extensions]
        candidates.sort(key=lambda h: (-h.priority, h.order))
        return candidates

    def _open_handler_choices(self, path_str: str) -> list[tuple[str, str]]:
        return [(handler.name, handler.id) for handler in self._handlers_for(Path(path_str))]

    def _open_file(self, path_str: str) -> None:
        """双击 / 回车打开文件。

        只有 ``priority >= 0`` 的打开方式才会成为默认方式；``priority < 0`` 的插件
        打开方式（如十六进制查看器）只出现在右键“打开方式”菜单里，不劫持双击。
        """
        path = Path(path_str)
        handlers = [h for h in self._handlers_for(path) if h.priority >= 0]
        if handlers:
            handlers[0].callback(path)
            return
        self._open_with_os(path)

    def _open_with_os(self, path: Path) -> None:
        if not path.exists():
            self._flash(f"文件不存在：{path}", "error")
            return
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if not ok:
            self.logger.warning("无法用系统默认程序打开：%s", path)
            QMessageBox.warning(self, "无法打开文件", f"系统没有找到可以打开此文件的程序：\n{path.name}")

    def _open_with(self, path_str: str, handler_id: str) -> None:
        path = Path(path_str)
        if handler_id == "__os__":
            self._open_with_os(path)
            return
        handler = self._handlers_by_id.get(handler_id)
        if handler is None:
            self._flash("该打开方式已不可用（对应的插件可能已被禁用）", "warning")
            return
        handler.callback(path)

    # ==================================================================
    # 杂项命令
    # ==================================================================
    def _cmd_tasks(self, *_args) -> None:
        dialog = TaskListDialog(self.tasks, self)
        dialog.exec()

    def _cmd_plugins(self, *_args) -> None:
        if self.plugins is None:
            return
        dialog = PluginManagerDialog(self.plugins, self.config.log_dir, self)
        dialog.exec()
        self._report_plugin_errors(quiet=True)
        self._refresh_status()

    def _cmd_reload_plugins(self, *_args) -> None:
        if self.plugins is None:
            return
        self.plugins.reload_all()
        self._report_plugin_errors(quiet=False)

    def _cmd_shortcuts_help(self, *_args) -> None:
        text = (
            "<b>文件操作</b><br>"
            "复制 Ctrl+C　剪切 Ctrl+X　粘贴 Ctrl+V　删除 Delete　重命名 F2<br>"
            "新建文件夹 Ctrl+Shift+N　复制完整路径 Ctrl+Shift+C　全选 Ctrl+A<br><br>"
            "<b>双面板</b><br>"
            "复制到另一面板 F6　移动到另一面板 Shift+F6　切换活动面板 Tab<br><br>"
            "<b>导航</b><br>"
            "后退 Alt+←　前进 Alt+→　上级目录 Alt+↑ 或 Backspace　刷新 F5<br>"
            "此电脑（磁盘列表）Alt+Home<br>"
            "打开 Enter 或双击　进入文件夹 双击<br><br>"
            "<b>其它</b><br>"
            "搜索当前文件夹 Ctrl+F　显示隐藏文件 Ctrl+H　插件管理 Ctrl+Shift+P　退出 Ctrl+Q"
        )
        box = QMessageBox(self)
        box.setWindowTitle("快捷键说明")
        box.setIcon(QMessageBox.Icon.Information)
        box.setTextFormat(Qt.TextFormat.RichText)
        box.setText(text)
        box.exec()

    def _cmd_about(self, *_args) -> None:
        loaded = self.plugins.loaded_count() if self.plugins else 0
        total = self.plugins.total_count() if self.plugins else 0
        dialog = AboutDialog(
            self,
            tagline=APP_TAGLINE,
            extra_rows=(
                ("插件", f"已启用 {loaded} / 共 {total} 个"),
            ),
        )
        dialog.exec()

    # ==================================================================
    # 插件宿主接口（供插件在 register(app) 中调用）
    # ==================================================================
    def _next_plugin_seq(self) -> int:
        self._plugin_sequence += 1
        return self._plugin_sequence

    def _register_cleanup(self, callback: Callable[[], Any]) -> None:
        if self.plugins is not None:
            self.plugins.add_cleanup(callback)

    def _current_plugin_record(self):
        if self.plugins is None:
            return None
        plugin_id = self.plugins.current_plugin_id
        return self.plugins.get(plugin_id) if plugin_id else None

    def _wrap_plugin_callback(self, callback: Callable, description: str) -> Callable:
        """包一层异常保护：插件回调出错时只记录日志并提示，不让主程序崩溃。"""

        def wrapped(*args, **kwargs):
            try:
                return callback(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                self.logger.exception("插件功能 “%s” 执行出错", description)
                QMessageBox.warning(
                    self,
                    "插件出错",
                    f"“{description}”执行失败：\n{type(exc).__name__}: {exc}\n\n详细信息已写入日志文件。",
                )
                return None

        return wrapped

    def _resolve_plugin_icon(self, icon) -> QIcon:
        if isinstance(icon, QIcon):
            return icon
        if isinstance(icon, str) and icon:
            path = Path(icon)
            if not path.is_absolute():
                record = self._current_plugin_record()
                if record is not None:
                    path = record.path / path
            if path.is_file():
                return QIcon(str(path))
            builtin = icons.get_icon(icon)
            if not builtin.isNull():
                return builtin
        return icons.get_icon("plugins")

    @staticmethod
    def _clean_menu_title(text: str) -> str:
        return text.split("(")[0].replace("&", "").strip()

    def _find_top_menu(self, name: str) -> QMenu | None:
        for action in self.menuBar().actions():
            menu = action.menu()
            if menu is not None and self._clean_menu_title(action.text()) == name:
                return menu
        return None

    def _find_submenu(self, parent_menu: QMenu, title: str) -> QMenu | None:
        for action in parent_menu.actions():
            submenu = action.menu()
            if submenu is not None and self._clean_menu_title(action.text()) == title:
                return submenu
        return None

    def add_menu(self, path: str, text: str, callback: Callable, *, shortcut: str | None = None,
                 tooltip: str | None = None, icon=None) -> QAction:
        """添加顶部菜单项。``path`` 用 ``/`` 分隔，例如 ``"工具/我的插件/打开"``。"""
        parts = [p.strip() for p in str(path).replace("\\", "/").split("/") if p.strip()]
        if not parts:
            parts = ["插件"]
        created_top: QMenu | None = None
        menu = self._find_top_menu(parts[0])
        if menu is None:
            menu = QMenu(parts[0], self)
            help_action = self.menu_help.menuAction() if hasattr(self, "menu_help") else None
            if help_action is not None:
                self.menuBar().insertMenu(help_action, menu)
            else:
                self.menuBar().addMenu(menu)
            created_top = menu
        created_subs: list[tuple[QMenu, QMenu]] = []
        for part in parts[1:]:
            submenu = self._find_submenu(menu, part)
            if submenu is None:
                submenu = menu.addMenu(part)
                created_subs.append((menu, submenu))
            menu = submenu

        label = f"{text}\t{shortcut}" if shortcut else text
        action = QAction()
        if icon is not None:
            action.setIcon(self._resolve_plugin_icon(icon))
        action.setText(label)
        if tooltip:
            action.setToolTip(tooltip)
            action.setStatusTip(tooltip)
        if shortcut:
            sequence = QKeySequence(shortcut)
            if sequence.isEmpty():
                self.logger.warning("插件菜单 “%s” 的快捷键无效：%s", text, shortcut)
            else:
                action.setShortcut(sequence)
        wrapped = self._wrap_plugin_callback(callback, text)
        action.triggered.connect(lambda _checked=False, cb=wrapped: cb())
        menu.addAction(action)

        def cleanup() -> None:
            try:
                menu.removeAction(action)
            except RuntimeError:
                pass
            action.deleteLater()
            for parent_menu, submenu in reversed(created_subs):
                try:
                    if submenu.menuAction() in parent_menu.actions() and not submenu.actions():
                        parent_menu.removeAction(submenu.menuAction())
                        submenu.deleteLater()
                except RuntimeError:
                    pass
            if created_top is not None:
                try:
                    if not created_top.actions():
                        self.menuBar().removeAction(created_top.menuAction())
                        created_top.deleteLater()
                except RuntimeError:
                    pass

        self._register_cleanup(cleanup)
        return action

    def add_tool(self, text: str, callback: Callable, *, tooltip: str | None = None,
                 icon=None, shortcut: str | None = None) -> QAction:
        """在工具栏添加插件按钮。"""
        action = QAction(self._resolve_plugin_icon(icon), text, self)
        action.setToolTip(tooltip or text)
        action.setStatusTip(tooltip or text)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        wrapped = self._wrap_plugin_callback(callback, text)
        action.triggered.connect(lambda _checked=False, cb=wrapped: cb())
        self.toolbar.add_plugin_action(action)

        def cleanup() -> None:
            try:
                self.toolbar.remove_plugin_action(action)
            except RuntimeError:
                pass
            action.deleteLater()

        self._register_cleanup(cleanup)
        return action

    def add_file_handler(self, extensions, callback: Callable, *, name: str | None = None,
                         description: str | None = None, priority: int = 0) -> str:
        """注册文件打开方式。``extensions`` 可以是 ".db"、["db", ".sqlite"] 或 "*"（所有文件）。

        ``callback(path)`` 在用户双击或以该方式打开文件时被调用（主线程）。
        返回可作为 ``app.add_menu(..., shortcut=...)`` 之外引用该处理器的 id。
        """
        if isinstance(extensions, str):
            extensions = [extensions]
        normalized: set[str] = set()
        for ext in extensions or []:
            ext = str(ext).strip().lower()
            if not ext:
                continue
            if ext == "*":
                normalized.add("*")
            else:
                normalized.add(ext if ext.startswith(".") else "." + ext)
        if not normalized:
            raise ValueError("add_file_handler 需要至少一个扩展名，例如 '.db' 或 '*'。")

        plugin_id = self.plugins.current_plugin_id if self.plugins is not None else None
        handler_id = f"{plugin_id or 'core'}:{self._next_plugin_seq()}"
        label = name or "插件打开方式"
        handler = FileHandler(
            id=handler_id,
            name=label,
            description=description or "",
            extensions=normalized,
            callback=self._wrap_plugin_callback(callback, label),
            priority=int(priority),
            order=self._next_plugin_seq(),
        )
        self._file_handlers.append(handler)
        self._handlers_by_id[handler_id] = handler

        def cleanup() -> None:
            self._handlers_by_id.pop(handler_id, None)
            if handler in self._file_handlers:
                self._file_handlers.remove(handler)

        self._register_cleanup(cleanup)
        return handler_id

    def add_sidebar(self, name: str, widget_or_factory, *, side: str = "right") -> QDockWidget:
        """添加侧边栏面板。``widget_or_factory`` 可以是 QWidget，也可以是无参工厂函数。"""
        widget = widget_or_factory() if callable(widget_or_factory) else widget_or_factory
        if not isinstance(widget, QWidget):
            raise TypeError("add_sidebar 需要 QWidget 或返回 QWidget 的工厂函数。")
        dock = QDockWidget(name, self)
        dock.setObjectName(f"pluginDock_{self._next_plugin_seq()}")
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable | QDockWidget.DockWidgetFeature.DockWidgetMovable)
        area = {
            "left": Qt.DockWidgetArea.LeftDockWidgetArea,
            "right": Qt.DockWidgetArea.RightDockWidgetArea,
            "top": Qt.DockWidgetArea.TopDockWidgetArea,
            "bottom": Qt.DockWidgetArea.BottomDockWidgetArea,
        }.get(str(side).lower(), Qt.DockWidgetArea.RightDockWidgetArea)
        self.addDockWidget(area, dock)
        dock.show()

        if self._sidebar_separator is None:
            self._sidebar_separator = self.menu_view.addSeparator()
        toggle_action = dock.toggleViewAction()
        toggle_action.setText(name)
        self.menu_view.addAction(toggle_action)
        self._sidebar_toggle_actions.append(toggle_action)
        self._sidebar_docks.append(dock)

        def cleanup() -> None:
            try:
                if toggle_action in self.menu_view.actions():
                    self.menu_view.removeAction(toggle_action)
                if dock in self._sidebar_docks:
                    self._sidebar_docks.remove(dock)
                if toggle_action in self._sidebar_toggle_actions:
                    self._sidebar_toggle_actions.remove(toggle_action)
                self.removeDockWidget(dock)
                dock.setParent(None)
                dock.deleteLater()
                if not self._sidebar_docks and self._sidebar_separator is not None:
                    self.menu_view.removeAction(self._sidebar_separator)
                    self._sidebar_separator = None
            except RuntimeError:
                pass

        self._register_cleanup(cleanup)
        return dock

    def add_shortcut(self, key: str, callback: Callable, *, description: str | None = None) -> QShortcut:
        """注册快捷键，例如 ``app.add_shortcut("Ctrl+Alt+H", self.open_panel)``。"""
        sequence = QKeySequence(key)
        if sequence.isEmpty():
            raise ValueError(f"无效的快捷键：{key}")
        shortcut = QShortcut(sequence, self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        wrapped = self._wrap_plugin_callback(callback, description or f"快捷键 {key}")
        shortcut.activated.connect(wrapped)
        shortcut.activatedAmbiguously.connect(
            lambda: self.logger.warning("插件快捷键冲突：%s（%s）", key, description or "")
        )

        def cleanup() -> None:
            try:
                shortcut.setEnabled(False)
                shortcut.deleteLater()
            except RuntimeError:
                pass

        self._register_cleanup(cleanup)
        return shortcut

    def add_task(self, title: str, fn: Callable, *, cancellable: bool = True) -> str:
        """提交插件后台任务：``fn(progress, cancel_event, )`` 在子线程运行。返回任务 id。"""

        def finished(task, ok: bool) -> None:
            if not ok and task.status == STATUS_FAILED:
                QMessageBox.warning(self, "插件任务失败", f"“{title}”执行失败：\n{task.error}")
                if self.plugins is not None and self.plugins.current_plugin_id:
                    self.logger.error("插件 %s 的任务 “%s” 失败：%s", self.plugins.current_plugin_id, title, task.error)

        return self.tasks.submit(title, fn, cancellable=cancellable, on_finished=finished)

    def add_context_action(self, text: str, callback: Callable, *, predicate: Callable | None = None,
                           group: str = "插件") -> None:
        """在文件右键菜单中追加动作。``callback(entries)`` 收到选中的 FileEntry 列表。"""
        plugin_id = self.plugins.current_plugin_id if self.plugins is not None else None
        action = ContextAction(
            text=text,
            callback=self._wrap_plugin_callback(callback, text),
            predicate=predicate,
            group=group,
            order=self._next_plugin_seq(),
        )
        action._plugin_id = plugin_id  # type: ignore[attr-defined]
        self._context_actions.append(action)

        def cleanup() -> None:
            if action in self._context_actions:
                self._context_actions.remove(action)

        self._register_cleanup(cleanup)

    def notify(self, message: str, level: str = "info") -> None:
        """在状态栏显示一条插件消息。level 可选 info / success / warning / error。"""
        self.status.flash_message(str(message), level if level in ("info", "success", "warning", "error") else "info", 6000)

    def _extend_context_menu(self, menu: QMenu, entries: list) -> None:
        if not self._context_actions:
            return
        grouped: dict[str, list[tuple[ContextAction, list]]] = {}
        for action in sorted(self._context_actions, key=lambda a: a.order):
            try:
                visible = bool(action.predicate(entries)) if action.predicate is not None else bool(entries)
            except Exception:  # noqa: BLE001
                self.logger.exception("插件右键菜单条件判断出错：%s", action.text)
                visible = False
            if visible:
                grouped.setdefault(action.group or "", []).append((action, entries))
        if not grouped:
            return
        menu.addSeparator()
        for group, items in grouped.items():
            target = menu.addMenu(group) if group else menu
            for action, selected in items:
                item = target.addAction(action.text)
                item.triggered.connect(lambda _checked=False, a=action, e=selected: a.callback(list(e)))

    # ==================================================================
    # 插件生命周期
    # ==================================================================
    def _setup_plugins(self, enabled: bool) -> None:
        self.plugins = PluginManager(self, self.plugins_dir, self.config, package_name="plugins")
        self.plugins.pluginsChanged.connect(self._on_plugins_changed)
        self.plugins.pluginError.connect(self._on_plugin_error)
        self._on_plugins_changed()
        if enabled:
            self.plugins.load_all()
            self._report_plugin_errors(quiet=True)
        else:
            self.logger.info("已通过命令行参数禁用插件系统")

    def _on_plugins_changed(self) -> None:
        if self.plugins is None:
            return
        loaded, total = self.plugins.loaded_count(), self.plugins.total_count()
        if hasattr(self, "status"):
            self.status.set_plugin_info(loaded, total)
        if hasattr(self, "act_plugins"):
            self.act_plugins.setText(f"插件 {loaded}/{total}")
            self.act_plugins.setToolTip(f"插件管理：已启用 {loaded} / 共 {total} 个 (Ctrl+Shift+P)")

    def _on_plugin_error(self, plugin_id: str, message: str) -> None:
        self.logger.error("插件 %s 出错：%s", plugin_id, message)

    def _report_plugin_errors(self, quiet: bool) -> None:
        if self.plugins is None:
            return
        problems = [r for r in self.plugins.records() if r.state in (STATE_ERROR, STATE_INCOMPLETE)]
        if not problems:
            if not quiet:
                self._flash("插件已全部重新加载", "success")
            return
        for record in problems:
            self.logger.error("插件 %s：%s", record.dir_name, record.error)
        self._flash(f"{len(problems)} 个插件加载失败，点击“插件”或按 Ctrl+Shift+P 查看详情", "warning")
