"""插件加载器与生命周期管理。

* ``scan()``：扫描 ``plugins/`` 下的每个子目录，检查 ``__init__.py`` 与 ``plugin.py``。
* ``load_all()``：逐个导入、校验、实例化并调用 ``register(app)``。
* ``enable() / disable() / reload() / uninstall()``：运行时管理插件。

任何一个插件出错都只会记录到该插件的状态与日志中，绝不影响主程序或其它插件。
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import logging
import re
import shutil
import sys
import traceback
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QObject, pyqtSignal

from core.plugin_base import AxxPlugin

logger = logging.getLogger("axxplore.plugins")

# 插件状态
STATE_LOADED = "loaded"
STATE_DISABLED = "disabled"
STATE_ERROR = "error"
STATE_INCOMPLETE = "incomplete"

STATE_LABELS = {
    STATE_LOADED: "已启用",
    STATE_DISABLED: "已禁用",
    STATE_ERROR: "加载失败",
    STATE_INCOMPLETE: "结构不完整",
}

_REQUIRED_FILES = ("__init__.py", "plugin.py")
_REQUIRED_ATTRS = ("id", "name", "version", "author", "description")
_ID_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+$")


class PluginLoadError(Exception):
    """插件结构或加载过程错误（消息为中文，可直接展示）。"""


def _format_exception(exc: BaseException) -> str:
    text = "".join(traceback.format_exception_only(type(exc), exc)).strip()
    return text or type(exc).__name__


@dataclass
class PluginRecord:
    """插件管理界面使用的插件信息。"""

    dir_name: str
    path: Path
    plugin_id: str = ""
    name: str = ""
    version: str = ""
    author: str = ""
    description: str = ""
    state: str = STATE_ERROR
    error: str = ""
    plugin: AxxPlugin | None = None
    cleanups: list[Callable[[], None]] = field(default_factory=list)

    @property
    def state_label(self) -> str:
        return STATE_LABELS.get(self.state, self.state)

    @property
    def is_loaded(self) -> bool:
        return self.state == STATE_LOADED and self.plugin is not None


class PluginManager(QObject):
    """负责发现、加载、启用、禁用、重载与卸载插件。"""

    pluginsChanged = pyqtSignal()
    pluginError = pyqtSignal(str, str)  # 插件 id, 错误信息

    def __init__(self, app: Any, plugins_dir: str | Path, config: Any = None, package_name: str = "plugins"):
        super().__init__(app if isinstance(app, QObject) else None)
        self.app = app
        self.plugins_dir = Path(plugins_dir)
        self.config = config
        self.package_name = package_name
        self._records: dict[str, PluginRecord] = {}  # 目录名 -> 记录
        self._cleanup_stack: list[list[Callable[[], None]]] = []
        self._loading_record: PluginRecord | None = None
        self._pkg_base: str | None = None

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def records(self) -> list[PluginRecord]:
        return list(self._records.values())

    def get(self, plugin_id: str) -> PluginRecord | None:
        for record in self._records.values():
            if record.plugin_id == plugin_id:
                return record
        return None

    def loaded_count(self) -> int:
        return sum(1 for r in self._records.values() if r.is_loaded)

    def total_count(self) -> int:
        return len(self._records)

    @property
    def current_plugin_id(self) -> str | None:
        """正在执行 register() 的插件 id（供主窗口记录归属）。"""
        if self._loading_record is not None:
            return self._loading_record.plugin_id
        return None

    def add_cleanup(self, callback: Callable[[], None]) -> None:
        """登记撤销动作；仅当有插件正在注册时有效。"""
        if self._cleanup_stack:
            self._cleanup_stack[-1].append(callback)

    # ------------------------------------------------------------------
    # 扫描与加载
    # ------------------------------------------------------------------
    def scan(self) -> None:
        """重新扫描插件目录（只读取目录结构，不导入模块）。"""
        self._records.clear()
        if not self.plugins_dir.is_dir():
            logger.warning("插件目录不存在：%s", self.plugins_dir)
            return
        for entry in sorted(self.plugins_dir.iterdir(), key=lambda p: p.name.casefold()):
            if not entry.is_dir():
                continue
            if entry.name.startswith((".", "_")) or entry.name == "__pycache__":
                continue
            record = PluginRecord(dir_name=entry.name, path=entry)
            missing = [name for name in _REQUIRED_FILES if not (entry / name).is_file()]
            if missing:
                record.plugin_id = entry.name
                record.name = entry.name
                record.state = STATE_INCOMPLETE
                record.error = "插件目录缺少必要文件：" + "、".join(missing)
                logger.error("插件 %s 结构不完整：%s", entry.name, record.error)
            self._records[entry.name] = record

    def load_all(self) -> None:
        """扫描并加载全部未被禁用的插件。"""
        self.scan()
        for record in list(self._records.values()):
            if record.state == STATE_INCOMPLETE:
                continue
            self._load_record(record, force_reimport=False)
        self.pluginsChanged.emit()

    def reload_all(self) -> None:
        """卸载全部插件、清理已导入模块后重新扫描加载（用于开发调试）。"""
        for record in list(self._records.values()):
            if record.plugin is not None:
                self._unload_record(record)
        self._evict_modules()
        self.load_all()

    def unload_all(self) -> None:
        """程序退出前调用：执行所有已加载插件的 on_unload() 并撤销其注册项（不改动配置文件）。"""
        for record in list(self._records.values()):
            if record.plugin is not None:
                self._unload_record(record)
            elif record.cleanups:
                cleanups, record.cleanups = record.cleanups, []
                self._run_cleanups(record, cleanups)

    def _package_base(self) -> str:
        """插件模块的顶层命名空间前缀（按插件目录区分，避免与其它目录冲突）。"""
        if self._pkg_base is None:
            digest = hashlib.sha1(str(self.plugins_dir.resolve()).encode("utf-8")).hexdigest()[:10]
            self._pkg_base = f"{self.package_name}_{digest}"
            if self._pkg_base not in sys.modules:
                namespace = types.ModuleType(self._pkg_base)
                namespace.__path__ = [str(self.plugins_dir)]
                namespace.__package__ = self._pkg_base
                sys.modules[self._pkg_base] = namespace
        return self._pkg_base

    def _dir_package_name(self, dir_name: str) -> str:
        return f"{self._package_base()}.{dir_name}"

    def _evict_modules(self, dir_name: str | None = None) -> None:
        prefix = self._package_base() + "."
        for name in list(sys.modules):
            if not name.startswith(prefix):
                continue
            rest = name[len(prefix):]
            if dir_name is None or rest == dir_name or rest.startswith(dir_name + "."):
                del sys.modules[name]
        importlib.invalidate_caches()

    def _load_source_module(self, module_name: str, file_path: Path, package_dir: Path | None = None):
        """按文件路径加载模块；package_dir 不为 None 时把该模块当作包（支持相对导入）。"""
        spec = importlib.util.spec_from_file_location(
            module_name,
            str(file_path),
            submodule_search_locations=[str(package_dir)] if package_dir is not None else None,
        )
        if spec is None or spec.loader is None:
            raise PluginLoadError(f"无法加载文件：{file_path.name}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(module_name, None)
            raise
        return module

    def _import_module(self, dir_name: str, force_reimport: bool):
        """导入 plugins/<dir_name>/plugin.py。"""
        if force_reimport:
            self._evict_modules(dir_name)
        plugin_dir = self.plugins_dir / dir_name
        package_name = self._dir_package_name(dir_name)
        module_name = f"{package_name}.plugin"
        existing = sys.modules.get(module_name)
        if existing is not None:
            return existing
        try:
            self._package_base()
            # 先执行插件包的 __init__.py，使插件支持 “from .xxx import ...”
            self._load_source_module(package_name, plugin_dir / "__init__.py", package_dir=plugin_dir)
            module = self._load_source_module(module_name, plugin_dir / "plugin.py")
        except Exception as exc:  # 语法错误、缺少依赖等
            self._evict_modules(dir_name)
            detail = traceback.format_exc(limit=4)
            logger.error("导入插件 %s 失败：%s", dir_name, detail)
            raise PluginLoadError(f"导入 plugin.py 失败：{_format_exception(exc)}") from exc
        return module

    @staticmethod
    def _find_plugin_class(module) -> type[AxxPlugin]:
        candidates = []
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, AxxPlugin)
                and value is not AxxPlugin
                and value.__module__ == module.__name__
            ):
                candidates.append(value)
        if not candidates:
            raise PluginLoadError("plugin.py 中没有找到继承自 AxxPlugin 的插件类。")
        # 优先选择以 Plugin 结尾的类，其余按名称排序，保证结果稳定
        candidates.sort(key=lambda cls: (not cls.__name__.endswith("Plugin"), cls.__name__))
        return candidates[0]

    @classmethod
    def _validate_class(cls, plugin_cls: type[AxxPlugin]) -> None:
        missing = []
        for attr in _REQUIRED_ATTRS:
            value = getattr(plugin_cls, attr, "")
            if not isinstance(value, str) or not value.strip():
                missing.append(attr)
        if missing:
            raise PluginLoadError("插件类缺少必要属性：" + "、".join(missing))
        if not _ID_PATTERN.match(plugin_cls.id.strip()):
            raise PluginLoadError("插件 id 只能包含字母、数字、下划线和连字符。")
        if not callable(getattr(plugin_cls, "register", None)):
            raise PluginLoadError("插件类缺少可调用的 register(app) 方法。")
        if plugin_cls.register is AxxPlugin.register:
            raise PluginLoadError("插件类没有实现 register(app) 方法。")

    def _find_duplicate(self, plugin_id: str, exclude: PluginRecord) -> PluginRecord | None:
        for record in self._records.values():
            if record is exclude:
                continue
            if record.plugin_id == plugin_id and record.state in (STATE_LOADED, STATE_DISABLED):
                if record.plugin_id and record.dir_name != exclude.dir_name:
                    return record
        return None

    def _load_record(self, record: PluginRecord, force_reimport: bool = False) -> bool:
        """导入并（在未被禁用时）注册单个插件。返回是否成功加载。"""
        record.error = ""
        record.plugin = None
        try:
            module = self._import_module(record.dir_name, force_reimport)
            plugin_cls = self._find_plugin_class(module)
            self._validate_class(plugin_cls)
        except PluginLoadError as exc:
            self._fail(record, str(exc))
            return False
        except Exception as exc:  # noqa: BLE001
            logger.exception("读取插件 %s 失败", record.dir_name)
            self._fail(record, f"读取插件失败：{_format_exception(exc)}")
            return False

        record.plugin_id = plugin_cls.id.strip()
        record.name = plugin_cls.name
        record.version = plugin_cls.version
        record.author = plugin_cls.author
        record.description = plugin_cls.description

        duplicate = self._find_duplicate(record.plugin_id, record)
        if duplicate is not None:
            self._fail(record, f"插件 id “{record.plugin_id}” 与目录 {duplicate.dir_name} 中的插件重复。")
            return False

        if self.config is not None and self.config.is_plugin_disabled(record.plugin_id):
            record.state = STATE_DISABLED
            return False

        try:
            plugin = plugin_cls()
        except Exception as exc:  # noqa: BLE001
            logger.exception("创建插件 %s 实例失败", record.plugin_id)
            self._fail(record, f"创建插件实例失败：{_format_exception(exc)}")
            return False

        plugin.app = self.app
        plugin.logger = logging.getLogger(f"axxplore.plugin.{record.plugin_id}")
        record.plugin = plugin

        cleanups: list[Callable[[], None]] = []
        self._cleanup_stack.append(cleanups)
        self._loading_record = record
        try:
            plugin.register(self.app)
            plugin.on_loaded()
        except Exception as exc:  # noqa: BLE001 - 插件失败不能影响主程序
            logger.error("插件 %s 加载失败：\n%s", record.plugin_id, traceback.format_exc(limit=6))
            self._run_cleanups(record, cleanups)
            self._safe_on_unload(record)
            record.plugin = None
            self._fail(record, f"加载插件失败：{_format_exception(exc)}")
            return False
        finally:
            self._loading_record = None
            self._cleanup_stack.pop()

        record.cleanups = cleanups
        record.state = STATE_LOADED
        record.error = ""
        logger.info("已加载插件：%s（%s %s）", record.name, record.plugin_id, record.version)
        return True

    def _fail(self, record: PluginRecord, message: str) -> None:
        record.state = STATE_ERROR
        record.error = message
        record.plugin = None
        logger.error("插件 %s 加载失败：%s", record.dir_name, message)
        self.pluginError.emit(record.plugin_id or record.dir_name, message)

    # ------------------------------------------------------------------
    # 卸载与生命周期操作
    # ------------------------------------------------------------------
    def _safe_on_unload(self, record: PluginRecord) -> None:
        plugin = record.plugin
        if plugin is None:
            return
        try:
            plugin.on_unload()
        except Exception:  # noqa: BLE001
            logger.exception("插件 %s 的 on_unload() 出错", record.plugin_id)

    @staticmethod
    def _run_cleanups(record: PluginRecord, cleanups: list[Callable[[], None]]) -> None:
        for callback in reversed(cleanups):
            try:
                callback()
            except Exception:  # noqa: BLE001
                logger.exception("撤销插件 %s 的注册项时出错", record.plugin_id)

    def _unload_record(self, record: PluginRecord) -> None:
        self._safe_on_unload(record)
        cleanups = record.cleanups
        record.cleanups = []
        self._run_cleanups(record, cleanups)
        record.plugin = None

    def disable(self, plugin_id: str) -> bool:
        record = self.get(plugin_id)
        if record is None:
            return False
        if record.state == STATE_INCOMPLETE:
            return False
        if record.plugin is not None:
            self._unload_record(record)
        if record.state != STATE_ERROR:
            record.state = STATE_DISABLED
            record.error = ""
        if self.config is not None:
            self.config.set_plugin_disabled(plugin_id, True)
            self.config.save()
        logger.info("已禁用插件：%s", plugin_id)
        self.pluginsChanged.emit()
        return True

    def enable(self, plugin_id: str) -> bool:
        record = self.get(plugin_id)
        if record is None or record.state == STATE_INCOMPLETE:
            return False
        if self.config is not None:
            self.config.set_plugin_disabled(plugin_id, False)
            self.config.save()
        if record.is_loaded:
            return True
        ok = self._load_record(record, force_reimport=(record.state == STATE_ERROR))
        if not ok:
            # 启用失败时保持禁用标记被清除，但状态显示为错误，方便用户修正后重试
            if record.state == STATE_ERROR and self.config is not None:
                self.config.set_plugin_disabled(plugin_id, True)
                self.config.save()
        self.pluginsChanged.emit()
        return ok

    def reload(self, plugin_id: str) -> bool:
        record = self.get(plugin_id)
        if record is None or record.state == STATE_INCOMPLETE:
            return False
        was_disabled = record.state == STATE_DISABLED
        if record.plugin is not None:
            self._unload_record(record)
        if was_disabled or (self.config is not None and self.config.is_plugin_disabled(plugin_id)):
            record.state = STATE_DISABLED
            self.pluginsChanged.emit()
            return True
        ok = self._load_record(record, force_reimport=True)
        self.pluginsChanged.emit()
        return ok

    def uninstall(self, plugin_id: str, delete_files: bool = False) -> bool:
        """卸载插件。``delete_files=True`` 时同时删除插件目录（确认后由界面传入）。"""
        record = self.get(plugin_id)
        if record is None:
            return False
        if record.plugin is not None:
            self._unload_record(record)
        if delete_files:
            try:
                target = record.path.resolve()
                base = self.plugins_dir.resolve()
                target.relative_to(base)
                if target == base or target.parent != base:
                    raise PluginLoadError("拒绝删除插件目录之外的路径。")
                shutil.rmtree(target)
                self._evict_modules(record.dir_name)
                logger.info("已删除插件目录：%s", target)
            except (OSError, ValueError, PluginLoadError) as exc:
                logger.error("删除插件目录失败：%s", exc)
                record.state = STATE_ERROR
                record.error = f"删除插件目录失败：{_format_exception(exc) if isinstance(exc, Exception) else exc}"
                self.pluginError.emit(plugin_id, record.error)
                self.pluginsChanged.emit()
                return False
        if self.config is not None:
            self.config.set_plugin_disabled(plugin_id, False)
            self.config.save()
        self._records.pop(record.dir_name, None)
        logger.info("已卸载插件：%s", plugin_id)
        self.pluginsChanged.emit()
        return True
