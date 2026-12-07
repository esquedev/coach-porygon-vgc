# -*- coding: utf-8 -*-
"""Numbered forward schema migrations with pre-migration `.bak` safety backups."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Any, Callable, List, Optional, Tuple


def _table_columns(conn: Any, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info('{table_name}');").fetchall()
    return {str(r[1]).lower() for r in rows}


def _migrate_001_profile_and_deep_audit_k(conn: Any) -> None:
    """Create `user_profile_settings` and add `(regulation, num_mc)` columns to `lead_lab_deep_audits`."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profile_settings (
            profile_key VARCHAR PRIMARY KEY,
            showdown_nicknames VARCHAR NOT NULL DEFAULT '',
            active_regulation VARCHAR NOT NULL DEFAULT 'reg_md',
            updated_at VARCHAR NOT NULL
        );
        """
    )
    deep_cols = _table_columns(conn, "lead_lab_deep_audits")
    if deep_cols:
        if "regulation" not in deep_cols:
            conn.execute(
                "ALTER TABLE lead_lab_deep_audits ADD COLUMN regulation VARCHAR NOT NULL DEFAULT 'reg_mc';"
            )
        if "num_mc" not in deep_cols:
            conn.execute(
                "ALTER TABLE lead_lab_deep_audits ADD COLUMN num_mc INTEGER NOT NULL DEFAULT 128;"
            )


def _migrate_002_bo3_sessions_and_turns(conn: Any) -> None:
    """Create `bo3_sessions`, `bo3_session_games`, and `bo3_turn_analyses` persistence tables."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bo3_sessions (
            session_id VARCHAR PRIMARY KEY,
            title VARCHAR NOT NULL DEFAULT '',
            regulation VARCHAR NOT NULL DEFAULT 'reg_md',
            my_nicknames VARCHAR NOT NULL DEFAULT '',
            t1_roster_id VARCHAR,
            t2_roster_id VARCHAR,
            t1_paste VARCHAR NOT NULL DEFAULT '',
            t2_paste VARCHAR NOT NULL DEFAULT '',
            active_game_index INTEGER NOT NULL DEFAULT 0,
            summary_json VARCHAR NOT NULL DEFAULT '{}',
            created_at VARCHAR NOT NULL,
            updated_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bo3_session_games (
            game_key VARCHAR PRIMARY KEY,
            session_id VARCHAR NOT NULL,
            game_number INTEGER NOT NULL,
            pov_wire VARCHAR NOT NULL,
            my_player_name VARCHAR NOT NULL,
            opp_player_name VARCHAR NOT NULL,
            raw_input VARCHAR NOT NULL,
            parsed_json VARCHAR NOT NULL DEFAULT '{}',
            telemetry_csv_path VARCHAR NOT NULL DEFAULT '',
            updated_at VARCHAR NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS bo3_turn_analyses (
            turn_key VARCHAR PRIMARY KEY,
            session_id VARCHAR NOT NULL,
            game_number INTEGER NOT NULL,
            turn_number INTEGER NOT NULL,
            engine_version VARCHAR NOT NULL,
            rng_samples INTEGER NOT NULL,
            analysis_json VARCHAR NOT NULL,
            llm_comment VARCHAR NOT NULL DEFAULT '',
            llm_model VARCHAR NOT NULL DEFAULT '',
            updated_at VARCHAR NOT NULL
        );
        """
    )


def _migrate_003_telemetry_turns(conn: Any) -> None:
    """Create canonical `telemetry_turns` table (`1 row = 1 battle turn`)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS telemetry_turns (
            turn_record_id VARCHAR PRIMARY KEY,
            team_folder VARCHAR NOT NULL DEFAULT 'default',
            match_id VARCHAR NOT NULL,
            timestamp VARCHAR NOT NULL,
            turn INTEGER NOT NULL,
            regulation VARCHAR NOT NULL DEFAULT 'reg_md',
            format_name VARCHAR NOT NULL DEFAULT '',
            game_number INTEGER NOT NULL DEFAULT 1,
            replay_id VARCHAR NOT NULL DEFAULT '',
            trainer_1 VARCHAR NOT NULL,
            trainer_2 VARCHAR NOT NULL,
            trainer_1_elo VARCHAR NOT NULL DEFAULT '',
            trainer_2_elo VARCHAR NOT NULL DEFAULT '',
            trainer_1_active_1 VARCHAR NOT NULL DEFAULT 'None',
            trainer_1_active_2 VARCHAR NOT NULL DEFAULT 'None',
            trainer_2_active_1 VARCHAR NOT NULL DEFAULT 'None',
            trainer_2_active_2 VARCHAR NOT NULL DEFAULT 'None',
            trainer_1_moves VARCHAR NOT NULL DEFAULT '',
            trainer_2_moves VARCHAR NOT NULL DEFAULT '',
            damage_dealt_to_trainer_2 DOUBLE NOT NULL DEFAULT 0.0,
            damage_dealt_to_trainer_1 DOUBLE NOT NULL DEFAULT 0.0,
            faints_this_turn VARCHAR NOT NULL DEFAULT 'None',
            variance_events VARCHAR NOT NULL DEFAULT 'None',
            weather VARCHAR NOT NULL DEFAULT 'Clear',
            terrain VARCHAR NOT NULL DEFAULT 'None',
            field_conditions VARCHAR NOT NULL DEFAULT 'None',
            winner VARCHAR NOT NULL DEFAULT 'Unknown',
            nash_value DOUBLE NOT NULL DEFAULT 0.0,
            qre_value DOUBLE NOT NULL DEFAULT 0.0,
            actual_ev DOUBLE NOT NULL DEFAULT 0.0,
            cvar_10 DOUBLE NOT NULL DEFAULT 0.0,
            nash_regret DOUBLE NOT NULL DEFAULT 0.0,
            nash_pct DOUBLE NOT NULL DEFAULT 0.0,
            ieds_survived BOOLEAN NOT NULL DEFAULT TRUE,
            strict_dominated_by VARCHAR NOT NULL DEFAULT '',
            top_nash_action VARCHAR NOT NULL DEFAULT '',
            verdict_key VARCHAR NOT NULL DEFAULT '',
            skill_delta DOUBLE NOT NULL DEFAULT 0.0,
            luck_delta DOUBLE NOT NULL DEFAULT 0.0,
            telemetry_tags VARCHAR NOT NULL DEFAULT '',
            comment VARCHAR NOT NULL DEFAULT '',
            llm_model VARCHAR NOT NULL DEFAULT '',
            updated_at VARCHAR NOT NULL
        );
        """
    )


def _migrate_004_llm_profile_settings(conn: Any) -> None:
    """Add persistent Local LLM configuration columns (`llm_endpoint`, `llm_model`, `llm_auto_comment`)."""
    cols = _table_columns(conn, "user_profile_settings")
    if cols:
        if "llm_endpoint" not in cols:
            conn.execute(
                "ALTER TABLE user_profile_settings ADD COLUMN llm_endpoint VARCHAR NOT NULL DEFAULT '';"
            )
        if "llm_model" not in cols:
            conn.execute(
                "ALTER TABLE user_profile_settings ADD COLUMN llm_model VARCHAR NOT NULL DEFAULT '';"
            )
        if "llm_auto_comment" not in cols:
            conn.execute(
                "ALTER TABLE user_profile_settings ADD COLUMN llm_auto_comment BOOLEAN NOT NULL DEFAULT TRUE;"
            )


def _migrate_005_active_training_team(conn: Any) -> None:
    """Add persistent global `active_team_roster_id` and `training_milestones_json` to profile settings."""
    cols = _table_columns(conn, "user_profile_settings")
    if cols:
        if "active_team_roster_id" not in cols:
            conn.execute(
                "ALTER TABLE user_profile_settings ADD COLUMN active_team_roster_id VARCHAR NOT NULL DEFAULT '';"
            )
        if "training_milestones_json" not in cols:
            conn.execute(
                "ALTER TABLE user_profile_settings ADD COLUMN training_milestones_json VARCHAR NOT NULL DEFAULT '{}';"
            )


MIGRATIONS: Tuple[Tuple[int, str, Callable[[Any], None]], ...] = (
    (1, "001_profile_settings_and_deep_audit_k", _migrate_001_profile_and_deep_audit_k),
    (2, "002_bo3_sessions_and_turns", _migrate_002_bo3_sessions_and_turns),
    (3, "003_telemetry_turns", _migrate_003_telemetry_turns),
    (4, "004_llm_profile_settings", _migrate_004_llm_profile_settings),
    (5, "005_active_training_team", _migrate_005_active_training_team),
)


def create_pre_migration_backup(db_path: Path, next_version: int) -> Optional[Path]:
    """Copy `db_path` to `backups/` before applying forward DDL migrations."""
    if str(db_path) == ":memory:" or not db_path.is_file():
        return None
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"{db_path.stem}_pre_v{int(next_version)}_{ts}.duckdb.bak"
    shutil.copy2(db_path, backup_path)
    return backup_path


def run_migrations(storage_or_conn: Any, db_path: Optional[Path] = None) -> List[int]:
    """Apply all pending numbered DuckDB migrations atomically and record `schema_migrations`."""
    conn = getattr(storage_or_conn, "connection", storage_or_conn)
    resolved_path = db_path if db_path is not None else getattr(storage_or_conn, "db_path", None)

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name VARCHAR NOT NULL,
            applied_at VARCHAR NOT NULL
        );
        """
    )
    applied_rows = conn.execute("SELECT version FROM schema_migrations;").fetchall()
    applied_versions = {int(r[0]) for r in applied_rows}
    pending = [m for m in MIGRATIONS if int(m[0]) not in applied_versions]
    if not pending:
        return []

    if resolved_path is not None:
        create_pre_migration_backup(Path(resolved_path), int(pending[0][0]))

    applied_now: List[int] = []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for version, name, migrate_fn in pending:
        conn.execute("BEGIN TRANSACTION;")
        try:
            migrate_fn(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?);",
                [int(version), str(name), now],
            )
            conn.execute("COMMIT;")
        except Exception:
            try:
                conn.execute("ROLLBACK;")
            except Exception:
                pass
            raise
        applied_now.append(int(version))
    return applied_now
