import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class DatabaseManager:
    """Execute read-only SQLite queries against the football database.

    Security is enforced by multiple layers:
      1. SQLite is opened with mode=ro.
      2. PRAGMA query_only is enabled.
      3. SQLite's authorizer allows reads/selects only.
      4. Only one SELECT/WITH statement is accepted.
      5. Query execution time and returned row count are limited.

    This class protects database operations. It does not classify natural-
    language questions; unsupported questions (for example, fan counts)
    must be refused by the LLM/application layer because those questions
    cannot be identified reliably from SQL text alone.
    """

    _DANGEROUS_FUNCTIONS = {
        "load_extension",
        "readfile",
        "writefile",
        "fts3_tokenizer",
        "edit",
        "eval",
    }

    def __init__(
        self,
        db_path: str | Path = "football.db",
        query_timeout_seconds: float = 8.0,
        max_rows: int = 1000,
        max_sql_length: int = 20000,
    ) -> None:
        self.db_path = Path(db_path).expanduser().resolve()
        self.query_timeout_seconds = float(query_timeout_seconds)
        self.max_rows = int(max_rows)
        self.max_sql_length = int(max_sql_length)
        self._lock = threading.Lock()
        self._closed = False

        if not self.db_path.is_file():
            raise FileNotFoundError(f"Database file not found: {self.db_path}")
        if self.query_timeout_seconds <= 0:
            raise ValueError("query_timeout_seconds must be positive")
        if self.max_rows < 1:
            raise ValueError("max_rows must be at least 1")
        if self.max_sql_length < 1:
            raise ValueError("max_sql_length must be positive")

        # Path.as_uri() correctly handles spaces and Windows paths.
        db_uri = self.db_path.as_uri() + "?mode=ro"
        self.conn = sqlite3.connect(
            db_uri,
            uri=True,
            timeout=5.0,
            check_same_thread=False,
        )

        # Apply query_only before installing the authorizer, because PRAGMA
        # operations are intentionally denied after initialization.
        self.conn.execute("PRAGMA query_only = ON")

        # Only allow reading application tables/views in the main database.
        self._allowed_objects = self._load_database_objects()
        self.conn.set_authorizer(self._authorize)

    def _load_database_objects(self) -> set[str]:
        cursor = self.conn.cursor()
        try:
            cursor.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type IN ('table', 'view')
                  AND name NOT LIKE 'sqlite_%'
                """
            )
            return {str(row[0]) for row in cursor.fetchall()}
        finally:
            cursor.close()

    def _authorize(
        self,
        action: int,
        arg1: str | None,
        arg2: str | None,
        database_name: str | None,
        trigger_name: str | None,
    ) -> int:
        """SQLite authorizer: default-deny, with a small read-only allowlist."""
        if action == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK

        recursive_action = getattr(sqlite3, "SQLITE_RECURSIVE", None)
        if recursive_action is not None and action == recursive_action:
            return sqlite3.SQLITE_OK

        if action == sqlite3.SQLITE_READ:
            table_name = arg1 or ""
            if database_name not in (None, "main"):
                return sqlite3.SQLITE_DENY
            if table_name.startswith("sqlite_"):
                return sqlite3.SQLITE_DENY
            if table_name not in self._allowed_objects:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        if action == sqlite3.SQLITE_FUNCTION:
            # SQLite normally supplies the function name in arg2.
            function_name = (arg2 or arg1 or "").lower()
            if function_name in self._DANGEROUS_FUNCTIONS:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        # This denies INSERT/UPDATE/DELETE, DDL, PRAGMA, ATTACH/DETACH,
        # transaction control, savepoints, and all unlisted operations.
        return sqlite3.SQLITE_DENY

    @staticmethod
    def _remove_leading_comments(sql: str) -> str:
        """Remove SQL comments before checking the first statement keyword."""
        remaining = sql.lstrip()

        while remaining:
            if remaining.startswith("--"):
                newline_index = remaining.find("\n")
                if newline_index == -1:
                    return ""
                remaining = remaining[newline_index + 1 :].lstrip()
                continue

            if remaining.startswith("/*"):
                end_index = remaining.find("*/", 2)
                if end_index == -1:
                    return ""
                remaining = remaining[end_index + 2 :].lstrip()
                continue

            break

        return remaining

    def is_safe_query(self, sql: Any) -> bool:
        if not isinstance(sql, str):
            return False
        if not sql.strip() or len(sql) > self.max_sql_length:
            return False

        cleaned_sql = self._remove_leading_comments(sql)
        return bool(re.match(r"^(SELECT|WITH)\b", cleaned_sql, re.IGNORECASE))

    def execute_query(self, sql: str) -> dict[str, Any]:
        if not self.is_safe_query(sql):
            return {
                "error": "Access denied: only one read-only SELECT/WITH query is allowed."
            }

        cursor: sqlite3.Cursor | None = None
        deadline = time.monotonic() + self.query_timeout_seconds

        def interrupt_if_too_slow() -> int:
            return 1 if time.monotonic() > deadline else 0

        # Keep the lock through cleanup as well as execution. This prevents one
        # request from clearing another request's SQLite progress handler.
        with self._lock:
            try:
                if self._closed:
                    return {"error": "Database connection is closed."}

                cursor = self.conn.cursor()
                self.conn.set_progress_handler(interrupt_if_too_slow, 10000)

                # sqlite3.Cursor.execute rejects multiple SQL statements.
                cursor.execute(sql)

                if cursor.description is None:
                    return {"error": "The query did not return a result set."}

                columns = [description[0] for description in cursor.description]
                rows = cursor.fetchmany(self.max_rows + 1)

                if len(rows) > self.max_rows:
                    return {
                        "error": (
                            f"Result limit exceeded: maximum {self.max_rows} rows. "
                            "Please narrow the query or add LIMIT."
                        )
                    }

                return {
                    "columns": columns,
                    "data": [list(row) for row in rows],
                }

            except sqlite3.ProgrammingError as exc:
                message = str(exc)
                if "one statement at a time" in message.lower():
                    return {"error": "Access denied: multiple SQL statements are not allowed."}
                return {"error": message}

            except sqlite3.OperationalError as exc:
                message = str(exc)
                if "interrupted" in message.lower():
                    return {
                        "error": (
                            f"Query timeout: execution exceeded "
                            f"{self.query_timeout_seconds:g} seconds."
                        )
                    }
                if "not authorized" in message.lower() or "authorization denied" in message.lower():
                    return {"error": "Access denied: this SQL operation is not permitted."}
                return {"error": message}

            except sqlite3.Error as exc:
                message = str(exc)
                if "not authorized" in message.lower():
                    return {"error": "Access denied: this SQL operation is not permitted."}
                return {"error": message}

            finally:
                try:
                    self.conn.set_progress_handler(None, 0)
                except sqlite3.Error:
                    pass
                if cursor is not None:
                    cursor.close()

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self.conn.close()
                self._closed = True
