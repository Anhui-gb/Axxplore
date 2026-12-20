"""基础文件操作。

界面层只负责收集用户意图和展示结果，真正的文件系统操作全部集中在这里。
约定：
* 耗时操作都接受 ``progress``（回调 ``(done, total, message)``）与
  ``cancel``（``threading.Event``，置位后抛出 ``OperationCancelled``）。
* 所有错误都转换成带中文说明的异常，由界面统一提示。
"""
from __future__ import annotations

import errno
import fnmatch
import os
import shutil
import stat
import threading
from dataclasses import dataclass, field
from pathlib import Path

from core.path_utils import (
    describe_error,
    fs_path,
    is_hidden,
    is_subpath,
    natural_sort_key,
    normalize_path,
    unique_destination,
    validate_filename,
)

CHUNK_SIZE = 1024 * 1024  # 1 MiB
DEFAULT_MAX_RESULTS = 5000

ProgressCallback = "callable[[int, int, str], None]"


class FileOperationError(Exception):
    """可展示给用户的文件操作错误。"""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class OperationCancelled(Exception):
    """用户取消了后台任务。"""


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------
@dataclass
class FileEntry:
    """文件列表中的一行。"""

    name: str
    path: Path
    is_dir: bool
    size: int = 0
    modified: float = 0.0
    is_hidden: bool = False
    is_symlink: bool = False
    type_name: str = ""

    @property
    def ext(self) -> str:
        return "" if self.is_dir else self.path.suffix.lower()


@dataclass
class CopyItem:
    source: Path
    target: Path
    is_dir: bool
    size: int = 0
    file_count: int = 0


@dataclass
class CopyPlan:
    items: list[CopyItem] = field(default_factory=list)
    total_bytes: int = 0
    total_items: int = 0


@dataclass
class SearchResult:
    root: Path
    keyword: str
    entries: list[FileEntry] = field(default_factory=list)
    truncated: bool = False
    scanned: int = 0


_TYPE_NAMES = {
    ".txt": "文本文档", ".md": "Markdown 文档", ".log": "日志文件", ".pdf": "PDF 文档",
    ".doc": "Word 文档", ".docx": "Word 文档", ".xls": "Excel 表格", ".xlsx": "Excel 表格",
    ".ppt": "PowerPoint 演示文稿", ".pptx": "PowerPoint 演示文稿",
    ".py": "Python 文件", ".pyw": "Python 窗口脚本", ".js": "JavaScript 文件", ".ts": "TypeScript 文件",
    ".html": "HTML 文档", ".htm": "HTML 文档", ".css": "CSS 样式表", ".json": "JSON 文件",
    ".xml": "XML 文档", ".yaml": "YAML 文件", ".yml": "YAML 文件", ".ini": "配置文件", ".cfg": "配置文件",
    ".zip": "ZIP 压缩包", ".7z": "7-Zip 压缩包", ".rar": "RAR 压缩包", ".tar": "TAR 归档", ".gz": "GZIP 压缩文件",
    ".jpg": "JPEG 图片", ".jpeg": "JPEG 图片", ".png": "PNG 图片", ".gif": "GIF 图片", ".bmp": "BMP 图片",
    ".ico": "图标文件", ".svg": "SVG 矢量图", ".webp": "WebP 图片",
    ".mp3": "MP3 音频", ".wav": "WAV 音频", ".flac": "FLAC 音频", ".mp4": "MP4 视频", ".mkv": "MKV 视频",
    ".exe": "应用程序", ".dll": "动态链接库", ".msi": "Windows 安装包", ".bat": "批处理文件", ".cmd": "命令脚本",
    ".lnk": "快捷方式", ".db": "数据库文件", ".sqlite": "SQLite 数据库", ".sqlite3": "SQLite 数据库",
    ".ttf": "TrueType 字体", ".otf": "OpenType 字体",
}


def type_name_for(path: Path, is_dir: bool) -> str:
    if is_dir:
        return "文件夹"
    suffix = path.suffix.lower()
    if not suffix:
        return "文件"
    return _TYPE_NAMES.get(suffix, f"{suffix[1:].upper()} 文件")


