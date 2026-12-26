"""Axxplore 原创矢量图标。

所有图标都用 QPainter 在 64×64 的设计坐标中现场绘制，不依赖任何外部图片资源，
因此在高 DPI 屏幕和任意缩放比例下都保持清晰。
"""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

from ui import styles

_DESIGN = 64.0
_SIZES = (16, 20, 24, 32, 48, 64, 128)


# ---------------------------------------------------------------------------
# 绘制辅助
# ---------------------------------------------------------------------------
def _pen(color: str, width: float) -> QPen:
    pen = QPen(QColor(color))
    pen.setWidthF(width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _stroke(p: QPainter, color: str, width: float = 5.0) -> None:
    p.setPen(_pen(color, width))
    p.setBrush(Qt.BrushStyle.NoBrush)


def _poly(points) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


def _render(drawer) -> QIcon:
    icon = QIcon()
    for size in _SIZES:
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.scale(size / _DESIGN, size / _DESIGN)
        drawer(painter)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


# ---------------------------------------------------------------------------
# 导航与操作图标
# ---------------------------------------------------------------------------
def _draw_back(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.5)
    p.drawPolyline(_poly([(39, 13), (20, 32), (39, 51)]))


def _draw_forward(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.5)
    p.drawPolyline(_poly([(25, 13), (44, 32), (25, 51)]))


def _draw_up(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.5)
    p.drawLine(QPointF(32, 52), QPointF(32, 16))
    p.drawPolyline(_poly([(15, 31), (32, 15), (49, 31)]))
    _stroke(p, styles.TEXT_MUTED, 4)
    p.drawLine(QPointF(14, 56), QPointF(50, 56))


def _draw_refresh(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.5)
    rect = QRectF(13, 13, 38, 38)
    start_deg, span_deg = 55.0, 290.0
    p.drawArc(rect, int(start_deg * 16), int(span_deg * 16))
    radius = 19.0
    cx = cy = 32.0
    ang = math.radians(start_deg)
    px, py = cx + radius * math.cos(ang), cy - radius * math.sin(ang)
    tx, ty = -math.sin(ang), -math.cos(ang)  # 逆时针运动方向
    nx, ny = math.cos(ang), -math.sin(ang)
    head = QPolygonF([
        QPointF(px + tx * 10, py + ty * 10),
        QPointF(px + nx * 8, py + ny * 8),
        QPointF(px - nx * 8, py - ny * 8),
    ])
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(styles.ACCENT))
    p.drawPolygon(head)


def _draw_home(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.0)
    p.drawPolyline(_poly([(9, 32), (32, 11), (55, 32)]))
    p.drawPolyline(_poly([(17, 27), (17, 53), (47, 53), (47, 27)]))
    p.drawRect(QRectF(27, 37, 10, 16))


def _draw_search(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.5)
    p.drawEllipse(QRectF(12, 12, 28, 28))
    p.setPen(_pen(styles.ACCENT, 6.0))
    p.drawLine(QPointF(37, 37), QPointF(53, 53))


def _draw_folder(p: QPainter, open_: bool = False) -> None:
    gradient = QLinearGradient(0, 14, 0, 56)
    gradient.setColorAt(0.0, QColor("#FFC670"))
    gradient.setColorAt(1.0, QColor("#F0A23A"))
    p.setPen(Qt.PenStyle.NoPen)
    # 顶部标签
    p.setBrush(QColor("#FFD08A"))
    p.drawRoundedRect(QRectF(7, 14, 24, 16), 4, 4)
    # 主体
    p.setBrush(gradient)
    p.drawRoundedRect(QRectF(7, 22, 50, 32), 5, 5)
    if open_:
        flap = QLinearGradient(0, 26, 0, 56)
        flap.setColorAt(0.0, QColor("#FFD896"))
        flap.setColorAt(1.0, QColor("#F7B24E"))
        p.setBrush(flap)
        p.drawPolygon(_poly([(17, 27), (60, 27), (53, 55), (7, 55)]))
        _stroke(p, "#7A4A12", 2.0)
        p.drawLine(QPointF(17, 27), QPointF(55, 27))


def _draw_folder_open(p: QPainter) -> None:
    _draw_folder(p, open_=True)


def _draw_new_folder(p: QPainter) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFD08A"))
    p.drawRoundedRect(QRectF(5, 12, 22, 14), 4, 4)
    p.setBrush(QColor("#F0A23A"))
    p.drawRoundedRect(QRectF(5, 19, 46, 30), 5, 5)
    # 右下角的加号徽标
    p.setBrush(QColor(styles.BG))
    p.setPen(_pen(styles.ACCENT, 3.0))
    p.drawEllipse(QRectF(34, 33, 26, 26))
    p.setPen(_pen("#FFFFFF", 4.0))
    p.drawLine(QPointF(47, 39), QPointF(47, 53))
    p.drawLine(QPointF(40, 46), QPointF(54, 46))


