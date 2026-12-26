"""十六进制编辑器的字节层：读取、修改、撤销、搜索与安全保存。

不依赖 Qt，便于单元测试。设计要点：

* 原始文件以只读方式长期打开，修改记录在 ``edits`` 字典（偏移 → 新字节）。
  这样即使文件较大也不必整体载入内存，显示时按需读取并叠加修改。
* 保存时先在同目录生成 ``.bak`` 备份，再把结果写到 ``.axnew`` 临时文件，
  最后用 ``os.replace`` 原子替换。Windows 上 ``os.replace`` 要求目标没有
  打开的句柄，因此替换前会先关闭自己的读取句柄，替换后再重新打开。
* 第一版只支持"覆盖单个字节"，不支持插入 / 删除，以免改变文件长度。
"""
from __future__ import annotations

import bisect
import hashlib
import os
import re
import shutil
from pathlib import Path

#: 允许编辑的最大文件大小（字节）；超过后仍可查看，但不能修改
MAX_EDIT_BYTES = 64 * 1024 * 1024
#: 读写分块大小
CHUNK_SIZE = 1024 * 1024
#: 撤销栈上限（条）
MAX_UNDO = 50000
#: 备份文件后缀
BACKUP_SUFFIX = ".bak"
#: 临时文件后缀
TEMP_SUFFIX = ".axnew"


class HexError(Exception):
    """十六进制编辑相关的可预期错误（消息可直接展示给用户）。"""


