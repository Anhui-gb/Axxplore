"""主工具栏：普通功能按钮 + 插件动态添加的按钮。"""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QToolBar, QToolButton

from ui import icons


class MainToolBar(QToolBar):
    """顶部工具栏。插件按钮统一排列在内置按钮之后，并由分隔线区分。"""

    def __init__(self, parent=None):
        super().__init__("主工具栏", parent)
        self.setObjectName("mainToolBar")
        self.setMovable(False)
        self.setFloatable(False)
        self.setIconSize(QSize(20, 20))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._plugin_actions: list[QAction] = []
        self._plugin_separator: QAction | None = None

    # -- 内置按钮 -----------------------------------------------------------
    def add_action(self, action: QAction, text_beside: bool = False) -> QAction:
        self.addAction(action)
        button = self.widgetForAction(action)
        if isinstance(button, QToolButton):
            button.setObjectName("toolbarButton")
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon if text_beside else Qt.ToolButtonStyle.ToolButtonIconOnly
            )
        return action

    def add_separator(self) -> QAction:
        separator = self.addSeparator()
        separator.setObjectName("toolbarSeparator")
        return separator

    # -- 插件按钮 -----------------------------------------------------------
    def add_plugin_action(self, action: QAction) -> QAction:
        if self._plugin_separator is None:
            self._plugin_separator = self.addSeparator()
        self.addAction(action)
        button = self.widgetForAction(action)
        if isinstance(button, QToolButton):
            button.setObjectName("toolbarButton")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._plugin_actions.append(action)
        return action

    def remove_plugin_action(self, action: QAction) -> None:
        self.removeAction(action)
        if action in self._plugin_actions:
            self._plugin_actions.remove(action)
        if not self._plugin_actions and self._plugin_separator is not None:
            self.removeAction(self._plugin_separator)
            self._plugin_separator.deleteLater()
            self._plugin_separator = None


def plugin_action(text: str, tooltip: str = "", icon_name: str | None = None) -> QAction:
    """创建插件工具栏按钮对应的 QAction（图标缺省为原创拼图图标）。"""
    action = QAction(icons.get_icon(icon_name or "plugins"), text)
    action.setToolTip(tooltip or text)
    action.setStatusTip(tooltip or text)
    return action