def _draw_copy(p: QPainter) -> None:
    _stroke(p, styles.TEXT_MUTED, 4.5)
    p.drawRoundedRect(QRectF(23, 8, 30, 36), 5, 5)
    p.setBrush(QColor(styles.PANEL_ALT))
    _stroke(p, styles.TEXT, 4.5)
    p.drawRoundedRect(QRectF(11, 20, 30, 36), 5, 5)
    _stroke(p, styles.ACCENT, 3.5)
    p.drawLine(QPointF(18, 32), QPointF(34, 32))
    p.drawLine(QPointF(18, 41), QPointF(30, 41))


def _draw_cut(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 4.8)
    p.drawEllipse(QRectF(8, 10, 17, 17))
    p.drawEllipse(QRectF(8, 38, 17, 17))
    _stroke(p, styles.ACCENT, 5.0)
    p.drawLine(QPointF(22, 25), QPointF(54, 49))
    p.drawLine(QPointF(22, 40), QPointF(54, 16))


def _draw_paste(p: QPainter) -> None:
    p.setBrush(QColor(styles.PANEL_ALT))
    _stroke(p, styles.TEXT, 4.5)
    p.drawRoundedRect(QRectF(12, 13, 40, 43), 5, 5)
    p.setBrush(QColor(styles.ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(23, 7, 18, 12), 3, 3)
    _stroke(p, styles.TEXT_MUTED, 3.6)
    p.drawLine(QPointF(21, 30), QPointF(43, 30))
    p.drawLine(QPointF(21, 39), QPointF(43, 39))
    p.drawLine(QPointF(21, 48), QPointF(35, 48))


def _draw_delete(p: QPainter) -> None:
    color = "#FF8B8B"
    _stroke(p, color, 4.8)
    p.drawLine(QPointF(10, 19), QPointF(54, 19))
    p.drawPolyline(_poly([(24, 19), (24, 12), (40, 12), (40, 19)]))
    p.drawPolyline(_poly([(16, 19), (20, 54), (44, 54), (48, 19)]))
    _stroke(p, color, 3.8)
    p.drawLine(QPointF(27, 28), QPointF(28, 45))
    p.drawLine(QPointF(37, 28), QPointF(36, 45))


def _draw_rename(p: QPainter) -> None:
    p.setPen(_pen("#9CCBFF", 3.0))
    p.setBrush(QColor("#3F8FE0"))
    p.drawPolygon(_poly([(10, 54), (17, 36), (42, 11), (53, 22), (28, 47)]))
    _stroke(p, "#0F2237", 3.0)
    p.drawLine(QPointF(17, 36), QPointF(28, 47))
    p.drawLine(QPointF(42, 11), QPointF(53, 22))
    _stroke(p, styles.TEXT_MUTED, 4.0)
    p.drawLine(QPointF(10, 58), QPointF(54, 58))


def _draw_settings(p: QPainter) -> None:
    _stroke(p, styles.TEXT, 5.5)
    p.drawEllipse(QPointF(32, 32), 10.5, 10.5)
    for i in range(8):
        angle = math.radians(i * 45)
        inner, outer = 16.5, 24.0
        p.drawLine(
            QPointF(32 + inner * math.cos(angle), 32 + inner * math.sin(angle)),
            QPointF(32 + outer * math.cos(angle), 32 + outer * math.sin(angle)),
        )
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(styles.ACCENT))
    p.drawEllipse(QPointF(32, 32), 4.2, 4.2)


