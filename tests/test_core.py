"""核心层单元测试（不依赖 Qt，可直接在命令行运行）。

运行方式（在项目根目录）：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import file_operations as ops  # noqa: E402
from core.config_manager import ConfigManager  # noqa: E402
from core.path_utils import (  # noqa: E402
    describe_error,
    fs_path,
    human_size,
    natural_sort_key,
    unique_destination,
    validate_filename,
)


def make_tree(base: Path) -> None:
    (base / "文档").mkdir()
    (base / "文档" / "报告 2024.txt").write_text("hello", encoding="utf-8")
    (base / "文档" / "子目录").mkdir()
    (base / "文档" / "子目录" / "数据.bin").write_bytes(b"\x00" * 4096)
    (base / "file2.txt").write_text("2", encoding="utf-8")
    (base / "file10.txt").write_text("10", encoding="utf-8")
    (base / ".hidden").write_text("h", encoding="utf-8")


class PathUtilsTest(unittest.TestCase):
    def test_validate_filename(self):
        self.assertIsNone(validate_filename("普通 文件.txt"))
        self.assertIsNotNone(validate_filename(""))
        self.assertIsNotNone(validate_filename("a/b"))
        self.assertIsNotNone(validate_filename("CON"))
        self.assertIsNotNone(validate_filename("bad<name>"))
        self.assertIsNotNone(validate_filename("拖尾."))

    def test_human_size(self):
        self.assertEqual(human_size(0), "0 B")
        self.assertEqual(human_size(1536), "1.5 KB")

    def test_natural_sort(self):
        names = ["file10.txt", "file2.txt", "file1.txt"]
        self.assertEqual(sorted(names, key=natural_sort_key), ["file1.txt", "file2.txt", "file10.txt"])

    def test_unique_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = base / "a.txt"
            target.write_text("x")
            self.assertEqual(unique_destination(target).name, "a (1).txt")
            (base / "a (1).txt").write_text("y")
            self.assertEqual(unique_destination(target).name, "a (2).txt")

    def test_describe_error(self):
        self.assertIn("路径不存在", describe_error(FileNotFoundError(), "C:/x"))
        self.assertIn("权限不足", describe_error(PermissionError(), "C:/x"))
        busy = OSError(13, "busy")
        busy.winerror = 32  # 模拟 Windows 的“文件被占用”错误
        self.assertIn("占用", describe_error(busy, "C:/x"))

    def test_fs_path_plain(self):
        self.assertEqual(fs_path("/tmp/a"), "/tmp/a")


class FileOperationsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.src = self.base / "源 目录"
        self.dst = self.base / "目标 目录"
        self.src.mkdir()
        self.dst.mkdir()
        make_tree(self.src)

    def tearDown(self):
        self._tmp.cleanup()

    def test_list_directory_hidden_and_sort(self):
        entries = ops.list_directory(self.src)
        names = [e.name for e in entries]
        self.assertNotIn(".hidden", names)
        self.assertIn("文档", names)
        self.assertEqual(names.index("file2.txt") + 1, names.index("file10.txt"))
        self.assertTrue(ops.list_directory(self.src, show_hidden=True)[0].name.startswith("."))

    def test_list_directory_missing_path_chinese_error(self):
        with self.assertRaises(ops.FileOperationError) as ctx:
            ops.list_directory(self.base / "不存在")
        self.assertIn("路径不存在", ctx.exception.message)

    def test_copy_file_chinese_path(self):
        src_file = self.src / "文档" / "报告 2024.txt"
        plan = ops.build_copy_plan([src_file], self.dst)
        result = ops.execute_copy_plan(plan)
        target = self.dst / "报告 2024.txt"
        self.assertTrue(target.exists())
        self.assertEqual(target.read_text(encoding="utf-8"), "hello")
        self.assertEqual(result.total_bytes, 5)
        # 再次复制不覆盖，自动改名
        ops.copy_paths([src_file], self.dst)
        self.assertTrue((self.dst / "报告 2024 (1).txt").exists())

    def test_copy_directory_progress(self):
        plans = []
        progress_calls = []

        def progress(done, total, message):
            progress_calls.append((done, total, message))

        plan = ops.build_copy_plan([self.src / "文档"], self.dst)
        plans.append(plan)
        ops.execute_copy_plan(plan, progress=progress)
        target = self.dst / "文档"
        self.assertTrue((target / "报告 2024.txt").is_file())
        self.assertTrue((target / "子目录" / "数据.bin").is_file())
        self.assertEqual(plan.total_bytes, 5 + 4096)
        self.assertTrue(progress_calls[:1] or progress_calls)
        last_done, last_total, _ = progress_calls[-1]
        self.assertEqual(last_total, plan.total_bytes)
        self.assertEqual(last_done, plan.total_bytes)

    def test_copy_into_itself_rejected(self):
        with self.assertRaises(ops.FileOperationError) as ctx:
            ops.build_copy_plan([self.src / "文档"], self.src / "文档" / "子目录")
        self.assertIn("自身", ctx.exception.message)

    def test_move_same_and_nested(self):
        folder = self.src / "文档"
        ops.move_path(folder, self.dst)
        self.assertFalse(folder.exists())
        self.assertTrue((self.dst / "文档" / "子目录" / "数据.bin").is_file())

    def test_move_file(self):
        f = self.src / "file2.txt"
        ops.move_path(f, self.dst)
        self.assertFalse(f.exists())
        self.assertEqual((self.dst / "file2.txt").read_text(encoding="utf-8"), "2")

    def test_rename_file(self):
        new_path = ops.rename_path(self.src / "file2.txt", "改名 后.txt")
        self.assertEqual(new_path.name, "改名 后.txt")
        self.assertTrue(new_path.exists())
        with self.assertRaises(ops.FileOperationError):
            ops.rename_path(new_path, "file10.txt")

    def test_rename_invalid_name(self):
        with self.assertRaises(ops.FileOperationError) as ctx:
            ops.rename_path(self.src / "file2.txt", "a|b")
        self.assertIn("不能包含", ctx.exception.message)

    def test_create_folder(self):
        created = ops.create_folder(self.src, "新建 文件夹")
        self.assertTrue(created.is_dir())
        with self.assertRaises(ops.FileOperationError):
            ops.create_folder(self.src, "新建 文件夹")

    def test_delete_paths_and_errors(self):
        entries = ops.list_directory(self.src)
        paths = [e.path for e in entries]
        errors = ops.delete_paths(paths + [self.src / "不存在.txt"])
        self.assertEqual(len(errors), 1)
        self.assertIn("路径不存在", errors[0])
        self.assertEqual(ops.list_directory(self.src), [])

    def test_delete_readonly_file(self):
        target = self.src / "file2.txt"
        os.chmod(target, 0o444)
        errors = ops.delete_paths([target])
        self.assertEqual(errors, [])
        self.assertFalse(target.exists())

    def test_cancel_copy(self):
        big = self.base / "big.bin"
        big.write_bytes(b"x" * (3 * 1024 * 1024 + 17))
        cancel = threading.Event()
        plan = ops.build_copy_plan([big], self.dst)

        def progress(done, total, message):
            if done > 0:
                cancel.set()

        with self.assertRaises(ops.OperationCancelled):
            ops.execute_copy_plan(plan, progress=progress, cancel=cancel)
        # 取消后不留下半截文件
        self.assertFalse((self.dst / "big.bin").exists())

    def test_search(self):
        result = ops.search_files(self.src, "file")
        names = sorted(e.name for e in result.entries)
        self.assertEqual(names, ["file10.txt", "file2.txt"])
        nested = ops.search_files(self.src, "数据")
        self.assertEqual([e.name for e in nested.entries], ["数据.bin"])
        non_recursive = ops.search_files(self.src, "数据", recursive=False)
        self.assertEqual(non_recursive.entries, [])
        wildcard = ops.search_files(self.src, "*.txt")
        self.assertTrue(all(e.name.lower().endswith(".txt") for e in wildcard.entries))

    def test_search_empty_keyword(self):
        with self.assertRaises(ops.FileOperationError):
            ops.search_files(self.src, "   ")


class ConfigManagerTest(unittest.TestCase):
    def test_defaults_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(tmp)
            self.assertEqual(cfg.get("window.width"), 1280)
            self.assertEqual(len(cfg.data["panels"]), 2)
            cfg.set_window_state(width=1500, height=900, splitter=[300, 700])
            cfg.set_panel_state(0, path=tmp, sort_by="size", sort_desc=True)
            cfg.set_plugin_disabled("ftp", True)
            self.assertTrue(cfg.save())

            again = ConfigManager(tmp)
            self.assertEqual(again.get("window.width"), 1500)
            self.assertEqual(again.get("window.splitter"), [300, 700])
            self.assertEqual(again.panel_state(0)["sort_by"], "size")
            self.assertTrue(again.panel_state(0)["sort_desc"])
            self.assertTrue(again.is_plugin_disabled("ftp"))
            self.assertFalse(again.is_plugin_disabled("http"))

    def test_broken_json_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "config.json").write_text("{ not json", encoding="utf-8")
            cfg = ConfigManager(tmp)
            self.assertEqual(cfg.get("window.width"), 1280)
            backups = list(Path(tmp).glob("config.json.broken-*"))
            self.assertEqual(len(backups), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
