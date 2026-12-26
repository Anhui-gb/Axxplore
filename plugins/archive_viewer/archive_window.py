"""压缩包预览窗口：列表、过滤、单条目预览、安全提取（后台任务 + 进度）。"""
from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.text_probe import decode_bytes, looks_binary

from .archive_io import ArchiveError, ArchiveReader, extract

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico"}


class NumericItem(QTreeWidgetItem):
    """让"大小 / 压缩后 / 时间"按数值排序，而不是按字符串。"""

    def __lt__(self, other):  # noqa: D105 - Qt 排序比较
        column = self.treeWidget().sortColumn() if self.treeWidget() is not None else 0
        if column in (1, 2, 3):
            left = self.data(column, Qt.ItemDataRole.UserRole)
            right = other.data(column, Qt.ItemDataRole.UserRole)
            if left is not None and right is not None:
                return left < right
        return super().__lt__(other)


class MemberPreviewDialog(QDialog):
    """压缩包内单个条目的只读预览。"""

    def __init__(self, parent, title: str, data: bytes, suffix: str):
        super().__init__(parent)
        self.setWindowTitle(f"{title} — 条目预览")
        self.resize(780, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)

        if suffix in IMAGE_SUFFIXES:
            image = QImage.fromData(data)
            if not image.isNull():
                label = QLabel(self)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                pixmap = QPixmap.fromImage(image)
                label.setPixmap(
                    pixmap.scaled(
                        760, 520,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
                layout.addWidget(label)
                return

        view = QPlainTextEdit(self)
        view.setReadOnly(True)
        view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        if looks_binary(data):
            view.setPlainText(_hex_dump(data))
        else:
            try:
                text, _encoding = decode_bytes(data)
            except Exception:  # noqa: BLE001 - 解码失败就退化成十六进制
                view.setPlainText(_hex_dump(data))
            else:
                view.setPlainText(text)
        layout.addWidget(view)


def _hex_dump(data: bytes, limit: int = 4096) -> str:
    lines = [f"共 {len(data)} 字节，以下显示前 {min(len(data), limit)} 字节", ""]
    for offset in range(0, min(len(data), limit), 16):
        chunk = data[offset:offset + 16]
        hex_part = " ".join(f"{byte:02X}" for byte in chunk)
        ascii_part = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk)
        lines.append(f"{offset:08X}  {hex_part:<48}  {ascii_part}")
    return "\n".join(lines)


class ArchiveWindow(QMainWindow):
    """一个压缩包对应一个窗口。"""

    def __init__(self, path: Path, host, on_closed=None):
        super().__init__()
        self.path = Path(path)
        self.host = host
        self._on_closed = on_closed
        self.reader: ArchiveReader | None = None
        self._items: list[QTreeWidgetItem] = []
        self._task_id: str | None = None

        self._build_ui()
        self.setWindowTitle(f"{self.path.name} — 压缩包预览")
        self.resize(900, 620)
        self._load_archive()

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self.path_label = QLabel(str(self.path), self)
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        top.addWidget(self.path_label, 1)
        layout.addLayout(top)

        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("过滤", self))
        self.filter_edit = QLineEdit(self)
        self.filter_edit.setPlaceholderText("按名称过滤，例如 .png 或 src/")
        self.filter_edit.textChanged.connect(self._apply_filter)
        search_row.addWidget(self.filter_edit, 1)
        layout.addLayout(search_row)

        self.tree = QTreeWidget(self)
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["名称", "大小", "压缩后", "修改时间"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSortingEnabled(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(0, 420)
        self.tree.itemDoubleClicked.connect(self._preview_item)
        layout.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        self.count_label = QLabel("")
        bottom.addWidget(self.count_label, 1)
        self.btn_extract_all = QPushButton("全部提取到…", self)
        self.btn_extract_all.clicked.connect(lambda: self._extract(all_entries=True))
        self.btn_extract_sel = QPushButton("提取所选到…", self)
        self.btn_extract_sel.clicked.connect(lambda: self._extract(all_entries=False))
        close_button = QPushButton("关闭", self)
        close_button.clicked.connect(self.close)
        bottom.addWidget(self.btn_extract_all)
        bottom.addWidget(self.btn_extract_sel)
        bottom.addWidget(close_button)
        layout.addLayout(bottom)

        self.setCentralWidget(central)

    # ------------------------------------------------------------------
    # 载入列表
    # ------------------------------------------------------------------
    def _load_archive(self) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.reader = ArchiveReader(self.path)
            entries = self.reader.entries()
        except ArchiveError as exc:
            self.loaded = False
            QMessageBox.warning(self, "无法打开压缩包", str(exc))
            return
        except OSError as exc:
            self.loaded = False
            QMessageBox.warning(self, "无法打开压缩包", f"读取失败：{exc}")
            return
        finally:
            QApplication.restoreOverrideCursor()

        self.loaded = True
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        self._items = []
        for entry in entries:
            item = NumericItem(
                [
                    entry.display_name,
                    _human_size(entry.size) if not entry.is_dir else "",
                    _human_size(entry.compressed) if entry.compressed else "",
                    _format_time(entry.mtime),
                ]
            )
            item.setData(1, Qt.ItemDataRole.UserRole, entry.size)
            item.setData(2, Qt.ItemDataRole.UserRole, entry.compressed)
            item.setData(3, Qt.ItemDataRole.UserRole, entry.mtime)
            item.setData(0, Qt.ItemDataRole.UserRole, entry.name)
            if entry.is_dir:
                font = item.font(0)
                font.setBold(True)
                item.setFont(0, font)
            self.tree.addTopLevelItem(item)
            self._items.append(item)
        self.tree.setSortingEnabled(True)

        total_size = sum(entry.size for entry in entries if not entry.is_dir)
        self.count_label.setText(f"共 {len(entries)} 项，解压后约 {_human_size(total_size)}")
        if self.reader is not None and self.reader.encrypted:
            self.host.notify("该压缩包含加密条目，提取时会跳过。", "warning")
        if entries:
            self.tree.setCurrentItem(self._items[0])

    # ------------------------------------------------------------------
    # 过滤
    # ------------------------------------------------------------------
    def _apply_filter(self, text: str) -> None:
        needle = text.strip().casefold()
        visible = 0
        for item in self._items:
            matched = not needle or needle in item.text(0).casefold()
            item.setHidden(not matched)
            if matched:
                visible += 1
        if needle:
            self.count_label.setText(f"过滤后 {visible} / {len(self._items)} 项")
        else:
            self.count_label.setText(f"共 {len(self._items)} 项")

    # ------------------------------------------------------------------
    # 预览
    # ------------------------------------------------------------------
    def _preview_item(self, item: QTreeWidgetItem, _column: int) -> None:
        if self.reader is None or item is None:
            return
        name = item.data(0, Qt.ItemDataRole.UserRole)
        entry = self.reader.get_entry(name)
        if entry is None:
            return
        if entry.is_dir:
            self.filter_edit.setText(Path(entry.name.rstrip("/")).name)
            return
        if entry.size > 32 * 1024 * 1024:
            self.host.notify(
                f"条目太大（{_human_size(entry.size)}），请提取后再查看。", "warning"
            )
            return
        try:
            data = self.reader.read_member(entry.name)
        except ArchiveError as exc:
            QMessageBox.warning(self, "无法预览", str(exc))
            return
        suffix = Path(entry.name.rstrip("/")).suffix.lower()
        MemberPreviewDialog(self, entry.display_name, data, suffix).exec()

    # ------------------------------------------------------------------
    # 提取
    # ------------------------------------------------------------------
    def _selected_names(self) -> list[str]:
        names: list[str] = []
        for item in self.tree.selectedItems():
            name = item.data(0, Qt.ItemDataRole.UserRole)
            if name:
                names.append(name)
        return names

    def _extract(self, all_entries: bool) -> None:
        if self.reader is None:
            return
        if all_entries:
            names = [item.data(0, Qt.ItemDataRole.UserRole) for item in self._items]
        else:
            names = self._selected_names()
            if not names:
                self.host.notify("请先在列表里选中要提取的条目。", "info")
                return
        start_dir = ""
        try:
            active = Path(self.host.get_active_path())
            start_dir = str(active if active.is_dir() else active.parent)
        except Exception:  # noqa: BLE001
            start_dir = str(self.path.parent)
        dest = QFileDialog.getExistingDirectory(self, "选择提取到的目录", start_dir)
        if not dest:
            return

        path = self.path
        host = self.host

        def job(progress, cancel):
            return extract(path, names, dest, progress=progress, cancel=cancel)

        self.btn_extract_all.setEnabled(False)
        self.btn_extract_sel.setEnabled(False)
        self._task_id = host.tasks.submit(
            f"解压 {path.name}", job, on_finished=self._on_extract_done
        )
        host.notify(f"开始提取 {len(names)} 个条目到 {dest}", "info")

    def _on_extract_done(self, task, ok: bool) -> None:
        self.btn_extract_all.setEnabled(True)
        self.btn_extract_sel.setEnabled(True)
        if not ok:
            if task.status == "failed":
                QMessageBox.warning(self, "提取失败", task.error or "未知错误")
            else:
                self.host.notify("提取已取消", "info")
            return
        files, written, skipped = task.result or (0, 0, [])
        self.host.notify(f"提取完成：{files} 个文件，{_human_size(written)}", "success")
        try:
            self.host.refresh_panels()
        except Exception:  # noqa: BLE001 - 刷新失败不影响结果提示
            pass
        if skipped:
            preview = "\n".join(skipped[:10])
            more = f"\n… 另有 {len(skipped) - 10} 条被跳过" if len(skipped) > 10 else ""
            QMessageBox.information(
                self, "部分条目被跳过", f"以下 {len(skipped)} 个条目没有提取：\n\n{preview}{more}"
            )

    # ------------------------------------------------------------------
    # 关闭
    # ------------------------------------------------------------------
    def closeEvent(self, event):  # noqa: N802
        if self.reader is not None:
            self.reader.close()
            self.reader = None
        if self._on_closed is not None:
            self._on_closed(self)
        super().closeEvent(event)


def _human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def _format_time(timestamp: float) -> str:
    if not timestamp:
        return ""
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(timestamp))
    except (OverflowError, OSError, ValueError):
        return ""