def _draw_plugins(p: QPainter) -> None:
    path = QPainterPath()
    path.addRoundedRect(QRectF(9, 26, 34, 29), 5, 5)
    path.addEllipse(QPointF(26, 21), 8.5, 8.5)
    path.addEllipse(QPointF(48, 40), 8.5, 8.5)
    gradient = QLinearGradient(0, 12, 0, 56)
    gradient.setColorAt(0.0, QColor("#7BBEFF"))
    gradient.setColorAt(1.0, QColor("#3A8BE6"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient)
    p.drawPath(path)
    p.setBrush(QColor(styles.BG))
    p.drawEllipse(QPointF(26, 21), 3.0, 3.0)


def _draw_copy_to(p: QPainter, color: str) -> None:
    _stroke(p, styles.TEXT_MUTED, 4.0)
    p.drawRoundedRect(QRectF(5, 14, 15, 36), 3, 3)
    _stroke(p, color, 4.0)
    p.drawRoundedRect(QRectF(44, 14, 15, 36), 3, 3)
    p.drawLine(QPointF(22, 32), QPointF(41, 32))
    p.drawPolyline(_poly([(35, 25), (42, 32), (35, 39)]))


def _draw_copy_to_other(p: QPainter) -> None:
    _draw_copy_to(p, styles.ACCENT)


def _draw_move_to_other(p: QPainter) -> None:
    _draw_copy_to(p, styles.WARNING)


def _draw_tasks(p: QPainter) -> None:
    for index, y in enumerate((17, 32, 47)):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(styles.SUCCESS if index == 0 else styles.ACCENT))
        p.drawEllipse(QPointF(14, y), 6, 6)
        _stroke(p, styles.TEXT_MUTED, 4.2)
        p.drawLine(QPointF(27, y), QPointF(55 if index != 2 else 46, y))


def _draw_clear(p: QPainter) -> None:
    _stroke(p, styles.TEXT_MUTED, 5.5)
    p.drawLine(QPointF(17, 17), QPointF(47, 47))
    p.drawLine(QPointF(47, 17), QPointF(17, 47))


def _draw_eye(p: QPainter) -> None:
    path = QPainterPath()
    path.moveTo(6, 32)
    path.quadTo(32, 9, 58, 32)
    path.quadTo(32, 55, 6, 32)
    _stroke(p, styles.TEXT, 4.5)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(styles.ACCENT))
    p.drawEllipse(QPointF(32, 32), 8.5, 8.5)
    p.setBrush(QColor(styles.BG))
    p.drawEllipse(QPointF(32, 32), 3.2, 3.2)


def _draw_info(p: QPainter) -> None:
    _stroke(p, styles.ACCENT, 4.8)
    p.drawEllipse(QRectF(8, 8, 48, 48))
    p.setPen(_pen(styles.ACCENT, 5.5))
    p.drawLine(QPointF(32, 29), QPointF(32, 46))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(styles.ACCENT))
    p.drawEllipse(QPointF(32, 19), 3.4, 3.4)


def _draw_sort(p: QPainter) -> None:
    _stroke(p, styles.TEXT_MUTED, 4.2)
    p.drawLine(QPointF(12, 18), QPointF(40, 18))
    p.drawLine(QPointF(12, 32), QPointF(32, 32))
    p.drawLine(QPointF(12, 46), QPointF(24, 46))
    _stroke(p, styles.ACCENT, 4.8)
    p.drawLine(QPointF(48, 14), QPointF(48, 50))
    p.drawPolyline(_poly([(40, 42), (48, 51), (56, 42)]))



def _draw_hex(p: QPainter) -> None:
    """“十六进制”图标：一个带切角的方框，内部是 0/1 风格的字节格。"""
    _stroke(p, styles.ACCENT, 4.4)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(9, 13, 46, 38), 7, 7)
    p.setPen(Qt.PenStyle.NoPen)
    colors = (styles.ACCENT, styles.SUCCESS, styles.WARNING, styles.TEXT_MUTED)
    positions = ((20, 24), (32, 24), (44, 24), (20, 40), (32, 40), (44, 40))
    for index, (x, y) in enumerate(positions):
        p.setBrush(QColor(colors[index % len(colors)]))
        p.drawEllipse(QPointF(x, y), 3.2, 3.2)


def _draw_drives(p: QPainter) -> None:
    """“此电脑”图标：两块叠放的磁盘 + 指示灯。"""
    p.setBrush(QColor(styles.PANEL_ALT))
    _stroke(p, styles.TEXT_MUTED, 3.8)
    p.drawRoundedRect(QRectF(8, 12, 48, 17), 4, 4)
    p.setBrush(QColor(styles.PANEL))
    _stroke(p, styles.TEXT, 4.0)
    p.drawRoundedRect(QRectF(8, 33, 48, 19), 4, 4)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(styles.ACCENT))
    p.drawEllipse(QPointF(46, 42.5), 3.4, 3.4)
    _stroke(p, styles.TEXT_MUTED, 3.0)
    p.drawLine(QPointF(15, 42.5), QPointF(33, 42.5))


