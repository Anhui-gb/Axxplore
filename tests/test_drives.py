"""「此电脑」磁盘视图与管理员检测的测试。

纯逻辑部分不需要 Qt；界面部分在 offscreen 模式下创建真实控件。
运行方式（项目根目录）：
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.drive_utils import (  # noqa: E402
    CRITICAL_FREE_BYTES,
    LEVEL_CRITICAL,
    LEVEL_NORMAL,
    LEVEL_UNKNOWN,
    LEVEL_WARNING,
    DriveInfo,
    drive_level,
    list_drive_info,
    percentage,
    read_drive_info,
)
from core.runtime_info import is_running_as_admin  # noqa: E402

GB = 1024 ** 3

QtApp = None
try:  # PyQt6 缺失时只跑逻辑测试
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication  # noqa: E402

    from core.task_manager import TaskManager  # noqa: E402
    from ui import styles  # noqa: E402
    from ui.drives_view import DrivesView, level_color  # noqa: E402
    from ui.file_panel import FilePanel  # noqa: E402

    QtApp = QApplication
except Exception:  # noqa: BLE001 - 无 Qt 环境时跳过界面测试
    QtApp = None


class DriveLevelTest(unittest.TestCase):
    def test_normal(self):
        self.assertEqual(drive_level(300 * GB, 500 * GB), LEVEL_NORMAL)

    def test_warning_between_5_and_15_percent(self):
        self.assertEqual(drive_level(40 * GB, 500 * GB), LEVEL_WARNING)

    def test_critical_under_5_percent(self):
        self.assertEqual(drive_level(10 * GB, 500 * GB), LEVEL_CRITICAL)

    def test_critical_when_almost_full_even_if_percent_ok(self):
        # 2 TB 盘只剩 1.5 GB：比例很小，绝对值也很小
        self.assertEqual(drive_level(int(1.5 * GB), 2000 * GB), LEVEL_CRITICAL)

    def test_critical_when_free_under_2gb_on_big_ratio(self):
        # 64 GB 盘剩 1.9 GB：比例约 3%，仍是告警
        self.assertEqual(drive_level(int(1.9 * GB), 64 * GB), LEVEL_CRITICAL)

    def test_small_drive_with_2gb_free_is_critical(self):
        # 8 GB U 盘剩 2 GB 以上才算不告警
        self.assertEqual(drive_level(3 * GB, 8 * GB), LEVEL_NORMAL)
        self.assertEqual(drive_level(int(1.5 * GB), 8 * GB), LEVEL_CRITICAL)

    def test_zero_free_and_unknown(self):
        self.assertEqual(drive_level(0, 500 * GB), LEVEL_CRITICAL)
        self.assertEqual(drive_level(10 * GB, 0), LEVEL_UNKNOWN)

    def test_percentage(self):
        self.assertEqual(percentage(50, 200), 25)
        self.assertEqual(percentage(0, 0), 0)
        self.assertEqual(percentage(200, 200), 100)


class DriveInfoTest(unittest.TestCase):
    def make(self, **kwargs) -> DriveInfo:
        base = dict(path=Path("C:/"), label="系统", kind="本地磁盘", filesystem="NTFS",
                    total=200 * GB, free=50 * GB)
        base.update(kwargs)
        return DriveInfo(**base)

    def test_usage_text_and_ratios(self):
        info = self.make()
        self.assertAlmostEqual(info.free_ratio, 0.25)
        self.assertAlmostEqual(info.used_ratio, 0.75)
        self.assertIn("可用", info.usage_text)
        self.assertIn("共", info.usage_text)
        self.assertEqual(info.warning_text, "")

    def test_warning_text_for_critical(self):
        info = self.make(free=1 * GB)
        self.assertEqual(info.level, LEVEL_CRITICAL)
        self.assertIn("空间即将用完", info.warning_text)

    def test_usage_text_when_unreadable(self):
        info = self.make(total=0, free=0)
        self.assertEqual(info.level, LEVEL_UNKNOWN)
        self.assertIn("无法读取容量", info.usage_text)

    def test_display_name_contains_label(self):
        info = self.make()
        self.assertIn("系统", info.display_name)

    def test_read_missing_drive(self):
        info = read_drive_info(Path(tempfile.gettempdir()) / "axx_no_such_drive_9f3a")
        if sys.platform.startswith("win"):
            self.assertEqual(info.total, 0)

    def test_list_drive_info(self):
        infos = list_drive_info()
        self.assertIsInstance(infos, list)
        for info in infos:
            self.assertGreater(info.total, 0)
            self.assertIn(info.level, (LEVEL_NORMAL, LEVEL_WARNING, LEVEL_CRITICAL))


class RuntimeInfoTest(unittest.TestCase):
    def test_is_running_as_admin_returns_bool(self):
        self.assertIsInstance(is_running_as_admin(), bool)


@unittest.skipIf(QtApp is None, "缺少 PyQt6，跳过界面测试")
class DrivesViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtApp.instance() or QtApp([])

    def test_refresh_builds_cards(self):
        view = DrivesView()
        view.refresh()
        expected = len(list_drive_info())
        self.assertEqual(view.drive_count(), expected)
        self.assertEqual(view.summary_label.text(), view.summary_text())

    def test_level_color(self):
        self.assertEqual(level_color(LEVEL_CRITICAL), styles.ERROR)
        self.assertEqual(level_color(LEVEL_WARNING), styles.WARNING)
        self.assertEqual(level_color(LEVEL_NORMAL), styles.ACCENT)


@unittest.skipIf(QtApp is None, "缺少 PyQt6，跳过界面测试")
class PanelDrivesModeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtApp.instance() or QtApp([])

    def setUp(self):
        self.tasks = TaskManager()
        self.panel = FilePanel(self.tasks, side_label="左侧")
        self.base = Path(tempfile.mkdtemp(prefix="axx_drives_"))

    def tearDown(self):
        self.panel.deleteLater()
        self.tasks.shutdown(1000)

    def test_start_in_files_mode(self):
        self.assertFalse(self.panel.is_drives_mode())
        self.assertIs(self.panel.stack.currentWidget(), self.panel.view)

    def test_show_drives_switches_view(self):
        self.panel.show_drives()
        self.assertTrue(self.panel.is_drives_mode())
        self.assertIs(self.panel.stack.currentWidget(), self.panel.drives_view)
        self.assertEqual(self.panel.path_edit.text(), "")
        self.assertFalse(self.panel.up_button.isEnabled())
        self.assertFalse(self.panel.sort_combo.isEnabled())
        self.assertIn("此电脑", self.panel.contents_summary())
        self.assertEqual(self.panel.selected_entries(), [])
        self.assertIsNone(self.panel.drop_target(None))

    def test_set_path_leaves_drives_mode(self):
        self.panel.show_drives()
        self.assertTrue(self.panel.set_path(self.base, emit_signal=False))
        self.assertFalse(self.panel.is_drives_mode())
        self.assertIs(self.panel.stack.currentWidget(), self.panel.view)
        self.assertEqual(Path(self.panel.path_edit.text()).resolve(), self.base.resolve())
        self.assertTrue(self.panel.sort_combo.isEnabled())

    def test_refresh_in_drives_mode_keeps_view(self):
        self.panel.show_drives()
        self.panel.refresh()
        self.assertTrue(self.panel.is_drives_mode())
        self.assertIs(self.panel.stack.currentWidget(), self.panel.drives_view)

    def test_search_is_rejected_in_drives_mode(self):
        errors: list[str] = []
        self.panel.errorOccurred.connect(errors.append)
        self.panel.show_drives()
        self.panel.search_edit.setText("abc")
        self.panel.start_search()
        self.assertTrue(errors)
        self.assertIn("此电脑", errors[0])


if __name__ == "__main__":
    unittest.main()
