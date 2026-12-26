"""v0.3 新增功能的逻辑层测试：十六进制编辑器与 FTP 客户端。

覆盖：
    * hex_editor  字节读取/覆盖、撤销重做、备份保存、另存为、查找、模式解析
    * ftp         LIST/MLSD 解析、下载上传回调与取消、错误中文化与路径拼接

运行方式（项目根目录）：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import ftplib
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plugins.ftp.ftp_io import (  # noqa: E402
    FtpCancelled,
    FtpEntry,
    FtpError,
    FtpSession,
    describe_ftp_error,
    parse_list_line,
    parse_mlsd_facts,
)
from plugins.ftp.ftp_window import _join, _parent  # noqa: E402
from plugins.hex_editor.hex_io import (  # noqa: E402
    MAX_EDIT_BYTES,
    HexDocument,
    HexError,
    find_bytes,
    find_text,
    parse_hex_pattern,
)


class _TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="axx_test_")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def make_file(self, name: str, data: bytes) -> Path:
        path = self.tmp / name
        path.write_bytes(data)
        return path


# ----------------------------------------------------------------------
# 十六进制编辑器
# ----------------------------------------------------------------------
class HexDocumentTests(_TempDirCase):
    def test_read_and_overlay(self) -> None:
        path = self.make_file("a.bin", bytes(range(32)))
        doc = HexDocument(path)
        try:
            self.assertEqual(doc.size, 32)
            self.assertEqual(doc.byte_at(0x10), 0x10)
            doc.set_byte(0x10, 0xAB)
            self.assertEqual(doc.byte_at(0x10), 0xAB)
            self.assertEqual(doc.read(0x0E, 4), bytes([0x0E, 0x0F, 0xAB, 0x11]))
            # 越界读取自动截断
            self.assertEqual(len(doc.read(30, 100)), 2)
            self.assertEqual(doc.read(32, 4), b"")
        finally:
            doc.close()

    def test_set_byte_validation(self) -> None:
        doc = HexDocument(self.make_file("b.bin", b"abcd"))
        try:
            self.assertIsNone(doc.set_byte(0, ord("a")))  # 与原值相同
            self.assertEqual(doc.set_byte(0, 0x41), (ord("a"), 0x41))
            with self.assertRaises(HexError):
                doc.set_byte(4, 0x00)  # 越界
            with self.assertRaises(HexError):
                doc.set_byte(0, 256)  # 非法字节值
        finally:
            doc.close()

    def test_undo_redo_and_revert(self) -> None:
        doc = HexDocument(self.make_file("c.bin", b"0123456789"))
        try:
            doc.set_byte(2, 0x41)
            doc.set_byte(3, 0x42)
            self.assertEqual(doc.edit_count, 2)
            self.assertEqual(doc.undo(), 3)
            self.assertEqual(doc.byte_at(3), ord("3"))
            self.assertEqual(doc.edit_count, 1)
            self.assertEqual(doc.redo(), 3)
            self.assertEqual(doc.byte_at(3), 0x42)
            # 撤销回原值后该偏移不应留在 edits 里
            doc.undo()
            doc.undo()
            self.assertEqual(doc.edit_count, 0)
            self.assertFalse(doc.modified)
            doc.set_byte(0, 0x7A)
            doc.revert()
            self.assertEqual(doc.byte_at(0), ord("0"))
            self.assertEqual(doc.undo_count, 0)
        finally:
            doc.close()

    def test_save_creates_backup(self) -> None:
        path = self.make_file("d.bin", b"hello")
        doc = HexDocument(path)
        self.assertIsNone(doc.save())  # 无修改不写盘
        doc.set_byte(0, ord("H"))
        backup = doc.save(backup=True)
        try:
            self.assertIsNotNone(backup)
            self.assertTrue(backup.exists())
            self.assertEqual(path.read_bytes(), b"Hello")
            self.assertEqual(backup.read_bytes(), b"hello")
            self.assertFalse(doc.modified)
            self.assertEqual(doc.byte_at(0), ord("H"))
        finally:
            doc.close()

    def test_save_without_backup(self) -> None:
        path = self.make_file("e.bin", b"xyz")
        doc = HexDocument(path)
        try:
            doc.set_byte(1, ord("Y"))
            self.assertIsNone(doc.save(backup=False))
            self.assertEqual(path.read_bytes(), b"xYz")
            self.assertFalse((self.tmp / "e.bin.bak").exists())
        finally:
            doc.close()

    def test_save_as_keeps_original(self) -> None:
        path = self.make_file("f.bin", b"abcd")
        doc = HexDocument(path)
        try:
            doc.set_byte(0, ord("A"))
            target = self.tmp / "f_copy.bin"
            doc.save_as(target)
            self.assertEqual(path.read_bytes(), b"abcd")
            self.assertEqual(target.read_bytes(), b"Abcd")
            self.assertEqual(doc.path, target)
            self.assertFalse(doc.modified)
        finally:
            doc.close()

    def test_large_file_is_read_only(self) -> None:
        path = self.tmp / "big.bin"
        with open(path, "wb") as handle:
            handle.truncate(MAX_EDIT_BYTES + 1)
        doc = HexDocument(path)
        try:
            self.assertFalse(doc.editable)
            with self.assertRaises(HexError):
                doc.set_byte(0, 0x00)
            self.assertEqual(doc.byte_at(0), 0)
        finally:
            doc.close()

    def test_checksum_tracks_edits(self) -> None:
        doc = HexDocument(self.make_file("g.bin", b"abc"))
        try:
            before = doc.checksum()
            doc.set_byte(0, ord("A"))
            self.assertNotEqual(before, doc.checksum())
        finally:
            doc.close()


class HexSearchTests(_TempDirCase):
    def test_find_across_chunk_boundary(self) -> None:
        from plugins.hex_editor import hex_io

        size = hex_io.CHUNK_SIZE * 2
        data = bytearray(b"\x00" * size)
        needle = b"\xde\xad\xbe\xef"
        start = hex_io.CHUNK_SIZE - 2  # 跨 1 MiB 分块边界
        data[start:start + len(needle)] = needle
        doc = HexDocument(self.make_file("h.bin", bytes(data)))
        try:
            self.assertEqual(find_bytes(doc, needle), start)
            self.assertEqual(find_bytes(doc, b"\x11\x22"), -1)
        finally:
            doc.close()

    def test_find_wraps(self) -> None:
        doc = HexDocument(self.make_file("i.bin", b"abcdefabcdef"))
        try:
            self.assertEqual(find_bytes(doc, b"abc", 1), 6)
            self.assertEqual(find_bytes(doc, b"abc", 7, wrap=True), 0)
            self.assertEqual(find_bytes(doc, b"abc", 7, wrap=False), -1)
        finally:
            doc.close()

    def test_find_includes_unsaved_edits(self) -> None:
        doc = HexDocument(self.make_file("j.bin", b"aaaa"))
        try:
            self.assertEqual(find_bytes(doc, b"AB"), -1)
            doc.set_byte(1, ord("A"))
            doc.set_byte(2, ord("B"))
            self.assertEqual(find_bytes(doc, b"AB"), 1)
        finally:
            doc.close()

    def test_find_text_case_insensitive(self) -> None:
        doc = HexDocument(self.make_file("k.bin", b"xxHELLOyy"))
        try:
            self.assertEqual(find_text(doc, "hello", 0, case_sensitive=False), 2)
            self.assertEqual(find_text(doc, "hello", 0, case_sensitive=True), -1)
        finally:
            doc.close()

    def test_parse_hex_pattern(self) -> None:
        self.assertEqual(parse_hex_pattern("48 65 6C"), b"Hel")
        self.assertEqual(parse_hex_pattern("0x48,0x65"), b"He")
        self.assertEqual(parse_hex_pattern("4865"), b"He")
        self.assertIsNone(parse_hex_pattern("48 6"))
        self.assertIsNone(parse_hex_pattern("zz"))
        self.assertIsNone(parse_hex_pattern(""))


# ----------------------------------------------------------------------
# FTP
# ----------------------------------------------------------------------
class FtpParseTests(unittest.TestCase):
    def test_unix_lines(self) -> None:
        folder = parse_list_line("drwxr-xr-x 2 axx users 4096 Dec 25 10:20 文档")
        self.assertIsNotNone(folder)
        self.assertTrue(folder.is_dir)
        self.assertEqual(folder.name, "文档")
        plain = parse_list_line("-rw-r--r-- 1 axx users 1234 Dec 25 10:20 a.txt")
        self.assertFalse(plain.is_dir)
        self.assertEqual(plain.size, 1234)
        link = parse_list_line("lrwxrwxrwx 1 axx users 7 Dec 25 10:20 cur -> /tmp/x")
        self.assertEqual(link.name, "cur")
        self.assertFalse(link.is_dir)

    def test_dos_lines(self) -> None:
        folder = parse_list_line("12-25-26  10:20AM       <DIR>          logs")
        self.assertTrue(folder.is_dir)
        self.assertEqual(folder.name, "logs")
        plain = parse_list_line("12-25-26  10:20AM                 2048 b.bin")
        self.assertFalse(plain.is_dir)
        self.assertEqual(plain.size, 2048)

    def test_ignored_lines(self) -> None:
        self.assertIsNone(parse_list_line("total 12"))
        self.assertIsNone(parse_list_line(""))
        self.assertIsNone(parse_list_line("随便一行"))

    def test_mlsd_facts(self) -> None:
        entry = parse_mlsd_facts("data.zip", {"type": "file", "size": "2048", "modify": "20261225102030"})
        self.assertFalse(entry.is_dir)
        self.assertEqual(entry.size, 2048)
        self.assertEqual(entry.modified, "2026-12-25 10:20")
        folder = parse_mlsd_facts("docs", {"type": "dir"})
        self.assertTrue(folder.is_dir)
        self.assertEqual(folder.size_text, "<文件夹>")

    def test_size_text(self) -> None:
        self.assertEqual(FtpEntry("a", size=0).size_text, "0 B")
        self.assertIn("KB", FtpEntry("a", size=2048).size_text)


class FtpErrorTests(unittest.TestCase):
    def test_login_failure(self) -> None:
        self.assertIn("用户名或密码", describe_ftp_error(ftplib.error_perm("530 Login incorrect.")))

    def test_permission(self) -> None:
        self.assertIn("550", describe_ftp_error(ftplib.error_perm("550 No such file.")))

    def test_dns(self) -> None:
        self.assertIn("无法解析主机名", describe_ftp_error(socket.gaierror(11001), "nohost.invalid"))

    def test_refused(self) -> None:
        self.assertIn("拒绝连接", describe_ftp_error(ConnectionRefusedError(10061)))

    def test_timeout(self) -> None:
        self.assertIn("超时", describe_ftp_error(socket.timeout("timed out")))

    def test_passthrough(self) -> None:
        self.assertEqual(describe_ftp_error(FtpError("自定义错误")), "自定义错误")
        self.assertIn("取消", describe_ftp_error(FtpCancelled()))


class _FakeFtp:
    """冒牌 ftplib.FTP，只实现测试用到的几个方法。"""

    def __init__(self, payload: bytes = b"") -> None:
        self.payload = payload
        self.received = b""

    def size(self, remote: str) -> int:
        return len(self.payload)

    def retrbinary(self, cmd, callback, blocksize=8192) -> None:
        data = self.payload
        for start in range(0, len(data), blocksize):
            callback(data[start:start + blocksize])

    def storbinary(self, cmd, fp, blocksize=8192) -> None:
        while True:
            chunk = fp.read(blocksize)
            if not chunk:
                break
            self.received += chunk


class FtpSessionTests(_TempDirCase):
    def _session(self, payload: bytes = b"", host: str = "127.0.0.1") -> FtpSession:
        session = FtpSession()
        session.ftp = _FakeFtp(payload)
        session.host = host
        return session

    def test_download(self) -> None:
        session = self._session(b"0123456789" * 100)
        target = self.tmp / "down.bin"
        seen: list[int] = []
        written = session.download("/x.bin", target, progress=lambda done, total: seen.append(done))
        self.assertEqual(written, 1000)
        self.assertEqual(target.read_bytes(), b"0123456789" * 100)
        self.assertEqual(seen[-1], 1000)
        self.assertFalse((self.tmp / "down.bin.part").exists())

    def test_download_cancel_leaves_no_part(self) -> None:
        session = self._session(b"x" * 5000)
        cancel = threading.Event()
        cancel.set()
        part = self.tmp / "cancel.bin"
        with self.assertRaises(FtpCancelled):
            session.download("/x.bin", part, cancel=cancel)
        self.assertFalse(part.exists())
        self.assertFalse((self.tmp / "cancel.bin.part").exists())

    def test_upload(self) -> None:
        session = self._session()
        source = self.tmp / "up.txt"
        source.write_bytes(b"abc" * 1000)
        seen: list[int] = []
        sent = session.upload(source, "/up.txt", progress=lambda done, total: seen.append(done))
        self.assertEqual(sent, 3000)
        self.assertEqual(session.ftp.received, b"abc" * 1000)
        self.assertEqual(seen[-1], 3000)

    def test_not_connected(self) -> None:
        session = FtpSession()
        with self.assertRaises(FtpError):
            session.pwd()
        with self.assertRaises(FtpError):
            session.download("/a", self.tmp / "a")

    def test_path_helpers(self) -> None:
        self.assertEqual(_join("/", "a"), "/a")
        self.assertEqual(_join("/pub", "a"), "/pub/a")
        self.assertEqual(_join("/pub/", "a"), "/pub/a")
        self.assertEqual(_parent("/pub/a"), "/pub")
        self.assertEqual(_parent("/pub"), "/")
        self.assertEqual(_parent("/"), "/")


if __name__ == "__main__":
    unittest.main()
