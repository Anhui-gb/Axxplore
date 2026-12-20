"""Axxplore 视觉主题：深蓝灰配色与统一的控件样式表。

配色全部为本项目原创定义，只用于 Axxplore 自身界面。
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtGui import QColor, QFont, QFontDatabase, QPalette

# ---- 调色板 ---------------------------------------------------------------
BG = "#171A20"            # 主背景
PANEL = "#1F242C"         # 面板背景
PANEL_ALT = "#262C36"     # 次级面板 / 菜单 / 表头
PANEL_HOVER = "#2C3441"   # 悬停
PANEL_ACTIVE = "#141920"  # 输入框内凹背景
BORDER = "#343C48"        # 边框
TEXT = "#E8EDF5"          # 主文字
TEXT_MUTED = "#9AA7B8"    # 次要文字
TEXT_DISABLED = "#5B6675"
ACCENT = "#4DA3FF"        # 强调色
ACCENT_HOVER = "#6DB5FF"
ACCENT_PRESSED = "#3A8BE6"
SUCCESS = "#35D0A0"
WARNING = "#FFB454"
ERROR = "#FF6B6B"
SELECTION = "#23405F"     # 选中行背景
SELECTION_INACTIVE = "#2A3442"

COLORS = {
    "bg": BG,
    "panel": PANEL,
    "panel_alt": PANEL_ALT,
    "panel_hover": PANEL_HOVER,
    "panel_active": PANEL_ACTIVE,
    "border": BORDER,
    "text": TEXT,
    "muted": TEXT_MUTED,
    "disabled": TEXT_DISABLED,
    "accent": ACCENT,
    "accent_hover": ACCENT_HOVER,
    "accent_pressed": ACCENT_PRESSED,
    "success": SUCCESS,
    "warning": WARNING,
    "error": ERROR,
    "selection": SELECTION,
    "selection_inactive": SELECTION_INACTIVE,
}

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def _icon_url(name: str) -> str:
    path = (ASSETS_DIR / "icons" / name).as_posix()
    return f"url('{path}')"


# ---- 样式表 ---------------------------------------------------------------
_QSS = """
* { outline: none; }

QMainWindow, QDialog, QMessageBox, QInputDialog { background-color: %(bg)s; color: %(text)s; }
QWidget { color: %(text)s; font-size: 9.5pt; }
QWidget#centralRoot { background-color: %(bg)s; }

QLabel { background: transparent; color: %(text)s; }
QLabel#mutedText { color: %(muted)s; }
QLabel#titleText { font-size: 13pt; font-weight: 600; color: %(text)s; }
QLabel#searchBanner {
    background-color: #223247; color: %(text)s; border: 1px solid #35547A;
    border-radius: 6px; padding: 5px 10px; font-size: 9pt;
}
QLabel#panelBadge {
    background-color: %(panel_alt)s; border: 1px solid %(border)s; border-radius: 5px;
    color: %(muted)s; padding: 2px 8px; font-size: 8.5pt; font-weight: 600;
}

/* ---------- 工具栏 ---------- */
QToolBar { background-color: %(panel)s; border: none; border-bottom: 1px solid %(border)s; padding: 6px 10px; spacing: 2px; }
QToolBar::separator { background-color: %(border)s; width: 1px; margin: 6px 8px; }
QToolButton {
    background-color: transparent; color: %(text)s; border: 1px solid transparent;
    border-radius: 6px; padding: 5px 8px;
}
QToolButton:hover { background-color: %(panel_hover)s; border-color: %(border)s; }
QToolButton:pressed { background-color: %(panel_active)s; }
QToolButton:checked { background-color: rgba(77, 163, 255, 0.18); border-color: %(accent)s; }
QToolButton:disabled { color: %(disabled)s; }
QToolButton#toolbarButton { padding: 6px 11px; }
QToolButton::menu-indicator { image: none; }

