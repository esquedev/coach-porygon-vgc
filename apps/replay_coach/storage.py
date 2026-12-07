# -*- coding: utf-8 -*-
"""Local persistent-user-data storage configuration.

This module owns database path resolution and the lifecycle of the single
persistent DuckDB connection used by the Replay Coach. It deliberately does
not create, migrate, or query application tables; that remains the responsibility
of the repository/model layer.
"""
from __future__ import annotations

import os
from pathlib import Path
import threading
from typing import Any, Optional

import duckdb


DEFAULT_USER_DATABASE_RELATIVE_PATH = Path("data/replay_coach_ots.duckdb")
ENV_DATABASE_PATH = "COACH_PORYGON_DATABASE_PATH"


def resolve_user_database_path(
    db_path: Optional[Path | str] = None,
    app_root: Optional[Path] = None,
) -> Path:
    """Resolve a user database path consistently for launcher and library use.

    Priority:
    1. An explicit `db_path` argument.
    2. The `COACH_PORYGON_DATABASE_PATH` environment variable.
    3. The repository/application-root-relative default path.

    Relative explicit and environment paths are anchored to `app_root` so direct
    server invocation cannot create a database in an unrelated working directory.
    """
    root = (app_root or Path(__file__).resolve().parents[2]).resolve()

    raw: Optional[str] = None
    if db_path is not None:
        raw = str(db_path)
    elif os.environ.get(ENV_DATABASE_PATH):
        raw = os.environ[ENV_DATABASE_PATH]

    if raw:
        if raw.strip() == ":memory:":
            return Path(":memory:")
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = root / path
        return path.resolve()

    return (root / DEFAULT_USER_DATABASE_RELATIVE_PATH).resolve()


class ReplayCoachStorage:
    """Own the local persistent DuckDB connection and serialization lock."""

    def __init__(
        self,
        db_path: Optional[Path | str] = None,
        app_root: Optional[Path] = None,
    ) -> None:
        self.db_path = resolve_user_database_path(db_path=db_path, app_root=app_root)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        # Repeated reads/writes in this process are serialized. Thread-local
        # repository cursors can be added later without changing this boundary.
        self._lock = threading.RLock()
        self._closed = False
        self.connection = duckdb.connect(str(self.db_path))

    def execute(self, sql: str, parameters: Optional[list | tuple] = None) -> Any:
        """Execute a read or write statement under the storage lock."""
        with self._lock:
            if parameters:
                return self.connection.execute(sql, parameters)
            return self.connection.execute(sql)

    def fetchone(self, sql: str, parameters: Optional[list | tuple] = None) -> Any:
        """Return one row atomically under the storage lock."""
        with self._lock:
            cur = self.connection.execute(sql, parameters) if parameters else self.connection.execute(sql)
            return cur.fetchone()

    def fetchall(self, sql: str, parameters: Optional[list | tuple] = None) -> list:
        """Return all rows atomically under the storage lock."""
        with self._lock:
            cur = self.connection.execute(sql, parameters) if parameters else self.connection.execute(sql)
            return cur.fetchall()

    def close(self) -> None:
        """Close the persistent local DuckDB connection idempotently."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self.connection.close()

    def __enter__(self) -> "ReplayCoachStorage":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