def _entry_hidden(de: os.DirEntry, path: Path) -> bool:
    if de.name.startswith("."):
        return True
    if os.name == "nt":
        try:
            attrs = de.stat(follow_symlinks=False).st_file_attributes
            return bool(attrs & stat.FILE_ATTRIBUTE_HIDDEN)
        except (OSError, AttributeError):
            return False
    return False


def _emit(progress, done: int, total: int, message: str) -> None:
    if progress is not None:
        progress(done, total, message)


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise OperationCancelled()


# ---------------------------------------------------------------------------
# 目录读取
# ---------------------------------------------------------------------------
def list_directory(path: str | os.PathLike, show_hidden: bool = False) -> list[FileEntry]:
    """列出目录内容（不递归）。路径不存在或不是目录时抛出带中文消息的异常。"""
    p = Path(path)
    try:
        if not os.path.exists(fs_path(p)):
            raise FileOperationError(f"路径不存在：{p}")
        if not os.path.isdir(fs_path(p)):
            raise FileOperationError(f"不是文件夹：{p}")
    except OSError as exc:
        raise FileOperationError(describe_error(exc, p)) from exc

    entries: list[FileEntry] = []
    try:
        with os.scandir(fs_path(p)) as iterator:
            for de in iterator:
                item_path = Path(de.path)
                try:
                    hidden = _entry_hidden(de, item_path)
                    if hidden and not show_hidden:
                        continue
                    is_link = de.is_symlink()
                    try:
                        is_dir = de.is_dir(follow_symlinks=True)
                    except OSError:
                        is_dir = False
                    try:
                        st = de.stat(follow_symlinks=True)
                    except OSError:
                        st = de.stat(follow_symlinks=False)
                    size = 0 if is_dir else st.st_size
                    entries.append(
                        FileEntry(
                            name=de.name,
                            path=item_path,
                            is_dir=is_dir,
                            size=size,
                            modified=st.st_mtime,
                            is_hidden=hidden,
                            is_symlink=is_link,
                            type_name=type_name_for(item_path, is_dir),
                        )
                    )
                except OSError:
                    # 单个条目无权限或已被删除时跳过，不影响整个目录
                    continue
    except FileNotFoundError as exc:
        raise FileOperationError(f"路径不存在：{p}") from exc
    except PermissionError as exc:
        raise FileOperationError(f"权限不足，无法打开文件夹：{p}") from exc
    except OSError as exc:
        raise FileOperationError(describe_error(exc, p)) from exc

    entries.sort(key=lambda e: natural_sort_key(e.name))
    return entries


def get_free_space(path: str | os.PathLike) -> int | None:
    """返回所在磁盘的可用空间（字节），失败返回 None。"""
    try:
        target = Path(path)
        while not target.exists() and target.parent != target:
            target = target.parent
        return shutil.disk_usage(fs_path(target)).free
    except OSError:
        return None


# ---------------------------------------------------------------------------
# 复制 / 移动
# ---------------------------------------------------------------------------
def _dir_stats(path: Path) -> tuple[int, int, int]:
    """返回目录内（递归）的 (字节数, 文件数, 子目录数)。"""
    total_bytes = 0
    files = 0
    dirs = 0
    for current, dirnames, filenames in os.walk(fs_path(path), followlinks=False):
        dirs += len(dirnames)
        for name in filenames:
            files += 1
            try:
                total_bytes += os.stat(os.path.join(current, name), follow_symlinks=False).st_size
            except OSError:
                continue
    return total_bytes, files, dirs


def _exists(path: Path) -> bool:
    return os.path.lexists(fs_path(path))


def _unique_in(dest_dir: Path, name: str, reserved: set[str]) -> Path:
    """在 dest_dir 中找一个不和磁盘或本批次其它目标冲突的名称。"""
    candidate = dest_dir / name
    if _exists(candidate) or candidate.name.casefold() in reserved:
        # 已存在的文件夹若带点号，按完整名称加序号；文件则保留扩展名
        if candidate.is_dir():
            stem, suffix = name, ""
        else:
            stem, suffix = Path(name).stem, Path(name).suffix
        index = 1
        while True:
            candidate = dest_dir / f"{stem} ({index}){suffix}"
            if not _exists(candidate) and candidate.name.casefold() not in reserved:
                break
            index += 1
    reserved.add(candidate.name.casefold())
    return candidate


