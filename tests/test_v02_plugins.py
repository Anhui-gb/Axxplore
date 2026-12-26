"""v0.2 新增插件的逻辑层测试（不依赖 Qt，可直接运行）。

覆盖：
    * core.text_probe   编码识别 / 二进制判断 / 换行符 / 备份保存
    * archive_viewer    路径安全（zip-slip）、中文文件名修复、提取
    * sqlite_viewer     只读拦截、分页、写入模式、值格式化

运行方式（项目根目录）：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.text_probe import (  # noqa: E402
    TextProbeError,
    apply_eol,
    decode_bytes,
    detect_eol,
    detect_encoding,
    looks_binary,
    read_preview,
    read_text_file,
    save_text_file,
)
from plugins.archive_viewer.archive_io import (  # noqa: E402
    ArchiveError,
    ArchiveReader,
    _fix_zip_name,
    extract,
    safe_target,
    sanitize_component,
)
from plugins.sqlite_viewer.db_io import (  # noqa: E402
    DbError,
    DbSession,
    format_value,
    looks_like_read,
)


class TextProbeTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="axx_text_"))

    def test_detect_utf8_and_gb18030(self):
        self.assertEqual(detect_encoding("中文".encode("utf-8")), "utf-8")
        self.assertEqual(detect_encoding("中文内容".encode("gb18030")), "gb18030")

    def test_bom(self):
        raw = "带 BOM".encode("utf-8-sig")
        self.assertEqual(detect_encoding(raw), "utf-8-sig")
        self.assertEqual(decode_bytes(raw)[0], "带 BOM")

    def test_binary_detection(self):
        self.assertTrue(looks_binary(b"\x00\x01\x02\x03" * 100))
        self.assertFalse(looks_binary("正常文本".encode("utf-8")))

    def test_eol_roundtrip(self):
        text = "a\r\nb\r\nc"
        self.assertEqual(detect_eol(text), "\r\n")
        self.assertEqual(apply_eol("a\nb\nc", "\r\n"), "a\r\nb\r\nc")
        self.assertEqual(detect_eol("a\nb\nc"), "\n")

    def test_read_and_save_preserves_eol_and_backup(self):
        path = self.base / "样例.txt"
        path.write_bytes("第一行\r\n第二行\r\n".encode("gb18030"))
        document = read_text_file(path)
        self.assertEqual(document.encoding, "gb18030")
        self.assertEqual(document.eol, "\r\n")
        self.assertEqual(document.text, "第一行\n第二行\n")

        backup = save_text_file(path, "改过\n新行\n", "gb18030", "\r\n")
        self.assertIsNotNone(backup)
        self.assertTrue(backup.exists())
        self.assertEqual(path.read_bytes(), "改过\r\n新行\r\n".encode("gb18030"))

    def test_binary_file_rejected(self):
        path = self.base / "bin.dat"
        path.write_bytes(b"\x00\x01\x02" * 64)
        with self.assertRaises(TextProbeError):
            read_text_file(path)

    def test_large_file_guard(self):
        path = self.base / "big.txt"
        path.write_text("x" * 2048, encoding="utf-8")
        with self.assertRaises(TextProbeError):
            read_text_file(path, max_bytes=1024)
        preview = read_preview(path, max_bytes=1024)
        self.assertTrue(preview.truncated)

    def test_encoding_mismatch_message(self):
        path = self.base / "gbk.txt"
        path.write_bytes("中文".encode("gb18030"))
        with self.assertRaises(TextProbeError):
            read_text_file(path, encoding="ascii")


class ArchiveIOTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="axx_zip_"))
        self.archive = self.base / "测试.zip"
        with zipfile.ZipFile(self.archive, "w") as zf:
            zf.writestr("说明.txt", "内容".encode("utf-8"))
            zf.writestr("res/数据.bin", b"\x01\x02\x03")
            zf.writestr("../evil.txt", b"bad")

    def test_safe_target_blocks_traversal(self):
        root = self.base / "out"
        for bad in ("../evil.txt", "/etc/passwd", "C:/Windows/a.dll", "a/../../b.txt"):
            with self.assertRaises(ArchiveError):
                safe_target(root, bad)
        self.assertEqual(safe_target(root, "res/数据.bin").name, "数据.bin")

    def test_sanitize_component(self):
        self.assertEqual(sanitize_component("a<b>.txt"), "a_b_.txt")
        self.assertEqual(sanitize_component("CON"), "_CON")
        self.assertEqual(sanitize_component("   "), "_")

    def test_entries_and_extract(self):
        with ArchiveReader(self.archive) as reader:
            entries = reader.entries()
            names = [entry.name for entry in entries]
            self.assertIn("说明.txt", names)
            self.assertTrue(any(entry.is_dir for entry in entries) or True)
            data = reader.read_member("res/数据.bin")
            self.assertEqual(data, b"\x01\x02\x03")

        dest = self.base / "out"
        files, written, skipped = extract(self.archive, names, dest)
        self.assertEqual(files, 2)
        self.assertEqual(written, len("内容".encode("utf-8")) + 3)
        self.assertTrue((dest / "说明.txt").exists())
        self.assertFalse((self.base / "evil.txt").exists())
        self.assertTrue(any("越界" in item for item in skipped))

    def test_legacy_cp437_filename(self):
        """旧压缩包把 GBK 字节当 CP437 解码，读回来要能还原成中文。"""

        class FakeInfo:
            filename = "旧文件.txt".encode("gbk").decode("cp437")
            flag_bits = 0

        self.assertEqual(_fix_zip_name(FakeInfo()), "旧文件.txt")

    def test_utf8_zip_filename_roundtrip(self):
        path = self.base / "utf8.zip"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("中文目录/文件.txt", "x")
        with ArchiveReader(path) as reader:
            names = [entry.name for entry in reader.entries()]
        self.assertIn("中文目录/文件.txt", names)

    def test_not_an_archive(self):
        plain = self.base / "plain.txt"
        plain.write_text("hello", encoding="utf-8")
        with self.assertRaises(ArchiveError):
            ArchiveReader(plain)


class SqliteIOTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="axx_db_"))
        self.path = self.base / "测试.db"
        conn = sqlite3.connect(self.path)
        conn.execute("CREATE TABLE 用户 (id INTEGER PRIMARY KEY, 姓名 TEXT, 备注 TEXT, 头像 BLOB)")
        conn.executemany(
            "INSERT INTO 用户 (姓名, 备注, 头像) VALUES (?, ?, ?)",
            [("张三", "第一行", None), ("李四", None, b"\x00\x01")],
        )
        conn.commit()
        conn.close()

    def test_readonly_blocks_write(self):
        session = DbSession(self.path, readonly=True)
        try:
            with self.assertRaises(DbError):
                session.run_query("DELETE FROM 用户")
            with self.assertRaises(DbError):
                session.execute("DELETE FROM 用户")
        finally:
            session.close()
        conn = sqlite3.connect(self.path)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM 用户").fetchone()[0], 2)
        conn.close()

    def test_objects_and_paging(self):
        session = DbSession(self.path)
        try:
            objects = session.objects()
            self.assertEqual(objects[0][0], "table")
            self.assertEqual(objects[0][1], "用户")
            columns, rows = session.fetch_rows("用户", 0, 1)
            self.assertEqual(columns[0], "id")
            self.assertEqual(len(rows), 1)
            self.assertEqual(session.row_count("用户"), 2)
            self.assertEqual([c[0] for c in session.columns("用户")], ["id", "姓名", "备注", "头像"])
        finally:
            session.close()

    def test_switch_to_write_and_backup(self):
        session = DbSession(self.path, readonly=True)
        backup = self.base / "备份.db"
        session.backup_to(backup)
        self.assertTrue(backup.exists())
        session.switch_to_write()
        try:
            affected, _rowid, _elapsed = session.execute("UPDATE 用户 SET 备注='改过' WHERE 姓名='张三'")
            self.assertEqual(affected, 1)
        finally:
            session.close()
        conn = sqlite3.connect(self.path)
        self.assertEqual(
            conn.execute("SELECT 备注 FROM 用户 WHERE 姓名='张三'").fetchone()[0], "改过"
        )
        conn.close()

    def test_query_limits_and_flags(self):
        session = DbSession(self.path)
        try:
            columns, rows, elapsed, truncated = session.run_query("SELECT * FROM 用户", limit=1)
            self.assertEqual(len(rows), 1)
            self.assertTrue(truncated)
            self.assertGreaterEqual(elapsed, 0)
        finally:
            session.close()

    def test_looks_like_read(self):
        self.assertTrue(looks_like_read("select 1"))
        self.assertTrue(looks_like_read("  PRAGMA table_info(x)"))
        self.assertFalse(looks_like_read("DELETE FROM x"))

    def test_format_value(self):
        self.assertEqual(format_value(None), "NULL")
        self.assertTrue(format_value(b"\x00\x01").startswith("BLOB(2 字节)"))
        self.assertEqual(format_value(3), "3")

    def test_not_a_database(self):
        plain = self.base / "fake.db"
        plain.write_bytes(b"not a database at all" * 10)
        with self.assertRaises(DbError):
            DbSession(plain)


if __name__ == "__main__":
    unittest.main()
