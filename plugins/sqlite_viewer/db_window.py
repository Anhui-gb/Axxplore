"""SQLite 查看/编辑窗口：对象树、分页数据、建表语句、SQL 面板与写入模式切换。"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QColor, QFont, QFontDatabase
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableView,
    QTabWidget,
    QToolBar,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .db_io import DbError, DbSession, format_value, looks_like_read

PAGE_SIZES = (100, 200, 500, 1000)
TYPE_LABELS = {"table": "表", "view": "视图", "index": "索引", "trigger": "触发器"}


class RowsModel(QAbstractTableModel):
    """把查询结果塞进 QTableView 的简单模型。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._columns: list[str] = []
        self._rows: list[tuple] = []

    def set_data(self, columns: list[str], rows: list[tuple]) -> None:
        self.beginResetModel()
        self._columns = list(columns)
        self._rows = list(rows)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        value = self._rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return format_value(value)
        if role == Qt.ItemDataRole.ForegroundRole:
            if value is None:
                return QColor("#8a8f98")
            if isinstance(value, bytes):
                return QColor("#b07a3c")
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        return None

    def headerData(self, section: int, orientation, role: int = Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return self._columns[section] if section < len(self._columns) else ""
        return str(section + 1)


class DbWindow(QMainWindow):
    """一个数据库文件对应一个窗口。"""

    def __init__(self, path: Path, host, on_closed=None):
        super().__init__()
        self.path = Path(path)
        self.host = host
        self._on_closed = on_closed
        self.session: DbSession | None = None
        self.table_name: str | None = None
        self.offset = 0
        self.page_size = 200
        self.total_rows: int | None = None
        self.loaded = False

        try:
            self.session = DbSession(self.path, readonly=True)
        except DbError as exc:
            QMessageBox.warning(self, "无法打开数据库", str(exc))
            return

        self._build_ui()
        self.setWindowTitle(f"{self.path.name} — SQLite 查看器（只读）")
        self.resize(1040, 680)
        self.loaded = True
        self._refresh_all()

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        self.model = RowsModel(self)
        self.result_model = RowsModel(self)

        bar = QToolBar("数据库", self)
        bar.setMovable(False)
        self.addToolBar(bar)
        self.act_refresh = bar.addAction("刷新")
        self.act_refresh.triggered.connect(self._refresh_all)
        bar.addSeparator()
        self.btn_mode = QPushButton("只读", self)
        self.btn_mode.setToolTip("点击切换为可编辑（会先备份 .bak）")
        self.btn_mode.clicked.connect(self._toggle_mode)
        bar.addWidget(self.btn_mode)
        bar.addSeparator()
        self.info_label = QLabel("", self)
        bar.addWidget(self.info_label)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.tree = QTreeWidget(splitter)
        self.tree.setHeaderLabels(["对象", "类型"])
        self.tree.setColumnWidth(0, 180)
        self.tree.itemDoubleClicked.connect(self._on_object_activated)
        self.tree.itemSelectionChanged.connect(self._on_object_selected)
        splitter.addWidget(self.tree)

        self.tabs = QTabWidget(splitter)
        self.tabs.addTab(self._build_data_tab(), "数据")
        self.tabs.addTab(self._build_structure_tab(), "结构")
        self.tabs.addTab(self._build_sql_tab(), "SQL")
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 800])
        self.setCentralWidget(splitter)

        self.statusBar().showMessage("只读模式：不会修改数据库文件")

    def _build_data_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.table_view = QTableView(page)
        self.table_view.setModel(self.model)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table_view.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table_view, 1)

        controls = QHBoxLayout()
        self.btn_prev = QPushButton("上一页", page)
        self.btn_prev.clicked.connect(lambda: self._goto_page(-1))
        self.btn_next = QPushButton("下一页", page)
        self.btn_next.clicked.connect(lambda: self._goto_page(1))
        self.page_label = QLabel("", page)
        controls.addWidget(self.btn_prev)
        controls.addWidget(self.btn_next)
        controls.addWidget(self.page_label)
        controls.addStretch(1)
        controls.addWidget(QLabel("每页", page))
        self.combo_page = QComboBox(page)
        for size in PAGE_SIZES:
            self.combo_page.addItem(str(size), size)
        self.combo_page.setCurrentIndex(PAGE_SIZES.index(self.page_size))
        self.combo_page.currentIndexChanged.connect(self._on_page_size_changed)
        controls.addWidget(self.combo_page)
        layout.addLayout(controls)
        return page

    def _build_structure_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        self.structure_view = QPlainTextEdit(page)
        self.structure_view.setReadOnly(True)
        self.structure_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed.setPointSize(10)
        self.structure_view.setFont(fixed)
        layout.addWidget(self.structure_view)
        return page

    def _build_sql_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.sql_edit = QPlainTextEdit(page)
        self.sql_edit.setPlaceholderText("在这里输入 SQL，Ctrl+Enter 执行")
        self.sql_edit.setMaximumHeight(150)
        fixed = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        fixed.setPointSize(10)
        self.sql_edit.setFont(fixed)
        layout.addWidget(self.sql_edit)

        row = QHBoxLayout()
        self.btn_run = QPushButton("执行 (Ctrl+Enter)", page)
        self.btn_run.clicked.connect(self._run_sql)
        live = QPushButton("执行当前表的 SELECT", page)
        live.clicked.connect(self._quick_select)
        row.addWidget(self.btn_run)
        row.addWidget(live)
        row.addStretch(1)
        layout.addLayout(row)

        self.sql_message = QLabel("", page)
        self.sql_message.setWordWrap(True)
        layout.addWidget(self.sql_message)

        self.result_view = QTableView(page)
        self.result_view.setModel(self.result_model)
        self.result_view.setAlternatingRowColors(True)
        self.result_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.result_view.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.result_view, 1)
        return page

    # ------------------------------------------------------------------
    # 数据载入
    # ------------------------------------------------------------------
    def _refresh_all(self) -> None:
        if self.session is None:
            return
        try:
            self._load_objects()
            info = self.session.info()
        except DbError as exc:
            QMessageBox.warning(self, "读取失败", str(exc))
            return
        size_mb = info["size"] / 1024 / 1024
        mode = "只读" if self.session.readonly else "可编辑"
        self.info_label.setText(
            f"{mode} · {size_mb:.2f} MB · {info['tables']} 表 / {info['views']} 视图 · "
            f"页大小 {info['page_size']} · {info['encoding']} · journal={info['journal_mode']}"
        )
        if self.table_name:
            self._load_table(self.table_name, keep_page=True)

    def _load_objects(self) -> None:
        assert self.session is not None
        objects = self.session.objects()
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for kind, name, _sql in objects:
            parent = groups.get(kind)
            if parent is None:
                parent = QTreeWidgetItem(self.tree, [TYPE_LABELS.get(kind, kind), ""])
                font = parent.font(0)
                font.setBold(True)
                parent.setFont(0, font)
                parent.setExpanded(True)
                groups[kind] = parent
            item = QTreeWidgetItem(parent, [name, TYPE_LABELS.get(kind, kind)])
            item.setData(0, Qt.ItemDataRole.UserRole, (kind, name))
        if not groups:
            QTreeWidgetItem(self.tree, ["（这个数据库里没有可显示的对象）", ""])

    def _current_object(self) -> tuple[str, str] | None:
        item = self.tree.currentItem()
        if item is None:
            return None
        data = item.data(0, Qt.ItemDataRole.UserRole)
        return tuple(data) if data else None

    def _on_object_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] in ("table", "view"):
            self.tabs.setCurrentIndex(0)
            self._load_table(data[1])

    def _on_object_selected(self) -> None:
        current = self._current_object()
        if current is None:
            return
        kind, name = current
        self.table_name = name if kind in ("table", "view") else self.table_name
        self._show_structure(kind, name)
        if kind in ("table", "view") and self.tabs.currentIndex() == 0:
            self._load_table(name)

    def _show_structure(self, kind: str, name: str) -> None:
        if self.session is None:
            return
        lines = [f"{TYPE_LABELS.get(kind, kind)}：{name}", ""]
        try:
            for row in self.session.objects():
                if row[1] == name and row[0] == kind:
                    lines.append(row[2] or "（没有 SQL 记录，可能是系统自动创建的对象）")
                    break
            if kind in ("table", "view"):
                lines.append("")
                lines.append("列：")
                lines.append(f"{'名称':<24}{'类型':<16}{'非空':<6}{'主键'}")
                for column, declared, notnull, primary in self.session.columns(name):
                    lines.append(f"{column:<24}{declared or '—':<16}{'是' if notnull else '否':<6}{'是' if primary else ''}")
        except DbError as exc:
            lines.append(f"读取失败：{exc}")
        self.structure_view.setPlainText("\n".join(lines))

    def _load_table(self, name: str, keep_page: bool = False) -> None:
        if self.session is None:
            return
        if self.table_name != name or not keep_page:
            self.table_name = name
            self.offset = 0
            self.total_rows = self.session.row_count(name)
        try:
            columns, rows = self.session.fetch_rows(name, self.offset, self.page_size)
        except DbError as exc:
            QMessageBox.warning(self, "读取数据失败", str(exc))
            return
        self.model.set_data(columns, rows)
        if 0 < len(columns) <= 12:
            for index in range(len(columns)):
                self.table_view.resizeColumnToContents(index)
        self._update_page_label()

    def _update_page_label(self) -> None:
        page = self.offset // self.page_size + 1
        if self.total_rows is None:
            self.page_label.setText(f"第 {page} 页 · 总行数未知")
            self.btn_next.setEnabled(self.model.rowCount() == self.page_size)
        else:
            pages = max(1, (self.total_rows + self.page_size - 1) // self.page_size)
            self.page_label.setText(f"第 {page} / {pages} 页 · 共 {self.total_rows} 行")
            self.btn_next.setEnabled(self.offset + self.page_size < self.total_rows)
        self.btn_prev.setEnabled(self.offset > 0)

    def _goto_page(self, delta: int) -> None:
        if self.table_name is None:
            return
        target = self.offset + delta * self.page_size
        if target < 0:
            return
        self.offset = target
        self._load_table(self.table_name, keep_page=True)

    def _on_page_size_changed(self, _index: int) -> None:
        self.page_size = int(self.combo_page.currentData() or 200)
        if self.table_name:
            self.offset = 0
            self._load_table(self.table_name, keep_page=True)

    # ------------------------------------------------------------------
    # SQL
    # ------------------------------------------------------------------
    def _quick_select(self) -> None:
        if not self.table_name:
            self.host.notify("请先在左边选择一个表。", "info")
            return
        self.sql_edit.setPlainText(f'SELECT * FROM "{self.table_name}" LIMIT 200;')
        self.tabs.setCurrentIndex(2)
        self._run_sql()

    def _run_sql(self) -> None:
        if self.session is None:
            return
        sql = self.sql_edit.toPlainText().strip()
        if not sql:
            return
        try:
            if looks_like_read(sql) or self.session.readonly:
                columns, rows, elapsed, truncated = self.session.run_query(sql)
                self.result_model.set_data(columns, rows)
                message = f"返回 {len(rows)} 行，耗时 {elapsed:.1f} ms"
                if truncated:
                    message += "（结果超过上限，已截断）"
                self.sql_message.setText(message)
            else:
                affected, last_id, elapsed = self.session.execute(sql)
                self.sql_message.setText(f"影响 {affected} 行，耗时 {elapsed:.1f} ms")
                self.result_model.set_data([], [])
                self._refresh_all()
        except DbError as exc:
            self.result_model.set_data([], [])
            self.sql_message.setText(str(exc))
            self.host.notify(str(exc), "error")

    # ------------------------------------------------------------------
    # 模式切换
    # ------------------------------------------------------------------
    def _toggle_mode(self) -> None:
        if self.session is None:
            return
        if not self.session.readonly:
            self.host.notify("已经在可编辑模式。重新打开窗口可回到只读。", "info")
            return
        answer = QMessageBox.question(
            self, "切换为可编辑",
            "可编辑模式会直接修改数据库文件。\n\n"
            "切换前会自动在同一目录生成 .bak 备份；其他程序同时写入时可能被锁定。\n\n继续吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        backup = self.path.with_name(self.path.name + ".bak")
        try:
            self.session.backup_to(backup)
            self.session.switch_to_write()
        except DbError as exc:
            QMessageBox.warning(self, "无法切换", str(exc))
            return
        self.btn_mode.setText("可编辑")
        self.setWindowTitle(f"{self.path.name} — SQLite 查看器（可编辑）")
        self.statusBar().showMessage(f"可编辑模式：写入前已备份为 {backup.name}")
        self.host.notify(f"已切换为可编辑，备份：{backup.name}", "success")
        self._refresh_all()

    # ------------------------------------------------------------------
    # 关闭
    # ------------------------------------------------------------------
    def closeEvent(self, event):  # noqa: N802
        if self.session is not None:
            self.session.close()
            self.session = None
        if self._on_closed is not None:
            self._on_closed(self)
        super().closeEvent(event)
