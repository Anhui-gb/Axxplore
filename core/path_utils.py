"""路径与文件名工具。

所有路径处理统一使用 pathlib，并对 Windows 的长路径、盘符、保留字、
非法字符和中文路径做了兼容处理。
"""
from __future__ import annotations

import errno
import os
import re
import sys
from datetime import datetime
from pathlib import Path

IS_WINDOWS = os.name == "nt"

# Windows 文件名中不允许出现的字符
_INVALID_CHARS = '<>:"/\\|?*'
_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
# 超过该长度时在 Windows 上使用 \\?\ 扩展路径前缀
_LONG_PATH_THRESHOLD = 240
_WINDOWS_MAX_COMPONENT = 255


# ---------------------------------------------------------------------------
# 路径规范化
# ---------------------------------------------------------------------------
def normalize_path(path: str | os.PathLike) -> Path:
    """把用户输入或配置中的路径转成绝对路径（不要求路径一定存在）。"""
    p = Path(str(path)).expanduser()
    try:
        return p.resolve(strict=False)
    except OSError:
        return Path(os.path.abspath(str(p)))


def fs_path(path: str | os.PathLike) -> str:
    """返回适合传给 os/shutil 的路径字符串。

    Windows 上超过 240 个字符时自动加上 ``\\\\?\\`` 前缀，
    避免超出 MAX_PATH（260）导致操作失败。
    """
    text = os.fspath(path)
    if not IS_WINDOWS:
        return text
    if text.startswith("\\\\?\\") or text.startswith("\\\\.\\"):
        return text
    if len(text) > _LONG_PATH_THRESHOLD and len(text) >= 3 and text[1] == ":":
        return "\\\\?\\" + text
    return text


def is_drive_root(path: str | os.PathLike) -> bool:
    """判断是否为磁盘根目录（如 C:\\ 或 /）。"""
    p = Path(path)
    return p.parent == p


def is_subpath(child: str | os.PathLike, parent: str | os.PathLike) -> bool:
    """判断 child 是否等于 parent 或位于 parent 内部（用于阻止把目录复制进自身）。"""
    try:
        c = normalize_path(child)
        p = normalize_path(parent)
    except (OSError, ValueError):
        return False
    if c == p:
        return True
    try:
        c.relative_to(p)
        return True
    except ValueError:
        return False


def same_path(a: str | os.PathLike, b: str | os.PathLike) -> bool:
    """判断两个路径是否指向同一位置（大小写不敏感的文件系统也能正确判断）。"""
    try:
        if os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b))):
            return True
    except (OSError, ValueError):
        pass
    try:
        return os.path.samefile(fs_path(a), fs_path(b))
    except OSError:
        return False


def shorten_path(path: str | os.PathLike, max_length: int = 60) -> str:
    """中间省略的长路径显示，例如 ``C:\\Users\\…\\Documents``。"""
    text = str(path)
    if len(text) <= max_length:
        return text
    keep = max_length - 1
    head = keep // 2
    tail = keep - head
    return text[:head] + "…" + text[-tail:]


# ---------------------------------------------------------------------------
# 文件名校验
# ---------------------------------------------------------------------------
def validate_filename(name: str) -> str | None:
    """校验单个文件/文件夹名，合法返回 None，否则返回中文错误说明。"""
    if name is None:
        return "名称不能为空。"
    name = name.strip()
    if not name:
        return "名称不能为空。"
    if name in (".", ".."):
        return "名称不能是 “.” 或 “..”。"
    if any(ch in _INVALID_CHARS or ord(ch) < 32 for ch in name):
        return '名称不能包含下列任何字符：\\ / : * ? " < > |'
    # 以下两条按 Windows 规则始终校验，保证在其它系统上创建的目录也能安全用于 Windows
    if name.endswith(".") or name.endswith(" "):
        return "名称不能以空格或句点结尾。"
    stem = name.split(".")[0].strip().upper()
    if stem in _RESERVED_NAMES:
        return f"“{name}” 是 Windows 保留名称，不能使用。"
    if len(name) > _WINDOWS_MAX_COMPONENT:
        return f"名称过长（最多 {_WINDOWS_MAX_COMPONENT} 个字符）。"
    return None


def unique_destination(dest: Path) -> Path:
    """目标已存在时生成不冲突的新名称：``报告.txt`` → ``报告 (1).txt``。"""
    if not dest.exists() and not dest.is_symlink():
        return dest
    parent = dest.parent
    if dest.is_dir():
        stem, suffix = dest.name, ""
    else:
        stem, suffix = dest.stem, dest.suffix
    index = 1
    while True:
        candidate = parent / f"{stem} ({index}){suffix}"
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        index += 1


