"""压缩包读取与安全提取（纯逻辑，不依赖 PyQt，可单元测试）。

支持 ZIP 家族（zip / jar / apk / whl / xpi 等）与 TAR 家族（tar / tar.gz / tgz / tar.bz2 / tar.xz）。

安全边界（写在这里而不是界面里，避免调用方漏掉）：
    * 条目路径必须落在目标目录内，`../`、绝对路径、盘符一律拒绝；
    * Windows 非法字符会被替换，避免解压出一堆无法删除的文件；
    * 只读不写压缩包本身，也不处理加密压缩包（明确报错）。
"""
from __future__ import annotations

import os
import shutil
import tarfile
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

#: 单个压缩包允许的最大条目数（防止畸形包把界面拖死）
MAX_ENTRIES = 200_000
#: 预览单个条目时最多读取的字节数
MAX_MEMBER_PREVIEW = 32 * 1024 * 1024
#: 提取时每块读取的字节数
CHUNK_SIZE = 1024 * 1024

ZIP_EXTENSIONS = {".zip", ".jar", ".apk", ".war", ".whl", ".xpi", ".aar", ".epub", ".docx", ".xlsx"}
TAR_EXTENSIONS = {".tar", ".tgz", ".tbz2", ".txz"}
TAR_SUFFIXES = (".tar.gz", ".tar.bz2", ".tar.xz", ".tar.zst")

_ILLEGAL_CHARS = '<>:"|?*'
_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


class ArchiveError(Exception):
    """压缩包相关错误（中文消息可直接展示）。"""


@dataclass
class ArchiveEntry:
    """一个条目的展示信息。"""

    name: str
    size: int
    compressed: int
    mtime: float
    is_dir: bool

    @property
    def display_name(self) -> str:
        return self.name.rstrip("/")


def is_archive(path: str | os.PathLike) -> bool:
    """按扩展名与文件头判断是否为受支持的压缩包。"""
    path = Path(path)
    if not path.is_file():
        return False
    suffix = path.suffix.lower()
    if suffix in ZIP_EXTENSIONS or suffix in TAR_EXTENSIONS:
        return True
    if any(path.name.lower().endswith(item) for item in TAR_SUFFIXES):
        return True
    try:
        return zipfile.is_zipfile(path) or tarfile.is_tarfile(path)
    except OSError:
        return False


def _fix_zip_name(info: zipfile.ZipInfo) -> str:
    """修复未标记 UTF-8 的旧压缩包里的中文文件名（CP437 → GBK）。"""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("gbk")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def sanitize_component(part: str) -> str:
    """清洗单个路径片段，去掉 Windows 非法字符与保留名。"""
    cleaned = "".join("_" if ch in _ILLEGAL_CHARS or ord(ch) < 32 else ch for ch in part)
    cleaned = cleaned.rstrip(" .")
    if not cleaned:
        return "_"
    stem = cleaned.split(".")[0].upper()
    if stem in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    return cleaned


def safe_target(root: str | os.PathLike, member_name: str) -> Path:
    """把条目名解析成 root 下的绝对路径；越界或非法时抛 :class:`ArchiveError`。"""
    raw = str(member_name).replace("\\", "/")
    if raw.startswith("/") or (len(raw) > 1 and raw[1] == ":"):
        raise ArchiveError(f"压缩包内是绝对路径，已拦截：{member_name}")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise ArchiveError(f"压缩包内路径越界（含 ..），已拦截：{member_name}")
        parts.append(sanitize_component(part))
    if not parts:
        raise ArchiveError(f"条目名为空，已跳过：{member_name!r}")
    root_path = Path(root).resolve()
    target = (root_path / Path(*parts)).resolve()
    if target != root_path and root_path not in target.parents:
        raise ArchiveError(f"压缩包内路径越界，已拦截：{member_name}")
    return target