class HexDocument:
    """一个文件的字节视图与修改记录。"""

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = Path(path)
        if not self.path.is_file():
            raise HexError(f"文件不存在或不是普通文件：{self.path}")
        self._handle = open(self.path, "rb")
        self.size = os.fstat(self._handle.fileno()).st_size
        self.edits: dict[int, int] = {}
        self._undo: list[tuple[int, int, int]] = []
        self._redo: list[tuple[int, int, int]] = []
        self._sorted_offsets: list[int] | None = []

    # ------------------------------------------------------------------
    # 基本信息
    # ------------------------------------------------------------------
    @property
    def editable(self) -> bool:
        """是否允许编辑（受文件大小限制）。"""
        return self.size <= MAX_EDIT_BYTES

    @property
    def modified(self) -> bool:
        return bool(self.edits)

    @property
    def edit_count(self) -> int:
        return len(self.edits)

    @property
    def undo_count(self) -> int:
        return len(self._undo)

    @property
    def redo_count(self) -> int:
        return len(self._redo)

    # ------------------------------------------------------------------
    # 读取
    # ------------------------------------------------------------------
    def _check_offset(self, offset: int) -> None:
        if not isinstance(offset, int) or offset < 0 or offset >= self.size:
            raise HexError(f"偏移 {offset} 超出文件范围（0 ~ {max(self.size - 1, 0)}）。")

    def _base_byte(self, offset: int) -> int:
        """读取磁盘上的原始字节（不含修改）。"""
        self._handle.seek(offset)
        data = self._handle.read(1)
        if not data:
            raise HexError(f"偏移 {offset} 处没有数据，文件可能已被截断。")
        return data[0]

    def byte_at(self, offset: int) -> int:
        """返回偏移处的当前字节（含修改）。"""
        self._check_offset(offset)
        if offset in self.edits:
            return self.edits[offset]
        return self._base_byte(offset)

    def read(self, offset: int, length: int) -> bytes:
        """读取一段数据并叠加修改；越界部分自动截断。"""
        if length <= 0 or offset >= self.size:
            return b""
        offset = max(0, offset)
        length = min(length, self.size - offset)
        self._handle.seek(offset)
        data = bytearray(self._handle.read(length))
        if self.edits:
            end = offset + length
            for pos in self._offsets_between(offset, end):
                data[pos - offset] = self.edits[pos]
        return bytes(data)

    def _offsets_between(self, start: int, end: int) -> list[int]:
        keys = self._sorted()
        index = bisect.bisect_left(keys, start)
        found: list[int] = []
        while index < len(keys) and keys[index] < end:
            found.append(keys[index])
            index += 1
        return found

    def _sorted(self) -> list[int]:
        if self._sorted_offsets is None:
            self._sorted_offsets = sorted(self.edits)
        return self._sorted_offsets

    # ------------------------------------------------------------------
    # 修改与撤销
    # ------------------------------------------------------------------
    def set_byte(self, offset: int, value: int) -> tuple[int, int] | None:
        """覆盖一个字节，返回 ``(旧值, 新值)``；与当前值相同则返回 None。"""
        self._check_offset(offset)
        if not self.editable:
            raise HexError(f"文件超过 {MAX_EDIT_BYTES // (1024 * 1024)} MB，只能查看不能修改。")
        if not 0 <= value <= 0xFF:
            raise HexError(f"字节值必须在 0 ~ 255 之间，收到 {value}。")
        old = self.byte_at(offset)
        if old == value:
            return None
        self._undo.append((offset, old, value))
        if len(self._undo) > MAX_UNDO:
            del self._undo[0]
        self._redo.clear()
        self._write_edit(offset, value)
        return old, value

    def _write_edit(self, offset: int, value: int) -> None:
        base = self._base_byte(offset)
        if value == base:
            self.edits.pop(offset, None)
        else:
            self.edits[offset] = value
        self._sorted_offsets = None

    def undo(self) -> int | None:
        """撤销最近一次修改，返回受影响的偏移。"""
        if not self._undo:
            return None
        offset, old, new = self._undo.pop()
        self._redo.append((offset, old, new))
        self._write_edit(offset, old)
        return offset

    def redo(self) -> int | None:
        """重做最近一次撤销，返回受影响的偏移。"""
        if not self._redo:
            return None
        offset, old, new = self._redo.pop()
        self._undo.append((offset, old, new))
        self._write_edit(offset, new)
        return offset

    def revert(self) -> None:
        """放弃所有未保存的修改。"""
        self.edits.clear()
        self._undo.clear()
        self._redo.clear()
        self._sorted_offsets = []

    # ------------------------------------------------------------------
    # 保存
    # ------------------------------------------------------------------
    def _stream(self, handle) -> int:
        """把当前内容（含修改）写入 handle，返回写入的字节数。"""
        offset = 0
        while offset < self.size:
            chunk = self.read(offset, CHUNK_SIZE)
            if not chunk:
                break
            handle.write(chunk)
            offset += len(chunk)
        return offset

    def save(self, backup: bool = True) -> Path | None:
        """保存到原文件；``backup=True`` 时先生成 ``.bak``。没有修改则返回 None。"""
        if not self.edits:
            return None
        backup_path: Path | None = None
        if backup:
            backup_path = self.path.with_name(self.path.name + BACKUP_SUFFIX)
            try:
                shutil.copy2(self.path, backup_path)
            except OSError as exc:
                raise HexError(f"无法创建备份文件：{exc}") from exc

        temp = self.path.with_name(self.path.name + TEMP_SUFFIX)
        try:
            with open(temp, "wb") as out:
                self._stream(out)
                out.flush()
                os.fsync(out.fileno())
            # Windows 上必须关掉自己的读句柄才能替换文件
            self._handle.close()
            os.replace(temp, self.path)
        except OSError as exc:
            self._safe_unlink(temp)
            if self._handle.closed:
                self._reopen()
            raise HexError(f"保存失败：{exc}") from exc
        self._reopen()
        return backup_path

    def save_as(self, target: str | os.PathLike, backup: bool = False) -> Path:
        """另存为新文件（原文件不变），并把文档切换到新文件。"""
        target = Path(target)
        if target.is_dir():
            raise HexError(f"目标是文件夹：{target}")
        if backup and target.exists():
            try:
                shutil.copy2(target, target.with_name(target.name + BACKUP_SUFFIX))
            except OSError as exc:
                raise HexError(f"无法创建备份文件：{exc}") from exc
        temp = target.with_name(target.name + TEMP_SUFFIX)
        try:
            with open(temp, "wb") as out:
                self._stream(out)
                out.flush()
                os.fsync(out.fileno())
            self._handle.close()
            os.replace(temp, target)
        except OSError as exc:
            self._safe_unlink(temp)
            if self._handle.closed:
                self._reopen()
            raise HexError(f"另存为失败：{exc}") from exc
        self.path = target
        self._reopen()
        return target

    def _reopen(self) -> None:
        self._handle = open(self.path, "rb")
        self.size = os.fstat(self._handle.fileno()).st_size
        self.revert()

    @staticmethod
    def _safe_unlink(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def checksum(self, algorithm: str = "sha256") -> str:
        """计算当前内容（含修改）的摘要。"""
        digest = hashlib.new(algorithm)
        offset = 0
        while offset < self.size:
            chunk = self.read(offset, CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            offset += len(chunk)
        return digest.hexdigest()

    def close(self) -> None:
        try:
            self._handle.close()
        except OSError:
            pass


# ----------------------------------------------------------------------
# 搜索
# ----------------------------------------------------------------------
def find_bytes(document: HexDocument, needle: bytes, start: int = 0, wrap: bool = True) -> int:
    """在文档中查找字节串，返回偏移，找不到返回 -1。"""
    if not needle or document.size < len(needle):
        return -1
    start = max(0, min(start, document.size - 1))

    found = _search_range(document, needle, start, document.size)
    if found >= 0 or not wrap:
        return found
    return _search_range(document, needle, 0, min(start + len(needle) - 1, document.size))


def _search_range(document: HexDocument, needle: bytes, begin: int, end: int) -> int:
    length = len(needle)
    if end - begin < length:
        return -1
    pos = begin
    overlap = b""
    while pos < end:
        chunk = document.read(pos, min(CHUNK_SIZE, end - pos))
        if not chunk:
            break
        data = overlap + chunk
        index = data.find(needle)
        if index >= 0:
            candidate = pos - len(overlap) + index
            if candidate + length <= document.size:
                return candidate
        overlap = data[-(length - 1):] if length > 1 else b""
        pos += len(chunk)
    return -1


def find_text(
    document: HexDocument,
    text: str,
    start: int = 0,
    wrap: bool = True,
    case_sensitive: bool = False,
    encoding: str = "utf-8",
) -> int:
    """按文本查找（默认不区分大小写），返回偏移，找不到返回 -1。"""
    if not text:
        return -1
    if case_sensitive:
        return find_bytes(document, text.encode(encoding, "replace"), start, wrap)
    # 不区分大小写：把整个文件当作 latin-1 读进来逐字节比较（长度有限制时也够快）
    needle = text.lower().encode(encoding, "replace")
    if not needle:
        return -1
    pos = find_bytes(document, needle, start, wrap)
    if pos >= 0:
        return pos
    # 大小写混排的情况：退化为逐位置比较
    haystack = _lower_bytes(document)
    if not haystack or document.size < len(needle):
        return -1
    begin = max(0, min(start, document.size - 1))
    index = haystack.find(needle, begin)
    if index < 0 and wrap:
        index = haystack.find(needle, 0, begin + len(needle) - 1)
    return index


def _lower_bytes(document: HexDocument) -> bytes:
    if document.size > 32 * 1024 * 1024:
        # 过大文件不做不区分大小写的全文扫描，避免卡顿
        return b""
    return document.read(0, document.size).lower()


_HEX_CLEAN_RE = re.compile(r"[\s,_\-]+")


def parse_hex_pattern(text: str) -> bytes | None:
    """把 ``48 65 6C`` / ``0x48 0x65`` / ``48656C`` 解析为字节串，非法返回 None。"""
    cleaned = str(text or "").replace("0x", " ").replace("0X", " ")
    cleaned = _HEX_CLEAN_RE.sub("", cleaned)
    if not cleaned or len(cleaned) % 2:
        return None
    try:
        return bytes.fromhex(cleaned)
    except ValueError:
        return None
