"""自绘的十六进制网格控件。

每行 16 字节，左侧是偏移、中间是十六进制、右侧是 ASCII。
只渲染可见行，所以大文件也不会卡。支持：

* 鼠标点选字节、方向键 / Home / End / PageUp / PageDown 移动光标
* 只读模式（默认）与编辑模式（``Ctrl+E`` 由窗口切换）
* 编辑模式下直接输入十六进制数字覆盖当前字节（高半字节 → 低半字节）
* 修改过的字节用警示色显示
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPaintEvent
from PyQt6.QtWidgets import QAbstractScrollArea, QFrame

from ui import styles

from .hex_io import HexDocument

BYTES_PER_LINE = 16
HEX_DIGITS = "0123456789abcdefABCDEF"
MONOSPACE_FAMILIES = [
    "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono", "monospace",
]


def make_monospace_font(point_size: int = 10) -> QFont:
    font = QFont()
    font.setFamilies(MONOSPACE_FAMILIES)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    font.setPointSize(point_size)
    return font


class HexView(QAbstractScrollArea):
    """十六进制网格。"""

    cursor_changed = pyqtSignal(int)
    content_changed = pyqtSignal()
    edit_mode_changed = pyqtSignal(bool)
    message = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.document: HexDocument | None = None
        self.cursor = 0
        self.edit_mode = False
        self._pending_high: int | None = None

        self.setFont(make_monospace_font())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self._cw = 8.0
        self._ascent = 10.0
        self._row_h = 18
        self._addr_chars = 8
        self._byte_x: list[float] = []
        self._ascii_x = 0.0
        self._update_metrics()

    # ------------------------------------------------------------------
    # 文档与度量
    # ------------------------------------------------------------------
    def set_document(self, document: HexDocument | None) -> None:
        self.document = document
        self.cursor = 0
        self._pending_high = None
        self._update_metrics()
        self._update_scrollbars()
        self.viewport().update()
        self.cursor_changed.emit(0)

    def set_edit_mode(self, enabled: bool) -> None:
        enabled = bool(enabled) and self.document is not None and self.document.editable
        if enabled == self.edit_mode:
            return
        self.edit_mode = enabled
        self._pending_high = None
        self.viewport().update()
        self.edit_mode_changed.emit(enabled)

    def _update_metrics(self) -> None:
        metrics = self.fontMetrics()
        cw = float(metrics.horizontalAdvance("0")) or 8.0
        self._cw = max(cw, 4.0)
        self._ascent = float(metrics.ascent())
        self._row_h = max(int(metrics.height() + 4), 12)
        size = self.document.size if self.document is not None else 0
        self._addr_chars = max(8, len(f"{max(size - 1, 0):X}"))
        hex_x = 6.0 + (self._addr_chars + 2) * self._cw
        self._byte_x = [hex_x + (index * 3 + (1 if index >= 8 else 0)) * self._cw for index in range(BYTES_PER_LINE)]
        self._ascii_x = hex_x + (BYTES_PER_LINE * 3 + 1) * self._cw + self._cw

    def _rows(self) -> int:
        if self.document is None or self.document.size <= 0:
            return 1
        return (self.document.size + BYTES_PER_LINE - 1) // BYTES_PER_LINE

    def _visible_rows(self) -> int:
        return max(1, self.viewport().height() // self._row_h)

    def _update_scrollbars(self) -> None:
        rows = self._rows()
        bar = self.verticalScrollBar()
        bar.setRange(0, max(0, rows - 1))
        bar.setPageStep(self._visible_rows())
        bar.setSingleStep(1)
        need = int(self._ascii_x + BYTES_PER_LINE * self._cw + 10)
        self.setMinimumWidth(min(need, 1200))

    # ------------------------------------------------------------------
    # 绘制
    # ------------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt 命名
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor(styles.PANEL_ACTIVE))
        if self.document is None:
            return
        if self.document.size <= 0:
            painter.setPen(QColor(styles.TEXT_MUTED))
            painter.drawText(self.viewport().rect().adjusted(8, 8, -8, -8), Qt.AlignmentFlag.AlignTop,
                             "（这是一个空文件，没有任何内容）")
            return

        muted = QColor(styles.TEXT_MUTED)
        normal = QColor(styles.TEXT)
        changed = QColor(styles.WARNING)
        accent = QColor(styles.ACCENT)
        row_bg = QColor(styles.PANEL_HOVER)
        row_bg.setAlpha(60)
        dark = QColor(styles.BG)

        first = self.verticalScrollBar().value()
        rows = self._rows()
        height = self.viewport().height()
        width = self.viewport().width()
        row_index = first
        y = 0
        while y < height and row_index < rows:
            base = row_index * BYTES_PER_LINE
            data = self.document.read(base, BYTES_PER_LINE)
            cursor_row = self.cursor // BYTES_PER_LINE
            if row_index == cursor_row:
                painter.fillRect(0, y, width, self._row_h, row_bg)
            painter.setPen(muted)
            painter.drawText(QPointF(6.0, y + self._ascent + 2),
                             f"{base:0{self._addr_chars}X}")
            for index, value in enumerate(data):
                offset = base + index
                x = self._byte_x[index]
                is_cursor = offset == self.cursor
                if is_cursor:
                    painter.fillRect(int(x) - 1, y + 1, int(self._cw * 2) + 2, self._row_h - 2, accent)
                if is_cursor and self._pending_high is not None:
                    text = f"{self._pending_high:X}_"
                else:
                    text = f"{value:02X}"
                painter.setPen(dark if is_cursor else (changed if offset in self.document.edits else normal))
                painter.drawText(QPointF(x, y + self._ascent + 2), text)

                char = chr(value) if 32 <= value < 127 else "."
                ax = self._ascii_x + index * self._cw
                if is_cursor:
                    painter.fillRect(int(ax) - 1, y + 1, int(self._cw) + 2, self._row_h - 2, accent)
                painter.setPen(dark if is_cursor else (changed if offset in self.document.edits else normal))
                painter.drawText(QPointF(ax, y + self._ascent + 2), char)
            y += self._row_h
            row_index += 1

    # ------------------------------------------------------------------
    # 光标
    # ------------------------------------------------------------------
    def set_cursor(self, offset: int) -> None:
        if self.document is None or self.document.size <= 0:
            return
        offset = max(0, min(int(offset), self.document.size - 1))
        if offset != self.cursor:
            self.cursor = offset
            self._pending_high = None
            self.cursor_changed.emit(offset)
        self._ensure_visible()
        self.viewport().update()

    def _ensure_visible(self) -> None:
        row = self.cursor // BYTES_PER_LINE
        bar = self.verticalScrollBar()
        first = bar.value()
        visible = self._visible_rows()
        if row < first:
            bar.setValue(max(0, row))
        elif row >= first + visible:
            bar.setValue(min(max(0, self._rows() - 1), row - visible + 1))

    def _move(self, delta: int) -> None:
        self.set_cursor(self.cursor + delta)

    def _move_row(self, rows: int) -> None:
        self.set_cursor(self.cursor + rows * BYTES_PER_LINE)

    # ------------------------------------------------------------------
    # 事件
    # ------------------------------------------------------------------
    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        super().resizeEvent(event)
        self._update_scrollbars()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 - Qt 命名
        if event.button() != Qt.MouseButton.LeftButton or self.document is None:
            super().mousePressEvent(event)
            return
        self.setFocus()
        self.set_cursor(self._offset_at(event.position().x(), event.position().y()))

    def _offset_at(self, x: float, y: float) -> int:
        assert self.document is not None
        row = int(y // self._row_h) + self.verticalScrollBar().value()
        row = max(0, min(row, self._rows() - 1))
        column = 0
        if x >= self._ascii_x:
            column = int((x - self._ascii_x) // self._cw)
        elif self._byte_x and x >= self._byte_x[0]:
            for index in range(BYTES_PER_LINE - 1, -1, -1):
                if x >= self._byte_x[index]:
                    column = index
                    break
        column = max(0, min(BYTES_PER_LINE - 1, column))
        return min(row * BYTES_PER_LINE + column, max(0, self.document.size - 1))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 - Qt 命名
        if self.document is None or self.document.size <= 0:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_Left:
            self._move(-1)
        elif key == Qt.Key.Key_Right:
            self._move(1)
        elif key == Qt.Key.Key_Up:
            self._move_row(-1)
        elif key == Qt.Key.Key_Down:
            self._move_row(1)
        elif key == Qt.Key.Key_Home:
            self.set_cursor(self.cursor - self.cursor % BYTES_PER_LINE)
        elif key == Qt.Key.Key_End:
            self.set_cursor(self.cursor - self.cursor % BYTES_PER_LINE + BYTES_PER_LINE - 1)
        elif key == Qt.Key.Key_PageUp:
            self._move_row(-self._visible_rows())
        elif key == Qt.Key.Key_PageDown:
            self._move_row(self._visible_rows())
        elif key == Qt.Key.Key_Escape:
            self._pending_high = None
            self.viewport().update()
        else:
            text = event.text()
            if len(text) == 1 and text in HEX_DIGITS:
                self._type_hex(text)
            else:
                super().keyPressEvent(event)
                return
        event.accept()

    def _type_hex(self, text: str) -> None:
        if not self.edit_mode:
            self.message.emit("当前是只读模式，按 Ctrl+E 解锁后才能修改字节。")
            return
        if self.document is None:
            return
        digit = int(text, 16)
        if self._pending_high is None:
            self._pending_high = digit
            self.viewport().update()
            self.message.emit(f"已输入高半字节 {digit:X}，再输入一个十六进制数字完成修改。")
            return
        value = (self._pending_high << 4) | digit
        self._pending_high = None
        try:
            result = self.document.set_byte(self.cursor, value)
        except Exception as exc:  # noqa: BLE001 - 交给窗口显示
            self.message.emit(str(exc))
            self.viewport().update()
            return
        self.viewport().update()
        if result is not None:
            self.content_changed.emit()
            if self.cursor + 1 < self.document.size:
                self.set_cursor(self.cursor + 1)
        else:
            self.message.emit("这个字节本来就是该值，没有产生修改。")

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        self._pending_high = None
        self.viewport().update()
        super().leaveEvent(event)
