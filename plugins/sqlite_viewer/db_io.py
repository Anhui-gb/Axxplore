"""SQLite 读写封装（纯逻辑，不依赖 PyQt，可单元测试）。

设计原则：
    * **默认只读**：用 ``mode=ro`` 打开，物理上无法写库，避免误改与抢锁；
    * 只有用户显式切换到编辑模式才用读写连接，并且切换前自动备份 ``.bak``；
    * 所有错误都翻译成中文，界面直接展示，不把 sqlite3 的英文异常抛给用户。
"""
from __future__ import annotations

import sqlite3
import time
import urllib.parse
from pathlib import Path

#: 查询结果最多返回的行数（界面还要二次截断），防止一条 SELECT 把内存打满
MAX_QUERY_ROWS = 5000
#: 打开数据库时的等待秒数，超时按"被占用"处理
LOCK_TIMEOUT = 2.0


class DbError(Exception):
    """数据库操作错误（中文消息可直接展示）。"""


def quote_ident(name: str) -> str:
    """把表名/列名包成安全的双引号标识符。"""
    return '"' + str(name).replace('"', '""') + '"'


def _friendly(exc: Exception, *, readonly: bool) -> str:
    """把 sqlite3 的异常翻译成中文说明。"""
    text = str(exc)
    if "readonly database" in text or "attempt to write" in text:
        return "当前是只读模式，不能执行写入语句。先点“切换为可编辑”。"
    if "database is locked" in text:
        return "数据库被其他程序占用（可能正在写入），请关闭占用它的程序后重试。"
    if "file is not a database" in text or "file is encrypted" in text:
        return "这不是有效的 SQLite 数据库文件（可能已加密或格式不符）。"
    if "no such table" in text:
        return f"表不存在：{text}"
    if "no such column" in text:
        return f"列不存在：{text}"
    if "syntax error" in text:
        return f"SQL 语法错误：{text}"
    if "unable to open database file" in text:
        return "无法打开数据库文件（路径不存在或没有权限）。"
    return text