class ArchiveReader:
    """统一的压缩包读取接口（ZIP / TAR 两套后端）。"""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self._zip: zipfile.ZipFile | None = None
        self._tar: tarfile.TarFile | None = None
        self._zip_infos: dict[str, zipfile.ZipInfo] = {}
        self._tar_members: dict[str, tarfile.TarInfo] = {}
        self._entry_map: dict[str, ArchiveEntry] = {}
        self.encrypted = False
        self._open()

    # -- 打开 ---------------------------------------------------------------
    def _open(self) -> None:
        if not self.path.is_file():
            raise ArchiveError(f"文件不存在：{self.path}")
        try:
            if zipfile.is_zipfile(self.path):
                self._zip = zipfile.ZipFile(self.path, "r")
                return
        except (OSError, zipfile.BadZipFile) as exc:
            raise ArchiveError(f"无法读取 ZIP：{exc}") from exc
        try:
            if tarfile.is_tarfile(self.path):
                self._tar = tarfile.open(self.path, "r:*")
                return
        except (OSError, tarfile.TarError) as exc:
            raise ArchiveError(f"无法读取 TAR：{exc}") from exc
        raise ArchiveError("不是受支持的压缩包（仅支持 ZIP / JAR / TAR 系列）。加密或分卷压缩包不支持。")

    @property
    def kind(self) -> str:
        return "zip" if self._zip is not None else "tar"

    # -- 列表 ---------------------------------------------------------------
    def entries(self) -> list[ArchiveEntry]:
        result: list[ArchiveEntry] = []
        if self._zip is not None:
            for info in self._zip.infolist():
                if len(result) >= MAX_ENTRIES:
                    raise ArchiveError(f"压缩包条目超过 {MAX_ENTRIES} 个，已停止读取。")
                name = _fix_zip_name(info)
                if info.flag_bits & 0x1:
                    self.encrypted = True
                self._zip_infos[name] = info
                result.append(
                    ArchiveEntry(
                        name=name + ("/" if info.is_dir() and not name.endswith("/") else ""),
                        size=info.file_size,
                        compressed=info.compress_size,
                        mtime=_zip_time(info),
                        is_dir=info.is_dir(),
                    )
                )
        elif self._tar is not None:
            for member in self._tar.getmembers():
                if len(result) >= MAX_ENTRIES:
                    raise ArchiveError(f"压缩包条目超过 {MAX_ENTRIES} 个，已停止读取。")
                self._tar_members[member.name] = member
                result.append(
                    ArchiveEntry(
                        name=member.name + ("/" if member.isdir() and not member.name.endswith("/") else ""),
                        size=member.size,
                        compressed=0,
                        mtime=float(member.mtime or 0),
                        is_dir=member.isdir(),
                    )
                )
        result.sort(key=lambda item: (not item.is_dir, item.name.casefold()))
        self._entry_map = {entry.name.rstrip("/"): entry for entry in result}
        return result

    def get_entry(self, name: str) -> ArchiveEntry | None:
        """按条目名查一条记录（自动触发一次列表读取）。"""
        if not self._entry_map:
            self.entries()
        return self._entry_map.get(str(name).rstrip("/"))

    # -- 读取 ---------------------------------------------------------------
    def open_member(self, name: str):
        """返回条目对应的只读二进制流（调用方负责关闭）。"""
        if self._zip is not None:
            info = self._zip_infos.get(name) or self._zip_infos.get(name.rstrip("/"))
            if info is None:
                raise ArchiveError(f"条目不存在：{name}")
            if info.flag_bits & 0x1:
                raise ArchiveError("该条目已加密，本插件不支持加密压缩包。")
            try:
                return self._zip.open(info, "r")
            except (RuntimeError, zipfile.BadZipFile) as exc:
                raise ArchiveError(f"无法读取条目：{exc}") from exc
        if self._tar is not None:
            member = self._tar_members.get(name) or self._tar_members.get(name.rstrip("/"))
            if member is None:
                raise ArchiveError(f"条目不存在：{name}")
            stream = self._tar.extractfile(member)
            if stream is None:
                raise ArchiveError(f"该条目不是普通文件：{name}")
            return stream
        raise ArchiveError("压缩包尚未打开。")

    def read_member(self, name: str, limit: int = MAX_MEMBER_PREVIEW) -> bytes:
        """读取条目内容（超过 limit 时截断）。"""
        with self.open_member(name) as stream:
            return stream.read(limit)

    # -- 关闭 ---------------------------------------------------------------
    def close(self) -> None:
        for handle in (self._zip, self._tar):
            if handle is not None:
                try:
                    handle.close()
                except Exception:  # noqa: BLE001 - 关闭失败不影响退出
                    pass
        self._zip = None
        self._tar = None

    def __enter__(self) -> "ArchiveReader":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def _zip_time(info: zipfile.ZipInfo) -> float:
    try:
        return time.mktime(info.date_time + (0, 0, -1))
    except (OverflowError, ValueError):
        return 0.0


def extract(
    archive_path: str | os.PathLike,
    names: list[str],
    dest_dir: str | os.PathLike,
    *,
    progress=None,
    cancel: threading.Event | None = None,
    overwrite: bool = True,
) -> tuple[int, int, list[str]]:
    """把指定条目提取到 ``dest_dir``，返回 ``(文件数, 字节数, 被跳过的条目说明)``。

    ``progress(done, total, message)`` 与 ``cancel`` 的约定与 `core.task_manager` 一致。
    """
    from core.file_operations import OperationCancelled

    root = Path(dest_dir)
    root.mkdir(parents=True, exist_ok=True)
    skipped: list[str] = []
    files = 0
    written = 0
    total = max(1, len(names))

    with ArchiveReader(archive_path) as reader:
        reader.entries()  # 建立 名称 → 条目 映射
        for index, name in enumerate(names, start=1):
            if cancel is not None and cancel.is_set():
                raise OperationCancelled()
            info = reader.get_entry(name)
            if info is None:
                skipped.append(f"{name}（条目不存在）")
                continue
            try:
                target = safe_target(root, name)
            except ArchiveError as exc:
                skipped.append(str(exc))
                continue
            if info.is_dir:
                target.mkdir(parents=True, exist_ok=True)
                _report(progress, index, total, f"创建目录 {target.name}")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists() and not overwrite:
                skipped.append(f"{name}（目标已存在）")
                continue
            try:
                with reader.open_member(name) as source, open(target, "wb") as sink:
                    while True:
                        if cancel is not None and cancel.is_set():
                            raise OperationCancelled()
                        chunk = source.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        sink.write(chunk)
                        written += len(chunk)
            except ArchiveError as exc:
                skipped.append(str(exc))
                continue
            except OSError as exc:
                skipped.append(f"{name}（写入失败：{exc}）")
                continue
            files += 1
            _report(progress, index, total, f"提取 {Path(name).name}")
    return files, written, skipped


def _report(progress, done: int, total: int, message: str) -> None:
    if progress is not None:
        try:
            progress(done, total, message)
        except Exception:  # noqa: BLE001 - 进度回调失败不应中断提取
            pass
