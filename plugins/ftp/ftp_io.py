"""FTP 客户端的数据层（不依赖 Qt，便于单元测试）。

只使用标准库 ``ftplib``，支持：

* 登录（UTF-8 失败时自动改用 GBK，兼容中文文件名）
* 目录列表（优先 MLSD，失败回退 LIST 的 Unix / DOS 两种格式）
* 下载、上传（带进度回调与取消）
* 新建文件夹、重命名、删除
"""
from __future__ import annotations

import ftplib
import os
import re
import socket
import threading
from dataclasses import dataclass
from pathlib import Path

#: 默认连接超时（秒）
DEFAULT_TIMEOUT = 15.0
#: 传输分块大小
CHUNK_SIZE = 64 * 1024


class FtpError(Exception):
    """可直接展示给用户的中文错误。"""


class FtpCancelled(Exception):
    """用户取消了传输。"""


@dataclass
class FtpEntry:
    """远程目录中的一项。"""

    name: str
    size: int = 0
    is_dir: bool = False
    modified: str = ""

    @property
    def size_text(self) -> str:
        return "<文件夹>" if self.is_dir else _human_size(self.size)


def _human_size(size: int) -> str:
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


_UNIX_RE = re.compile(
    r"^([-dlbcps])[rwxsStT-]{9}\s+\d+\s+\S+\s+\S+\s+(\d+)\s+"
    r"(\S+\s+\d+\s+[\d:]+)\s+(.*)$"
)
_DOS_RE = re.compile(
    r"^(\d{2}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})\s+(\d{1,2}:\d{2}\s*[AP]M)\s+(<DIR>|\d+)\s+(.*)$",
    re.IGNORECASE,
)


def parse_list_line(line: str) -> FtpEntry | None:
    """解析一行 ``LIST`` 输出（Unix 或 DOS 格式），无法识别返回 None。"""
    text = (line or "").rstrip("\r\n")
    if not text or text.lower().startswith("total "):
        return None

    match = _UNIX_RE.match(text)
    if match:
        kind, size, when, name = match.groups()
        name = _strip_link_target(name)
        if name in (".", ".."):
            return None
        return FtpEntry(name=name, size=int(size or 0), is_dir=kind == "d", modified=when.strip())

    match = _DOS_RE.match(text)
    if match:
        when, clock, size, name = match.groups()
        name = name.strip()
        if name in (".", ".."):
            return None
        is_dir = size.upper() == "<DIR>"
        return FtpEntry(
            name=name,
            size=0 if is_dir else int(size),
            is_dir=is_dir,
            modified=f"{when} {clock.strip()}",
        )
    return None


def _strip_link_target(name: str) -> str:
    """``链接名 -> 目标`` 只保留链接名本身。"""
    if " -> " in name:
        return name.split(" -> ", 1)[0].strip()
    return name.strip()


def parse_mlsd_facts(name: str, facts: dict) -> FtpEntry:
    """把 ``mlsd()`` 返回的 (name, facts) 转换成 FtpEntry。"""
    entry_type = str(facts.get("type", "")).lower()
    is_dir = "dir" in entry_type
    size = 0
    if not is_dir:
        try:
            size = int(facts.get("size", 0) or 0)
        except (TypeError, ValueError):
            size = 0
    modified = str(facts.get("modify", "") or "")
    if len(modified) >= 14 and modified[:14].isdigit():
        modified = (
            f"{modified[0:4]}-{modified[4:6]}-{modified[6:8]} "
            f"{modified[8:10]}:{modified[10:12]}"
        )
    return FtpEntry(name=name, size=size, is_dir=is_dir, modified=modified)