/* ---------- 按钮 ---------- */
QPushButton {
    background-color: %(panel_alt)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: 6px; padding: 6px 16px; min-height: 18px;
}
QPushButton:hover { background-color: %(panel_hover)s; border-color: #4A5568; }
QPushButton:pressed { background-color: %(panel_active)s; }
QPushButton:disabled { color: %(disabled)s; border-color: #2A313B; background-color: #1D222A; }
QPushButton:default, QPushButton#primaryButton {
    background-color: %(accent)s; color: #0A1420; border: 1px solid %(accent)s; font-weight: 600;
}
QPushButton:default:hover, QPushButton#primaryButton:hover { background-color: %(accent_hover)s; border-color: %(accent_hover)s; }
QPushButton:default:pressed, QPushButton#primaryButton:pressed { background-color: %(accent_pressed)s; }
QPushButton#dangerButton { background-color: transparent; color: %(error)s; border: 1px solid #6B3A3F; }
QPushButton#dangerButton:hover { background-color: rgba(255, 107, 107, 0.14); border-color: %(error)s; }
QPushButton#flatButton { background-color: transparent; border: 1px solid transparent; padding: 4px 8px; }
QPushButton#flatButton:hover { background-color: %(panel_hover)s; }

/* ---------- 输入框 ---------- */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: %(panel_active)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: 6px; padding: 5px 9px; selection-background-color: %(accent)s;
    selection-color: #0A1420;
}
QLineEdit:hover, QComboBox:hover { border-color: #465162; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid %(accent)s; }
QLineEdit:disabled, QComboBox:disabled { color: %(disabled)s; background-color: %(panel)s; }
QLineEdit#pathEdit { font-weight: 600; padding: 6px 10px; font-size: 10pt; }
QLineEdit#searchEdit { padding: 5px 10px; }
QLineEdit#searchEdit:focus { border-color: %(accent)s; background-color: #16202C; }
QComboBox { padding-right: 24px; }
QComboBox QAbstractItemView {
    background-color: %(panel_alt)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: 6px; outline: 0; padding: 4px; selection-background-color: %(selection)s;
    selection-color: %(text)s;
}

/* ---------- 文件列表 ---------- */
QTreeView, QTableView, QTableWidget, QListWidget {
    background-color: %(panel)s; alternate-background-color: #222831; color: %(text)s;
    border: 1px solid %(border)s; border-radius: 8px; outline: 0;
    selection-background-color: %(selection)s; selection-color: #FFFFFF;
}
QTreeView#fileTree, QListWidget#taskList { padding: 2px; }
QTreeView::item { padding: 4px 6px; border: none; }
QTreeView::item:hover { background-color: %(panel_hover)s; }
QTreeView::item:selected { background-color: %(selection)s; color: #FFFFFF; }
QTreeView::item:selected:!active { background-color: %(selection_inactive)s; }
QTreeView::indicator { width: 14px; height: 14px; }
QListWidget::item { padding: 6px 8px; border-radius: 5px; }
QListWidget::item:hover { background-color: %(panel_hover)s; }
QListWidget::item:selected { background-color: %(selection)s; }

QHeaderView { background-color: transparent; border: none; }
QHeaderView::section {
    background-color: %(panel_alt)s; color: %(muted)s; border: none;
    border-right: 1px solid %(border)s; border-bottom: 1px solid %(border)s;
    padding: 6px 10px; font-weight: 600;
}
QHeaderView::section:hover { color: %(text)s; background-color: #2B323D; }
QHeaderView::section:last { border-right: none; }
QHeaderView::section:pressed { background-color: %(panel_hover)s; }

/* ---------- 右键菜单 ---------- */
QMenu {
    background-color: %(panel_alt)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: 8px; padding: 6px;
}
QMenu::item { background-color: transparent; padding: 6px 28px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background-color: #2F4059; color: #FFFFFF; }
QMenu::item:disabled { color: %(disabled)s; }
QMenu::separator { height: 1px; background-color: %(border)s; margin: 5px 8px; }
QMenu::icon { padding-left: 8px; }
QMenu::right-arrow { width: 10px; height: 10px; }

/* ---------- 滚动条 ---------- */
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: #3B4555; min-height: 28px; border-radius: 4px; margin: 0 2px; }
QScrollBar::handle:vertical:hover { background: #4D5A6E; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: #3B4555; min-width: 28px; border-radius: 4px; margin: 2px 0; }
QScrollBar::handle:horizontal:hover { background: #4D5A6E; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------- 状态栏 ---------- */
QStatusBar { background-color: %(panel)s; border-top: 1px solid %(border)s; color: %(muted)s; min-height: 28px; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: %(muted)s; padding: 0 10px; background: transparent; }
QStatusBar QLabel#statusPrimary { color: %(text)s; font-weight: 600; }
QStatusBar QLabel#statusSuccess { color: %(success)s; }
QStatusBar QLabel#statusError { color: %(error)s; }
QStatusBar QPushButton { padding: 2px 10px; min-height: 16px; font-size: 8.5pt; }

/* ---------- 进度条 ---------- */
QProgressBar {
    background-color: %(panel_active)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: 6px; text-align: center; min-height: 14px; max-height: 14px; font-size: 8pt;
}
QProgressBar::chunk { background-color: %(accent)s; border-radius: 5px; }
QProgressBar#taskBar { min-height: 8px; max-height: 8px; text-align: center; }

/* ---------- 分隔条 ---------- */
QSplitter::handle { background-color: %(bg)s; }
QSplitter::handle:horizontal { width: 8px; }
QSplitter::handle:hover { background-color: %(border)s; }

/* ---------- 标签页 ---------- */
QTabWidget::pane { background-color: %(panel)s; border: 1px solid %(border)s; border-radius: 0 0 8px 8px; top: -1px; }
QTabBar::tab {
    background-color: transparent; color: %(muted)s; padding: 7px 16px; margin-right: 2px;
    border: 1px solid transparent; border-bottom: 2px solid transparent; border-top-left-radius: 6px; border-top-right-radius: 6px;
}
QTabBar::tab:hover { color: %(text)s; background-color: %(panel_alt)s; }
QTabBar::tab:selected { color: %(text)s; background-color: %(panel)s; border-color: %(border)s; border-bottom: 2px solid %(accent)s; }

/* ---------- 侧边栏 / 停靠面板 ---------- */
QDockWidget { color: %(text)s; font-weight: 600; }
QDockWidget::title { background-color: %(panel_alt)s; border: 1px solid %(border)s; padding: 6px 10px; text-align: left; }

/* ---------- 复选框 / 单选框 ---------- */
QCheckBox, QRadioButton { color: %(text)s; spacing: 8px; background: transparent; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; }
QCheckBox::indicator { border: 1px solid #4A5568; border-radius: 4px; background-color: %(panel_active)s; }
QCheckBox::indicator:hover { border-color: %(accent)s; }
QCheckBox::indicator:checked { background-color: %(accent)s; border-color: %(accent)s; image: %(chevron)s; }

/* ---------- 提示 / 其它 ---------- */
QToolTip { background-color: #0E1218; color: %(text)s; border: 1px solid %(border)s; padding: 4px 7px; }
QMessageBox QLabel { color: %(text)s; min-width: 260px; }
QMessageBox QPushButton { min-width: 84px; }
QInputDialog QLineEdit { min-width: 280px; }
QTextBrowser, QPlainTextEdit, QTextEdit {
    background-color: %(panel)s; color: %(text)s; border: 1px solid %(border)s; border-radius: 8px;
    selection-background-color: %(accent)s; selection-color: #0A1420;
}
QFrame#card { background-color: %(panel)s; border: 1px solid %(border)s; border-radius: 8px; }
QFrame#hLine { background-color: %(border)s; max-height: 1px; min-height: 1px; border: none; }
"""


def build_stylesheet() -> str:
    values = dict(COLORS)
    values["chevron"] = _icon_url("check.svg")
    return _QSS % values


def build_palette() -> QPalette:
    """Fusion 风格依赖 QPalette 绘制原生箭头、光标等细节。"""
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor(PANEL_ACTIVE))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(PANEL_ALT))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#0A1420"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#0E1218"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_DISABLED))
    palette.setColor(QPalette.ColorRole.Mid, QColor(BORDER))
    palette.setColor(QPalette.ColorRole.Dark, QColor("#10141A"))
    palette.setColor(QPalette.ColorRole.Light, QColor("#3D4757"))
    for group in (QPalette.ColorGroup.Disabled,):
        palette.setColor(group, QPalette.ColorRole.WindowText, QColor(TEXT_DISABLED))
        palette.setColor(group, QPalette.ColorRole.Text, QColor(TEXT_DISABLED))
        palette.setColor(group, QPalette.ColorRole.ButtonText, QColor(TEXT_DISABLED))
    return palette


def preferred_font_family() -> str:
    """优先使用适合中文界面的字体。"""
    available = set(QFontDatabase.families())
    for family in ("Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei"):
        if family in available:
            return family
    return ""


def apply_theme(app) -> None:
    """把深色主题应用到整个 QApplication（高 DPI 由 Qt6 默认开启）。"""
    app.setStyle("Fusion")
    app.setPalette(build_palette())
    family = preferred_font_family()
    if family:
        font = QFont(family, 10)
        app.setFont(font)
    app.setStyleSheet(build_stylesheet())
