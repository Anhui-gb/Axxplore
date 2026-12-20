"""配置管理：读写用户目录下的 config.json。

默认位置：
* Windows：``%APPDATA%\\Axxplore\\config.json``
* 其它系统：``~/.config/axxplore/config.json``

可用环境变量 ``AXXPLORE_CONFIG_DIR`` 指定其它目录（便于便携使用或测试）。
"""
from __future__ import annotations

import copy
import json
import logging
import os
import time
from pathlib import Path

from core.path_utils import default_start_path

APP_NAME = "Axxplore"
CONFIG_FILENAME = "config.json"

logger = logging.getLogger("axxplore.config")


def default_config_dir() -> Path:
    env = os.environ.get("AXXPLORE_CONFIG_DIR")
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / APP_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / "axxplore"
    return Path.home() / ".config" / "axxplore"


def default_config() -> dict:
    start = str(default_start_path())
    return {
        "version": 1,
        "window": {
            "width": 1280,
            "height": 820,
            "x": None,
            "y": None,
            "maximized": False,
            "splitter": [1, 1],
        },
        "panels": [
            {"path": start, "sort_by": "name", "sort_desc": False, "show_hidden": False},
            {"path": start, "sort_by": "name", "sort_desc": False, "show_hidden": False},
        ],
        "active_panel": 0,
        "plugins": {
            "disabled": [],
        },
        "recent_paths": [],
    }


def _merge(defaults, loaded):
    """把已保存的配置合并到默认配置上（只保留默认配置中出现过的键）。"""
    if isinstance(defaults, dict) and isinstance(loaded, dict):
        result = {}
        for key, value in defaults.items():
            if key in loaded:
                result[key] = _merge(value, loaded[key])
            else:
                result[key] = copy.deepcopy(value)
        return result
    if isinstance(defaults, list) and isinstance(loaded, list):
        return copy.deepcopy(loaded)
    if defaults is None:
        return copy.deepcopy(loaded)
    if type(defaults) is type(loaded):
        return loaded
    # 类型不匹配（例如 JSON 被手工改坏）时回退到默认值
    return copy.deepcopy(defaults)


class ConfigManager:
    """线程安全的简单配置存储，支持点号路径访问。"""

    def __init__(self, config_dir: str | os.PathLike | None = None, filename: str = CONFIG_FILENAME):
        self.config_dir = Path(config_dir).expanduser() if config_dir else default_config_dir()
        self.filename = filename
        self._data: dict = default_config()
        self._dirty = False
        self.load()

    # -- 路径 ---------------------------------------------------------------
    @property
    def path(self) -> Path:
        return self.config_dir / self.filename

    @property
    def log_dir(self) -> Path:
        return self.config_dir / "logs"

    # -- 读写 ---------------------------------------------------------------
    def load(self) -> None:
        defaults = default_config()
        path = self.path
        if not path.exists():
            self._data = defaults
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if not isinstance(loaded, dict):
                raise ValueError("配置文件根节点不是对象")
            self._data = _merge(defaults, loaded)
            self._normalize()
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            # 配置文件损坏：备份后使用默认值，绝不让程序启动失败
            logger.warning("配置文件读取失败，将使用默认配置：%s", exc)
            try:
                backup = path.with_name(f"{path.name}.broken-{int(time.time())}")
                path.replace(backup)
                logger.warning("已把损坏的配置文件备份为：%s", backup)
            except OSError:
                pass
            self._data = defaults

    def _normalize(self) -> None:
        panels = self._data.get("panels")
        defaults = default_config()["panels"]
        if not isinstance(panels, list):
            panels = []
        while len(panels) < 2:
            panels.append(copy.deepcopy(defaults[len(panels)]))
        normalized = []
        for index in range(2):
            item = panels[index] if isinstance(panels[index], dict) else {}
            base = defaults[index].copy()
            base.update({k: v for k, v in item.items() if k in ("path", "sort_by", "sort_desc", "show_hidden")})
            base["sort_by"] = base["sort_by"] if base["sort_by"] in SORT_FIELDS else "name"
            base["sort_desc"] = bool(base["sort_desc"])
            base["show_hidden"] = bool(base["show_hidden"])
            normalized.append(base)
        self._data["panels"] = normalized

        window = self._data.get("window") or {}
        splitter = window.get("splitter")
        if not (isinstance(splitter, list) and len(splitter) == 2 and all(isinstance(v, int) and v > 0 for v in splitter)):
            window["splitter"] = [1, 1]
        self._data["window"] = window

        plugins = self._data.get("plugins") or {}
        disabled = plugins.get("disabled")
        if not isinstance(disabled, list):
            disabled = []
        plugins["disabled"] = [str(v) for v in disabled]
        self._data["plugins"] = plugins

        if self._data.get("active_panel") not in (0, 1):
            self._data["active_panel"] = 0
        recent = self._data.get("recent_paths")
        if not isinstance(recent, list):
            recent = []
        self._data["recent_paths"] = [str(p) for p in recent[:10]]

    def save(self) -> bool:
        """原子写回磁盘：先写临时文件再替换，避免写到一半损坏配置。"""
        try:
            self.config_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._data, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            self._dirty = False
            return True
        except OSError as exc:
            logger.error("保存配置失败：%s", exc)
            return False

    # -- 访问 ---------------------------------------------------------------
    @property
    def data(self) -> dict:
        return self._data

    def get(self, key_path: str, default=None):
        node = self._data
        for part in key_path.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node

    def set(self, key_path: str, value) -> None:
        parts = key_path.split(".")
        node = self._data
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = value
        self._dirty = True

    # -- 业务辅助 -----------------------------------------------------------
    def window_state(self) -> dict:
        return self._data["window"]

    def set_window_state(self, **values) -> None:
        window = self._data["window"]
        changed = False
        for key, value in values.items():
            if key in window and window[key] != value:
                window[key] = value
                changed = True
        if changed:
            self._dirty = True

    def panel_state(self, index: int) -> dict:
        return self._data["panels"][index]

    def set_panel_state(self, index: int, **values) -> None:
        panel = self._data["panels"][index]
        changed = False
        for key in ("path", "sort_by", "sort_desc", "show_hidden"):
            if key in values and values[key] is not None and panel.get(key) != values[key]:
                panel[key] = values[key]
                changed = True
        if changed:
            self._dirty = True

    def add_recent_path(self, path: str) -> None:
        recent = [p for p in self._data.get("recent_paths", []) if p != path]
        recent.insert(0, path)
        self._data["recent_paths"] = recent[:10]

    def is_plugin_disabled(self, plugin_id: str) -> bool:
        return plugin_id in self._data["plugins"]["disabled"]

    def set_plugin_disabled(self, plugin_id: str, disabled: bool) -> None:
        disabled_list = self._data["plugins"]["disabled"]
        if disabled and plugin_id not in disabled_list:
            disabled_list.append(plugin_id)
            self._dirty = True
        elif not disabled and plugin_id in disabled_list:
            disabled_list.remove(plugin_id)
            self._dirty = True

    @property
    def dirty(self) -> bool:
        return self._dirty


# 支持的文件列表排序字段
SORT_FIELDS = ("name", "size", "type", "modified")
SORT_LABELS = {"name": "名称", "size": "大小", "type": "类型", "modified": "修改时间"}