def describe_ftp_error(exc: BaseException, host: str = "") -> str:
    """把 ftplib / socket 异常翻译成中文提示。"""
    if isinstance(exc, FtpError):
        return str(exc)
    if isinstance(exc, FtpCancelled):
        return "操作已取消。"
    if isinstance(exc, socket.gaierror):
        target = f"“{host}”" if host else "服务器地址"
        return f"无法解析主机名：{target}。请检查地址拼写和网络连接。"
    if isinstance(exc, ConnectionRefusedError):
        return "服务器拒绝连接：端口可能不正确，或 FTP 服务未启动。"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return "连接超时：服务器没有响应，请检查地址、端口和防火墙设置。"
    if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError)):
        return "连接被服务器中断，请稍后重试。"
    if isinstance(exc, ftplib.error_perm):
        text = str(exc)
        code = _error_code(text)
        if code in (530, 531, 532):
            return "登录失败：用户名或密码不正确，或该账号没有登录权限。"
        if code == 550:
            return "服务器拒绝操作（550）：文件不存在，或没有该目录的读写权限。"
        if code == 553:
            return "服务器拒绝创建文件（553）：文件名可能包含非法字符。"
        if code in (500, 502, 504):
            return f"服务器不支持该命令（{code}），可能是权限限制或服务配置问题。"
        return f"服务器拒绝了操作：{text}"
    if isinstance(exc, ftplib.error_temp):
        code = _error_code(str(exc))
        if code == 421:
            return "服务器暂时不可用（421）：可能连接数过多或服务正在维护。"
        return f"服务器暂时无法处理：{exc}"
    if isinstance(exc, ftplib.error_reply):
        return f"服务器返回了意外的应答：{exc}"
    if isinstance(exc, ftplib.error_proto):
        return f"服务器应答格式错误，可能不是标准的 FTP 服务：{exc}"
    if isinstance(exc, OSError):
        return f"网络或文件操作失败：{exc}"
    return f"操作失败：{exc}"


def _error_code(text: str) -> int | None:
    match = re.match(r"\s*(\d{3})", text or "")
    return int(match.group(1)) if match else None


