# -*- coding: utf-8 -*-
"""Compatibility and integration tests for the Replay Coach storage boundary."""
from __future__ import annotations

from pathlib import Path

from apps.replay_coach.ots_db import OTSRosterDatabase
from apps.replay_coach.server import ReplayCoachAppState
from apps.replay_coach.storage import ReplayCoachStorage, resolve_user_database_path


def test_ots_database_accepts_explicit_storage_object(tmp_path: Path) -> None:
    db_path = tmp_path / "shared.duckdb"
    storage = ReplayCoachStorage(db_path=db_path)
    db = OTSRosterDatabase(storage=storage)
    try:
        row = db.save_roster(
            roster_id="storage_contract_team",
            display_name="Storage Contract Team",
            trainer_hint="Local Player",
            paste_text="Charizard @ Choice Specs\nAbility: Solar Power\nLevel: 50\n",
        )
        assert row["roster_id"] == "storage_contract_team"
        assert db.get_roster("storage_contract_team") is not None
        assert db.storage is storage
        assert db.conn is storage.connection
        assert db.db_path == resolve_user_database_path(db_path=db_path)
    finally:
        db.close()


def test_ots_database_explicit_db_path_remains_supported(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_api.duckdb"
    db = OTSRosterDatabase(db_path=db_path)
    try:
        assert db.db_path == db_path.resolve()
        assert db.storage.db_path == db_path.resolve()
        assert db.get_roster("treces_gc_char_y_v4") is not None
    finally:
        db.close()


def test_app_state_reuses_one_storage_for_server_and_replay_database(tmp_path: Path) -> None:
    db_path = tmp_path / "app_state.duckdb"
    storage = ReplayCoachStorage(db_path=db_path)
    app = ReplayCoachAppState(
        preload_sample=False,
        db_path=db_path,
        device="cpu",
        storage=storage,
    )
    try:
        assert app.storage is storage
        assert app.ots_db.storage is storage
        assert app.ots_db.db_path == db_path.resolve()
        assert app.ots_db.conn is storage.connection
    finally:
        app.close()


def test_app_state_close_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "close_once.duckdb"
    storage = ReplayCoachStorage(db_path=db_path)
    app = ReplayCoachAppState(
        preload_sample=False,
        db_path=db_path,
        device="cpu",
        storage=storage,
    )

    app.close()
    app.close()

