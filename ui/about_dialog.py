"""「关于 Axxplore」窗口。

布局（左右两半）：

* 左半部分：软件图标，水平与垂直都居中；
* 右半部分：上边是两行红字「科技不再高高在上 / 而是服务于人民」，
  下面是软件信息（名称、版本、作者、界面技术、开源仓库）。

窗口不加载任何网络内容或第三方页面，只显示软件自身信息。
"""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui import icons, styles

# 作者要求「关于」窗口里显示 0.2.0（与对外发布版本一致），
# 代码内部的 core.__version__ 仍随开发进度递增，两者互不影响。
ABOUT_VERSION = "0.2.0"
ABOUT_AUTHOR = "dy 安慧-gb"
ABOUT_REPO = "GitHub · AHHUI-GB"
RED = "#E5484D"
ICON_SIZE = 184

_ABOUT_QSS = f"""
QDialog {{ background-color: {styles.BG}; }}
QWidget#aboutLeftPane {{
    background-color: #1B2028;
    border-right: 1px solid {styles.BORDER};
}}
QWidget#aboutContent {{ background-color: {styles.BG}; }}
QFrame#aboutDivider {{
    background-color: {styles.BORDER}; border: none;
    min-height: 1px; max-height: 1px;
}}
QPushButton#aboutPrimary {{
    background-color: {styles.ACCENT}; color: #0A1420; border: none; border-radius: 6px;
    padding: 7px 26px; font-weight: 600;
}}
QPushButton#aboutPrimary:hover {{ background-color: {styles.ACCENT_HOVER}; }}
QPushButton#aboutPrimary:pressed {{ background-color: {styles.ACCENT_PRESSED}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3B4555; min-height: 30px; border-radius: 4px; }}
QScrollBar::handle:vertical:hover {{ background: #4D5A6E; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""


def big_icon_pixmap(size: int = ICON_SIZE) -> QPixmap:
    """按目标尺寸渲染程序图标。

    优先用 ``assets/icons/axxplore.ico``，其次用 ``axxplore.svg`` 矢量渲染
    （放大不糊），最后退回 :func:`ui.icons.app_icon` 生成的矢量图标。
    """
    custom = styles.ASSETS_DIR / "icons" / "axxplore.ico"
    if custom.is_file():
        pixmap = QIcon(str(custom)).pixmap(size, size)
        if not pixmap.isNull():
            return pixmap

    svg_path = styles.ASSETS_DIR / "icons" / "axxplore.svg"
    if svg_path.is_file():
        try:
            from PyQt6.QtSvg import QSvgRenderer

            renderer = QSvgRenderer(str(svg_path))
            if renderer.isValid():
                pixmap = QPixmap(size, size)
                pixmap.fill(Qt.GlobalColor.transparent)
                painter = QPainter(pixmap)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                renderer.render(painter)
                painter.end()
                return pixmap
        except Exception:  # noqa: BLE001 - 没有 QtSvg 时退回矢量图标
            pass

    return icons.app_icon().pixmap(size, size)


def _label(
    text: str,
    *,
    size: float | None = None,
    bold: bool = False,
    color: str | None = None,
    align: Qt.AlignmentFlag | None = None,
    wrap: bool = True,
) -> QLabel:
    label = QLabel(text)
    font = QFont(label.font())
    if size is not None:
        font.setPointSizeF(size)
    font.setBold(bold)
    label.setFont(font)
    if color:
        label.setStyleSheet(f"color: {color};")
    if align is not None:
        label.setAlignment(align)
    label.setWordWrap(wrap)
    return label


def _divider() -> QFrame:
    line = QFrame()
    line.setObjectName("aboutDivider")
    line.setFixedHeight(1)
    return line


class AboutDialog(QDialog):
    """Axxplore 的「关于」窗口：左边图标，右边标语与软件信息。"""

    def __init__(self, parent=None, *, version: str = ABOUT_VERSION,
                 tagline: str = "双面板文件管理器",
                 extra_rows: tuple[tuple[str, str], ...] = ()) -> None:
        super().__init__(parent)
        self.setWindowTitle("关于 Axxplore")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(520, 380)
        self.resize(660, 430)
        self.setStyleSheet(_ABOUT_QSS)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- 左半部分：图标居中 --------------------------------------
        left = QWidget()
        left.setObjectName("aboutLeftPane")
        left.setMinimumWidth(240)
        left_column = QVBoxLayout(left)
        left_column.setContentsMargins(24, 24, 24, 24)
        left_column.setSpacing(0)
        left_column.addStretch(1)

        icon = QLabel()
        icon.setPixmap(big_icon_pixmap(ICON_SIZE))
        icon.setFixedSize(ICON_SIZE, ICON_SIZE)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setToolTip(f"Axxplore {version}")
        left_column.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
        left_column.addStretch(1)
        root.addWidget(left, 4)

        # ---- 右半部分：红字标语 + 软件信息 ---------------------------
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        right = QWidget()
        right.setObjectName("aboutContent")
        column = QVBoxLayout(right)
        column.setContentsMargins(26, 26, 26, 20)
        column.setSpacing(0)

        for text in ("科技不再高高在上", "而是服务于人民"):
            line = _label(text, size=14.5, bold=True, color=RED,
                          align=Qt.AlignmentFlag.AlignLeft)
            font = line.font()
            font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
            line.setFont(font)
            column.addWidget(line)
            column.addSpacing(5)

        column.addSpacing(16)
        column.addWidget(_divider())
        column.addSpacing(18)

        column.addWidget(_label("Axxplore", size=20, bold=True, color="#FFFFFF", wrap=False))
        column.addSpacing(4)
        column.addWidget(_label(tagline, size=9, color=styles.TEXT_MUTED, wrap=False))
        column.addSpacing(16)

        rows = (
            ("版本", version),
            ("作者", ABOUT_AUTHOR),
            ("界面", "Python 3.12 + PyQt6"),
            ("开源", ABOUT_REPO),
        ) + tuple(extra_rows)
        info = QFrame()
        grid = QGridLayout(info)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        for index, (key, value) in enumerate(rows):
            grid.addWidget(
                _label(key, size=9, color=styles.TEXT_MUTED, wrap=False),
                index, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
            shown = value if len(value) <= 38 else f"{value[:18]}…{value[-18:]}"
            cell = _label(shown, size=9.5, color=styles.TEXT, wrap=False)
            if shown != value:
                cell.setToolTip(value)
            grid.addWidget(
                cell, index, 1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )
        grid.setColumnStretch(1, 1)
        column.addWidget(info)
        column.addSpacing(16)

        column.addWidget(_label(
            "本窗口只显示软件自身信息，不加载任何网络内容或第三方页面。",
            size=8.5, color="#6E7B8C",
        ))
        column.addStretch(1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        ok_button = QPushButton("确定")
        ok_button.setObjectName("aboutPrimary")
        ok_button.setCursor(Qt.CursorShape.PointingHandCursor)
        ok_button.setDefault(True)
        ok_button.clicked.connect(self.accept)
        button_row.addWidget(ok_button)
        column.addLayout(button_row)

        scroll.setWidget(right)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        root.addWidget(scroll, 6)

        self.scroll = scroll