_DRAWERS = {
    "back": _draw_back,
    "forward": _draw_forward,
    "up": _draw_up,
    "refresh": _draw_refresh,
    "home": _draw_home,
    "search": _draw_search,
    "folder": _draw_folder,
    "folder_open": _draw_folder_open,
    "new_folder": _draw_new_folder,
    "copy": _draw_copy,
    "cut": _draw_cut,
    "paste": _draw_paste,
    "delete": _draw_delete,
    "rename": _draw_rename,
    "settings": _draw_settings,
    "plugins": _draw_plugins,
    "copy_to": _draw_copy_to_other,
    "move_to": _draw_move_to_other,
    "tasks": _draw_tasks,
    "clear": _draw_clear,
    "eye": _draw_eye,
    "info": _draw_info,
    "sort": _draw_sort,
    "hex": _draw_hex,
    "drives": _draw_drives,
}


@lru_cache(maxsize=None)
def get_icon(name: str) -> QIcon:
    """按名称获取界面图标（带缓存）。未知名称返回空图标。"""
    drawer = _DRAWERS.get(name)
    if drawer is None:
        return QIcon()
    return _render(drawer)


# ---------------------------------------------------------------------------
# 文件类型图标
# ---------------------------------------------------------------------------
_CATEGORY_EXTENSIONS = {
    "text": {".txt", ".md", ".log", ".rtf", ".csv", ".tsv", ".nfo", ".srt"},
    "code": {
        ".py", ".pyw", ".js", ".ts", ".jsx", ".tsx", ".json", ".xml", ".html", ".htm", ".css", ".scss",
        ".c", ".h", ".cpp", ".hpp", ".cs", ".java", ".kt", ".go", ".rs", ".rb", ".php", ".sh", ".bat",
        ".cmd", ".ps1", ".ini", ".cfg", ".conf", ".toml", ".yaml", ".yml", ".sql", ".vue", ".lua",
    },
    "image": {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".svg", ".tif", ".tiff", ".heic", ".psd"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".jar", ".war", ".apk", ".iso", ".cab"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma", ".mid", ".midi", ".opus"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".ts", ".mpg", ".mpeg"},
    "pdf": {".pdf"},
    "exe": {".exe", ".dll", ".msi", ".sys", ".com", ".ocx", ".scr", ".lnk"},
    "db": {".db", ".sqlite", ".sqlite3", ".mdb", ".accdb", ".ldb"},
}

_CATEGORY_COLORS = {
    "text": "#8FB3DE",
    "code": "#4DA3FF",
    "image": "#35D0A0",
    "archive": "#FFB454",
    "audio": "#B79CFF",
    "video": "#FF7FB0",
    "pdf": "#FF6B6B",
    "exe": "#93A4BA",
    "db": "#3FC7C0",
    "default": "#A9B6C9",
}

_EXT_TO_CATEGORY = {ext: cat for cat, exts in _CATEGORY_EXTENSIONS.items() for ext in exts}
_GLYPH_COLOR = "#0E1620"


def file_category(suffix: str) -> str:
    return _EXT_TO_CATEGORY.get((suffix or "").lower(), "default")


def _page_path() -> QPainterPath:
    path = QPainterPath()
    path.moveTo(15, 7)
    path.lineTo(37, 7)
    path.lineTo(52, 22)
    path.lineTo(52, 53)
    path.quadTo(52, 57, 48, 57)
    path.lineTo(17, 57)
    path.quadTo(13, 57, 13, 53)
    path.lineTo(13, 10)
    path.quadTo(13, 7, 15, 7)
    path.closeSubpath()
    return path


def _draw_glyph(p: QPainter, category: str) -> None:
    dark = QColor(_GLYPH_COLOR)
    if category == "text":
        p.setPen(_pen(_GLYPH_COLOR, 3.2))
        p.drawLine(QPointF(20, 33), QPointF(45, 33))
        p.drawLine(QPointF(20, 41), QPointF(45, 41))
        p.drawLine(QPointF(20, 49), QPointF(35, 49))
    elif category == "code":
        p.setPen(_pen(_GLYPH_COLOR, 3.4))
        p.drawPolyline(_poly([(25, 30), (17, 39), (25, 48)]))
        p.drawPolyline(_poly([(39, 30), (47, 39), (39, 48)]))
        p.drawLine(QPointF(35, 28), QPointF(29, 50))
    elif category == "image":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        p.drawEllipse(QPointF(23, 32), 3.6, 3.6)
        p.drawPolygon(_poly([(16, 52), (28, 38), (37, 47), (42, 41), (50, 52)]))
    elif category == "archive":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        for y in (30, 37, 44):
            p.drawRoundedRect(QRectF(20, y, 25, 4.2), 2, 2)
        p.drawRect(QRectF(30, 22, 5, 5))
    elif category == "audio":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        p.drawEllipse(QPointF(23, 46), 5.5, 4.6)
        _stroke(p, _GLYPH_COLOR, 3.4)
        p.drawLine(QPointF(28, 46), QPointF(28, 28))
        p.drawPolyline(_poly([(28, 28), (40, 31), (40, 37)]))
    elif category == "video":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        p.drawPolygon(_poly([(25, 29), (25, 49), (43, 39)]))
    elif category == "pdf":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        p.drawRoundedRect(QRectF(17, 33, 31, 15), 2.5, 2.5)
        p.setPen(QColor("#FFE1E1"))
        font = QFont("Segoe UI", 8)
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(17, 33, 31, 15), Qt.AlignmentFlag.AlignCenter, "PDF")
    elif category == "exe":
        _stroke(p, _GLYPH_COLOR, 3.2)
        p.drawEllipse(QPointF(32, 39), 5.5, 5.5)
        for i in range(6):
            angle = math.radians(i * 60)
            p.drawLine(
                QPointF(32 + 8.5 * math.cos(angle), 39 + 8.5 * math.sin(angle)),
                QPointF(32 + 13 * math.cos(angle), 39 + 13 * math.sin(angle)),
            )
    elif category == "db":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dark)
        p.drawRect(QRectF(18, 31, 28, 14))
        p.drawEllipse(QRectF(18, 26, 28, 11))
        p.drawEllipse(QRectF(18, 39, 28, 11))
        _stroke(p, _GLYPH_COLOR, 2.2)
        p.drawLine(QPointF(18, 38), QPointF(46, 38))
    # default 不画符号


