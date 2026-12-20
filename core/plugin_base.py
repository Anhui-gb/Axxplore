"""插件基类与宿主接口说明。

所有插件都必须继承 :class:`AxxPlugin`，并在 ``plugin.py`` 中提供同名子类。
插件目录结构::

    plugins/my_plugin/
        __init__.py      # 必需，可为空
        plugin.py        # 必需，包含 AxxPlugin 子类
        ...              # 插件自己的界面、资源、配置

``register(app)`` 中的 ``app`` 是主窗口（:class:`ui.main_window.MainWindow`），
它提供下列能力（全部在主线程调用）：

注册类方法
    * ``app.add_menu(path, text, callback, shortcut=None, tooltip=None)``
      添加顶部菜单项，``path`` 用 ``/`` 分隔，例如 ``"工具/我的插件/打开"``。
    * ``app.add_tool(text, callback, tooltip=None, icon=None, shortcut=None)``
      在工具栏添加按钮。
    * ``app.add_file_handler(extensions, callback, name=None, description=None, priority=0)``
      注册文件打开方式；``callback(path: Path)`` 在用户打开匹配扩展名的文件时被调用。
    * ``app.add_sidebar(name, widget_or_factory, side="right")``
      添加侧边栏面板，返回 ``QDockWidget``。
    * ``app.add_shortcut(key, callback, description=None)``
      注册全局快捷键，例如 ``"Ctrl+Alt+H"``。
    * ``app.add_task(title, fn, cancellable=True)``
      提交后台任务，``fn(progress, cancel)`` 在子线程执行，返回任务 id。
    * ``app.add_context_action(text, callback, predicate=None, group="插件")``
      在文件右键菜单中添加动作，``callback(entries)``，``predicate(entries) -> bool`` 控制是否显示（``entries`` 为选中的 FileEntry 列表）。

查询类方法 / 属性
    * ``app.get_active_panel()``  当前获得焦点的文件面板（``ui.file_panel.FilePanel``）
    * ``app.get_active_path()``   当前面板正在显示的目录（``pathlib.Path``）
    * ``app.get_selected_paths()`` 当前面板选中的路径列表（``list[pathlib.Path]``）
    * ``app.get_inactive_panel()`` / ``app.get_panel(index)``
    * ``app.config``  配置管理器（``core.config_manager.ConfigManager``）
    * ``app.tasks``   任务管理器（``core.task_manager.TaskManager``）
    * ``app.logger``  日志对象（``logging.Logger``，名为 ``axxplore.plugin.<id>``）
    * ``app.notify(message, level="info")`` 在状态栏显示一条提示
    * ``app.refresh_panels()`` 刷新两个面板

约定
    * 插件在 ``register`` 里注册的所有内容都归属于该插件，插件被禁用、重载或卸载时
      主程序会自动撤销它们，插件无需手动清理。
    * 插件自己创建的窗口、线程、定时器应在 ``on_unload()`` 中释放。
"""
from __future__ import annotations

import logging
from typing import Any, Callable


class AxxPlugin:
    """Axxplore 插件基类。"""

    #: 插件唯一标识（小写字母、数字、下划线），例如 "ftp"
    id: str = ""
    #: 显示名称
    name: str = ""
    #: 版本号，建议使用语义化版本，例如 "1.0.0"
    version: str = "0.0.0"
    #: 作者
    author: str = ""
    #: 一句话说明
    description: str = ""
    #: 可选：相对于插件目录的图标路径，例如 "assets/icon.svg"
    icon: str = ""

    def __init__(self) -> None:
        self.app: Any = None
        self.logger: logging.Logger = logging.getLogger(f"axxplore.plugin.{self.id or 'unknown'}")

    # -- 生命周期 -----------------------------------------------------------
    def register(self, app: Any) -> None:
        """向主程序注册菜单、工具栏、打开方式、侧边栏、快捷键和后台任务。

        必须由子类实现。抛出的任何异常都会被插件管理器捕获并记录为加载失败。
        """
        raise NotImplementedError("插件必须实现 register(app) 方法。")

    def on_loaded(self) -> None:
        """注册完成后的回调（可选）。"""

    def on_unload(self) -> None:
        """插件被禁用、重载、卸载或程序退出时的回调（可选），用于释放资源。"""

    # -- 辅助 ---------------------------------------------------------------
    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<{type(self).__name__} id={self.id!r} version={self.version!r}>"


def call_safely(func: Callable, *args, logger: logging.Logger | None = None, **kwargs) -> Any:
    """调用插件回调并吞掉异常，异常只记录到日志，不影响主程序。"""
    try:
        return func(*args, **kwargs)
    except Exception:  # noqa: BLE001
        (logger or logging.getLogger("axxplore.plugin")).exception("插件回调执行失败")
        return None
