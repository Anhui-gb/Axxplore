"""FTP 远程管理窗口：连接、浏览、上传、下载、新建、重命名、删除。

所有网络操作都放进单线程池执行（FTP 连接不能并发使用），
界面线程只负责刷新，因此连接慢或传输大文件时窗口不会卡住。
"""
from __future__ import annotations

import threading
from pathlib import Path

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.path_utils import human_size, unique_destination, validate_filename
from ui import icons, styles

from .ftp_io import FtpCancelled, FtpEntry, FtpError, FtpSession, describe_ftp_error


def _join(base: str, name: str) -> str:
    base = (base or "/").rstrip("/")
    return f"{base}/{name}" if base else f"/{name}"


def _parent(path: str) -> str:
    path = (path or "/").rstrip("/")
    if not path or path == "/":
        return "/"
    return path.rsplit("/", 1)[0] or "/"


class FtpItem(QTreeWidgetItem):
    """按数值排序“大小”列。"""

    def __lt__(self, other):  # noqa: D105 - Qt 排序比较
        column = self.treeWidget().sortColumn() if self.treeWidget() is not None else 0
        if column == 1:
            left = self.data(1, Qt.ItemDataRole.UserRole)
            right = other.data(1, Qt.ItemDataRole.UserRole)
            if left is not None and right is not None:
                return left < right
        return super().__lt__(other)


class _JobSignals(QObject):
    ok = pyqtSignal(int, object)
    error = pyqtSignal(int, str, str)
    progress = pyqtSignal(int, int, str)


class _Job(QRunnable):
    """在后台线程执行一个 FTP 操作。``fn(report)`` 中的 report 用于上报进度。"""

    def __init__(self, token: int, fn, signals: _JobSignals) -> None:
        super().__init__()
        self.token = token
        self.fn = fn
        self.signals = signals

    def run(self) -> None:  # noqa: D102 - QRunnable
        try:
            result = self.fn(lambda percent, text="": self.signals.progress.emit(self.token, int(percent), text))
        except FtpCancelled:
            self.signals.error.emit(self.token, "操作已取消。", "cancel")
        except FtpError as exc:
            self.signals.error.emit(self.token, str(exc), "error")
        except Exception as exc:  # noqa: BLE001 - 统一翻译成中文
            self.signals.error.emit(self.token, describe_ftp_error(exc), "error")
        else:
            self.signals.ok.emit(self.token, result)


