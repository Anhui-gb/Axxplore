"""底部状态栏与后台任务列表窗口。"""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from core.path_utils import human_size
from core.task_manager import STATUS_DONE, STATUS_FAILED, TaskInfo
from ui import styles

_MESSAGE_COLORS = {
    "info": styles.TEXT_MUTED,
    "success": styles.SUCCESS,
    "warning": styles.WARNING,
    "error": styles.ERROR,
}


class StatusBar(QStatusBar):
    """左侧显示面板统计，右侧显示当前任务进度、可用空间与任务列表入口。"""

    cancelRequested = pyqtSignal(str)
    tasksDialogRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeGripEnabled(True)
        self._current_task_id: str | None = None

        self.panel_label = QLabel("就绪")
        self.panel_label.setObjectName("statusPrimary")
        self.selection_label = QLabel("")
        self.addWidget(self.panel_label)
        self.addWidget(self.selection_label, 1)
        # 临时消息使用独立标签显示，避免与面板统计文字重叠
        self.message_label = QLabel("")
        self.message_label.setObjectName("statusMessage")
        self.message_label.setVisible(False)
        self.addWidget(self.message_label, 1)
        self._message_timer = QTimer(self)
        self._message_timer.setSingleShot(True)
        self._message_timer.timeout.connect(self._clear_message)

        # 任务区域（有任务时才显示）
        self.task_widget = QWidget()
        task_layout = QHBoxLayout(self.task_widget)
        task_layout.setContentsMargins(0, 0, 0, 0)
        task_layout.setSpacing(8)
        self.task_label = QLabel("")
        self.task_label.setMinimumWidth(170)
        self.task_label.setMaximumWidth(420)
        self.task_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(170)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%p%")
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setToolTip("取消当前任务")
        self.cancel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_button.clicked.connect(self._emit_cancel)
        task_layout.addWidget(self.task_label)
        task_layout.addWidget(self.progress_bar)
        task_layout.addWidget(self.cancel_button)
        self.task_widget.setVisible(False)
        self.addPermanentWidget(self.task_widget)

        self.free_label = QLabel("")
        self.addPermanentWidget(self.free_label)

        self.tasks_button = QPushButton("任务")
        self.tasks_button.setObjectName("flatButton")
        self.tasks_button.setToolTip("查看后台任务列表")
        self.tasks_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tasks_button.clicked.connect(self.tasksDialogRequested.emit)
        self.addPermanentWidget(self.tasks_button)

        self.plugin_label = QLabel("")
        self.addPermanentWidget(self.plugin_label)

    # -- 临时消息 -----------------------------------------------------------
    def flash_message(self, text: str, level: str = "info", timeout: int = 5000) -> None:
        """在状态栏显示一条临时消息，并按级别着色（info / success / warning / error）。

        显示期间会暂时隐藏左侧的面板统计与选择信息，超时后恢复。
        """
        message = " ".join(str(text or "").split())
        if not message:
            return
        color = _MESSAGE_COLORS.get(level, _MESSAGE_COLORS["info"])
        self.message_label.setStyleSheet(f"color: {color};")
        metrics = self.message_label.fontMetrics()
        elided = metrics.elidedText(message, Qt.TextElideMode.ElideRight, 900)
        self.message_label.setText(elided)
        self.message_label.setToolTip(message)
        self.panel_label.setVisible(False)
        self.selection_label.setVisible(False)
        self.message_label.setVisible(True)
        self._message_timer.stop()
        if timeout > 0:
            self._message_timer.start(timeout)

    def _clear_message(self) -> None:
        self.message_label.setVisible(False)
        self.message_label.setText("")
        self.panel_label.setVisible(True)
        self.selection_label.setVisible(True)

    # -- 左侧信息 -----------------------------------------------------------
    def set_panel_info(self, text: str) -> None:
        self.panel_label.setText(text)

    def set_selection_info(self, text: str) -> None:
        self.selection_label.setText(text)

    def set_free_space(self, free_bytes: int | None) -> None:
        self.free_label.setText(f"可用空间 {human_size(free_bytes)}" if free_bytes is not None else "")

    def set_plugin_info(self, loaded: int, total: int) -> None:
        self.plugin_label.setText(f"插件 {loaded}/{total}")

    # -- 任务进度 -----------------------------------------------------------
    def update_task(self, task: TaskInfo | None, active_count: int = 0) -> None:
        """显示当前进度任务；task 为 None 时隐藏进度区域。"""
        if task is None:
            self._current_task_id = None
            self.task_widget.setVisible(False)
            return
        self._current_task_id = task.id
        self.task_widget.setVisible(True)
        label = task.title
        if task.message and task.message not in ("完成",):
            label = f"{task.title} · {task.message}"
        extra = f"（另有 {active_count - 1} 个任务）" if active_count > 1 else ""
        metrics = self.task_label.fontMetrics()
        self.task_label.setText(metrics.elidedText(label, Qt.TextElideMode.ElideMiddle, 400) + extra)
        self.task_label.setToolTip(label + extra)
        if task.is_indeterminate:
            self.progress_bar.setRange(0, 0)
            self.progress_bar.setTextVisible(False)
        else:
            self.progress_bar.setRange(0, task.total)
            self.progress_bar.setValue(min(task.done, task.total))
            self.progress_bar.setTextVisible(True)
        self.cancel_button.setVisible(task.cancellable)
        self.cancel_button.setEnabled(task.active)

    def _emit_cancel(self) -> None:
        if self._current_task_id:
            self.cancelRequested.emit(self._current_task_id)

    def set_task_summary(self, active_count: int, total_count: int) -> None:
        self.tasks_button.setText(f"任务 ({active_count})" if active_count else "任务")