def build_copy_plan(
    sources: list[str | os.PathLike], dest_dir: str | os.PathLike, *, move: bool = False
) -> CopyPlan:
    """在真正复制/移动前生成执行计划，并完成全部前置校验。

    目标目录中已存在同名项目时自动改用 “名称 (1)” 这类不冲突的名称，
    不会覆盖已有文件。
    """
    dest = normalize_path(dest_dir)
    if not dest.exists():
        raise FileOperationError(f"目标文件夹不存在：{dest}")
    if not dest.is_dir():
        raise FileOperationError(f"目标不是文件夹：{dest}")

    plan = CopyPlan()
    reserved: set[str] = set()
    seen: set[str] = set()

    for raw in sources:
        src = normalize_path(raw)
        key = os.path.normcase(str(src))
        if key in seen:
            continue
        seen.add(key)
        if not os.path.lexists(fs_path(src)):
            raise FileOperationError(f"源文件不存在：{src}")
        is_dir = src.is_dir()
        if is_dir:
            if is_subpath(dest, src):
                verb = "移动" if move else "复制"
                raise FileOperationError(f"不能把文件夹{verb}到它自身或其子文件夹中：{src.name}")
            size, files, _ = _dir_stats(src)
            item = CopyItem(source=src, target=_unique_in(dest, src.name, reserved), is_dir=True, size=size, file_count=files)
        else:
            try:
                size = src.stat().st_size
            except OSError:
                size = 0
            item = CopyItem(source=src, target=_unique_in(dest, src.name, reserved), is_dir=False, size=size, file_count=1)
        plan.items.append(item)
        plan.total_bytes += item.size
        plan.total_items += item.file_count

    if not plan.items:
        raise FileOperationError("没有选择要操作的文件。")
    return plan


def _rmtree_onexc(func, path, exc):  # pragma: no cover - 依赖真实权限问题
    """shutil.rmtree 的错误处理：去掉只读属性后重试一次。"""
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except OSError:
        raise exc


def _copy_symlink(src: Path, dst: Path) -> None:
    if _exists(dst):
        os.unlink(fs_path(dst))
    os.symlink(os.readlink(fs_path(src)), fs_path(dst), target_is_directory=src.is_dir())


def _delete_item(path: Path) -> None:
    """删除单个文件、符号链接或整个目录（自动处理只读文件）。"""
    p = fs_path(path)
    if os.path.islink(p) or (hasattr(os.path, "isjunction") and os.path.isjunction(p)):
        os.unlink(p)
    elif os.path.isdir(p):
        shutil.rmtree(p, onexc=_rmtree_onexc)
    else:
        try:
            os.unlink(p)
        except PermissionError:
            os.chmod(p, stat.S_IWRITE | stat.S_IREAD)
            os.unlink(p)