class DbSession:
    """一个数据库连接会话。"""

    def __init__(self, path: str | Path, readonly: bool = True, timeout: float = LOCK_TIMEOUT):
        self.path = Path(path)
        self.readonly = readonly
        self._conn: sqlite3.Connection | None = None
        self._open(timeout)

    # -- 连接 ---------------------------------------------------------------
    def _open(self, timeout: float = LOCK_TIMEOUT) -> None:
        if not self.path.is_file():
            raise DbError(f"数据库文件不存在：{self.path}")
        try:
            if self.readonly:
                quoted = urllib.parse.quote(self.path.resolve().as_posix(), safe="/:")
                self._conn = sqlite3.connect(
                    f"file:{quoted}?mode=ro", uri=True, timeout=timeout, check_same_thread=False
                )
            else:
                self._conn = sqlite3.connect(str(self.path), timeout=timeout, check_same_thread=False)
            self._conn.text_factory = str
            self._conn.execute("SELECT 1").fetchone()
        except sqlite3.DatabaseError as exc:
            self._conn = None
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise DbError("数据库连接已关闭。")
        return self._conn

    def switch_to_write(self) -> None:
        """切换到读写连接（调用方必须先确认并完成备份）。"""
        if not self.readonly:
            return
        self.close()
        self.readonly = False
        self._open()

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
            self._conn = None

    # -- 信息 ---------------------------------------------------------------
    def info(self) -> dict:
        data = {
            "path": str(self.path),
            "size": self.path.stat().st_size,
            "page_size": None,
            "encoding": "?",
            "journal_mode": "?",
            "user_version": 0,
            "tables": 0,
            "views": 0,
        }
        try:
            data["page_size"] = self.conn.execute("PRAGMA page_size").fetchone()[0]
            data["encoding"] = self.conn.execute("PRAGMA encoding").fetchone()[0]
            data["journal_mode"] = self.conn.execute("PRAGMA journal_mode").fetchone()[0]
            data["user_version"] = self.conn.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.DatabaseError as exc:
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc
        try:
            data["tables"] = self.conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchone()[0]
            data["views"] = self.conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='view'"
            ).fetchone()[0]
        except sqlite3.DatabaseError:
            pass
        return data

    def objects(self) -> list[tuple[str, str, str]]:
        """返回 ``[(类型, 名称, 建表 SQL), ...]``。"""
        try:
            rows = self.conn.execute(
                "SELECT type, name, COALESCE(sql, '') FROM sqlite_master "
                "WHERE type IN ('table', 'view', 'index', 'trigger') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY type, name COLLATE NOCASE"
            ).fetchall()
        except sqlite3.DatabaseError as exc:
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc
        return [(str(row[0]), str(row[1]), str(row[2])) for row in rows]

    def columns(self, table: str) -> list[tuple[str, str, bool, bool]]:
        """返回 ``[(列名, 声明类型, 是否非空, 是否主键), ...]``。"""
        try:
            rows = self.conn.execute(f"PRAGMA table_info({quote_ident(table)})").fetchall()
        except sqlite3.DatabaseError as exc:
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc
        return [(str(row[1]), str(row[2] or ""), bool(row[3]), bool(row[5])) for row in rows]

    def row_count(self, table: str) -> int | None:
        try:
            return int(self.conn.execute(f"SELECT COUNT(*) FROM {quote_ident(table)}").fetchone()[0])
        except sqlite3.DatabaseError:
            return None

    # -- 数据 ---------------------------------------------------------------
    def fetch_rows(self, table: str, offset: int = 0, limit: int = 200) -> tuple[list[str], list[tuple]]:
        """分页读取表数据，返回 ``(列名, 行)``。"""
        sql = f"SELECT * FROM {quote_ident(table)} LIMIT ? OFFSET ?"
        try:
            cursor = self.conn.execute(sql, (int(limit), int(offset)))
            columns = [item[0] for item in cursor.description or []]
            rows = cursor.fetchall()
        except sqlite3.DatabaseError as exc:
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc
        return columns, rows

    def run_query(self, sql: str, limit: int = MAX_QUERY_ROWS) -> tuple[list[str], list[tuple], float, bool]:
        """执行查询语句，返回 ``(列名, 行, 耗时毫秒, 是否被截断)``。"""
        statement = (sql or "").strip()
        if not statement:
            raise DbError("请输入要执行的 SQL。")
        if self.readonly and not _looks_like_read(statement):
            raise DbError("当前是只读模式，只能执行 SELECT / PRAGMA / EXPLAIN。先点“切换为可编辑”。")
        started = time.perf_counter()
        try:
            cursor = self.conn.execute(statement)
            if cursor.description is None:
                if self.readonly:
                    raise DbError("该语句没有返回结果；只读模式下只能执行查询。")
                self.conn.commit()
                elapsed = (time.perf_counter() - started) * 1000
                return [], [(cursor.rowcount, cursor.lastrowid)], elapsed, False
            columns = [item[0] for item in cursor.description]
            rows = cursor.fetchmany(limit + 1)
        except sqlite3.DatabaseError as exc:
            self._safe_rollback()
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc
        truncated = len(rows) > limit
        if truncated:
            rows = rows[:limit]
        elapsed = (time.perf_counter() - started) * 1000
        return columns, rows, elapsed, truncated

    def execute(self, sql: str) -> tuple[int, int | None, float]:
        """执行写入语句（编辑模式），返回 ``(影响行数, lastrowid, 耗时毫秒)``。"""
        if self.readonly:
            raise DbError("当前是只读模式，先点“切换为可编辑”。")
        started = time.perf_counter()
        try:
            cursor = self.conn.execute(sql)
            self.conn.commit()
        except sqlite3.DatabaseError as exc:
            self._safe_rollback()
            raise DbError(_friendly(exc, readonly=self.readonly)) from exc
        return cursor.rowcount, cursor.lastrowid, (time.perf_counter() - started) * 1000

    def _safe_rollback(self) -> None:
        try:
            self.conn.rollback()
        except sqlite3.Error:
            pass

    # -- 备份 ---------------------------------------------------------------
    def backup_to(self, destination: str | Path) -> Path:
        """用 SQLite 在线备份 API 复制整个库（比复制文件更能处理 WAL）。"""
        destination = Path(destination)
        try:
            with sqlite3.connect(str(destination)) as target:
                self.conn.backup(target)
        except sqlite3.DatabaseError as exc:
            raise DbError(f"备份失败：{_friendly(exc, readonly=self.readonly)}") from exc
        return destination


def looks_like_read(sql: str) -> bool:
    """粗略判断是否为只读语句（只读连接本身也会兜底拦截写入）。"""
    head = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
    return head in ("SELECT", "PRAGMA", "EXPLAIN", "WITH", "VALUES")


_looks_like_read = looks_like_read


def format_value(value) -> str:
    """把单元格值转成展示文本。"""
    if value is None:
        return "NULL"
    if isinstance(value, bytes):
        head = value[:16].hex(" ").upper()
        return f"BLOB({len(value)} 字节) {head}{' …' if len(value) > 16 else ''}"
    if isinstance(value, float):
        return repr(value)
    return str(value)
