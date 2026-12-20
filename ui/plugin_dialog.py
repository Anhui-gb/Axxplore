"""插件管理窗口：查看状态与错误，启用、禁用、重新加载和卸载插件。"""
from __future__ import annotations

import html
from pathlib import Path

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from core.plugin_manager import (
    STATE_DISABLED,
    STATE_ERROR,
    STATE_INCOMPLETE,
    STATE_LOADED,
    PluginManager,
    PluginRecord,
)
from ui import icons, styles

_COLUMNS = ("名称", "标识", "版本", "作者", "状态", "说明 / 错误")
_STATE_COLORS = {
    STATE_LOADED: styles.SUCCESS,
    STATE_DISABLED: styles.TEXT_MUTED,
    STATE_ERROR: styles.ERROR,
    STATE_INCOMPLETE: styles.WARNING,
}
_DIR_NAME_ROLE = Qt.ItemDataRole.UserRole + 1


class PluginManagerDialog(QDialog):
    def __init__(self, manager: PluginManager, log_dir: Path | None = None, parent=None):
        super().__init__(parent)
        self.manager = manager
        self.log_dir = log_dir
        self.setWindowTitle("插件管理")
        self.setMinimumSize(880, 560)
        self.resize(980, 620)
        self._build_ui()
        self.manager.pluginsChanged.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        header.setSpacing(10)
        logo = QLabel()
        logo.setPixmap(icons.get_icon("plugins").pixmap(30, 30))
        header.addWidget(logo)
        title = QLabel("插件管理")
        title.setObjectName("titleText")
        header.addWidget(title)
        header.addStretch(1)
        layout.addLayout(header)

        hint = QLabel(
            "插件存放在 plugins 目录中，每个插件是一个独立文件夹（必须包含 __init__.py 和 plugin.py）。"
            "把第三方插件文件夹复制到该目录后，点击“重新扫描”即可识别，无需修改主程序。"
        )
        hint.setObjectName("mutedText")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(list(_COLUMNS))
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        header_view = self.table.horizontalHeader()
        header_view.setHighlightSections(False)
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header_view.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._update_detail)
        self.table.itemDoubleClicked.connect(lambda _item: self._toggle_selected())
        layout.addWidget(self.table, 1)

        self.detail = QLabel("")
        self.detail.setObjectName("card")
        self.detail.setTextFormat(Qt.TextFormat.RichText)
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(86)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.detail.setContentsMargins(10, 8, 10, 8)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.detail)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.toggle_button = QPushButton("启用")
        self.toggle_button.setObjectName("primaryButton")
        self.toggle_button.clicked.connect(self._toggle_selected)
        self.reload_button = QPushButton("重新加载")
        self.reload_button.clicked.connect(self._reload_selected)
        self.uninstall_button = QPushButton("卸载并删除文件夹")
        self.uninstall_button.setObjectName("dangerButton")
        self.uninstall_button.clicked.connect(self._uninstall_selected)
        self.rescan_button = QPushButton("重新扫描")
        self.rescan_button.setToolTip("重新扫描 plugins 目录并重新导入全部插件（修改插件代码后使用）")
        self.rescan_button.clicked.connect(self._rescan)
        self.log_button = QPushButton("打开日志文件夹")
        self.log_button.clicked.connect(self._open_log_dir)
        self.log_button.setEnabled(bool(self.log_dir))
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)

        buttons.addWidget(self.toggle_button)
        buttons.addWidget(self.reload_button)
        buttons.addWidget(self.uninstall_button)
        buttons.addWidget(self.rescan_button)
        buttons.addWidget(self.log_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

    # ------------------------------------------------------------------
    def _record_by_dir(self, dir_name: str | None) -> PluginRecord | None:
        if not dir_name:
            return None
        for record in self.manager.records():
            if record.dir_name == dir_name:
                return record
        return None

    def _selected_record(self) -> PluginRecord | None:
        item = self.table.item(self.table.currentRow(), 0)
        if item is None:
            return None
        return self._record_by_dir(item.data(_DIR_NAME_ROLE))

    def refresh(self) -> None:
        previous = self._selected_record()
        previous_dir = previous.dir_name if previous else None
        records = self.manager.records()

        self.table.blockSignals(True)
        self.table.setRowCount(len(records))
        if not records:
            self.table.setRowCount(1)
            self.table.setSpan(0, 0, 1, len(_COLUMNS))
            empty = QTableWidgetItem("plugins 目录中没有发现插件")
            empty.setFlags(Qt.ItemFlag.ItemIsEnabled)
            empty.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setForeground(QColor(styles.TEXT_MUTED))
            self.table.setItem(0, 0, empty)

        restore_row = -1
        for row, record in enumerate(records):
            values = (
                record.name or record.dir_name,
                record.plugin_id or record.dir_name,
                record.version or "—",
                record.author or "—",
                record.state_label,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(_DIR_NAME_ROLE, record.dir_name)
                if column == 0:
                    item.setIcon(icons.get_icon("plugins"))
                if column == 4:
                    item.setForeground(QColor(_STATE_COLORS.get(record.state, styles.TEXT)))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                if column == 5:
                    detail = record.error or record.description or "—"
                    item.setText(detail.replace("\n", " "))
                    item.setToolTip(detail)
                    item.setForeground(QColor(styles.ERROR if record.error else styles.TEXT_MUTED))
                if not record.error:
                    item.setToolTip(record.error or "")
                self.table.setItem(row, column, item)
            if record.dir_name == previous_dir:
                restore_row = row
        if records and restore_row >= 0:
            self.table.selectRow(restore_row)
        elif records and self.table.currentRow() < 0:
            self.table.selectRow(0)
        self.table.blockSignals(False)
        self._update_detail()

    def _update_detail(self) -> None:
        record = self._selected_record()
        if record is None:
            self.detail.setText(f"<span style='color:{styles.TEXT_MUTED}'>未选择插件。</span>")
            self._update_buttons()
            return
        parts = [
            f"<b>{html.escape(record.name or record.dir_name)}</b> "
            f"<span style='color:{_STATE_COLORS.get(record.state, styles.TEXT)}'>[{record.state_label}]</span>",
            f"<span style='color:{styles.TEXT_MUTED}'>插件目录：</span>{html.escape(str(record.path))}",
            f"<span style='color:{styles.TEXT_MUTED}'>说明：</span>{html.escape(record.description or '（无）')}",
        ]
        if record.error:
            parts.append(f"<span style='color:{styles.ERROR}'>错误：{html.escape(record.error)}</span>")
        self.detail.setText("<br>".join(parts))
        self._update_buttons()

    def _update_buttons(self) -> None:
        record = self._selected_record()
        if record is None:
            self.toggle_button.setEnabled(False)
            self.reload_button.setEnabled(False)
            self.uninstall_button.setEnabled(False)
            self.toggle_button.setText("启用")
            return
        incomplete = record.state == STATE_INCOMPLETE
        self.toggle_button.setEnabled(not incomplete)
        self.toggle_button.setText("禁用" if record.state == STATE_LOADED else "启用")
        self.reload_button.setEnabled(not incomplete)
        self.uninstall_button.setEnabled(True)

    # ------------------------------------------------------------------
    def _toggle_selected(self) -> None:
        record = self._selected_record()
        if record is None or record.state == STATE_INCOMPLETE:
            return
        if record.state == STATE_LOADED:
            self.manager.disable(record.plugin_id)
        else:
            self.manager.enable(record.plugin_id)
        self.refresh()

    def _reload_selected(self) -> None:
        record = self._selected_record()
        if record is None or record.state == STATE_INCOMPLETE:
            return
        self.manager.reload(record.plugin_id)
        self.refresh()

    def _uninstall_selected(self) -> None:
        record = self._selected_record()
        if record is None:
            return
        answer = QMessageBox.question(
            self,
            "卸载插件",
            f"确定要卸载插件 “{record.name or record.dir_name}” 吗？\n\n"
            f"插件将被停用，并删除文件夹：\n{record.path}\n\n此操作无法撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not self.manager.uninstall(record.plugin_id, delete_files=True):
            QMessageBox.warning(self, "卸载失败", record.error or "无法卸载该插件，详情请查看日志。")
        self.refresh()

    def _rescan(self) -> None:
        self.manager.reload_all()
        self.refresh()

    def _open_log_dir(self) -> None:
        if not self.log_dir:
            return
        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.log_dir)))
        except OSError as exc:
            QMessageBox.warning(self, "无法打开日志文件夹", str(exc))

    def done(self, result: int = 0) -> None:
        try:
            self.manager.pluginsChanged.disconnect(self.refresh)
        except (TypeError, RuntimeError):
            pass
        super().done(result)