# ---------------------------------------------------------------------------
# 隐藏属性、磁盘列表
# ---------------------------------------------------------------------------
def is_hidden(path: Path) -> bool:
    """判断是否隐藏文件（Windows 看文件属性，其它系统看前导点）。"""
    if path.name.startswith("."):
        return True
    if IS_WINDOWS:
        try:
            import ctypes

            attrs = ctypes.windll.kernel32.GetFileAttributesW(fs_path(path))
            if attrs != -1 and attrs & 0x2:  # FILE_ATTRIBUTE_HIDDEN
                return True
        except Exception:
            pass
    return False


def list_drives() -> list[Path]:
    """返回可用的磁盘根目录列表。"""
    drives: list[Path] = []
    if IS_WINDOWS:
        try:
            # Python 3.12 在 Windows 上提供 os.listdrives()
            for d in os.listdrives():  # type: ignore[attr-defined]
                drives.append(Path(d))
        except (AttributeError, OSError):
            import string

            for letter in string.ascii_uppercase:
                root = Path(f"{letter}:\\")
                try:
                    if root.exists():
                        drives.append(root)
                except OSError:
                    continue
    else:
        drives.append(Path("/"))
    return drives


def default_start_path() -> Path:
    """程序首次启动时的默认目录。"""
    home = Path.home()
    return home if home.is_dir() else Path.cwd()


# ---------------------------------------------------------------------------
# 排序
# ---------------------------------------------------------------------------
_NUM_RE = re.compile(r"(\d+)")


def natural_sort_key(text: str) -> list:
    """自然排序键：``file2`` 排在 ``file10`` 前面。"""
    parts = _NUM_RE.split(text.casefold())
    return [int(part) if part.isdigit() else part for part in parts]


# ---------------------------------------------------------------------------
# 格式化
# ---------------------------------------------------------------------------
def human_size(size: int | float | None) -> str:
    """把字节数转成人类可读的大小。"""
    if size is None:
        return ""
    try:
        value = float(size)
    except (TypeError, ValueError):
        return ""
    if value < 0:
        return ""
    units = ["B", "KB", "MB", "GB", "TB", "PB"]
    index = 0
    while value >= 1024 and index < len(units) - 1:
        value /= 1024.0
        index += 1
    if index == 0:
        return f"{int(value)} B"
    return f"{value:.1f} {units[index]}"


def format_time(timestamp: float | None) -> str:
    """格式化修改时间。"""
    if not timestamp:
        return ""
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return ""


# ---------------------------------------------------------------------------
# 中文错误提示
# ---------------------------------------------------------------------------
_WINERROR_TEXT = {
    5: "权限不足，无法访问该位置。",
    32: "文件正被其它程序占用，请关闭相关程序后重试。",
    33: "文件正被其它程序占用，请关闭相关程序后重试。",
    80: "文件已存在。",
    112: "磁盘空间不足。",
    123: "文件名或路径无效。",
    206: "文件名或路径过长。",
    225: "文件被标记为受保护，无法完成操作。",
    1223: "操作已被用户取消。",
}


def describe_error(exc: BaseException, path: str | os.PathLike | None = None) -> str:
    """把异常转换成面向用户的中文提示。"""
    from core.file_operations import FileOperationError, OperationCancelled

    if isinstance(exc, OperationCancelled):
        return "操作已取消。"
    if isinstance(exc, FileOperationError):
        return exc.message

    where = f"：{shorten_path(path)}" if path else ""

    if isinstance(exc, FileNotFoundError):
        return f"路径不存在{where}"
    if isinstance(exc, PermissionError):
        return f"权限不足，无法访问{where}。请检查文件是否只读或被占用。"
    if isinstance(exc, FileExistsError):
        return f"目标已存在{where}"
    if isinstance(exc, IsADirectoryError):
        return f"目标是文件夹，不是文件{where}"
    if isinstance(exc, NotADirectoryError):
        return f"目标不是文件夹{where}"
    if isinstance(exc, OSError):
        winerror = getattr(exc, "winerror", None)
        if winerror in _WINERROR_TEXT:
            return f"{_WINERROR_TEXT[winerror]}{where}"
        if exc.errno == errno.ENOSPC:
            return f"磁盘空间不足{where}"
        if exc.errno == errno.ENAMETOOLONG:
            return f"文件名或路径过长{where}"
        if exc.errno in (errno.EACCES, errno.EPERM):
            return f"权限不足，无法访问{where}"
        detail = exc.strerror or str(exc)
        return f"操作失败{where}：{detail}"
    return f"发生未知错误{where}：{exc}"
