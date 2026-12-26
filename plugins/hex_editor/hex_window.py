"""十六进制编辑器窗口：只读查看 → 解锁编辑 → 单字节覆盖 → 备份保存。

界面上方是操作条（保存 / 另存为 / 撤销 / 重做 / 编辑模式 / 跳转 / 查找 / 校验），
中间是自绘的十六进制网格，下方是状态栏。默认只读，按 Ctrl+E 解锁。
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.path_utils import describe_error, human_size
from ui import icons, styles

from .hex_io import HexDocument, HexError, find_bytes, find_text, parse_hex_pattern
from .hex_view import HexView

#: 修改这些类型的文件风险较高，保存前额外警告
RISKY_SUFFIXES = {".exe", ".dll", ".sys", ".ocx", ".scr", ".lnk", ".drv", ".cpl", ".msi"}


class HexEditorWindow(QMainWindow):
    """一个文件对应一个窗口（非模态，可同时打开多个）。"""

    def __init__(self, path: Path, host, on_closed=None) -> None:
        super().__init__()
        self.path = Path(path)
        self.host = host
        self._on_closed = on_closed
        self.document: HexDocument | None = None
        self.loaded = False
        self._force_close = False
        self._matches: list[int] = []

        self.setWindowTitle(f"十六进制编辑器 — {self.path.name}")
        self.setWindowIcon(icons.get_icon("hex"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(1000, 680)

        self._build_ui()
        self._load()

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.path_label = QLabel(str(self.path), central)
        self.path_label.setObjectName("hexEditPathLabel")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_label.setStyleSheet(f"color: {styles.TEXT_MUTED};")
        layout.addWidget(self.path_label)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.save_button = QPushButton("保存", central)
        self.save_button.setToolTip("保存修改并生成 .bak 备份（Ctrl+S）")
        self.save_button.clicked.connect(lambda: self.save())
        self.save_as_button = QPushButton("另存为…", central)
        self.save_as_button.setToolTip("把当前内容保存为新文件，原文件不变")
        self.save_as_button.clicked.connect(self.save_as)
        self.undo_button = QPushButton("撤销", central)
        self.undo_button.setToolTip("撤销上一次字节修改（Ctrl+Z）")
        self.undo_button.clicked.connect(self.undo)
        self.redo_button = QPushButton("重做", central)
        self.redo_button.setToolTip("重做被撤销的修改（Ctrl+Y）")
        self.redo_button.clicked.connect(self.redo)
        for button in (self.save_button, self.save_as_button, self.undo_button, self.redo_button):
            bar.addWidget(button)

        self.edit_button = QPushButton("编辑模式", central)
        self.edit_button.setCheckable(True)
        self.edit_button.setToolTip("解锁后可直接输入十六进制数字覆盖字节（Ctrl+E）")
        self.edit_button.toggled.connect(self._on_edit_toggled)
        bar.addWidget(self.edit_button)

        bar.addSpacing(8)
        bar.addWidget(QLabel("跳到偏移：", central))
        self.jump_edit = QLineEdit(central)
        self.jump_edit.setPlaceholderText("十六进制，如 1A2B 或 0x1A2B")
        self.jump_edit.setFixedWidth(170)
        self.jump_edit.returnPressed.connect(self.jump_to_offset)
        bar.addWidget(self.jump_edit)
        self.jump_button = QPushButton("跳转", central)
        self.jump_button.clicked.connect(self.jump_to_offset)
        bar.addWidget(self.jump_button)

        bar.addStretch(1)
        self.find_button = QPushButton("查找", central)
        self.find_button.setCheckable(True)
        self.find_button.setToolTip("查找文本或十六进制字节序列（Ctrl+F）")
        self.find_button.toggled.connect(self._toggle_find_bar)
        bar.addWidget(self.find_button)
        self.checksum_button = QPushButton("SHA-256", central)
        self.checksum_button.setToolTip("计算当前内容（含修改）的 SHA-256")
        self.checksum_button.clicked.connect(self.show_checksum)
        bar.addWidget(self.checksum_button)
        layout.addLayout(bar)

        # 查找栏（默认隐藏）
        self.find_bar = QWidget(central)
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(0, 0, 0, 0)
        find_layout.setSpacing(6)
        self.find_mode = QComboBox(self.find_bar)
        self.find_mode.addItem("文本", "text")
        self.find_mode.addItem("十六进制", "hex")
        self.find_mode.setToolTip("文本模式按字符串查找；十六进制模式输入 48 65 6C 这类字节")
        find_layout.addWidget(self.find_mode)
        self.find_edit = QLineEdit(self.find_bar)
        self.find_edit.setPlaceholderText("要查找的内容，回车查找下一个")
        self.find_edit.returnPressed.connect(lambda: self.find(True))
        find_layout.addWidget(self.find_edit, 1)
        self.find_case = QCheckBox("区分大小写", self.find_bar)
        find_layout.addWidget(self.find_case)
        prev_button = QPushButton("上一个", self.find_bar)
        prev_button.clicked.connect(lambda: self.find(False))
        next_button = QPushButton("下一个", self.find_bar)
        next_button.clicked.connect(lambda: self.find(True))
        find_layout.addWidget(prev_button)
        find_layout.addWidget(next_button)
        self.find_bar.setVisible(False)
        layout.addWidget(self.find_bar)

        self.view = HexView(central)
        self.view.cursor_changed.connect(lambda _offset: self._refresh_status())
        self.view.content_changed.connect(self._on_content_changed)
        self.view.message.connect(self._show_message)
        layout.addWidget(self.view, 1)

        self.status_label = QLabel(central)
        self.status_label.setStyleSheet(f"color: {styles.TEXT_MUTED};")
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status_label)

        self.setCentralWidget(central)

        QShortcut(QKeySequence("Ctrl+S"), self, activated=lambda: self.save())
        QShortcut(QKeySequence("Ctrl+Shift+S"), self, activated=self.save_as)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.undo)
        QShortcut(QKeySequence("Ctrl+Y"), self, activated=self.redo)
        QShortcut(QKeySequence("Ctrl+Shift+Z"), self, activated=self.redo)
        QShortcut(QKeySequence("Ctrl+E"), self, activated=self._toggle_edit)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_find)
        QShortcut(QKeySequence("Ctrl+G"), self, activated=self._focus_jump)
        QShortcut(QKeySequence("F3"), self, activated=lambda: self.find(True))
        QShortcut(QKeySequence("Shift+F3"), self, activated=lambda: self.find(False))

    # ------------------------------------------------------------------
    # 载入
    # ------------------------------------------------------------------
    def _load(self) -> None:
        try:
            self.document = HexDocument(self.path)
        except (HexError, OSError) as exc:
            message = str(exc) if isinstance(exc, HexError) else describe_error(exc, self.path)
            QMessageBox.warning(self, "无法打开文件", message)
            self.close()
            return
        self.loaded = True
        self.view.set_document(self.document)
        if not self.document.editable:
            self.edit_button.setEnabled(False)
            self.edit_button.setToolTip(
                f"文件大于 {human_size(self.document.size)}，超过可编辑上限，只能查看"
            )
        self._update_buttons()
        self._refresh_status()

    # ------------------------------------------------------------------
    # 状态与按钮
    # ------------------------------------------------------------------
    def _update_buttons(self) -> None:
        document = self.document
        dirty = document is not None and document.modified
        self.save_button.setEnabled(dirty)
        self.undo_button.setEnabled(document is not None and document.undo_count > 0)
        self.redo_button.setEnabled(document is not None and document.redo_count > 0)

    def _on_content_changed(self) -> None:
        self._update_buttons()
        self._refresh_status()
        self.setWindowTitle(f"十六进制编辑器 — {self.path.name}{' *' if self._dirty() else ''}")

    def _dirty(self) -> bool:
        return self.document is not None and self.document.modified

    def _refresh_status(self) -> None:
        document = self.document
        if document is None:
            return
        parts = [f"偏移 0x{self.view.cursor:0{max(8, len(f'{max(document.size - 1, 0):X}'))}X}"]
        try:
            value = document.byte_at(self.view.cursor)
        except HexError:
            value = None
        if value is not None:
            char = chr(value) if 32 <= value < 127 else "."
            parts.append(f"字节 0x{value:02X} ('{char}')")
        parts.append(f"大小 {human_size(document.size)}")
        parts.append(f"修改 {document.edit_count} 处" if document.modified else "未修改")
        parts.append("编辑中" if self.view.edit_mode else "只读")
        self.status_label.setText("    ".join(parts))

    def _show_message(self, message: str) -> None:
        if self.host is not None:
            try:
                self.host.notify(str(message), "info")
                return
            except Exception:  # noqa: BLE001 - 没有宿主时退回状态栏
                pass
        self.status_label.setText(str(message))

    # ------------------------------------------------------------------
    # 操作
    # ------------------------------------------------------------------
    def _toggle_edit(self) -> None:
        self.edit_button.setChecked(not self.edit_button.isChecked())

    def _on_edit_toggled(self, checked: bool) -> None:
        if checked and self.document is not None and not self.document.editable:
            self.edit_button.setChecked(False)
            self._show_message("文件超过可编辑上限，只能查看。")
            return
        self.view.set_edit_mode(checked)
        self.view.setFocus()
        self._refresh_status()
        if checked:
            self._show_message("已进入编辑模式：输入十六进制数字覆盖当前字节。")
        else:
            self._show_message("已回到只读模式。")

    def undo(self) -> None:
        if self.document is None:
            return
        offset = self.document.undo()
        if offset is None:
            self._show_message("没有可以撤销的修改。")
            return
        self.view.set_cursor(offset)
        self.view.viewport().update()
        self._on_content_changed()

    def redo(self) -> None:
        if self.document is None:
            return
        offset = self.document.redo()
        if offset is None:
            self._show_message("没有可以重做的修改。")
            return
        self.view.set_cursor(offset)
        self.view.viewport().update()
        self._on_content_changed()

    def save(self, ask: bool = True) -> bool:
        document = self.document
        if document is None:
            return False
        if not document.modified:
            self._show_message("没有需要保存的修改。")
            return False
        if ask and not self._confirm_save():
            return False
        try:
            backup = document.save(backup=True)
        except (HexError, OSError) as exc:
            message = str(exc) if isinstance(exc, HexError) else describe_error(exc, self.path)
            QMessageBox.warning(self, "保存失败", message)
            return False
        self.view.viewport().update()
        self._on_content_changed()
        backup_text = f"，备份：{backup.name}" if backup else "（未生成备份）"
        if self.host is not None:
            try:
                self.host.notify(f"已保存：{self.path.name}{backup_text}", "success")
                self.host.refresh_panels()
            except Exception:  # noqa: BLE001
                pass
        self._show_message(f"已保存 {self.path.name}{backup_text}")
        return True

    def _confirm_save(self) -> bool:
        document = self.document
        if document is None:
            return False
        lines = [
            f"文件：{self.path}",
            f"修改：{document.edit_count} 处字节",
            f"备份：保存前会在同目录生成 {self.path.name}.bak",
        ]
        if self.path.suffix.lower() in RISKY_SUFFIXES:
            lines.append("注意：这是一次对可执行文件的字节修改，可能导致程序无法运行。")
        lines.append("确定写入吗？")
        reply = QMessageBox.question(
            self, "保存修改", "\n".join(lines),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def save_as(self) -> None:
        document = self.document
        if document is None:
            return
        target, _flt = QFileDialog.getSaveFileName(
            self, "另存为", str(self.path.with_name(self.path.name)), "所有文件 (*)"
        )
        if not target:
            return
        try:
            new_path = document.save_as(Path(target))
        except (HexError, OSError) as exc:
            message = str(exc) if isinstance(exc, HexError) else describe_error(exc, Path(target))
            QMessageBox.warning(self, "另存为失败", message)
            return
        self.path = Path(new_path)
        self.path_label.setText(str(self.path))
        self.view.set_document(document)
        self._update_buttons()
        self._refresh_status()
        self.setWindowTitle(f"十六进制编辑器 — {self.path.name}")
        self._show_message(f"已另存为：{self.path}")

    def jump_to_offset(self) -> None:
        text = self.jump_edit.text().strip().replace(" ", "").replace("_", "")
        if text.lower().startswith("0x"):
            text = text[2:]
        if not text:
            return
        try:
            offset = int(text, 16)
        except ValueError:
            self._show_message("请输入有效的十六进制偏移，例如 1A2B 或 0x1A2B。")
            self.jump_edit.selectAll()
            return
        if self.document is None:
            return
        if offset >= self.document.size:
            self._show_message(
                f"偏移 0x{offset:X} 超出文件大小（{human_size(self.document.size)}），已跳到末尾。"
            )
            offset = max(0, self.document.size - 1)
        self.view.set_cursor(offset)
        self.view.setFocus()

    def _focus_jump(self) -> None:
        self.jump_edit.setFocus()
        self.jump_edit.selectAll()

    def _toggle_find_bar(self, visible: bool) -> None:
        self.find_bar.setVisible(visible)
        if visible:
            self.find_edit.setFocus()
            self.find_edit.selectAll()

    def _focus_find(self) -> None:
        if not self.find_button.isChecked():
            self.find_button.setChecked(True)
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def _find_needle(self) -> bytes | None:
        text = self.find_edit.text()
        if not text:
            self._show_message("请先输入要查找的内容。")
            return None
        if self.find_mode.currentData() == "hex":
            pattern = parse_hex_pattern(text)
            if pattern is None:
                self._show_message("十六进制格式不正确，示例：48 65 6C 6C 6F 或 48656C6C6F")
                return None
            return pattern
        return text.encode("utf-8", "replace")

    def find(self, forward: bool = True) -> None:
        document = self.document
        if document is None or document.size == 0:
            return
        needle = self._find_needle()
        if not needle:
            return
        start = self.view.cursor + 1 if forward else self.view.cursor
        hit = self._search_from(document, start) if forward else -1
        wrapped = False
        if forward and hit < 0:
            hit = self._search_from(document, 0)
            wrapped = hit >= 0
        elif not forward:
            hit = self._search_previous(document, needle)
        if hit < 0:
            self._show_message("没有找到匹配内容。")
            return
        self.view.set_cursor(hit)
        self.view.setFocus()
        self._refresh_status()
        if wrapped:
            self._show_message(f"已从头重新搜索，找到偏移 0x{hit:X}。")

    def _search_from(self, document: HexDocument, start: int) -> int:
        """从 start 向后找一处匹配（不环绕）。"""
        if self.find_mode.currentData() == "hex" or self.find_case.isChecked():
            needle = self._find_needle()
            if not needle:
                return -1
            return find_bytes(document, needle, start, wrap=False)
        return find_text(document, self.find_edit.text(), start, wrap=False, case_sensitive=False)

    def _search_previous(self, document: HexDocument, needle: bytes) -> int:
        """向前查找：枚举光标之前的匹配，取最后一个（都不到就回绕到最后一处）。"""
        cursor = self.view.cursor
        last = -1
        fallback = -1
        pos = 0
        for _ in range(500):
            hit = self._search_from(document, pos)
            if hit < 0:
                break
            fallback = hit
            if hit >= cursor:
                break
            last = hit
            pos = hit + 1
        if last >= 0:
            return last
        return fallback

    def show_checksum(self) -> None:
        document = self.document
        if document is None:
            return
        try:
            digest = document.checksum("sha256")
        except (HexError, OSError) as exc:
            QMessageBox.warning(self, "计算失败", str(exc))
            return
        message = f"SHA-256：{digest}"
        self._show_message(message)
        QMessageBox.information(self, "SHA-256（含未保存的修改）", digest)

    # ------------------------------------------------------------------
    # 关闭
    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        if not self._force_close and self._dirty():
            reply = QMessageBox.question(
                self, "还有未保存的修改",
                f"{self.path.name} 有 {self.document.edit_count} 处字节修改尚未保存，要保存吗？",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if reply == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if reply == QMessageBox.StandardButton.Save and not self.save():
                event.ignore()
                return
        if self.document is not None:
            self.document.close()
        if self._on_closed is not None:
            try:
                self._on_closed(self)
            except Exception:  # noqa: BLE001
                pass
        event.accept()

    def force_close(self) -> None:
        """插件卸载时无条件关闭，不弹未保存提示。"""
        self._force_close = True
        if self.document is not None:
            self.document.revert()
        self.close()