class FtpSession:
    """一个 FTP 连接。所有方法都应在同一个线程调用（窗口里用单线程池保证）。"""

    def __init__(self) -> None:
        self.ftp: ftplib.FTP | None = None
        self.host = ""
        self.encoding = "utf-8"

    # ------------------------------------------------------------------
    # 连接
    # ------------------------------------------------------------------
    @property
    def connected(self) -> bool:
        return self.ftp is not None

    def connect(
        self,
        host: str,
        port: int = 21,
        user: str = "anonymous",
        password: str = "",
        timeout: float = DEFAULT_TIMEOUT,
        encoding: str | None = None,
        passive: bool = True,
    ) -> str:
        """连接并登录，返回服务器欢迎语。"""
        self.close()
        host = (host or "").strip()
        if not host:
            raise FtpError("请填写服务器地址。")
        candidates = [encoding] if encoding else ["utf-8", "gbk"]
        last_decode_error: Exception | None = None
        for candidate in candidates:
            client = ftplib.FTP(timeout=timeout)
            client.encoding = candidate
            try:
                welcome = client.connect(host, int(port) or 21)
                client.login(user or "anonymous", password or "")
                client.set_pasv(bool(passive))
                try:
                    client.voidcmd("TYPE I")
                except ftplib.all_errors:
                    pass
            except UnicodeDecodeError as exc:  # 服务器文件名不是该编码
                last_decode_error = exc
                _quiet_close(client)
                continue
            except ftplib.all_errors as exc:
                _quiet_close(client)
                raise FtpError(describe_ftp_error(exc, host)) from exc
            self.ftp = client
            self.host = host
            self.encoding = candidate
            return welcome
        message = "服务器返回的文件名既不是 UTF-8 也不是 GBK 编码。"
        if last_decode_error is not None:
            message += "可尝试其它服务器编码，或改用支持 UTF-8 的服务器。"
        raise FtpError(message)

    def close(self) -> None:
        if self.ftp is not None:
            try:
                self.ftp.quit()
            except Exception:  # noqa: BLE001 - 关闭失败不影响后续
                _quiet_close(self.ftp)
            self.ftp = None

    def _require(self) -> ftplib.FTP:
        if self.ftp is None:
            raise FtpError("尚未连接到 FTP 服务器。")
        return self.ftp

    # ------------------------------------------------------------------
    # 目录
    # ------------------------------------------------------------------
    def pwd(self) -> str:
        try:
            return self._require().pwd()
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc

    def cwd(self, path: str) -> None:
        try:
            self._require().cwd(path)
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc

    def list_dir(self, path: str | None = None) -> list[FtpEntry]:
        """列出目录内容；``path`` 不为空时先切换过去。"""
        client = self._require()
        if path:
            self.cwd(path)
        entries: list[FtpEntry] = []
        try:
            for name, facts in client.mlsd():
                if name in (".", ".."):
                    continue
                entries.append(parse_mlsd_facts(name, facts))
        except ftplib.all_errors:
            entries = []
            lines: list[str] = []
            try:
                client.retrlines("LIST", lines.append)
            except ftplib.all_errors as exc:
                raise FtpError(describe_ftp_error(exc, self.host)) from exc
            for line in lines:
                entry = parse_list_line(line)
                if entry is not None:
                    entries.append(entry)
        entries.sort(key=lambda item: (not item.is_dir, item.name.lower()))
        return entries

    def mkdir(self, name: str) -> None:
        try:
            self._require().mkd(name)
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc

    def remove_dir(self, name: str) -> None:
        try:
            self._require().rmd(name)
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc

    def delete(self, name: str) -> None:
        try:
            self._require().delete(name)
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc

    def rename(self, old: str, new: str) -> None:
        try:
            self._require().rename(old, new)
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc

    def size(self, remote: str) -> int:
        try:
            value = self._require().size(remote)
        except ftplib.all_errors:
            return 0
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0

    # ------------------------------------------------------------------
    # 传输
    # ------------------------------------------------------------------
    def download(
        self,
        remote: str,
        local: str | os.PathLike,
        progress=None,
        cancel: threading.Event | None = None,
        blocksize: int = CHUNK_SIZE,
    ) -> int:
        """下载到本地；先写 ``.part`` 临时文件，完成后再改名。"""
        client = self._require()
        local_path = Path(local)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        expected = self.size(remote)
        temp = local_path.with_name(local_path.name + ".part")
        done = 0

        def callback(chunk: bytes) -> None:
            nonlocal done
            if cancel is not None and cancel.is_set():
                raise FtpCancelled()
            handle.write(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, expected)

        try:
            with open(temp, "wb") as handle:
                client.retrbinary(f"RETR {remote}", callback, blocksize)
        except BaseException:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        os.replace(temp, local_path)
        if progress is not None:
            progress(done, expected)
        return done

    def upload(
        self,
        local: str | os.PathLike,
        remote: str,
        progress=None,
        cancel: threading.Event | None = None,
        blocksize: int = CHUNK_SIZE,
    ) -> int:
        """上传本地文件到远程路径。"""
        client = self._require()
        local_path = Path(local)
        if not local_path.is_file():
            raise FtpError(f"本地文件不存在：{local_path}")
        total = local_path.stat().st_size
        reader = _ProgressReader(local_path, total, progress, cancel)
        try:
            client.storbinary(f"STOR {remote}", reader, blocksize)
        except ftplib.all_errors as exc:
            raise FtpError(describe_ftp_error(exc, self.host)) from exc
        finally:
            reader.close()
        return reader.done


class _ProgressReader:
    """给 ``storbinary`` 用的文件包装，负责进度与取消。"""

    def __init__(self, path: Path, total: int, progress=None, cancel=None) -> None:
        self.total = total
        self.done = 0
        self._progress = progress
        self._cancel = cancel
        self._handle = open(path, "rb")

    def read(self, size: int = -1) -> bytes:
        if self._cancel is not None and self._cancel.is_set():
            raise FtpCancelled()
        data = self._handle.read(size)
        if data:
            self.done += len(data)
            if self._progress is not None:
                self._progress(self.done, self.total)
        return data

    def close(self) -> None:
        try:
            self._handle.close()
        except OSError:
            pass


def _quiet_close(client: ftplib.FTP) -> None:
    try:
        client.close()
    except Exception:  # noqa: BLE001
        pass
