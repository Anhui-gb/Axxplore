"""文本编辑器窗口：行号、编码/换行符切换、只读保护、备份保存、JSON/XML 格式化。"""
from __future__ import annotations

import json
from pathlib import Path
from xml.dom import minidom
from xml.parsers.expat import ExpatError

from PyQt6.QtCore import QRect, QSize, Qt
from PyQt6.QtGui import (
    QAction,
    QFontDatabase,
    QKeySequence,
    QPainter,
    QPalette,
    QTextCursor,
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.text_probe import (
    TextProbeError,
    apply_eol,
    read_text_file,
    save_text_file,
)

#: 编码下拉框：显示名 → Python 编码名
ENCODING_CHOICES = [
    ("UTF-8", "utf-8"),
    ("UTF-8 BOM", "utf-8-sig"),
    ("GB18030", "gb18030"),
    ("GBK", "gbk"),
    ("UTF-16", "utf-16"),
    ("Latin-1", "latin-1"),
]
ENCODING_LABELS = {codec: label for label, codec in ENCODING_CHOICES}
EOL_CHOICES = [("CRLF", "\r\n"), ("LF", "\n"), ("CR", "\r")]
EOL_LABELS = {eol: label for label, eol in EOL_CHOICES}


class LineNumberArea(QWidget):
    """编辑器左侧行号栏。"""

    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt 命名
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):  # noqa: N802
        self._editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    """带行号的纯文本编辑器。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_margins)
        self.updateRequest.connect(self._on_update_request)
        self._update_margins()

    def line_number_area_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_margins(self, *_args) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _on_update_request(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_margins()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        contents = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(contents.left(), contents.top(), self.line_number_area_width(), contents.height())
        )

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), self.palette().color(QPalette.ColorRole.AlternateBase))
        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        width = self.line_number_area.width() - 6
        height = self.fontMetrics().height()
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(0, top, width, height, Qt.AlignmentFlag.AlignRight, str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            number += 1


class EditorWindow(QMainWindow):
    """一个文件对应一个编辑器窗口。"""

    def __init__(self, path: Path, host, on_closed=None):
        super().__init__()
        self.path = Path(path)
        self.host = host
        self._on_closed = on_closed
        self.read_only = True
        self.encoding = "utf-8"
        self.eol = "\n"
        self._building = True

        self.editor = CodeEditor(self)
        self.editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed.setPointSize(11)
        self.editor.setFont(fixed)
        self.editor.setTabStopDistance(self.editor.fontMetrics().horizontalAdvance(" ") * 4)

        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_find_bar())
        layout.addWidget(self.editor, 1)
        self.setCentralWidget(central)

        self._build_actions()
        self._build_toolbar()
        self._build_status()
        self.resize(960, 680)

        self.editor.document().modificationChanged.connect(self._on_modified)
        self.editor.cursorPositionChanged.connect(self._update_status)
        self.editor.textChanged.connect(self._update_status)
        self.loaded = self._load(initial=True)
        self._set_read_only(True)
        self._building = False

    def _add_action(self, menu, text: str, slot, shortcut=None) -> QAction:
        action = QAction(text, self)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(lambda _checked=False: slot())
        menu.addAction(action)
        return action

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_actions(self) -> None:
        self.act_save = QAction("保存", self)
        self.act_save.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save.triggered.connect(self.save)

        self.act_save_as = QAction("另存为…", self)
        self.act_save_as.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.act_save_as.triggered.connect(self.save_as)

        self.act_reload = QAction("重新载入", self)
        self.act_reload.setShortcut(QKeySequence("Ctrl+R"))
        self.act_reload.triggered.connect(lambda: self._reload(ask=True))

        self.act_close = QAction("关闭", self)
        self.act_close.setShortcut(QKeySequence.StandardKey.Close)
        self.act_close.triggered.connect(self.close)

        self.act_unlock = QAction("解锁编辑 / 锁定", self)
        self.act_unlock.setShortcut(QKeySequence("Ctrl+E"))
        self.act_unlock.triggered.connect(lambda: self._set_read_only(not self.read_only))

        self.act_find = QAction("查找", self)
        self.act_find.setShortcut(QKeySequence.StandardKey.Find)
        self.act_find.triggered.connect(self._show_find)

        self.act_goto = QAction("转到行…", self)
        self.act_goto.setShortcut(QKeySequence("Ctrl+G"))
        self.act_goto.triggered.connect(self._goto_line)

        self.act_wrap = QAction("自动换行", self)
        self.act_wrap.setCheckable(True)
        self.act_wrap.toggled.connect(self._toggle_wrap)

        self.act_format_json = QAction("格式化 JSON", self)
        self.act_format_json.triggered.connect(self._format_json)

        self.act_format_xml = QAction("格式化 XML", self)
        self.act_format_xml.triggered.connect(self._format_xml)

        menu_file = self.menuBar().addMenu("文件(&F)")
        menu_file.addAction(self.act_save)
        menu_file.addAction(self.act_save_as)
        menu_file.addAction(self.act_reload)
        menu_file.addSeparator()
        menu_file.addAction(self.act_close)

        menu_edit = self.menuBar().addMenu("编辑(&E)")
        menu_edit.addAction(self.act_unlock)
        menu_edit.addSeparator()
        menu_edit.addAction(self.act_find)
        menu_edit.addAction(self.act_goto)
        menu_edit.addSeparator()
        self._add_action(menu_edit, "撤销", self.editor.undo, QKeySequence.StandardKey.Undo)
        self._add_action(menu_edit, "重做", self.editor.redo, QKeySequence.StandardKey.Redo)
        self._add_action(menu_edit, "剪切", self.editor.cut, QKeySequence.StandardKey.Cut)
        self._add_action(menu_edit, "复制", self.editor.copy, QKeySequence.StandardKey.Copy)
        self._add_action(menu_edit, "粘贴", self.editor.paste, QKeySequence.StandardKey.Paste)
        self._add_action(menu_edit, "全选", self.editor.selectAll, QKeySequence.StandardKey.SelectAll)

        menu_tools = self.menuBar().addMenu("工具(&T)")
        menu_tools.addAction(self.act_format_json)
        menu_tools.addAction(self.act_format_xml)

        menu_view = self.menuBar().addMenu("视图(&V)")
        menu_view.addAction(self.act_wrap)

    def _build_toolbar(self) -> None:
        bar = QToolBar("编辑器", self)
        bar.setMovable(False)
        self.addToolBar(bar)
        bar.addAction(self.act_save)
        bar.addAction(self.act_save_as)
        bar.addSeparator()
        self.btn_unlock = QToolButton(self)
        self.btn_unlock.setText("只读")
        self.btn_unlock.setCheckable(True)
        self.btn_unlock.setToolTip("点一下解锁编辑（Ctrl+E）；解锁后才可以保存")
        self.btn_unlock.toggled.connect(lambda checked: self._set_read_only(not checked))
        bar.addWidget(self.btn_unlock)
        bar.addSeparator()

        bar.addWidget(QLabel(" 编码 ", self))
        self.combo_encoding = QComboBox(self)
        for label, codec in ENCODING_CHOICES:
            self.combo_encoding.addItem(label, codec)
        self.combo_encoding.setToolTip("保存时使用的编码；切换后重新载入可按新编码读取")
        self.combo_encoding.currentIndexChanged.connect(self._on_encoding_changed)
        bar.addWidget(self.combo_encoding)

        bar.addWidget(QLabel(" 换行 ", self))
        self.combo_eol = QComboBox(self)
        for label, eol in EOL_CHOICES:
            self.combo_eol.addItem(label, eol)
        self.combo_eol.setToolTip("保存时使用的换行符")
        self.combo_eol.currentIndexChanged.connect(self._on_eol_changed)
        bar.addWidget(self.combo_eol)

        bar.addSeparator()
        bar.addAction(self.act_find)
        bar.addAction(self.act_goto)

    def _build_find_bar(self) -> QWidget:
        self.find_bar = QWidget(self)
        layout = QHBoxLayout(self.find_bar)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)
        layout.addWidget(QLabel("查找", self.find_bar))
        self.find_edit = QLineEdit(self.find_bar)
        self.find_edit.setPlaceholderText("输入要查找的文字，回车查找下一个")
        self.find_edit.returnPressed.connect(self._find_next)
        self.find_edit.textChanged.connect(self._find_reset)
        layout.addWidget(self.find_edit, 1)
        self.find_case = QToolButton(self.find_bar)
        self.find_case.setText("Aa")
        self.find_case.setCheckable(True)
        self.find_case.setToolTip("区分大小写")
        layout.addWidget(self.find_case)
        prev_button = QToolButton(self.find_bar)
        prev_button.setText("上一个")
        prev_button.clicked.connect(self._find_prev)
        next_button = QToolButton(self.find_bar)
        next_button.setText("下一个")
        next_button.clicked.connect(self._find_next)
        close_button = QToolButton(self.find_bar)
        close_button.setText("关闭")
        close_button.clicked.connect(self._hide_find)
        layout.addWidget(prev_button)
        layout.addWidget(next_button)
        layout.addWidget(close_button)
        self.find_bar.hide()
        return self.find_bar

    def _build_status(self) -> None:
        self.status_position = QLabel("", self)
        self.status_meta = QLabel("", self)
        self.statusBar().addWidget(self.status_position)
        self.statusBar().addPermanentWidget(self.status_meta)

    # ------------------------------------------------------------------
    # 载入 / 保存
    # ------------------------------------------------------------------
    def _load(self, initial: bool = False) -> bool:
        try:
            document = read_text_file(self.path)
        except TextProbeError as exc:
            QMessageBox.warning(self, "无法打开", str(exc))
            return False
        except OSError as exc:
            QMessageBox.warning(self, "无法打开", f"读取文件失败：{exc}")
            return False

        self.encoding = document.encoding
        self.eol = document.eol
        self._building = True
        self.editor.setPlainText(document.text)
        self.editor.document().setModified(False)
        self._sync_combos()
        self._building = False
        self._update_title()
        self._update_status()
        return True

    def _sync_combos(self) -> None:
        index = self.combo_encoding.findData(self.encoding)
        if index < 0:
            index = self.combo_encoding.findData("utf-8")
        self.combo_encoding.setCurrentIndex(max(0, index))
        eol_index = self.combo_eol.findData(self.eol)
        self.combo_eol.setCurrentIndex(max(0, eol_index))

    def _reload(self, ask: bool = False) -> None:
        if ask and self.editor.document().isModified():
            answer = QMessageBox.question(
                self, "重新载入",
                "当前修改尚未保存，重新载入会丢弃这些修改，继续吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        forced = self.combo_encoding.currentData()
        try:
            document = read_text_file(self.path, encoding=forced)
        except TextProbeError as exc:
            QMessageBox.warning(self, "重新载入失败", str(exc))
            return
        except OSError as exc:
            QMessageBox.warning(self, "重新载入失败", f"读取文件失败：{exc}")
            return
        self.encoding = forced or document.encoding
        self.eol = document.eol
        self._building = True
        self.editor.setPlainText(document.text)
        self.editor.document().setModified(False)
        self._sync_combos()
        self._building = False
        self._update_title()
        self._update_status()
        self.host.notify(f"已重新载入：{self.path.name}", "info")

    def save(self) -> bool:
        if self.read_only:
            self.host.notify("当前是只读模式，先点“只读”按钮解锁再保存。", "warning")
            return False
        return self._write_to(self.path)

    def save_as(self) -> bool:
        if self.read_only:
            self.host.notify("当前是只读模式，先解锁再另存为。", "warning")
            return False
        selected, _flt = QFileDialog.getSaveFileName(self, "另存为", str(self.path))
        if not selected:
            return False
        return self._write_to(Path(selected))

    def _write_to(self, target: Path) -> bool:
        text = self.editor.toPlainText()
        encoding = self.combo_encoding.currentData() or "utf-8"
        eol = self.combo_eol.currentData() or "\n"
        try:
            backup = save_text_file(target, text, encoding, eol)
        except TextProbeError as exc:
            QMessageBox.warning(self, "无法保存", str(exc))
            return False
        except PermissionError:
            QMessageBox.warning(self, "无法保存", f"没有写入权限：{target}")
            return False
        except OSError as exc:
            QMessageBox.warning(self, "无法保存", f"写入失败：{exc}")
            return False

        self.encoding = encoding
        self.eol = eol
        self.path = target
        self.editor.document().setModified(False)
        self._sync_combos()
        self._update_title()
        self._update_status()
        message = f"已保存：{target.name}"
        if backup is not None:
            message += f"（备份 {backup.name}）"
        self.host.notify(message, "success")
        self.host.refresh_panels()
        return True

    # ------------------------------------------------------------------
    # 状态与只读
    # ------------------------------------------------------------------
    def _set_read_only(self, read_only: bool) -> None:
        self.read_only = bool(read_only)
        self.editor.setReadOnly(self.read_only)
        self.act_save.setEnabled(not self.read_only)
        self.act_save_as.setEnabled(not self.read_only)
        self.btn_unlock.blockSignals(True)
        self.btn_unlock.setChecked(not self.read_only)
        self.btn_unlock.blockSignals(False)
        self.btn_unlock.setText("只读" if self.read_only else "可编辑")
        self._update_title()
        self._update_status()

    def _toggle_wrap(self, enabled: bool) -> None:
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if enabled else QPlainTextEdit.LineWrapMode.NoWrap
        )

    def _on_modified(self, *_args) -> None:
        self._update_title()

    def _update_title(self) -> None:
        mark = " *" if self.editor.document().isModified() else ""
        mode = "只读" if self.read_only else "可编辑"
        self.setWindowTitle(f"{self.path.name}{mark} — 文本编辑器（{mode}）")

    def _update_status(self) -> None:
        cursor = self.editor.textCursor()
        line = cursor.blockNumber() + 1
        column = cursor.positionInBlock() + 1
        total_lines = self.editor.blockCount()
        self.status_position.setText(f"第 {line} 行，第 {column} 列 · 共 {total_lines} 行")
        chars = len(self.editor.toPlainText())
        try:
            size = self.path.stat().st_size
            size_text = f"{size / 1024:.1f} KB"
        except OSError:
            size_text = "—"
        state = "只读" if self.read_only else "可编辑"
        self.status_meta.setText(
            f"{self.encoding.upper()} · {EOL_LABELS.get(self.eol, 'LF')} · {chars} 字符 · {size_text} · {state}"
        )

    def _on_encoding_changed(self, _index: int) -> None:
        if self._building:
            return
        codec = self.combo_encoding.currentData() or "utf-8"
        self.encoding = codec
        self._update_status()

    def _on_eol_changed(self, _index: int) -> None:
        if self._building:
            return
        self.eol = self.combo_eol.currentData() or "\n"
        self._update_status()

    # ------------------------------------------------------------------
    # 查找 / 跳转 / 格式化
    # ------------------------------------------------------------------
    def _show_find(self) -> None:
        self.find_bar.show()
        self.find_edit.setFocus()
        self.find_edit.selectAll()

    def _hide_find(self) -> None:
        self.find_bar.hide()
        self.editor.setFocus()

    def _find_reset(self, *_args) -> None:
        self._find(backward=False, first=True)

    def _find_next(self) -> None:
        self._find(backward=False)

    def _find_prev(self) -> None:
        self._find(backward=True)

    def _find(self, backward: bool, first: bool = False) -> bool:
        needle = self.find_edit.text()
        if not needle:
            return False
        flags = QTextDocument.FindFlag(0)
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        if self.find_case.isChecked():
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        start_cursor = self.editor.textCursor()
        if first:
            start_cursor.movePosition(QTextCursor.MoveOperation.Start)
            self.editor.setTextCursor(start_cursor)
        found = self.editor.find(needle, flags)
        if not found:
            wrap_cursor = self.editor.textCursor()
            wrap_cursor.movePosition(
                QTextCursor.MoveOperation.End if backward else QTextCursor.MoveOperation.Start
            )
            self.editor.setTextCursor(wrap_cursor)
            found = self.editor.find(needle, flags)
        if not found:
            self.host.notify(f"没有找到：{needle}", "warning")
        return found

    def _goto_line(self) -> None:
        line, ok = QInputDialog.getInt(
            self, "转到行", f"行号（1 - {self.editor.blockCount()}）：", 1, 1, self.editor.blockCount()
        )
        if not ok:
            return
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        cursor.movePosition(
            QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, line - 1
        )
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()

    def _format_json(self) -> None:
        if self.read_only:
            self.host.notify("只读模式下不能修改内容，先解锁编辑。", "warning")
            return
        text = self.editor.toPlainText()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            QMessageBox.warning(
                self, "JSON 格式错误",
                f"第 {exc.lineno} 行第 {exc.colno} 列：{exc.msg}\n\n{_snippet(text, exc.lineno)}",
            )
            return
        formatted = json.dumps(data, ensure_ascii=False, indent=2)
        self._replace_all(formatted)
        self.host.notify("已格式化 JSON", "success")

    def _format_xml(self) -> None:
        if self.read_only:
            self.host.notify("只读模式下不能修改内容，先解锁编辑。", "warning")
            return
        text = self.editor.toPlainText()
        try:
            document = minidom.parseString(text.encode("utf-8"))
            formatted = document.toprettyxml(indent="  ")
        except ExpatError as exc:
            QMessageBox.warning(
                self, "XML 格式错误",
                f"第 {exc.lineno} 行第 {exc.offset} 列：{exc}",
            )
            return
        except Exception as exc:  # noqa: BLE001 - 解析库的异常类型较多
            QMessageBox.warning(self, "XML 格式错误", f"无法解析该 XML：{exc}")
            return
        lines = [line for line in formatted.splitlines() if line.strip()]
        self._replace_all("\n".join(lines) + "\n")
        self.host.notify("已格式化 XML", "success")

    def _replace_all(self, text: str) -> None:
        if self.read_only:
            self.host.notify("只读模式下不能修改内容，先解锁编辑。", "warning")
            return
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(apply_eol(text, self.eol))
        cursor.endEditBlock()

    # ------------------------------------------------------------------
    # 关闭
    # ------------------------------------------------------------------
    def closeEvent(self, event):  # noqa: N802
        if self.editor.document().isModified():
            answer = QMessageBox.question(
                self, "尚未保存",
                f"{self.path.name} 有未保存的修改，要保存吗？",
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.StandardButton.Save and not self.save():
                event.ignore()
                return
        if self._on_closed is not None:
            self._on_closed(self)
        super().closeEvent(event)


def _snippet(text: str, line: int, context: int = 1) -> str:
    lines = text.splitlines()
    start = max(0, line - 1 - context)
    end = min(len(lines), line + context)
    return "\n".join(f"{index + 1:>5}| {lines[index]}" for index in range(start, end))
