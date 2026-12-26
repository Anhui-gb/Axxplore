"""快速预览面板：右侧侧边栏，随选中项变化显示文件内容摘要。

不新开窗口，只用一套界面同时服务图片、文本、二进制与文件夹摘要；
后续音视频（F7）与点 9（F12）预览在这里加分支即可，不必再写新窗口。
"""
from __future__ import annotations

import os
import zipfile
from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QImageReader, QPainter, QPixmap, QTransform
from PyQt6.QtWidgets import (
    QFrame,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.text_probe import TextProbeError, read_preview

#: 解码前允许的最大边长，超过则先降采样，避免一张 40000×40000 的图把内存吃光
MAX_DECODE_EDGE = 4096
#: 超过这个大小的图片不预览，直接提示（正常的照片不会这么大）
MAX_IMAGE_BYTES = 256 * 1024 * 1024
#: 文本预览最多显示的行数
MAX_PREVIEW_LINES = 300
#: 文件夹摘要最多统计的目录项数
MAX_FOLDER_SCAN = 500

IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico", ".tif", ".tiff",
    ".svg", ".avif", ".jfif",
}
ARCHIVE_EXTENSIONS = {".zip", ".jar", ".apk", ".whl", ".xpi"}
TEXT_EXTENSIONS = {
    ".txt", ".md", ".log", ".json", ".xml", ".ini", ".cfg", ".conf", ".yaml", ".yml",
    ".csv", ".tsv", ".py", ".js", ".ts", ".html", ".htm", ".css", ".bat", ".cmd",
    ".ps1", ".sh", ".c", ".h", ".cpp", ".java", ".kt", ".go", ".rs", ".sql", ".toml",
    ".gitignore", ".properties", ".gradle",
}


def human_size(size: int) -> str:
    """把字节数格式化成易读文本。"""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