class FtpWindow(QMainWindow):
    """FTP 远程管理主窗口。"""

    def __init__(self, host, on_closed=None) -> None:
        super().__init__()
        self.host = host
        self._on_closed = on_closed
        self.session = FtpSession()
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)
        self.signals = _JobSignals(self)
        self.signals.ok.connect(self._on_job_ok)
        self.signals.error.connect(self._on_job_error)
        self.signals.progress.connect(self._on_job_progress)
        self._callbacks: dict[int, object] = {}
        self._token = 0
        self._busy = False
        self.cancel_event = threading.Event()
        self.remote_path = "/"
        self._entries: list[FtpEntry] = []

        self.setWindowTitle("FTP 远程管理")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.resize(940, 640)
        self._build_ui()
        self._set_connected(False)

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        login_row = QHBoxLayout()
        login_row.setSpacing(6)
        login_row.addWidget(QLabel("主机", central))
        self.host_edit = QLineEdit(central)
        self.host_edit.setPlaceholderText("ftp.example.com 或 192.168.1.10")
        login_row.addWidget(self.host_edit, 2)
        login_row.addWidget(QLabel("端口", central))
        self.port_spin = QSpinBox(central)
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(21)
        login_row.addWidget(self.port_spin)
        login_row.addWidget(QLabel("用户", central))
        self.user_edit = QLineEdit(central)
        self.user_edit.setPlaceholderText("anonymous")
        login_row.addWidget(self.user_edit, 1)
        login_row.addWidget(QLabel("密码", central))
        self.pass_edit = QLineEdit(central)
        self.pass_edit.setEchoMode(QLineEdit.EchoMode.Password)
        login_row.addWidget(self.pass_edit, 1)
        self.connect_button = QPushButton("连接", central)
        self.connect_button.clicked.connect(self.connect_server)
        login_row.addWidget(self.connect_button)
        layout.addLayout(login_row)

        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)
        self.path_edit = QLineEdit(central)
        self.path_edit.setPlaceholderText("/")
        self.path_edit.returnPressed.connect(self.go_path)
        nav_row.addWidget(self.path_edit, 1)
        self.go_button = QPushButton("转到", central)
        self.go_button.clicked.connect(self.go_path)
        self.up_button = QPushButton("上级", central)
        self.up_button.clicked.connect(self.go_up)
        self.refresh_button = QPushButton("刷新", central)
        self.refresh_button.clicked.connect(self.refresh)
        self.mkdir_button = QPushButton("新建文件夹", central)
        self.mkdir_button.clicked.connect(self.new_folder)
        self.rename_button = QPushButton("重命名", central)
        self.rename_button.clicked.connect(self.rename_selected)
        self.delete_button = QPushButton("删除", central)
        self.delete_button.clicked.connect(self.delete_selected)
        for button in (self.go_button, self.up_button, self.refresh_button,
                       self.mkdir_button, self.rename_button, self.delete_button):
            nav_row.addWidget(button)
        layout.addLayout(nav_row)

        action_row = QHBoxLayout()
        action_row.setSpacing(6)
        self.download_button = QPushButton("下载到当前目录", central)
        self.download_button.setToolTip("把选中的远程文件下载到文件面板当前所在的目录")
        self.download_button.clicked.connect(self.download_selected)
        self.upload_button = QPushButton("上传文件…", central)
        self.upload_button.setToolTip("选择本地文件上传到当前远程目录")
        self.upload_button.clicked.connect(self.upload_files)
        action_row.addWidget(self.download_button)
        action_row.addWidget(self.upload_button)
        action_row.addStretch(1)
        self.state_label = QLabel("未连接", central)
        self.state_label.setStyleSheet(f"color: {styles.TEXT_MUTED};")
        action_row.addWidget(self.state_label)
        layout.addLayout(action_row)

        self.tree = QTreeWidget(central)
        self.tree.setColumnCount(3)
        self.tree.setHeaderLabels(["名称", "大小", "修改时间"])
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSortingEnabled(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().resizeSection(0, 420)
        self.tree.header().resizeSection(1, 110)
        self.tree.itemDoubleClicked.connect(self._on_item_activated)
        layout.addWidget(self.tree, 1)

        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        self.progress = QProgressBar(central)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        self.progress.setVisible(False)
        bottom.addWidget(self.progress, 1)
        self.cancel_button = QPushButton("取消", central)
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(self.cancel_current)
        bottom.addWidget(self.cancel_button)
        layout.addLayout(bottom)

        self.status_label = QLabel("填写服务器地址后点击“连接”。密码只保存在本次会话中。", central)
        self.status_label.setStyleSheet(f"color: {styles.TEXT_MUTED};")
        layout.addWidget(self.status_label)

        self.setCentralWidget(central)

    # ------------------------------------------------------------------
    # 状态
    # ------------------------------------------------------------------
    def _set_connected(self, connected: bool) -> None:
        for widget in (self.go_button, self.up_button, self.refresh_button, self.mkdir_button,
                       self.rename_button, self.delete_button, self.download_button, self.upload_button):
            widget.setEnabled(connected)
        self.tree.setEnabled(connected)
        self.connect_button.setEnabled(True)
        self.connect_button.setText("断开" if connected else "连接")
        try:
            self.connect_button.clicked.disconnect()
        except TypeError:
            pass
        self.connect_button.clicked.connect(self.disconnect_server if connected else self.connect_server)
        if connected:
            self.state_label.setText(f"已连接 {self.session.host}（编码 {self.session.encoding}）")
        else:
            self.state_label.setText("未连接")

    def _set_busy(self, busy: bool, text: str = "") -> None:
        self._busy = busy
        for widget in (self.connect_button, self.go_button, self.up_button, self.refresh_button,
                       self.mkdir_button, self.rename_button, self.delete_button,
                       self.download_button, self.upload_button):
            widget.setEnabled(not busy and (widget is self.connect_button or self.session.connected))
        self.progress.setVisible(busy)
        self.cancel_button.setVisible(busy)
        if busy:
            self.progress.setValue(0)
            self.cancel_event.clear()
        if text:
            self.status_label.setText(text)

    def _notify(self, message: str, level: str = "info") -> None:
        self.status_label.setText(str(message))
        if self.host is not None:
            try:
                self.host.notify(str(message), level)
            except Exception:  # noqa: BLE001
                pass

    def _run(self, fn, on_ok, text: str = "") -> None:
        if self._busy:
            self._notify("上一个操作还没结束，请稍候或先取消。", "warning")
            return
        self._token += 1
        token = self._token
        self._callbacks[token] = on_ok
        self._set_busy(True, text)
        self.pool.start(_Job(token, fn, self.signals))

    def _on_job_ok(self, token: int, result) -> None:
        callback = self._callbacks.pop(token, None)
        self._set_busy(False)
        if callback is not None:
            callback(result)

    def _on_job_error(self, token: int, message: str, kind: str) -> None:
        self._callbacks.pop(token, None)
        self._set_busy(False)
        self._notify(message, "info" if kind == "cancel" else "error")
        if kind == "error":
            try:
                self.refresh()
            except Exception:  # noqa: BLE001
                pass

    def _on_job_progress(self, token: int, percent: int, text: str) -> None:
        if token != self._token:
            return
        self.progress.setValue(max(0, min(100, percent)))
        if text:
            self.status_label.setText(text)

    def cancel_current(self) -> None:
        if self._busy:
            self.cancel_event.set()
            self.status_label.setText("正在取消…")

    # ------------------------------------------------------------------
    # 连接
    # ------------------------------------------------------------------
    def connect_server(self) -> None:
        host = self.host_edit.text().strip()
        if not host:
            self._notify("请先填写服务器地址。", "warning")
            self.host_edit.setFocus()
            return
        port = self.port_spin.value()
        user = self.user_edit.text().strip() or "anonymous"
        password = self.pass_edit.text()

        def job(_report):
            welcome = self.session.connect(host, port, user, password)
            current = self.session.pwd()
            return welcome, current, self.session.list_dir()

        def done(result):
            welcome, current, entries = result
            self._set_connected(True)
            self.remote_path = current
            self.path_edit.setText(current)
            self._populate(entries)
            first_line = (welcome or "").splitlines()[0] if welcome else "登录成功"
            self._notify(f"已连接 {host}：{first_line}", "success")

        self._run(job, done, f"正在连接 {host}:{port} …")

    def disconnect_server(self) -> None:
        def job(_report):
            self.session.close()
            return True

        def done(_result):
            self._set_connected(False)
            self.tree.clear()
            self._entries = []
            self.remote_path = "/"
            self.path_edit.setText("")
            self._notify("已断开连接。", "info")

        self._run(job, done, "正在断开…")

    # ------------------------------------------------------------------
    # 浏览
    # ------------------------------------------------------------------
    def _populate(self, entries: list[FtpEntry]) -> None:
        self._entries = list(entries)
        self.tree.clear()
        for entry in entries:
            item = FtpItem([entry.name, entry.size_text, entry.modified])
            item.setData(1, Qt.ItemDataRole.UserRole, 0 if entry.is_dir else entry.size)
            item.setData(0, Qt.ItemDataRole.UserRole, entry)
            item.setIcon(0, icons.file_icon(entry.name, is_dir=entry.is_dir))
            if not entry.is_dir:
                item.setToolTip(1, f"{entry.size} 字节（{human_size(entry.size)}）")
            self.tree.addTopLevelItem(item)
        self.status_label.setText(
            f"{self.remote_path} — 共 {len(entries)} 项（{sum(1 for e in entries if e.is_dir)} 个文件夹）"
        )

    def refresh(self) -> None:
        if not self.session.connected:
            return

        def job(_report):
            return self.session.pwd(), self.session.list_dir()

        def done(result):
            current, entries = result
            self.remote_path = current
            self.path_edit.setText(current)
            self._populate(entries)

        self._run(job, done, "正在读取目录…")

    def go_path(self) -> None:
        target = self.path_edit.text().strip() or "/"
        self._enter_path(target)

    def _enter_path(self, target: str) -> None:
        def job(_report):
            return self.session.pwd(), self.session.list_dir(target)

        def done(result):
            current, entries = result
            self.remote_path = current
            self.path_edit.setText(current)
            self._populate(entries)

        self._run(job, done, f"正在进入 {target} …")

    def go_up(self) -> None:
        self._enter_path(_parent(self.remote_path or self.path_edit.text().strip() or "/"))

    def _selected_entries(self) -> list[FtpEntry]:
        result: list[FtpEntry] = []
        for item in self.tree.selectedItems():
            entry = item.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(entry, FtpEntry):
                result.append(entry)
        return result

    def _on_item_activated(self, item: QTreeWidgetItem, _column: int) -> None:
        entry = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(entry, FtpEntry):
            return
        if entry.is_dir:
            self._enter_path(_join(self.remote_path, entry.name))
        else:
            self.download_selected()

    # ------------------------------------------------------------------
    # 传输
    # ------------------------------------------------------------------
    def _local_target_dir(self) -> Path:
        try:
            path = Path(self.host.get_active_path())
        except Exception:  # noqa: BLE001
            return Path.home()
        if path.is_file():
            path = path.parent
        return path if path.is_dir() else Path.home()

    def download_selected(self) -> None:
        entries = [e for e in self._selected_entries() if not e.is_dir]
        if not entries:
            self._notify("请先选中要下载的文件（文件夹需要逐个文件下载）。", "warning")
            return
        target_dir = self._local_target_dir()
        base = self.remote_path
        plan = [(entry, unique_destination(target_dir / entry.name)) for entry in entries]
        total = sum(entry.size for entry, _dest in plan) or 0
        cancel = self.cancel_event

        def job(report):
            offset = 0
            saved: list[Path] = []
            for entry, dest in plan:
                remote = _join(base, entry.name)
                size = entry.size or 0

                def progress(done: int, _expected: int, offset=offset, size=size, name=entry.name):
                    percent = int((offset + done) / total * 100) if total else 0
                    report(percent, f"正在下载 {name}（{human_size(done)} / {human_size(size)}）")

                self.session.download(remote, dest, progress=progress, cancel=cancel)
                offset += size
                saved.append(dest)
            report(100, "下载完成")
            return saved

        def done(saved):
            self._notify(f"已下载 {len(saved)} 个文件到 {target_dir}", "success")
            try:
                self.host.refresh_panels()
            except Exception:  # noqa: BLE001
                pass

        self._run(job, done, f"正在下载 {len(plan)} 个文件…")

    def upload_files(self) -> None:
        start_dir = str(self._local_target_dir())
        selected, _flt = QFileDialog.getOpenFileNames(self, "选择要上传的文件", start_dir, "所有文件 (*)")
        if not selected:
            return
        files = [Path(p) for p in selected]
        base = self.remote_path
        total = sum(p.stat().st_size for p in files if p.is_file()) or 0
        cancel = self.cancel_event

        def job(report):
            offset = 0
            for path in files:
                size = path.stat().st_size
                remote = _join(base, path.name)

                def progress(done: int, _expected: int, offset=offset, name=path.name):
                    percent = int((offset + done) / total * 100) if total else 0
                    report(percent, f"正在上传 {name}（{human_size(done)}）")

                self.session.upload(path, remote, progress=progress, cancel=cancel)
                offset += size
            report(100, "上传完成")
            return self.session.list_dir()

        def done(entries):
            self._populate(entries)
            self._notify(f"已上传 {len(files)} 个文件到 {base}", "success")

        self._run(job, done, f"正在上传 {len(files)} 个文件…")

    # ------------------------------------------------------------------
    # 远程文件操作
    # ------------------------------------------------------------------
    def new_folder(self) -> None:
        name, ok = QInputDialog.getText(self, "新建文件夹", "文件夹名称：")
        if not ok:
            return
        name = (name or "").strip()
        error = validate_filename(name)
        if error:
            self._notify(error, "warning")
            return
        target = _join(self.remote_path, name)

        def job(_report):
            self.session.mkdir(target)
            return self.session.list_dir()

        self._run(job, lambda entries: self._after_change(entries, f"已创建文件夹 {name}"),
                  f"正在创建 {name} …")

    def rename_selected(self) -> None:
        entries = self._selected_entries()
        if len(entries) != 1:
            self._notify("请选中一个文件或文件夹。", "warning")
            return
        entry = entries[0]
        new_name, ok = QInputDialog.getText(self, "重命名", "新名称：", text=entry.name)
        if not ok:
            return
        new_name = (new_name or "").strip()
        error = validate_filename(new_name)
        if error:
            self._notify(error, "warning")
            return
        if new_name == entry.name:
            return
        source = _join(self.remote_path, entry.name)
        target = _join(self.remote_path, new_name)

        def job(_report):
            self.session.rename(source, target)
            return self.session.list_dir()

        self._run(job, lambda items: self._after_change(items, f"已重命名为 {new_name}"),
                  f"正在重命名 {entry.name} …")

    def delete_selected(self) -> None:
        entries = self._selected_entries()
        if not entries:
            self._notify("请先选中要删除的项目。", "warning")
            return
        names = "、".join(e.name for e in entries[:5]) + ("…" if len(entries) > 5 else "")
        reply = QMessageBox.question(
            self, "删除远程文件",
            f"确定要删除以下 {len(entries)} 项吗？\n{names}\n\n注意：FTP 删除后无法恢复。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        base = self.remote_path

        def job(_report):
            for entry in entries:
                target = _join(base, entry.name)
                if entry.is_dir:
                    self.session.remove_dir(target)
                else:
                    self.session.delete(target)
            return self.session.list_dir()

        self._run(job, lambda items: self._after_change(items, f"已删除 {len(entries)} 项"),
                  "正在删除…")

    def _after_change(self, entries, message: str) -> None:
        self._populate(entries)
        self._notify(message, "success")

    # ------------------------------------------------------------------
    # 关闭
    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt 命名
        self.cancel_event.set()
        try:
            self.pool.waitForDone(2000)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.session.close()
        except Exception:  # noqa: BLE001
            pass
        if self._on_closed is not None:
            try:
                self._on_closed(self)
            except Exception:  # noqa: BLE001
                pass
        event.accept()
