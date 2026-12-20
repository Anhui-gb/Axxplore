"""十六进制查看器窗口。

按“页”读取文件：每页最多 4 KiB，因此即使是数 GB 的大文件也只会占用少量内存。
页面按 16 字节一行显示，格式为::

    00000000  48 65 6C 6C 6F 20 57 6F  72 6C 64 21 0A 00 00 00  |Hello World!....|

左侧是偏移，中间是十六进制字节，右侧是可打印字符（不可打印字符显示为 ``.``）。
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from core.path_utils import describe_error, human_size
from ui import icons, styles

BYTES_PER_LINE = 16

#: 每页大小选项（字节）
PAGE_SIZES = (512, 1024, 2048, 4096, 8192)
DEFAULT_PAGE_SIZE = 4096


def format_page(data: bytes, base_offset: int, offset_width: int = 8) -> str:
    """把一段字节格式化成十六进制视图文本（每行 16 字节，中间 8 字节处多一个空格）。"""
    lines: list[str] = []
    for start in range(0, len(data), BYTES_PER_LINE):
        chunk = data[start:start + BYTES_PER_LINE]
        hex_part = " ".join(f"{byte:02X}" for byte in chunk)
        # 16 字节的行在 8 字节处多一个空格；不足 16 字节的行补齐，保证右侧字符列对齐
        if len(chunk) > 8:
            hex_part = hex_part[: 8 * 3 - 1] + " " + hex_part[8 * 3 - 1:]
        hex_part = hex_part.ljust(BYTES_PER_LINE * 3)
        text = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk)
        lines.append(f"{base_offset + start:0{offset_width}X}  {hex_part} |{text}|")
    return "\n".join(lines)


class HexWindow(QDialog):
    """单个文件的十六进制查看窗口（非模态，可同时打开多个）。"""

    def __init__(self, path: Path, parent=None) -> None:
        super().__init__(parent)
        self.path = Path(path)
        self.page_size = DEFAULT_PAGE_SIZE
        self.page_offset = 0
        self.file_size = 0
        self.offset_width = 8
        self._text_cache = ""

        self.setWindowTitle(f"十六进制查看器 — {self.path.name}")
        self.setWindowIcon(icons.get_icon("hex"))
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.resize(920, 640)

        self._build_ui()
        self._refresh()

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # 路径栏
        self.path_label = QLabel()
        self.path_label.setObjectName("hexPathLabel")
        self.path_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path_label.setStyleSheet(f"color: {styles.TEXT_MUTED};")
        layout.addWidget(self.path_label)

        # 工具条
        bar = QHBoxLayout()
        bar.setSpacing(6)

        self.first_button = QPushButton("首页")
        self.first_button.setToolTip("跳到文件开头（Alt+Home）")
        self.first_button.clicked.connect(self.go_first)
        self.prev_button = QPushButton("上一页")
        self.prev_button.setToolTip("上一页（PageUp）")
        self.prev_button.clicked.connect(self.go_prev)
        self.next_button = QPushButton("下一页")
        self.next_button.setToolTip("下一页（PageDown）")
        self.next_button.clicked.connect(self.go_next)
        self.last_button = QPushButton("末页")
        self.last_button.setToolTip("跳到文件末尾（Alt+End）")
        self.last_button.clicked.connect(self.go_last)
        for button in (self.first_button, self.prev_button, self.next_button, self.last_button):
            bar.addWidget(button)

        bar.addSpacing(8)
        bar.addWidget(QLabel("跳到偏移："))
        self.jump_edit = QLineEdit()
        self.jump_edit.setPlaceholderText("十六进制，如 1A2B 或 0x1A2B")
        self.jump_edit.setFixedWidth(190)
        self.jump_edit.setToolTip("输入十六进制偏移后回车（Ctrl+G 聚焦）")
        self.jump_edit.returnPressed.connect(self.jump_to_offset)
        bar.addWidget(self.jump_edit)
        self.jump_button = QPushButton("跳转")
        self.jump_button.clicked.connect(self.jump_to_offset)
        bar.addWidget(self.jump_button)

        bar.addStretch(1)
        bar.addWidget(QLabel("每页："))
        self.page_combo = QComboBox()
        for size in PAGE_SIZES:
            self.page_combo.addItem(human_size(size), size)
        self.page_combo.setCurrentIndex(PAGE_SIZES.index(DEFAULT_PAGE_SIZE))
        self.page_combo.setToolTip("每页显示的字节数")
        self.page_combo.currentIndexChanged.connect(self._on_page_size_changed)
        bar.addWidget(self.page_combo)
        self.open_button = QPushButton("打开其它文件…")
        self.open_button.clicked.connect(self.open_other)
        bar.addWidget(self.open_button)
        layout.addLayout(bar)

        # 文本区域
        self.view = QPlainTextEdit()
        self.view.setObjectName("hexView")
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.view.setUndoRedoEnabled(False)
        font = QFont()
        font.setFamilies([
            "Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Noto Sans Mono", "Liberation Mono", "monospace",
        ])
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        font.setPointSize(10)
        self.view.setFont(font)
        layout.addWidget(self.view, 1)

        # 状态栏
        self.status_label = QLabel()
        self.status_label.setStyleSheet(f"color: {styles.TEXT_MUTED};")
        layout.addWidget(self.status_label)

        # 快捷键
        QShortcut(QKeySequence("PageUp"), self, activated=self.go_prev)
        QShortcut(QKeySequence("PageDown"), self, activated=self.go_next)
        QShortcut(QKeySequence("Alt+Home"), self, activated=self.go_first)
        QShortcut(QKeySequence("Alt+End"), self, activated=self.go_last)
        QShortcut(QKeySequence("Ctrl+G"), self, activated=self._focus_jump)

    # ------------------------------------------------------------------
    # 数据
    # ------------------------------------------------------------------
    def _reload_file_info(self) -> None:
        """读取文件大小；文件不存在或无权访问时抛出 OSError，由 _refresh() 统一提示。"""
        self.file_size = self.path.stat().st_size
        self.offset_width = max(8, len(f"{max(self.file_size - 1, 0):X}"))

    def _page_count(self) -> int:
        if self.file_size <= 0:
            return 1
        return (self.file_size + self.page_size - 1) // self.page_size

    def _read_page(self) -> bytes:
        """读取当前页；文件读取出错时抛出 OSError（由调用方给出中文提示）。"""
        with open(self.path, "rb") as handle:
            handle.seek(self.page_offset)
            return handle.read(self.page_size)

    def _refresh(self) -> None:
        """重新读取当前页并刷新界面。"""
        try:
            self._reload_file_info()
            if self.page_offset >= self.file_size > 0:
                self.page_offset = (self._page_count() - 1) * self.page_size
            data = self._read_page() if self.file_size > 0 else b""
        except OSError as exc:
            QMessageBox.warning(self, "无法读取文件", describe_error(exc, self.path))
            self.close()
            return

        self._text_cache = format_page(data, self.page_offset, self.offset_width)
        # 空文件或读不到数据时（文件被截断）给出明确说明
        if self.file_size == 0:
            self.view.setPlainText("（这是一个空文件，没有任何内容）")
        elif not data:
            self.view.setPlainText("（文件在此偏移之后没有数据，文件可能已被截断）")
        else:
            self.view.setPlainText(self._text_cache)
            self.view.verticalScrollBar().setValue(0)

        page_index = self.page_offset // self.page_size + 1
        page_total = self._page_count()
        self.path_label.setText(f"{self.path}    （{human_size(self.file_size)}，共 {self.file_size} 字节）")
        self.path_label.setToolTip(str(self.path))
        self.status_label.setText(
            f"第 {page_index} / {page_total} 页    偏移 0x{self.page_offset:0{self.offset_width}X} 起    "
            f"每页 {human_size(self.page_size)}    PageUp / PageDown 翻页，Ctrl+G 跳到偏移"
        )
        self.first_button.setEnabled(self.page_offset > 0)
        self.prev_button.setEnabled(self.page_offset > 0)
        self.next_button.setEnabled(self.page_offset + self.page_size < self.file_size)
        self.last_button.setEnabled(self.page_offset + self.page_size < self.file_size)
        self.setWindowTitle(f"十六进制查看器 — {self.path.name}")

    # ------------------------------------------------------------------
    # 导航
    # ------------------------------------------------------------------
    def go_prev(self) -> None:
        if self.page_offset > 0:
            self.page_offset = max(0, self.page_offset - self.page_size)
            self._refresh()

    def go_next(self) -> None:
        if self.page_offset + self.page_size < self.file_size:
            self.page_offset += self.page_size
            self._refresh()

    def go_first(self) -> None:
        if self.page_offset != 0:
            self.page_offset = 0
            self._refresh()

    def go_last(self) -> None:
        total = self._page_count()
        self.page_offset = (total - 1) * self.page_size
        self._refresh()

    def _focus_jump(self) -> None:
        self.jump_edit.setFocus()
        self.jump_edit.selectAll()

    def jump_to_offset(self) -> None:
        text = self.jump_edit.text().strip().replace(" ", "").replace("_", "")
        if text.lower().startswith("0x"):
            text = text[2:]
        try:
            offset = int(text, 16)
        except ValueError:
            self.status_label.setText("请输入有效的十六进制偏移，例如 1A2B 或 0x1A2B。")
            self.jump_edit.setFocus()
            self.jump_edit.selectAll()
            return
        if offset < 0:
            offset = 0
        notice = ""
        if self.file_size > 0 and offset >= self.file_size:
            notice = f"偏移 0x{offset:X} 超出了文件大小（{human_size(self.file_size)}），已跳到最后一页。"
            offset = self.file_size - 1
        self.page_offset = offset // self.page_size * self.page_size
        self._refresh()
        if notice:
            # _refresh() 会重写状态栏，因此在刷新之后再追加提示
            self.status_label.setText(f"{notice}    {self.status_label.text()}")

    def _on_page_size_changed(self, _index: int) -> None:
        size = int(self.page_combo.currentData() or DEFAULT_PAGE_SIZE)
        if size == self.page_size:
            return
        # 保持当前页首字节所在位置不跳动：新页从包含当前偏移的页开始
        first_byte = self.page_offset
        self.page_size = size
        self.page_offset = first_byte // size * size
        self._refresh()

    def open_other(self) -> None:
        """在当前窗口里直接打开另一个文件。"""
        start_dir = str(self.path.parent) if self.path.parent.exists() else str(Path.home())
        selected, _filter = QFileDialog.getOpenFileName(self, "选择要查看的文件", start_dir, "所有文件 (*)")
        if not selected:
            return
        new_path = Path(selected)
        if new_path.is_dir():
            QMessageBox.warning(self, "无法打开", f"这是一个文件夹，不是文件：{new_path}")
            return
        self.load_path(new_path)

    def load_path(self, path: Path) -> None:
        """切换到另一个文件并回到文件开头。"""
        path = Path(path)
        if not path.exists():
            QMessageBox.warning(self, "无法打开文件", f"路径不存在：{path}")
            return
        if path.is_dir():
            QMessageBox.warning(self, "无法打开文件", f"这是一个文件夹，不是文件：{path}")
            return
        self.path = path
        self.page_offset = 0
        self._refresh()