@lru_cache(maxsize=None)
def _file_icon(category: str) -> QIcon:
    color = _CATEGORY_COLORS.get(category, _CATEGORY_COLORS["default"])

    def drawer(p: QPainter) -> None:
        page = _page_path()
        gradient = QLinearGradient(13, 7, 52, 57)
        base = QColor(color)
        gradient.setColorAt(0.0, base.lighter(112))
        gradient.setColorAt(1.0, base.darker(112))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawPath(page)
        # 折角
        fold = QPolygonF([QPointF(37, 7), QPointF(52, 22), QPointF(37, 22)])
        fold_color = base.lighter(135)
        fold_color.setAlpha(235)
        p.setBrush(fold_color)
        p.drawPolygon(fold)
        _stroke(p, base.lighter(150), 1.6)
        p.drawPolyline(_poly([(37, 7), (37, 22), (52, 22)]))
        if category != "default":
            _draw_glyph(p, category)

    return _render(drawer)


def file_icon(path: str | Path | None = None, is_dir: bool = False, is_link: bool = False) -> QIcon:
    """根据文件类型返回图标；文件夹返回文件夹图标。"""
    if is_dir:
        return get_icon("folder")
    suffix = Path(path).suffix if path else ""
    return _file_icon(file_category(suffix))


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """Axxplore 程序图标。

    如果项目里放了 ``assets/icons/axxplore.ico``（用户自定义图标），优先使用它；
    否则使用下方代码绘制的原创矢量图标：两块并排的圆角面板，代表双面板文件管理。
    """
    custom = styles.ASSETS_DIR / "icons" / "axxplore.ico"
    if custom.is_file():
        icon = QIcon(str(custom))
        if not icon.isNull():
            return icon

    def drawer(p: QPainter) -> None:
        bg = QLinearGradient(0, 0, 64, 64)
        bg.setColorAt(0.0, QColor("#243244"))
        bg.setColorAt(1.0, QColor("#12161D"))
        p.setPen(_pen("#3E5A7A", 2.0))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(3, 3, 58, 58), 13, 13)

        # 左面板（强调色）
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(styles.ACCENT))
        p.drawRoundedRect(QRectF(11, 17, 18, 30), 4, 4)
        p.setBrush(QColor("#0A1420"))
        p.drawRoundedRect(QRectF(15, 22, 10, 3), 1.5, 1.5)
        p.drawRoundedRect(QRectF(15, 28.5, 7, 3), 1.5, 1.5)

        # 右面板（浅色描边）
        p.setPen(_pen("#8FB8E8", 1.8))
        p.setBrush(QColor("#2B3646"))
        p.drawRoundedRect(QRectF(35, 17, 18, 30), 4, 4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#9AA7B8"))
        p.drawRoundedRect(QRectF(39, 22, 10, 3), 1.5, 1.5)
        p.setBrush(QColor(styles.SUCCESS))
        p.drawRoundedRect(QRectF(39, 28.5, 7, 3), 1.5, 1.5)

        # 底部的强调色小横条
        p.setBrush(QColor("#35D0A0"))
        p.drawRoundedRect(QRectF(24, 51, 16, 3), 1.5, 1.5)

    return _render(drawer)