def _execute_plan(plan: CopyPlan, progress, cancel, move: bool) -> None:
    byte_mode = plan.total_bytes > 0
    total = plan.total_bytes if byte_mode else plan.total_items
    done = 0

    def report(label: str) -> None:
        _emit(progress, min(done, total) if total else done, total, label)

    def weight_of(item: CopyItem) -> int:
        return item.size if byte_mode else item.file_count

    def copy_file(src: Path, dst: Path, label: str) -> None:
        nonlocal done
        _check_cancel(cancel)
        if _exists(dst):
            dst = unique_destination(dst)
        src_s, dst_s = fs_path(src), fs_path(dst)
        created = False
        try:
            with open(src_s, "rb") as fsrc:
                with open(dst_s, "xb") as fdst:
                    created = True
                    while True:
                        _check_cancel(cancel)
                        buf = fsrc.read(CHUNK_SIZE)
                        if not buf:
                            break
                        fdst.write(buf)
                        if byte_mode:
                            done += len(buf)
                        report(label)
            shutil.copystat(src_s, dst_s)
            if not byte_mode:
                done += 1
                report(label)
        except BaseException:
            if created:
                try:
                    os.unlink(dst_s)
                except OSError:
                    pass
            raise

    def copy_tree(src: Path, dst: Path, label: str) -> None:
        _check_cancel(cancel)
        os.makedirs(fs_path(dst), exist_ok=True)
        with os.scandir(fs_path(src)) as iterator:
            children = list(iterator)
        for de in children:
            _check_cancel(cancel)
            child_src = Path(de.path)
            child_dst = dst / de.name
            if de.is_symlink():
                _copy_symlink(child_src, child_dst)
                if not byte_mode:
                    # 符号链接不计入字节数，按条目计数时补一项，避免进度条停在 99%
                    done += 1
                    report(label)
                continue
            if de.is_dir(follow_symlinks=False):
                copy_tree(child_src, child_dst, label)
            else:
                copy_file(child_src, child_dst, label)
        try:
            shutil.copystat(fs_path(src), fs_path(dst))
        except OSError:
            pass

    for item in plan.items:
        _check_cancel(cancel)
        label = item.source.name
        report(label)
        if move:
            # 同一磁盘内直接重命名，瞬时完成；跨磁盘时会抛出 EXDEV，转用复制 + 删除
            try:
                os.rename(fs_path(item.source), fs_path(item.target))
                done += weight_of(item)
                report(label)
                continue
            except OSError as exc:
                is_cross_device = exc.errno == errno.EXDEV or getattr(exc, "winerror", None) == 17
                if not is_cross_device:
                    raise FileOperationError(describe_error(exc, item.source)) from exc
        if item.is_dir:
            copy_tree(item.source, item.target, label)
        else:
            copy_file(item.source, item.target, label)
        if move:
            try:
                _delete_item(item.source)
            except OSError as exc:
                raise FileOperationError(
                    f"已复制到目标位置，但删除源文件失败：{describe_error(exc, item.source)}"
                ) from exc
        report(label)


def execute_copy_plan(plan: CopyPlan, progress=None, cancel: threading.Event | None = None) -> CopyPlan:
    """执行复制计划（通常在线程中调用）。"""
    try:
        _execute_plan(plan, progress, cancel, move=False)
    except OSError as exc:
        raise FileOperationError(describe_error(exc)) from exc
    return plan


def execute_move_plan(plan: CopyPlan, progress=None, cancel: threading.Event | None = None) -> CopyPlan:
    """执行移动计划（通常在线程中调用）。"""
    try:
        _execute_plan(plan, progress, cancel, move=True)
    except OSError as exc:
        raise FileOperationError(describe_error(exc)) from exc
    return plan


def copy_paths(sources, dest_dir, *, move: bool = False, progress=None, cancel=None) -> CopyPlan:
    """复制或移动文件/文件夹到目标目录的便捷入口。"""
    plan = build_copy_plan(list(sources), dest_dir, move=move)
    if move:
        return execute_move_plan(plan, progress, cancel)
    return execute_copy_plan(plan, progress, cancel)


def move_path(source, dest_dir, *, progress=None, cancel=None) -> CopyPlan:
    return copy_paths([source], dest_dir, move=True, progress=progress, cancel=cancel)


# ---------------------------------------------------------------------------
# 删除 / 重命名 / 新建文件夹
# ---------------------------------------------------------------------------
def delete_paths(paths, progress=None, cancel: threading.Event | None = None) -> list[str]:
    """删除多个路径，返回未能删除的项目说明列表（其余项目会被继续处理）。"""
    items = [Path(p) for p in paths]
    total = len(items)
    errors: list[str] = []
    for index, path in enumerate(items):
        _check_cancel(cancel)
        _emit(progress, index, total, path.name)
        try:
            if not _exists(path):
                errors.append(f"路径不存在：{path}")
                continue
            _delete_item(path)
        except OSError as exc:
            errors.append(describe_error(exc, path))
        except Exception as exc:  # 防御性：任何单项错误都不应中断整批删除
            errors.append(f"删除 {path.name} 失败：{exc}")
    _emit(progress, total, total, "")
    return errors