class ImageCanvas(QGraphicsView):
    """可缩放、可旋转的图片画布。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._item)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setRenderHints(
            QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing
        )
        self.setBackgroundBrush(self.palette().color(self.backgroundRole()))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self._fit_mode = True
        self._load_error = ""

    # -- 载入 ---------------------------------------------------------------
    def load(self, path: Path) -> str:
        """载入图片，成功返回空字符串，失败返回中文错误。"""
        self._load_error = ""
        try:
            size_bytes = path.stat().st_size
        except OSError as exc:
            return f"无法读取文件：{exc}"
        if size_bytes > MAX_IMAGE_BYTES:
            return f"图片太大（{human_size(size_bytes)}），不在预览面板解码。"
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        original = reader.size()
        if original.isValid():
            longest = max(original.width(), original.height())
            if longest > MAX_DECODE_EDGE:
                ratio = MAX_DECODE_EDGE / longest
                reader.setScaledSize(
                    QSize(max(1, int(original.width() * ratio)), max(1, int(original.height() * ratio)))
                )
        image = reader.read()
        if image.isNull():
            message = reader.errorString() or "无法解码这张图片"
            return f"{message}（该格式可能不受支持，可用系统程序打开）"
        pixmap = QPixmap.fromImage(image)
        self._item.setPixmap(pixmap)
        self._item.setRotation(0)
        self._scene.setSceneRect(QRectF(pixmap.rect()))
        self._fit_mode = True
        self.fit_image()
        return ""

    def clear(self) -> None:
        self._item.setPixmap(QPixmap())
        self._scene.setSceneRect(0, 0, 0, 0)
        self.resetTransform()

    # -- 视图操作 -----------------------------------------------------------
    def fit_image(self) -> None:
        if self._item.pixmap().isNull():
            return
        self._fit_mode = True
        self.resetTransform()
        self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)

    def actual_size(self) -> None:
        if self._item.pixmap().isNull():
            return
        self._fit_mode = False
        self.resetTransform()

    def zoom_by(self, factor: float) -> None:
        if self._item.pixmap().isNull():
            return
        self._fit_mode = False
        self.scale(factor, factor)

    def rotate_by(self, degrees: int) -> None:
        if self._item.pixmap().isNull():
            return
        self._item.setRotation((self._item.rotation() + degrees) % 360)
        self._scene.setSceneRect(self._item.mapToScene(self._item.boundingRect()).boundingRect())
        if self._fit_mode:
            self.fit_image()

    # -- 事件 ---------------------------------------------------------------
    def wheelEvent(self, event):  # noqa: N802 - Qt 命名
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.2 if event.angleDelta().y() > 0 else 1 / 1.2)
            event.accept()
            return
        super().wheelEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        if self._fit_mode:
            self.actual_size()
        else:
            self.fit_image()
        event.accept()

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self._fit_mode:
            self.fit_image()


class PreviewPane(QWidget):
    """预览面板主体。"""

    def __init__(self, host, parent: QWidget | None = None):
        super().__init__(parent)
        self.host = host
        self._path: Path | None = None
        self._build_ui()

    # -- 界面 ---------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        self.title_label = QLabel("未选择文件", self)
        self.title_label.setWordWrap(True)
        font = self.title_label.font()
        font.setBold(True)
        self.title_label.setFont(font)
        self.meta_label = QLabel("选中单个文件即可预览", self)
        self.meta_label.setWordWrap(True)
        self.meta_label.setEnabled(False)
        layout.addWidget(self.title_label)
        layout.addWidget(self.meta_label)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_info_page())
        self.image_canvas = ImageCanvas(self)
        self.stack.addWidget(self.image_canvas)
        self.text_view = QPlainTextEdit(self)
        self.text_view.setReadOnly(True)
        self.text_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        fixed = self.text_view.font()
        fixed.setFamily("Consolas")
        fixed.setPointSize(9)
        self.text_view.setFont(fixed)
        self.stack.addWidget(self.text_view)
        layout.addWidget(self.stack, 1)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)
        self.btn_fit = self._tool_button("适应", self.image_canvas.fit_image, "适应窗口")
        self.btn_actual = self._tool_button("1:1", self.image_canvas.actual_size, "原始大小")
        self.btn_zoom_in = self._tool_button("＋", lambda: self.image_canvas.zoom_by(1.25), "放大")
        self.btn_zoom_out = self._tool_button("－", lambda: self.image_canvas.zoom_by(0.8), "缩小")
        self.btn_rotate = self._tool_button("旋转", lambda: self.image_canvas.rotate_by(90), "顺时针旋转 90°")
        for button in (self.btn_fit, self.btn_actual, self.btn_zoom_in, self.btn_zoom_out, self.btn_rotate):
            toolbar.addWidget(button)
        toolbar.addStretch(1)
        self.image_toolbar = QWidget(self)
        self.image_toolbar.setLayout(toolbar)
        layout.addWidget(self.image_toolbar)

        self.btn_open = QPushButton("用系统默认程序打开", self)
        self.btn_open.clicked.connect(self._open_externally)
        layout.addWidget(self.btn_open)

        self.setMinimumWidth(240)
        self._set_image_tools_visible(False)

    def _build_info_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        self.info_label = QLabel("", page)
        self.info_label.setWordWrap(True)
        self.info_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.info_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.info_label, 1)
        return page

    def _tool_button(self, text: str, slot, tooltip: str) -> QToolButton:
        button = QToolButton(self)
        button.setText(text)
        button.setToolTip(tooltip)
        button.clicked.connect(lambda _checked=False: slot())
        return button

    def _set_image_tools_visible(self, visible: bool) -> None:
        self.image_toolbar.setVisible(visible)

    # -- 对外入口 -----------------------------------------------------------
    def show_paths(self, paths: list[Path]) -> None:
        """根据当前选中项刷新预览。选中多个或不选时显示提示。"""
        if len(paths) != 1:
            self._path = None
            self.title_label.setText("未选择文件" if not paths else f"已选中 {len(paths)} 项")
            self.meta_label.setText("选中单个文件即可预览")
            self.info_label.setText("")
            self.stack.setCurrentIndex(0)
            self._set_image_tools_visible(False)
            self.btn_open.setEnabled(False)
            self.image_canvas.clear()
            self.text_view.clear()
            return
        self.show_file(paths[0])

    def show_file(self, path: Path) -> None:
        path = Path(path)
        self._path = path
        self.btn_open.setEnabled(True)
        try:
            stat = path.stat()
        except OSError as exc:
            self._show_message(path.name, "已无法访问", f"读取文件信息失败：{exc}")
            return

        self.title_label.setText(path.name)
        modified = _format_time(stat.st_mtime)
        suffix = path.suffix.lower()

        if path.is_dir():
            self.meta_label.setText(f"文件夹 · {modified}")
            self._show_folder(path)
            return

        self.meta_label.setText(f"{human_size(stat.st_size)} · {suffix or '无扩展名'} · {modified}")

        if suffix in IMAGE_EXTENSIONS:
            error = self.image_canvas.load(path)
            if not error:
                self.stack.setCurrentIndex(1)
                self._set_image_tools_visible(True)
                self.text_view.clear()
                dims = self.image_canvas._item.pixmap().size()
                self.meta_label.setText(
                    f"{dims.width()}×{dims.height()} · {human_size(stat.st_size)} · {modified}"
                )
                return
            self._show_message(path.name, self.meta_label.text(), error)
            return

        if suffix in ARCHIVE_EXTENSIONS:
            self._show_archive(path, stat.st_size, modified)
            return

        if suffix in TEXT_EXTENSIONS or _texty_size(stat.st_size):
            try:
                document = read_preview(path)
            except TextProbeError as exc:
                self._show_hex_summary(path, str(exc))
                return
            except OSError as exc:
                self._show_message(path.name, self.meta_label.text(), f"读取失败：{exc}")
                return
            self._show_text(document)
            return

        self._show_hex_summary(path, "")

    # -- 各类内容 -----------------------------------------------------------
    def _show_message(self, title: str, meta: str, message: str) -> None:
        self.title_label.setText(title)
        self.meta_label.setText(meta)
        self.info_label.setText(message)
        self.stack.setCurrentIndex(0)
        self._set_image_tools_visible(False)
        self.text_view.clear()
        self.image_canvas.clear()

    def _show_folder(self, path: Path) -> None:
        folders = files = 0
        total = 0
        try:
            with os.scandir(path) as iterator:
                for index, entry in enumerate(iterator):
                    if index >= MAX_FOLDER_SCAN:
                        break
                    total += 1
                    try:
                        if entry.is_dir():
                            folders += 1
                        else:
                            files += 1
                    except OSError:
                        continue
        except OSError as exc:
            self._show_message(path.name, "文件夹", f"无法读取目录：{exc}")
            return
        hint = "（统计到 500 项后停止）" if total >= MAX_FOLDER_SCAN else ""
        self.info_label.setText(f"文件夹\n子文件夹 {folders} 个 · 文件 {files} 个{hint}")
        self.stack.setCurrentIndex(0)
        self._set_image_tools_visible(False)
        self.text_view.clear()
        self.image_canvas.clear()

    def _show_archive(self, path: Path, size: int, modified: str) -> None:
        lines = [f"压缩包 · {human_size(size)} · {modified}", ""]
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                lines.append(f"共 {len(infos)} 个条目")
                for info in infos[:8]:
                    lines.append(f"  {info.filename}  ({human_size(info.file_size)})")
                if len(infos) > 8:
                    lines.append(f"  … 还有 {len(infos) - 8} 项")
        except (zipfile.BadZipFile, OSError) as exc:
            lines = [f"无法读取压缩包：{exc}"]
        lines.append("")
        lines.append("双击文件可用“压缩包预览”打开完整列表。")
        self.info_label.setText("\n".join(lines))
        self.stack.setCurrentIndex(0)
        self._set_image_tools_visible(False)
        self.text_view.clear()
        self.image_canvas.clear()

    def _show_text(self, document) -> None:
        text = document.text
        lines = text.split("\n")
        if len(lines) > MAX_PREVIEW_LINES:
            text = "\n".join(lines[:MAX_PREVIEW_LINES])
            note = f"\n… 仅显示前 {MAX_PREVIEW_LINES} 行（共 {len(lines)} 行）"
        else:
            note = ""
        if document.truncated:
            note += f"\n… 文件较大，只读取了前 {human_size(document.size)} 的一部分"
        self.text_view.setPlainText(text + note)
        self.stack.setCurrentIndex(2)
        self._set_image_tools_visible(False)
        self.image_canvas.clear()
        self.meta_label.setText(
            f"{document.encoding_label} · {document.eol_label} · {human_size(document.size)}"
        )

    def _show_hex_summary(self, path: Path, reason: str) -> None:
        try:
            with open(path, "rb") as fh:
                head = fh.read(256)
        except OSError as exc:
            self._show_message(path.name, self.meta_label.text(), f"读取失败：{exc}")
            return
        lines = [reason] if reason else ["二进制内容，以下是前 256 字节"]
        lines.append("")
        for offset in range(0, len(head), 16):
            chunk = head[offset:offset + 16]
            hex_part = " ".join(f"{byte:02X}" for byte in chunk)
            ascii_part = "".join(chr(byte) if 32 <= byte < 127 else "." for byte in chunk)
            lines.append(f"{offset:08X}  {hex_part:<48}  {ascii_part}")
        lines.append("")
        lines.append("右键 → 打开方式 → 十六进制查看器 可查看完整内容。")
        self.info_label.setText("\n".join(lines))
        self.stack.setCurrentIndex(0)
        self._set_image_tools_visible(False)
        self.text_view.clear()
        self.image_canvas.clear()

    # -- 打开 ---------------------------------------------------------------
    def _open_externally(self) -> None:
        if self._path is None:
            return
        from PyQt6.QtCore import QUrl
        from PyQt6.QtGui import QDesktopServices

        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._path))):
            self.host.notify(f"系统没有可以打开该文件的程序：{self._path.name}", "warning")


def _format_time(timestamp: float) -> str:
    import datetime

    return datetime.datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def _texty_size(size: int) -> bool:
    """小文件即便扩展名不认识，也尝试当文本预览（上限 2 MB）。"""
    return 0 < size <= 2 * 1024 * 1024


class PreviewScheduler:
    """防抖调度：方向键连续移动选区时只在停下来后预览一次。"""

    def __init__(self, pane: PreviewPane, delay_ms: int = 200):
        self.pane = pane
        self.timer = QTimer(pane)
        self.timer.setSingleShot(True)
        self.timer.setInterval(delay_ms)
        self.timer.timeout.connect(self._flush)
        self._paths: list[Path] = []

    def schedule(self, paths: list[Path]) -> None:
        self._paths = list(paths)
        self.timer.start()

    def _flush(self) -> None:
        self.pane.show_paths(self._paths)

    def stop(self) -> None:
        self.timer.stop()
