"""单侧文件面板：路径栏、导航按钮、搜索、排序、文件列表、右键菜单与拖拽。"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QAbstractTableModel, QEvent, QMimeData, QModelIndex, QPoint, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDrag, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QStyle,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from core.config_manager import SORT_FIELDS, SORT_LABELS
from core.file_operations import FileEntry, list_directory, search_files
from core.path_utils import format_time, human_size, is_subpath, normalize_path, natural_sort_key
from ui import icons
from ui.drives_view import DrivesView

COLUMN_FIELDS = ("name", "size", "type", "modified")
HEADERS = ("名称", "大小", "类型", "修改时间")
COLUMN_WIDTHS = (0, 92, 118, 148)  # 第一列自适应，其余固定宽度


# ---------------------------------------------------------------------------
# 表格模型
# ---------------------------------------------------------------------------
class FileTableModel(QAbstractTableModel):
    """把 FileEntry 列表映射为四列表格：名称、大小、类型、修改时间。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._all: list[FileEntry] = []
        self._rows: list[FileEntry] = []
        self._sort_by = "name"
        self._sort_desc = False

    # -- 数据装载 -----------------------------------------------------------
    def set_entries(self, entries: list[FileEntry]) -> None:
        self._all = list(entries)
        self._apply_sort()

    def entries(self) -> list[FileEntry]:
        return list(self._rows)

    def entry_at(self, row: int) -> FileEntry | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def row_of(self, path: Path) -> int:
        for row, entry in enumerate(self._rows):
            if entry.path == path:
                return row
        return -1

    # -- 排序 ---------------------------------------------------------------
    def set_sort(self, field: str, desc: bool) -> None:
        if field not in COLUMN_FIELDS:
            field = "name"
        self._sort_by = field
        self._sort_desc = bool(desc)
        self._apply_sort()

    def sort_state(self) -> tuple[str, bool]:
        return self._sort_by, self._sort_desc

    def _apply_sort(self) -> None:
        self.beginResetModel()
        self._rows = self._sorted(self._all)
        self.endResetModel()

    def _sorted(self, entries: list[FileEntry]) -> list[FileEntry]:
        field, desc = self._sort_by, self._sort_desc

        def key(entry: FileEntry):
            name_key = natural_sort_key(entry.name.casefold())
            if field == "size":
                return (entry.size, name_key)
            if field == "type":
                return (entry.type_name.casefold(), name_key)
            if field == "modified":
                return (entry.modified, name_key)
            return (name_key,)

        dirs = [e for e in entries if e.is_dir]
        files = [e for e in entries if not e.is_dir]
        # 文件夹始终排在文件前面，升降序只作用于各自分组内部
        return sorted(dirs, key=key, reverse=desc) + sorted(files, key=key, reverse=desc)

    # -- Qt 模型接口 --------------------------------------------------------
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(HEADERS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return HEADERS[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                if section == 1:
                    return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        entry = self.entry_at(index.row())
        if entry is None:
            return None
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return entry.name
            if column == 1:
                return "" if entry.is_dir else human_size(entry.size)
            if column == 2:
                return entry.type_name
            if column == 3:
                return format_time(entry.modified)
        elif role == Qt.ItemDataRole.DecorationRole and column == 0:
            return icons.file_icon(entry.path, entry.is_dir, entry.is_symlink)
        elif role == Qt.ItemDataRole.ToolTipRole:
            return str(entry.path)
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            if column == 1:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        elif role == Qt.ItemDataRole.ForegroundRole and entry.is_hidden:
            from PyQt6.QtGui import QColor

            return QColor("#9AA7B8")
        return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled

    def mimeTypes(self) -> list[str]:
        return ["text/uri-list"]

    def mimeData(self, indexes) -> QMimeData:
        mime = QMimeData()
        urls: list[QUrl] = []
        seen: set[int] = set()
        for index in indexes:
            if index.column() != 0 or index.row() in seen:
                continue
            seen.add(index.row())
            entry = self.entry_at(index.row())
            if entry is not None:
                urls.append(QUrl.fromLocalFile(str(entry.path)))
        mime.setUrls(urls)
        return mime


# ---------------------------------------------------------------------------
# 支持拖放的树视图
# ---------------------------------------------------------------------------
class FileTreeView(QTreeView):
    """文件列表视图：把内部拖拽解释为“移动”，把系统拖入解释为“复制”。"""

    def __init__(self, panel: "FilePanel"):
        super().__init__(panel)
        self.panel = panel
        self.setObjectName("fileTree")
        self.setRootIsDecorated(False)
        self.setItemsExpandable(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setIconSize(QSize(20, 20))
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.configure_header()

    def configure_header(self) -> None:
        """配置表头列宽与排序指示。``setModel`` 会重置表头，所以设好模型后需要再调用一次。"""
        header = self.header()
        header.setSectionsClickable(True)
        header.setHighlightSections(False)
        header.setSortIndicatorShown(True)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, len(HEADERS)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(column, COLUMN_WIDTHS[column])

    # -- 键盘 ---------------------------------------------------------------
    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.panel.open_selected()
            return
        if key == Qt.Key.Key_Backspace:
            self.panel.handle_back()
            return
        if key == Qt.Key.Key_Escape:
            self.panel.handle_escape()
            return
        super().keyPressEvent(event)

    # -- 拖拽源 -------------------------------------------------------------
    def startDrag(self, supportedActions) -> None:  # noqa: N802
        indexes = [i for i in self.selectedIndexes() if i.column() == 0]
        if not indexes:
            return
        mime = self.model().mimeData(indexes)
        if mime is None or not mime.hasUrls():
            return
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, Qt.DropAction.MoveAction)

    # -- 拖拽目标 -----------------------------------------------------------
    @staticmethod
    def _local_paths(mime: QMimeData) -> list[Path]:
        paths: list[Path] = []
        for url in mime.urls():
            if url.isLocalFile():
                local = url.toLocalFile()
                if local:
                    paths.append(Path(local))
        return paths

    def _validate_drop(self, event) -> tuple[list[Path], Path | None, bool]:
        """返回 (拖入的路径, 目标目录, 是否内部移动)。不合法时目标目录为 None。"""
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            return [], None, False
        paths = self._local_paths(mime)
        if not paths:
            return [], None, False
        internal = isinstance(event.source(), FileTreeView)
        index = self.indexAt(event.position().toPoint())
        target = self.panel.drop_target(index)
        if target is None:
            return paths, None, internal
        for path in paths:
            if not path.exists():
                return paths, None, internal
            if internal:
                # 同一目录内拖拽、或把文件夹拖进自身/子文件夹都没有意义
                if path.parent == target or (path.is_dir() and is_subpath(target, path)):
                    return paths, None, internal
        return paths, target, internal

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        paths, target, internal = self._validate_drop(event)
        if target is not None and paths:
            event.setDropAction(Qt.DropAction.MoveAction if internal else Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        paths, target, internal = self._validate_drop(event)
        if target is not None and paths:
            event.setDropAction(Qt.DropAction.MoveAction if internal else Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths, target, internal = self._validate_drop(event)
        if target is None or not paths:
            event.ignore()
            return
        event.setDropAction(Qt.DropAction.MoveAction if internal else Qt.DropAction.CopyAction)
        event.accept()
        self.panel.dropRequested.emit([str(p) for p in paths], str(target), internal)


# ---------------------------------------------------------------------------
# 面板
# ---------------------------------------------------------------------------
class FilePanel(QWidget):
    """一个完整的文件面板。"""

    directoryChanged = pyqtSignal(str)
    contentsChanged = pyqtSignal()
    selectionChanged = pyqtSignal()
    activated = pyqtSignal()
    errorOccurred = pyqtSignal(str)
    openFileRequested = pyqtSignal(str)
    openWithRequested = pyqtSignal(str, str)  # 路径, 打开方式 id（"__os__" 表示系统默认）
    copyRequested = pyqtSignal()
    cutRequested = pyqtSignal()
    pasteRequested = pyqtSignal()
    deleteRequested = pyqtSignal()
    renameRequested = pyqtSignal()
    newFolderRequested = pyqtSignal()
    copyPathRequested = pyqtSignal()
    copyToOtherRequested = pyqtSignal(bool)  # True 表示移动
    refreshRequested = pyqtSignal()
    dropRequested = pyqtSignal(list, str, bool)  # 路径列表, 目标目录, 是否移动
    sortChanged = pyqtSignal(str, bool)
    contextMenuAboutToShow = pyqtSignal(object, object)  # QMenu, list[FileEntry]

    def __init__(self, tasks, side_label: str = "面板", sort_by: str = "name", sort_desc: bool = False,
                 show_hidden: bool = False, parent=None):
        super().__init__(parent)
        self.tasks = tasks
        self.side_label = side_label
        self._current_path: Path = Path.home()
        self._history: list[Path] = []
        self._history_index: int = -1
        self._show_hidden = bool(show_hidden)
        self._sort_by = sort_by if sort_by in SORT_FIELDS else "name"
        self._sort_desc = bool(sort_desc)
        self._load_token = 0
        self._search_active = False
        self._search_root: Path | None = None
        self._search_keyword = ""
        self._search_token = 0
        self._search_task_id: str | None = None
        self._open_handlers: Callable[[str], list[tuple[str, str]]] | None = None
        self._clipboard_provider: Callable[[], tuple[str, list[str]]] | None = None
        self._last_error = ""
        self._pending_select: Path | None = None
        # 视图模式："files" 普通文件列表，"drives" 此电脑（磁盘总览）
        self._mode = "files"
        self._path_placeholder = "输入文件夹路径后按回车跳转，例如 C:\\Users"
        self._drives_placeholder = "此电脑 — 点击下方磁盘进入，也可直接输入路径"

        self._build_ui()
        self._connect_signals()
        self.apply_sort(self._sort_by, self._sort_desc, notify=False)
        self._update_nav_buttons()

    # ------------------------------------------------------------------
    # 界面搭建
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(8)

        # 第一行：面板标记 + 路径栏 + 搜索框
        top = QHBoxLayout()
        top.setSpacing(8)
        self.badge = QLabel(self.side_label)
        self.badge.setObjectName("panelBadge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.badge)

        self.path_edit = QLineEdit()
        self.path_edit.setObjectName("pathEdit")
        self.path_edit.setPlaceholderText(self._path_placeholder)
        self.path_edit.setClearButtonEnabled(False)
        self.path_edit.setMinimumHeight(32)
        top.addWidget(self.path_edit, 1)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchEdit")
        self.search_edit.setPlaceholderText("搜索当前文件夹（Ctrl+F）")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(230)
        self.search_edit.setMinimumHeight(32)
        self.search_action = self.search_edit.addAction(icons.get_icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.search_action.setToolTip("开始搜索")
        top.addWidget(self.search_edit)
        root.addLayout(top)

        # 第二行：导航按钮 + 排序
        nav = QHBoxLayout()
        nav.setSpacing(4)
        self.drives_button = self._nav_button("drives", "此电脑（列出所有磁盘分区）")
        self.back_button = self._nav_button("back", "后退 (Alt+←)")
        self.forward_button = self._nav_button("forward", "前进 (Alt+→)")
        self.up_button = self._nav_button("up", "上级目录 (Backspace)")
        self.refresh_button = self._nav_button("refresh", "刷新 (F5)")
        self.home_button = self._nav_button("home", "主文件夹")
        for button in (
            self.drives_button,
            self.back_button,
            self.forward_button,
            self.up_button,
            self.refresh_button,
            self.home_button,
        ):
            nav.addWidget(button)
        nav.addStretch(1)

        self.sort_indicator = QLabel("排序")
        self.sort_indicator.setObjectName("mutedText")
        nav.addWidget(self.sort_indicator)
        self.sort_combo = QComboBox()
        self.sort_combo.setToolTip("选择排序字段")
        for field in SORT_FIELDS:
            self.sort_combo.addItem(SORT_LABELS[field], field)
        self.sort_combo.setFixedWidth(104)
        nav.addWidget(self.sort_combo)
        self.order_button = QToolButton()
        self.order_button.setObjectName("panelTool")
        self.order_button.setToolTip("切换升序 / 降序")
        self.order_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.order_button.setFixedHeight(28)
        nav.addWidget(self.order_button)
        root.addLayout(nav)

        # 第三行：搜索状态横幅（默认隐藏）
        self.banner = QWidget()
        banner_layout = QHBoxLayout(self.banner)
        banner_layout.setContentsMargins(0, 0, 0, 0)
        banner_layout.setSpacing(6)
        self.banner_label = QLabel("")
        self.banner_label.setObjectName("searchBanner")
        self.banner_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        banner_layout.addWidget(self.banner_label, 1)
        self.banner_clear_button = QPushButton("清除搜索")
        self.banner_clear_button.setObjectName("flatButton")
        self.banner_clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        banner_layout.addWidget(self.banner_clear_button)
        self.banner.setVisible(False)
        root.addWidget(self.banner)

        # 文件列表 / 此电脑 两种视图共用同一块区域
        self.model = FileTableModel(self)
        self.view = FileTreeView(self)
        self.view.setModel(self.model)
        self.view.configure_header()
        self.drives_view = DrivesView(self)
        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.view)
        self.stack.addWidget(self.drives_view)
        self.stack.setCurrentWidget(self.view)
        root.addWidget(self.stack, 1)

        self.setMinimumWidth(420)

    def _nav_button(self, icon_name: str, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setObjectName("panelTool")
        button.setIcon(icons.get_icon(icon_name))
        button.setIconSize(QSize(18, 18))
        button.setToolTip(tooltip)
        button.setAutoRaise(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedSize(30, 28)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def _connect_signals(self) -> None:
        self.path_edit.returnPressed.connect(self._navigate_from_text)
        self.search_edit.returnPressed.connect(self.start_search)
        self.search_edit.textChanged.connect(self._on_search_text_changed)
        self.search_action.triggered.connect(self.start_search)
        self.back_button.clicked.connect(self.go_back)
        self.forward_button.clicked.connect(self.go_forward)
        self.up_button.clicked.connect(self.go_up)
        self.refresh_button.clicked.connect(self.refresh)
        self.home_button.clicked.connect(self.go_home)
        self.drives_button.clicked.connect(self.show_drives)
        self.drives_view.driveActivated.connect(self._open_drive)
        self.sort_combo.currentIndexChanged.connect(self._on_sort_combo_changed)
        self.order_button.clicked.connect(self._toggle_order)
        self.banner_clear_button.clicked.connect(self.clear_search)

        self.view.doubleClicked.connect(self._on_double_clicked)
        self.view.header().sectionClicked.connect(self._on_header_clicked)
        self.view.customContextMenuRequested.connect(self._show_context_menu)
        self.view.selectionModel().selectionChanged.connect(self._on_selection_changed)

        # 面板内的快捷键只作用于文件列表，避免和输入框的 Ctrl+C / Ctrl+V 冲突
        shortcuts = (
            ("Ctrl+C", self.copyRequested.emit),
            ("Ctrl+X", self.cutRequested.emit),
            ("Ctrl+V", self.pasteRequested.emit),
            ("Delete", self.deleteRequested.emit),
            ("F2", self.renameRequested.emit),
            ("Ctrl+A", self.view.selectAll),
        )
        for key, callback in shortcuts:
            shortcut = QShortcut(QKeySequence(key), self.view)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)

        for widget in (self.view, self.view.viewport(), self.path_edit, self.search_edit):
            widget.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.MouseButtonPress):
            self.activated.emit()
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------------
    # 外部注入的回调
    # ------------------------------------------------------------------
    def set_open_handlers_provider(self, provider: Callable[[str], list[tuple[str, str]]]) -> None:
        self._open_handlers = provider

    def set_clipboard_provider(self, provider: Callable[[], tuple[str, list[str]]]) -> None:
        self._clipboard_provider = provider

    # ------------------------------------------------------------------
    # 视图模式：文件列表 / 此电脑
    # ------------------------------------------------------------------
    def is_drives_mode(self) -> bool:
        return self._mode == "drives"

    def show_drives(self, emit_signal: bool = True) -> None:
        """切换到「此电脑」：列出所有磁盘分区，未选择磁盘时不显示文件列表。"""
        if self._search_active:
            self._leave_search_state()
        self._mode = "drives"
        self.stack.setCurrentWidget(self.drives_view)
        self.path_edit.clear()
        self.path_edit.setPlaceholderText(self._drives_placeholder)
        self.path_edit.setToolTip("此电脑：点击磁盘进入，或直接输入路径后回车")
        self.sort_combo.setEnabled(False)
        self.order_button.setEnabled(False)
        self.drives_view.refresh()
        self._update_nav_buttons()
        if emit_signal:
            self.contentsChanged.emit()
            self.selectionChanged.emit()

    def _enter_files_mode(self) -> None:
        if self._mode == "files":
            return
        self._mode = "files"
        self.stack.setCurrentWidget(self.view)
        self.path_edit.setPlaceholderText(self._path_placeholder)
        self.sort_combo.setEnabled(True)
        self.order_button.setEnabled(True)

    def _open_drive(self, path: str) -> None:
        self.set_path(path)

    # ------------------------------------------------------------------
    # 路径与导航
    # ------------------------------------------------------------------
    def current_path(self) -> Path:
        return self._current_path

    def set_path(self, path: str | Path, add_history: bool = True, emit_signal: bool = True) -> bool:
        """切换到指定目录。目录不存在或不是文件夹时返回 False 并发出中文错误。"""
        try:
            target = normalize_path(path)
        except (OSError, ValueError) as exc:
            self.errorOccurred.emit(f"路径无效：{path}（{exc}）")
            self._restore_path_text()
            return False
        try:
            if not target.exists():
                self.errorOccurred.emit(f"路径不存在：{target}")
                self._restore_path_text()
                return False
            if not target.is_dir():
                self.errorOccurred.emit(f"目标不是文件夹：{target}")
                self._restore_path_text()
                return False
        except OSError as exc:
            self.errorOccurred.emit(f"无法访问：{target}（{exc}）")
            self._restore_path_text()
            return False

        self._leave_search_state()
        self._enter_files_mode()
        if add_history:
            if self._history and self._history[self._history_index] == target:
                pass
            else:
                self._history = self._history[: self._history_index + 1]
                self._history.append(target)
                self._history_index = len(self._history) - 1
        elif not self._history:
            self._history = [target]
            self._history_index = 0
        self._current_path = target
        self.path_edit.setText(str(target))
        self.path_edit.setCursorPosition(0)
        self.path_edit.setToolTip(str(target))
        self._update_nav_buttons()
        if emit_signal:
            self.directoryChanged.emit(str(target))
        self.refresh()
        return True

    def _restore_path_text(self) -> None:
        if self._mode == "drives":
            self.path_edit.clear()
            return
        self.path_edit.setText(str(self._current_path))

    def _navigate_from_text(self) -> None:
        text = self.path_edit.text().strip().strip('"')
        if not text:
            self._restore_path_text()
            return
        # 支持只输入盘符，例如 "D:" → "D:\"
        if len(text) == 2 and text[1] == ":":
            text += "\\"
        if not self.set_path(text):
            self.path_edit.setFocus()

    def go_back(self) -> None:
        if self._history_index > 0:
            self._history_index -= 1
            self._navigate_to_history(self._history[self._history_index])

    def go_forward(self) -> None:
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            self._navigate_to_history(self._history[self._history_index])

    def _navigate_to_history(self, target: Path) -> None:
        if not target.is_dir():
            self.errorOccurred.emit(f"路径不存在：{target}")
            # 从历史记录中剔除已失效的目录
            self._history.pop(self._history_index)
            if self._history_index >= len(self._history):
                self._history_index = len(self._history) - 1
            self._update_nav_buttons()
            return
        self._leave_search_state()
        self._enter_files_mode()
        self._current_path = target
        self.path_edit.setText(str(target))
        self.path_edit.setCursorPosition(0)
        self._update_nav_buttons()
        self.directoryChanged.emit(str(target))
        self.refresh()

    def go_up(self) -> None:
        parent = self._current_path.parent
        if parent != self._current_path:
            self.set_path(parent)

    def go_home(self) -> None:
        self.set_path(Path.home())

    def handle_back(self) -> None:
        if self._search_active:
            self.clear_search()
        elif self._mode == "drives":
            if self.back_button.isEnabled():
                self.go_back()
        else:
            self.go_up()

    def handle_escape(self) -> None:
        if self._search_active:
            self.clear_search()

    def _update_nav_buttons(self) -> None:
        has_back = self._history_index > 0
        has_forward = self._history_index < len(self._history) - 1
        self.back_button.setEnabled(has_back)
        self.forward_button.setEnabled(has_forward)
        if self._mode == "drives":
            self.up_button.setEnabled(False)
            return
        self.up_button.setEnabled(self._current_path.parent != self._current_path)

    # ------------------------------------------------------------------
    # 目录加载（后台线程）
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        if self._mode == "drives":
            self.drives_view.refresh()
            self._update_nav_buttons()
            self.contentsChanged.emit()
            self.selectionChanged.emit()
            return
        if self._search_active:
            self._run_search(self._search_root or self._current_path, self._search_keyword)
        else:
            self._load_directory()

    def _load_directory(self) -> None:
        if self._mode == "drives":
            return
        path = self._current_path
        show_hidden = self._show_hidden
        self._load_token += 1
        token = self._load_token

        def job(progress, cancel):
            if cancel.is_set():
                return []
            return list_directory(path, show_hidden=show_hidden)

        def finished(task, ok) -> None:
            if token != self._load_token:
                return  # 用户已经切换到别的位置，丢弃过期结果
            if ok:
                self._last_error = ""
                self.model.set_entries(task.result or [])
                if self._pending_select is not None:
                    pending, self._pending_select = self._pending_select, None
                    self.select_path(pending)
            else:
                self._last_error = task.error
                self.model.set_entries([])
                self.errorOccurred.emit(f"无法打开文件夹：{task.error}")
            self._update_nav_buttons()
            self.contentsChanged.emit()
            self.selectionChanged.emit()

        self.tasks.submit(f"读取文件夹 · {path.name or str(path)}", job, silent=True, on_finished=finished)

    # ------------------------------------------------------------------
    # 搜索（后台线程）
    # ------------------------------------------------------------------
    def focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def start_search(self) -> None:
        keyword = self.search_edit.text().strip()
        if not keyword:
            if self._search_active:
                self.clear_search()
            return
        if self._mode == "drives":
            self.errorOccurred.emit("此电脑视图不支持搜索，请先进入一个磁盘。")
            return
        self._run_search(self._current_path, keyword)

    def _run_search(self, root: Path, keyword: str) -> None:
        if self._search_task_id:
            self.tasks.cancel(self._search_task_id)
        self._search_active = True
        self._search_root = root
        self._search_keyword = keyword
        self._search_token += 1
        token = self._search_token
        show_hidden = self._show_hidden
        self._set_banner(f"正在搜索 “{keyword}” …")
        self.banner.setVisible(True)
        self.contentsChanged.emit()

        def job(progress, cancel):
            return search_files(
                root, keyword, recursive=True, include_hidden=show_hidden, progress=progress, cancel=cancel
            )

        def finished(task, ok) -> None:
            if token != self._search_token:
                return
            self._search_task_id = None
            if task.status == "cancelled":
                # 被取消（例如用户又输入了新的关键字）：由新的搜索接管界面
                return
            if not ok:
                self._set_banner(f"搜索失败：{task.error}")
                self.contentsChanged.emit()
                return
            result = task.result
            entries = result.entries if result is not None else []
            self.model.set_entries(entries)
            note = ""
            if result is not None and result.truncated:
                note = f"（结果较多，仅显示前 {len(entries)} 项，请输入更精确的关键字）"
            self._set_banner(
                f"在 “{result.root}” 中搜索 “{keyword}”：共找到 {len(entries)} 项，已扫描 {result.scanned} 项{note}"
            )
            self.banner.setVisible(True)
            self.contentsChanged.emit()
            self.selectionChanged.emit()

        self._search_task_id = self.tasks.submit(f"搜索 “{keyword}”", job, silent=False, on_finished=finished)

    def clear_search(self) -> None:
        self._pending_select = None
        if self._search_task_id:
            self.tasks.cancel(self._search_task_id)
            self._search_task_id = None
        self._search_active = False
        self._search_root = None
        self._search_keyword = ""
        self._search_token += 1
        self.banner.setVisible(False)
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)
        self._load_directory()

    def _leave_search_state(self) -> None:
        """离开当前目录（导航）时静默退出搜索状态。"""
        if self._search_task_id:
            self.tasks.cancel(self._search_task_id)
            self._search_task_id = None
        self._search_active = False
        self._search_root = None
        self._search_keyword = ""
        self._search_token += 1
        self.banner.setVisible(False)
        self.search_edit.blockSignals(True)
        self.search_edit.clear()
        self.search_edit.blockSignals(False)

    def _set_banner(self, text: str) -> None:
        self.banner_label.setText(text)
        self.banner_label.setToolTip(text)

    def _on_search_text_changed(self, text: str) -> None:
        if not text.strip() and self._search_active:
            self.clear_search()

    def is_searching(self) -> bool:
        return self._search_active

    # ------------------------------------------------------------------
    # 排序
    # ------------------------------------------------------------------
    def sort_state(self) -> tuple[str, bool]:
        return self._sort_by, self._sort_desc

    def apply_sort(self, field: str, desc: bool, notify: bool = True) -> None:
        if field not in SORT_FIELDS:
            field = "name"
        self._sort_by, self._sort_desc = field, bool(desc)
        self.model.set_sort(self._sort_by, self._sort_desc)
        self.sort_combo.blockSignals(True)
        self.sort_combo.setCurrentIndex(SORT_FIELDS.index(self._sort_by))
        self.sort_combo.blockSignals(False)
        self.order_button.setText("↑ 升序" if not self._sort_desc else "↓ 降序")
        column = COLUMN_FIELDS.index(self._sort_by)
        order = Qt.SortOrder.DescendingOrder if self._sort_desc else Qt.SortOrder.AscendingOrder
        self.view.header().setSortIndicator(column, order)
        if notify:
            self.sortChanged.emit(self._sort_by, self._sort_desc)

    def _on_sort_combo_changed(self, _index: int) -> None:
        field = self.sort_combo.currentData()
        if field:
            self.apply_sort(field, self._sort_desc)

    def _toggle_order(self) -> None:
        self.apply_sort(self._sort_by, not self._sort_desc)

    def _on_header_clicked(self, column: int) -> None:
        if not (0 <= column < len(COLUMN_FIELDS)):
            return
        field = COLUMN_FIELDS[column]
        if field == self._sort_by:
            self.apply_sort(field, not self._sort_desc)
        else:
            self.apply_sort(field, False)

    # ------------------------------------------------------------------
    # 隐藏文件
    # ------------------------------------------------------------------
    def set_show_hidden(self, show: bool) -> None:
        if self._show_hidden == show:
            return
        self._show_hidden = show
        self.refresh()

    def show_hidden(self) -> bool:
        return self._show_hidden

    # ------------------------------------------------------------------
    # 选择与打开
    # ------------------------------------------------------------------
    def selected_entries(self) -> list[FileEntry]:
        if self._mode == "drives":
            return []
        selection = self.view.selectionModel()
        if selection is None:
            return []
        rows = sorted({index.row() for index in selection.selectedRows(0)})
        return [entry for entry in (self.model.entry_at(row) for row in rows) if entry is not None]

    def selected_paths(self) -> list[Path]:
        return [entry.path for entry in self.selected_entries()]

    def select_path(self, path: str | Path) -> bool:
        row = self.model.row_of(Path(path))
        if row < 0:
            return False
        index = self.model.index(row, 0)
        self.view.setCurrentIndex(index)
        self.view.scrollTo(index)
        return True

    def select_after_refresh(self, path: str | Path) -> None:
        """刷新后自动选中指定路径（新建、重命名后使用）。"""
        self._pending_select = Path(path)
        self.refresh()

    def _on_selection_changed(self, *_args) -> None:
        self.selectionChanged.emit()

    def _on_double_clicked(self, index: QModelIndex) -> None:
        entry = self.model.entry_at(index.row())
        if entry is not None:
            self.open_entry(entry)

    def open_entry(self, entry: FileEntry) -> None:
        if entry.is_dir:
            self.set_path(entry.path)
        else:
            self.openFileRequested.emit(str(entry.path))

    def open_selected(self) -> None:
        entries = self.selected_entries()
        if entries:
            self.open_entry(entries[0])

    def open_containing_folder(self) -> None:
        """在搜索结果中打开当前项目所在的文件夹。"""
        entries = self.selected_entries()
        if not entries:
            return
        parent = entries[0].path.parent
        self.set_path(parent)
        self.select_path(entries[0].path)

    # ------------------------------------------------------------------
    # 拖放目标
    # ------------------------------------------------------------------
    def drop_target(self, index: QModelIndex) -> Path | None:
        """根据拖放位置计算目标目录：文件夹取自身，文件取其所在目录，空白处取当前目录。"""
        if self._mode == "drives":
            return None
        if self._search_active:
            return self._current_path if self._current_path.is_dir() else None
        if index is not None and index.isValid():
            entry = self.model.entry_at(index.row())
            if entry is not None:
                return entry.path if entry.is_dir else entry.path.parent
        return self._current_path

    # ------------------------------------------------------------------
    # 右键菜单
    # ------------------------------------------------------------------
    def _open_handlers_for(self, path: str) -> list[tuple[str, str]]:
        if self._open_handlers is None:
            return []
        try:
            return list(self._open_handlers(path))
        except Exception:  # noqa: BLE001 - 插件提供的回调不能影响菜单
            return []

    def _clipboard_paths(self) -> list[str]:
        if self._clipboard_provider is None:
            return []
        try:
            _mode, paths = self._clipboard_provider()
            return list(paths)
        except Exception:  # noqa: BLE001
            return []

    def _show_context_menu(self, pos: QPoint) -> None:
        index = self.view.indexAt(pos)
        selection = self.view.selectionModel()
        if index.isValid():
            if not selection.isSelected(index):
                self.view.setCurrentIndex(index)
        else:
            self.view.clearSelection()
        entries = self.selected_entries()
        menu = QMenu(self)
        self._build_context_menu(menu, entries, index.isValid())
        # 主窗口可在此追加插件注册的右键动作
        if self.receivers(self.contextMenuAboutToShow) > 0:
            self.contextMenuAboutToShow.emit(menu, entries)
        menu.exec(self.view.viewport().mapToGlobal(pos))

    def _build_context_menu(self, menu: QMenu, entries: list[FileEntry], on_item: bool) -> None:
        if entries:
            single = len(entries) == 1
            first = entries[0]

            open_action = menu.addAction(icons.get_icon("folder_open"), "打开")
            open_action.triggered.connect(lambda _checked=False: self.open_selected())
            if single and not first.is_dir:
                handlers = self._open_handlers_for(str(first.path))
                if handlers:
                    submenu = menu.addMenu("打开方式")
                    os_action = submenu.addAction("系统默认程序")
                    os_action.triggered.connect(
                        lambda _checked=False, p=str(first.path): self.openWithRequested.emit(p, "__os__")
                    )
                    for name, handler_id in handlers:
                        action = submenu.addAction(name)
                        action.triggered.connect(
                            lambda _checked=False, p=str(first.path), h=handler_id: self.openWithRequested.emit(p, h)
                        )
            if self._search_active:
                locate_action = menu.addAction("打开所在文件夹")
                locate_action.triggered.connect(lambda _checked=False: self.open_containing_folder())

            menu.addSeparator()
            copy_action = menu.addAction(icons.get_icon("copy"), "复制")
            copy_action.setShortcut(QKeySequence("Ctrl+C"))
            copy_action.triggered.connect(lambda _checked=False: self.copyRequested.emit())
            cut_action = menu.addAction(icons.get_icon("cut"), "剪切")
            cut_action.setShortcut(QKeySequence("Ctrl+X"))
            cut_action.triggered.connect(lambda _checked=False: self.cutRequested.emit())
            copy_to_action = menu.addAction(icons.get_icon("copy_to"), "复制到另一面板")
            copy_to_action.setShortcut(QKeySequence("F6"))
            copy_to_action.triggered.connect(lambda _checked=False: self.copyToOtherRequested.emit(False))
            move_to_action = menu.addAction(icons.get_icon("move_to"), "移动到另一面板")
            move_to_action.setShortcut(QKeySequence("Shift+F6"))
            move_to_action.triggered.connect(lambda _checked=False: self.copyToOtherRequested.emit(True))

            menu.addSeparator()
            rename_action = menu.addAction(icons.get_icon("rename"), "重命名")
            rename_action.setShortcut(QKeySequence("F2"))
            rename_action.setEnabled(single)
            rename_action.triggered.connect(lambda _checked=False: self.renameRequested.emit())
            delete_action = menu.addAction(icons.get_icon("delete"), "删除")
            delete_action.setShortcut(QKeySequence("Delete"))
            delete_action.triggered.connect(lambda _checked=False: self.deleteRequested.emit())

            menu.addSeparator()
            copy_path_action = menu.addAction("复制完整路径")
            copy_path_action.triggered.connect(lambda _checked=False: self.copyPathRequested.emit())
        else:
            paste_action = menu.addAction(icons.get_icon("paste"), "粘贴")
            paste_action.setShortcut(QKeySequence("Ctrl+V"))
            paste_action.setEnabled(bool(self._clipboard_paths()))
            paste_action.triggered.connect(lambda _checked=False: self.pasteRequested.emit())
            new_folder_action = menu.addAction(icons.get_icon("new_folder"), "新建文件夹")
            new_folder_action.setShortcut(QKeySequence("Ctrl+Shift+N"))
            new_folder_action.setEnabled(not self._search_active)
            new_folder_action.triggered.connect(lambda _checked=False: self.newFolderRequested.emit())

        menu.addSeparator()
        refresh_action = menu.addAction(icons.get_icon("refresh"), "刷新")
        refresh_action.setShortcut(QKeySequence("F5"))
        refresh_action.triggered.connect(lambda _checked=False: self.refreshRequested.emit())

    # ------------------------------------------------------------------
    # 活动状态与摘要文本
    # ------------------------------------------------------------------
    def set_active_visual(self, active: bool) -> None:
        if active:
            self.badge.setStyleSheet(
                "background-color: rgba(77, 163, 255, 0.16); color: #4DA3FF; border: 1px solid #3C6EA8;"
                " border-radius: 5px; padding: 2px 8px; font-size: 8.5pt; font-weight: 600;"
            )
            self.view.setStyleSheet("QTreeView#fileTree { border-color: #3C6EA8; }")
        else:
            self.badge.setStyleSheet("")
            self.view.setStyleSheet("")

    def contents_summary(self) -> str:
        if self._mode == "drives":
            count = self.drives_view.drive_count()
            if count:
                return f"{self.side_label} · 此电脑（{count} 个磁盘）"
            return f"{self.side_label} · 此电脑（没有可用磁盘）"
        entries = self.model.entries()
        n_dirs = sum(1 for e in entries if e.is_dir)
        n_files = len(entries) - n_dirs
        if self._search_active:
            return f"{self.side_label} · 搜索结果 {len(entries)} 项（{n_dirs} 个文件夹，{n_files} 个文件）"
        return f"{self.side_label} · {len(entries)} 项（{n_dirs} 个文件夹，{n_files} 个文件）"

    def selection_summary(self) -> str:
        entries = self.selected_entries()
        if not entries:
            return "未选择项目"
        n_dirs = sum(1 for e in entries if e.is_dir)
        total = sum(e.size for e in entries if not e.is_dir)
        text = f"已选 {len(entries)} 项"
        if total:
            text += f" · {human_size(total)}"
        if n_dirs:
            text += f"（含 {n_dirs} 个文件夹）"
        return text