def rename_path(path: str | os.PathLike, new_name: str) -> Path:
    """重命名文件或文件夹，返回新路径。"""
    src = Path(path)
    if not _exists(src):
        raise FileOperationError(f"路径不存在：{src}")
    new_name = (new_name or "").strip()
    error = validate_filename(new_name)
    if error:
        raise FileOperationError(error)
    if new_name == src.name:
        return src
    target = src.parent / new_name
    if target.exists() or target.is_symlink():
        if os.path.normcase(str(target)) != os.path.normcase(str(src)):
            raise FileOperationError(f"同一位置已存在名为 “{new_name}” 的项目。")
    try:
        os.rename(fs_path(src), fs_path(target))
    except OSError as exc:
        raise FileOperationError(describe_error(exc, src)) from exc
    return target


def create_folder(parent: str | os.PathLike, name: str) -> Path:
    """在 parent 下新建文件夹并返回路径。"""
    base = Path(parent)
    if not base.is_dir():
        raise FileOperationError(f"父文件夹不存在：{base}")
    name = (name or "").strip()
    error = validate_filename(name)
    if error:
        raise FileOperationError(error)
    target = base / name
    if target.exists() or target.is_symlink():
        raise FileOperationError(f"同一位置已存在名为 “{name}” 的项目。")
    try:
        target.mkdir()
    except OSError as exc:
        raise FileOperationError(describe_error(exc, target)) from exc
    return target


# ---------------------------------------------------------------------------
# 搜索
# ---------------------------------------------------------------------------
def search_files(
    root: str | os.PathLike,
    keyword: str,
    *,
    recursive: bool = True,
    case_sensitive: bool = False,
    include_hidden: bool = False,
    max_results: int = DEFAULT_MAX_RESULTS,
    progress=None,
    cancel: threading.Event | None = None,
) -> SearchResult:
    """在当前目录（或整个目录树）中按名称搜索文件与文件夹。"""
    root_path = normalize_path(root)
    keyword = (keyword or "").strip()
    if not keyword:
        raise FileOperationError("请输入要搜索的关键字。")
    if not root_path.exists():
        raise FileOperationError(f"路径不存在：{root_path}")
    if not root_path.is_dir():
        raise FileOperationError(f"不是文件夹：{root_path}")

    pattern = keyword if any(ch in keyword for ch in "*?") else f"*{keyword}*"
    if not case_sensitive:
        pattern = pattern.casefold()

    result = SearchResult(root=root_path, keyword=keyword)

    def matched(name: str) -> bool:
        return fnmatch.fnmatchcase(name if case_sensitive else name.casefold(), pattern)

    def add_entry(path: Path, is_dir: bool, st) -> None:
        result.entries.append(
            FileEntry(
                name=path.name,
                path=path,
                is_dir=is_dir,
                size=0 if is_dir else getattr(st, "st_size", 0),
                modified=getattr(st, "st_mtime", 0.0),
                is_hidden=path.name.startswith("."),
                is_symlink=stat.S_ISLNK(getattr(st, "st_mode", 0)),
                type_name=type_name_for(path, is_dir),
            )
        )

    def on_walk_error(_exc) -> None:
        return None

    _check_cancel(cancel)
    _emit(progress, 0, 0, f"正在搜索：{root_path}")
    for current, dirnames, filenames in os.walk(fs_path(root_path), topdown=True, onerror=on_walk_error, followlinks=False):
        _check_cancel(cancel)
        current_path = Path(current)
        dirnames.sort(key=natural_sort_key)
        filenames.sort(key=natural_sort_key)
        if not include_hidden:
            dirnames[:] = [d for d in dirnames if not d.startswith(".") and not is_hidden(current_path / d)]

        for name in dirnames + filenames:
            _check_cancel(cancel)
            path = current_path / name
            try:
                st = os.stat(fs_path(path), follow_symlinks=False)
            except OSError:
                continue
            is_dir = stat.S_ISDIR(st.st_mode)
            result.scanned += 1
            if matched(name):
                add_entry(path, is_dir, st)
                if len(result.entries) >= max_results:
                    result.truncated = True
                    _emit(progress, result.scanned, 0, f"已找到 {len(result.entries)} 项（达到上限）")
                    return result
            if result.scanned % 200 == 0:
                _emit(progress, result.scanned, 0, f"已扫描 {result.scanned} 项，找到 {len(result.entries)} 项")
        if not recursive:
            break

    _emit(progress, result.scanned, 0, f"搜索完成，共找到 {len(result.entries)} 项")
    return result
