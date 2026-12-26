"""「此电脑」磁盘总览视图：每个分区一张卡片，卡片下方显示占用条。

剩余空间不足时占用条变红，条内直接写「！空间即将用完」。
配色与图标全部来自项目自身的 styles / icons，不依赖系统资源。
"""
from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.drive_utils import (
    LEVEL_CRITICAL,
    LEVEL_UNKNOWN,
    LEVEL_WARNING,
    DriveInfo,
    percentage,
    list_drive_info,
)
from ui import icons, styles

CARD_MIN_WIDTH = 268
CARD_HEIGHT = 96
BAR_HEIGHT = 18


def level_color(level: str) -> str:
    """占用条填充色。"""
    if level == LEVEL_CRITICAL:
        return styles.ERROR
    if level == LEVEL_WARNING:
        return styles.WARNING
    if level == LEVEL_UNKNOWN:
        return styles.TEXT_DISABLED
    return styles.ACCENT


class UsageBar(QWidget):
    """自绘的占用条：填充已用比例，条内显示剩余百分比或空间告警。"""

    def __init__(self, info: DriveInfo, parent=None):
        super().__init__(parent)
        self._info = info
        self.setFixedHeight(BAR_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(
            f"{info.display_name}\n{info.usage_text}\n已用 {percentage(info.used, info.total)}%"
        )

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = self.height() / 2

        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.fillPath(path, QColor(styles.PANEL_ACTIVE))
        painter.setPen(QColor(styles.BORDER))
        painter.drawPath(path)

        level = self._info.level
        ratio = self._info.used_ratio if self._info.total > 0 else 0.0
        if level != LEVEL_UNKNOWN and ratio > 0:
            painter.save()
            painter.setClipPath(path)
            fill_width = max(rect.height(), rect.width() * min(1.0, max(0.02, ratio)))
            painter.fillRect(
                QRectF(rect.left(), rect.top(), fill_width, rect.height()),
                QColor(level_color(level)),
            )
            painter.restore()

        font = QFont(self.font())
        font.setPointSizeF(8.0)
        font.setBold(True)
        painter.setFont(font)
        if level == LEVEL_CRITICAL:
            text = "！ 空间即将用完"
            painter.setPen(QColor("#FFFFFF"))
        elif level == LEVEL_UNKNOWN:
            text = "无法读取容量"
            painter.setPen(QColor(styles.TEXT_MUTED))
        else:
            text = f"剩余 {percentage(self._info.free, self._info.total)}%"
            painter.setPen(QColor(styles.TEXT))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class DriveCard(QFrame):
    """单个磁盘卡片：图标 + 名称 + 占用条 + 容量说明。"""

    activated = pyqtSignal(str)
    activated_info = pyqtSignal(object)

    def __init__(self, info: DriveInfo, parent=None):
        super().__init__(parent)
        self.info = info
        self.setObjectName("driveCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumHeight(CARD_HEIGHT)
        self.setMinimumWidth(CARD_MIN_WIDTH)
        self.setToolTip(f"{info.display_name}\n{info.usage_text}\n点击进入该磁盘")
        self.setStyleSheet(
            "QFrame#driveCard {"
            f" background-color: {styles.PANEL}; border: 1px solid {styles.BORDER}; border-radius: 8px;"
            "}"
            "QFrame#driveCard:hover {"
            f" background-color: {styles.PANEL_HOVER}; border-color: {styles.ACCENT};"
            "}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.icon_label = QLabel()
        self.icon_label.setPixmap(icons.get_icon("drives").pixmap(QSize(26, 26)))
        self.icon_label.setFixedSize(28, 28)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head.addWidget(self.icon_label)

        self.name_label = QLabel(info.display_name)
        name_font = QFont(self.name_label.font())
        name_font.setBold(True)
        self.name_label.setFont(name_font)
        self.name_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.name_label.setToolTip(info.display_name)
        head.addWidget(self.name_label, 1)

        detail = info.filesystem or ""
        if info.total > 0:
            detail = f"{detail} {percentage(info.free, info.total)}% 空闲".strip()
        self.kind_label = QLabel(detail)
        self.kind_label.setObjectName("mutedText")
        self.kind_label.setStyleSheet(f"color: {styles.TEXT_MUTED}; font-size: 8pt;")
        head.addWidget(self.kind_label, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(head)

        self.bar = UsageBar(info)
        layout.addWidget(self.bar)

        self.usage_label = QLabel(info.usage_text)
        self.usage_label.setObjectName("mutedText")
        color = styles.ERROR if info.level == LEVEL_CRITICAL else styles.TEXT_MUTED
        weight = "600" if info.level == LEVEL_CRITICAL else "400"
        self.usage_label.setStyleSheet(f"color: {color}; font-size: 8.5pt; font-weight: {weight};")
        layout.addWidget(self.usage_label)

    # -- 交互 -----------------------------------------------------------
    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._open()
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._open()
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._open()
            return
        super().keyPressEvent(event)

    def _open(self) -> None:
        self.activated.emit(str(self.info.path))
        self.activated_info.emit(self.info)


class DrivesView(QWidget):
    """磁盘总览：卡片网格 + 顶部说明 + 刷新。"""

    driveActivated = pyqtSignal(str)
    refreshed = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cards: list[DriveCard] = []
        self._columns = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.title_label = QLabel("此电脑")
        title_font = QFont(self.title_label.font())
        title_font.setBold(True)
        title_font.setPointSizeF(title_font.pointSizeF() + 1.0)
        self.title_label.setFont(title_font)
        header.addWidget(self.title_label)
        self.summary_label = QLabel("正在读取磁盘信息…")
        self.summary_label.setStyleSheet(f"color: {styles.TEXT_MUTED}; font-size: 8.5pt;")
        header.addWidget(self.summary_label, 1)
        root.addLayout(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self.grid = QGridLayout(self._container)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(10)
        self.scroll.setWidget(self._container)
        root.addWidget(self.scroll, 1)

        self.empty_label = QLabel("没有检测到可用磁盘")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(f"color: {styles.TEXT_MUTED}; padding: 24px;")
        self.empty_label.setVisible(False)
        root.addWidget(self.empty_label)

    # ------------------------------------------------------------------
    def drive_count(self) -> int:
        return len(self._cards)

    def summary_text(self) -> str:
        if not self._cards:
            return "此电脑 · 没有可用磁盘"
        critical = sum(1 for card in self._cards if card.info.level == LEVEL_CRITICAL)
        text = f"此电脑 · {len(self._cards)} 个磁盘"
        if critical:
            text += f"（{critical} 个空间紧张）"
        return text

    def refresh(self) -> None:
        """重新读取磁盘容量并重建卡片。"""
        infos = list_drive_info()
        self._clear_cards()
        for info in infos:
            card = DriveCard(info)
            card.activated.connect(self.driveActivated.emit)
            self._cards.append(card)
        self._columns = 0
        self._relayout(force=True)
        has_drives = bool(self._cards)
        self.scroll.setVisible(has_drives)
        self.empty_label.setVisible(not has_drives)
        self.summary_label.setText(self.summary_text())
        self.refreshed.emit(len(self._cards))

    def _clear_cards(self) -> None:
        for card in self._cards:
            self.grid.removeWidget(card)
            card.setParent(None)
            card.deleteLater()
        self._cards = []

    def _relayout(self, force: bool = False) -> None:
        width = max(self.scroll.viewport().width(), self.width())
        columns = max(1, int((width + 10) // (CARD_MIN_WIDTH + 10)))
        if not force and columns == self._columns:
            return
        self._columns = columns
        for card in self._cards:
            self.grid.removeWidget(card)
        for index, card in enumerate(self._cards):
            self.grid.addWidget(card, index // columns, index % columns)
        rows = (len(self._cards) + columns - 1) // columns
        for column in range(self.grid.columnCount()):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
        for row in range(self.grid.rowCount()):
            self.grid.setRowStretch(row, 0)
        if rows:
            self.grid.setRowStretch(rows, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(CARD_MIN_WIDTH * 2 + 10, 240)
