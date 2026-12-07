# -*- coding: utf-8 -*-
"""Tests for the replay-coach persistent storage lifecycle."""
from __future__ import annotations

import os
from pathlib import Path

from apps.replay_coach.storage import (
    ENV_DATABASE_PATH,
    ReplayCoachStorage,
    resolve_user_database_path,
)


def test_explicit_relative_database_path_is_anchored_to_app_root(tmp_path: Path) -> None:
    app_root = tmp_path / "app"
    app_root.mkdir()

    resolved = resolve_user_database_path(db_path="user/vault.duckdb", app_root=app_root)

    assert resolved == (app_root / "user" / "vault.duckdb").resolve()


def test_environment_database_path_is_anchored_to_app_root(tmp_path: Path, monkeypatch) -> None:
    app_root = tmp_path / "app"
    app_root.mkdir()
    monkeypatch.setenv(ENV_DATABASE_PATH, "local/player.duckdb")

    resolved = resolve_user_database_path(app_root=app_root)

    assert resolved == (app_root / "local" / "player.duckdb").resolve()


def test_default_database_path_is_not_cwd_dependent(tmp_path: Path, monkeypatch) -> None:
    app_root = tmp_path / "app"
    app_root.mkdir()
    unrelated_cwd = tmp_path / "elsewhere"
    unrelated_cwd.mkdir()
    monkeypatch.delenv(ENV_DATABASE_PATH, raising=False)

    before = os.getcwd()
    try:
        os.chdir(unrelated_cwd)
        resolved = resolve_user_database_path(app_root=app_root)
    finally:
        os.chdir(before)

    assert resolved == (app_root / "data" / "replay_coach_ots.duckdb").resolve()


def test_storage_creates_parent_and_executes_bound_select(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "coaching.duckdb"

    storage = ReplayCoachStorage(db_path=db_path)
    try:
        storage.execute("CREATE TABLE storage_probe (value VARCHAR)")
        storage.execute("INSERT INTO storage_probe VALUES (?)", ["preserved"])
        row = storage.fetchone("SELECT value FROM storage_probe WHERE value = ?", ["preserved"])
        assert row == ("preserved",)
    finally:
        storage.close()

    assert db_path.exists()


def test_storage_reopens_existing_database(tmp_path: Path) -> None:
    db_path = tmp_path / "persistent.duckdb"

    first = ReplayCoachStorage(db_path=db_path)
    try:
        first.execute("CREATE TABLE reopen_probe (value INTEGER)")
        first.execute("INSERT INTO reopen_probe VALUES (?)", [42])
    finally:
        first.close()

    reopened = ReplayCoachStorage(db_path=db_path)
    try:
        row = reopened.fetchone("SELECT value FROM reopen_probe")
        assert row == (42,)
    finally:
        reopened.close()