class TaskListDialog(QDialog):
    """后台任务列表：显示进度、状态，并支持取消选中的任务。"""

    def __init__(self, task_manager, parent=None):
        super().__init__(parent)
        self.tasks = task_manager
        self.setWindowTitle("后台任务")
        self.setMinimumSize(640, 380)
        self.resize(720, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        title = QLabel("后台任务")
        title.setObjectName("titleText")
        layout.addWidget(title)
        hint = QLabel("复制、移动、删除、搜索等耗时操作都在后台线程执行，可以随时取消。")
        hint.setObjectName("mutedText")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.list_widget = QListWidget()
        self.list_widget.setObjectName("taskList")
        self.list_widget.setAlternatingRowColors(False)
        layout.addWidget(self.list_widget, 1)

        buttons = QHBoxLayout()
        self.cancel_selected_button = QPushButton("取消所选任务")
        self.cancel_selected_button.clicked.connect(self._cancel_selected)
        self.cancel_all_button = QPushButton("全部取消")
        self.cancel_all_button.clicked.connect(self._cancel_all)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.accept)
        buttons.addWidget(self.cancel_selected_button)
        buttons.addWidget(self.cancel_all_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self.list_widget.itemSelectionChanged.connect(self._update_buttons)
        self.tasks.tasksChanged.connect(self.refresh)
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._update_progress)
        self._timer.start()
        self.refresh()

    def refresh(self) -> None:
        self.list_widget.clear()
        # 静默任务（例如后台读取文件夹内容）不在这里列出，避免干扰
        tasks = [t for t in self.tasks.all_tasks() if not t.silent]
        if not tasks:
            item = QListWidgetItem("暂无后台任务")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_widget.addItem(item)
        for task in tasks:
            item = QListWidgetItem(self._describe(task))
            item.setData(Qt.ItemDataRole.UserRole, task.id)
            self.list_widget.addItem(item)
        self._update_buttons()

    @staticmethod
    def _describe(task: TaskInfo) -> str:
        percent = f"{task.percent}%" if not task.is_indeterminate else ""
        if task.status == STATUS_DONE:
            detail = "完成"
        elif task.status == STATUS_FAILED:
            detail = f"失败：{task.error}"
        elif task.status == "cancelled":
            detail = "已取消"
        else:
            detail = f"{percent} {task.message}".strip()
        return f"【{task.status_label}】{task.title}    {detail}"

    def _update_progress(self) -> None:
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            task_id = item.data(Qt.ItemDataRole.UserRole)
            task = self.tasks.get(task_id) if task_id else None
            if task is not None:
                text = self._describe(task)
                if item.text() != text:
                    item.setText(text)

    def _selected_task(self) -> TaskInfo | None:
        item = self.list_widget.currentItem()
        if item is None:
            return None
        task_id = item.data(Qt.ItemDataRole.UserRole)
        return self.tasks.get(task_id) if task_id else None

    def _update_buttons(self) -> None:
        task = self._selected_task()
        self.cancel_selected_button.setEnabled(bool(task and task.active and task.cancellable))
        self.cancel_all_button.setEnabled(bool(self.tasks.visible_active_tasks()))

    def _cancel_selected(self) -> None:
        task = self._selected_task()
        if task is not None:
            self.tasks.cancel(task.id)

    def _cancel_all(self) -> None:
        for task in self.tasks.visible_active_tasks():
            self.tasks.cancel(task.id)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().closeEvent(event)

    def done(self, result: int = 0) -> None:
        self._timer.stop()
        try:
            self.tasks.tasksChanged.disconnect(self.refresh)
        except (TypeError, RuntimeError):
            pass
        super().done(result)
