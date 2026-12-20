"""后台任务管理：用 QThread 执行耗时操作，主线程只接收信号刷新界面。

用法::

    def job(progress, cancel):
        for i in range(100):
            if cancel.is_set():
                raise OperationCancelled()
            progress(i + 1, 100, "处理中")
        return "结果"

    task_id = window.tasks.submit("示例任务", job, on_finished=callback)
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

from PyQt6.QtCore import QObject, QThread, pyqtSignal

from core.file_operations import OperationCancelled
from core.path_utils import describe_error

logger = logging.getLogger("axxplore.tasks")

# 进度信号的最小间隔（秒），避免大文件复制时信号过于频繁
_PROGRESS_INTERVAL = 0.05

STATUS_PENDING = "pending"
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

STATUS_LABELS = {
    STATUS_PENDING: "等待中",
    STATUS_RUNNING: "进行中",
    STATUS_DONE: "已完成",
    STATUS_FAILED: "失败",
    STATUS_CANCELLED: "已取消",
}


class TaskInfo:
    """一个后台任务的只读描述信息（界面直接读取）。"""

    def __init__(self, task_id: str, title: str, silent: bool = False, cancellable: bool = True):
        self.id = task_id
        self.title = title
        self.silent = silent
        self.cancellable = cancellable
        self.cancel_event = threading.Event()
        self.done = 0
        self.total = 0
        self.message = ""
        self.status = STATUS_PENDING
        self.error = ""
        self.result: Any = None
        self.created = time.time()
        self.finished_at: float | None = None
        self.callback: Callable[[TaskInfo, bool], None] | None = None

    @property
    def percent(self) -> int:
        if self.total > 0:
            return max(0, min(100, int(self.done * 100 / self.total)))
        return 0

    @property
    def is_indeterminate(self) -> bool:
        return self.total <= 0

    @property
    def active(self) -> bool:
        return self.status in (STATUS_PENDING, STATUS_RUNNING)

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status)


class _TaskSignals(QObject):
    progress = pyqtSignal(str, int, int, str)
    finished = pyqtSignal(str, bool, str)


class _TaskWorker(QThread):
    """在子线程中执行 fn(progress, cancel)。"""

    def __init__(self, task: TaskInfo, fn: Callable, signals: _TaskSignals):
        super().__init__()
        self._task = task
        self._fn = fn
        self._signals = signals
        self._last_emit = 0.0

    def _progress(self, done: int = 0, total: int = 0, message: str = "") -> None:
        now = time.monotonic()
        finished = total > 0 and done >= total
        if not finished and now - self._last_emit < _PROGRESS_INTERVAL:
            return
        self._last_emit = now
        self._signals.progress.emit(self._task.id, int(done or 0), int(total or 0), str(message or ""))

    def run(self) -> None:  # 运行在子线程
        try:
            self._task.result = self._fn(self._progress, self._task.cancel_event)
            self._signals.finished.emit(self._task.id, True, "")
        except OperationCancelled:
            self._signals.finished.emit(self._task.id, False, "已取消")
        except Exception as exc:  # noqa: BLE001 - 后台任务中的任何异常都不能让程序崩溃
            message = describe_error(exc)
            logger.error("后台任务「%s」失败：%s", self._task.title, message)
            if not isinstance(exc, (OSError,)):
                logger.debug("任务异常详情", exc_info=True)
            self._signals.finished.emit(self._task.id, False, message)


class TaskManager(QObject):
    """管理所有后台任务，并在主线程发出通知信号。"""

    taskAdded = pyqtSignal(str)
    taskProgress = pyqtSignal(str)
    taskFinished = pyqtSignal(str, bool)
    tasksChanged = pyqtSignal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._tasks: dict[str, TaskInfo] = {}
        self._history: list[str] = []
        self._workers: dict[str, _TaskWorker] = {}
        self._counter = 0
        self._signals = _TaskSignals(self)
        self._signals.progress.connect(self._on_progress)
        self._signals.finished.connect(self._on_finished)

    # -- 提交与取消 ---------------------------------------------------------
    def submit(
        self,
        title: str,
        fn: Callable[[Callable, threading.Event], Any],
        *,
        silent: bool = False,
        cancellable: bool = True,
        on_finished: Callable[[TaskInfo, bool], None] | None = None,
    ) -> str:
        """提交后台任务。fn 接收 (progress, cancel_event) 两个参数。"""
        self._counter += 1
        task_id = f"task-{self._counter}"
        task = TaskInfo(task_id, title, silent=silent, cancellable=cancellable)
        task.status = STATUS_RUNNING
        task.callback = on_finished
        worker = _TaskWorker(task, fn, self._signals)
        self._tasks[task_id] = task
        self._history.append(task_id)
        self._workers[task_id] = worker
        worker.start()
        self.taskAdded.emit(task_id)
        self.tasksChanged.emit()
        return task_id

    def cancel(self, task_id: str) -> None:
        task = self._tasks.get(task_id)
        if task is not None and task.active:
            task.cancel_event.set()
            if task.status == STATUS_PENDING:
                task.status = STATUS_CANCELLED

    def cancel_all(self) -> None:
        for task_id in list(self._workers.keys()):
            self.cancel(task_id)

    def shutdown(self, wait_ms: int = 4000) -> bool:
        """取消全部任务并等待线程退出，返回是否全部结束。"""
        self.cancel_all()
        all_stopped = True
        for worker in list(self._workers.values()):
            if not worker.wait(wait_ms):
                all_stopped = False
        return all_stopped

    # -- 查询 ---------------------------------------------------------------
    def get(self, task_id: str) -> TaskInfo | None:
        return self._tasks.get(task_id)

    def all_tasks(self) -> list[TaskInfo]:
        """最近的任务（新 → 旧），用于任务列表面板。"""
        return [self._tasks[t] for t in reversed(self._history[-50:]) if t in self._tasks]

    def active_tasks(self) -> list[TaskInfo]:
        return [t for t in self.all_tasks() if t.active]

    def visible_active_tasks(self) -> list[TaskInfo]:
        """需要在状态栏显示进度的任务（排除静默任务）。"""
        return [t for t in self.active_tasks() if not t.silent]

    def has_running_tasks(self) -> bool:
        return bool(self._workers)

    # -- 槽函数（始终在主线程执行） -----------------------------------------
    def _on_progress(self, task_id: str, done: int, total: int, message: str) -> None:
        task = self._tasks.get(task_id)
        if task is None or not task.active:
            return
        task.done = done
        task.total = total
        task.message = message
        self.taskProgress.emit(task_id)

    def _on_finished(self, task_id: str, ok: bool, error: str) -> None:
        task = self._tasks.get(task_id)
        worker = self._workers.pop(task_id, None)
        if worker is not None:
            worker.wait(500)
            worker.deleteLater()
        if task is None:
            return
        if ok:
            task.status = STATUS_DONE
            task.error = ""
            if task.total > 0:
                task.done = task.total
            task.message = "完成"
        elif error == "已取消" or task.cancel_event.is_set():
            task.status = STATUS_CANCELLED
            task.error = "已取消"
            task.message = "已取消"
        else:
            task.status = STATUS_FAILED
            task.error = error or "未知错误"
            task.message = task.error
        task.finished_at = time.time()

        callback, task.callback = task.callback, None
        if callback is not None:
            try:
                callback(task, ok)
            except Exception:  # noqa: BLE001
                logger.exception("任务「%s」的完成回调出错", task.title)

        self.taskFinished.emit(task_id, ok)
        self.tasksChanged.emit()
