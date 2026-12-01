# -*- coding: utf-8 -*-
"""Characterization tests for the existing persistent user-data database.

These tests intentionally exercise the current public OTSRosterDatabase API
without running the tensor engine. They provide a cheap baseline for the next
storage refactor; they are not a specification of the future portable bundle
or migration API.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import pytest

from apps.replay_coach.ots_db import (
    OTSRosterDatabase,
    canonical_mode_key,
    compute_lead_lab_matchup_hash,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_T1 = (REPO_ROOT / "data" / "teams" / "char_y_v4.txt").read_text(encoding="utf-8")
SAMPLE_T2 = (
    REPO_ROOT / "apps" / "replay_coach" / "sample_data" / "matchagotme_ots.txt"
).read_text(encoding="utf-8")


@pytest.fixture
 def user_db(tmp_path: Path):
    """Open an isolated persistent DuckDB file and close it after the test."""
    db = OTSRosterDatabase(db_path=tmp_path / "user-data.duckdb")
    try:
        yield db
    finally:
        db.conn.close()


def _lead_lab_payload(value: float, note: str) -> Dict[str, Any]:
    """Build a small persistence payload; no tensor simulation is required."""
    return {
        "global_game_value": value,
        "elapsed_s": 0.25,
        "trainer_1_species": ["Charizard", "Pelipper"],
        "trainer_2_species": ["Camerupt", "Indeedee"],
        "trainer_1_top_brings": [{"rank": 1, "note": note}],
        "trainer_2_top_brings": [{"rank": 1, "note": note}],
        "heatmap_cells": [[{"score": value, "note": note}]],
    }


def test_roster_crud_preserves_paste_and_scope(user_db: OTSRosterDatabase) -> None:
    """Roster save, scoped listing, metadata update, and deletion work on disk."""
    saved = user_db.save_roster(
        roster_id="characterization_team",
        display_name="Characterization Team",
        trainer_hint="Local Player",
        paste_text=SAMPLE_T1,
        team_scope="own",
        regulation="Reg M-C",
        notes="storage contract test",
    )

    assert saved["roster_id"] == "characterization_team"
    assert saved["paste_text"] == SAMPLE_T1.strip()
    assert saved["team_scope"] == "own"
    assert "characterization_team" in {
        row["roster_id"] for row in user_db.list_rosters(team_scope="own")
    }
    assert "characterization_team" not in {
        row["roster_id"] for row in user_db.list_rosters(team_scope="rival")
    }

    updated = user_db.update_roster_meta(
        roster_id="characterization_team",
        display_name="Updated Characterization Team",
        regulation="Custom",
        notes="updated locally",
    )
    assert updated is not None
    assert updated["display_name"] == "Updated Characterization Team"
    assert updated["regulation"] == "Custom"
    assert updated["notes"] == "updated locally"
    assert updated["paste_text"] == SAMPLE_T1.strip()

    assert user_db.delete_roster("characterization_team") is True
    assert user_db.get_roster("characterization_team") is None
    assert user_db.delete_roster("characterization_team") is False


def test_latest_lead_lab_save_replaces_same_identity_and_preserves_tags(
    user_db: OTSRosterDatabase,
) -> None:
    """A repeated save for the same current engine identity replaces its payload."""
    first = user_db.save_lead_lab_run(
        t1_name="Local Player Team",
        t2_name="Rival Team",
        t1_paste=SAMPLE_T1,
        t2_paste=SAMPLE_T2,
        preset="fast",
        result_payload=_lead_lab_payload(0.1, "first calculation"),
    )
    assert user_db.update_lead_lab_tags(first["run_id"], "regional prep") is True

    second = user_db.save_lead_lab_run(
        t1_name="Local Player Team",
        t2_name="Rival Team",
        t1_paste=SAMPLE_T1,
        t2_paste=SAMPLE_T2,
        preset="fast",
        result_payload=_lead_lab_payload(0.35, "replacement calculation"),
    )

    assert second["run_id"] == first["run_id"]
    loaded = user_db.load_lead_lab_run(second["run_id"])
    assert loaded is not None
    assert loaded["payload"]["global_game_value"] == pytest.approx(0.35)
    assert loaded["payload"]["heatmap_cells"][0][0]["note"] == "replacement calculation"
    assert loaded["tags"] == "regional prep"

    search = user_db.search_lead_lab_runs(t1_name="Local Player Team")
    assert search["matched_count"] == 1
    assert search["runs"][0]["run_id"] == first["run_id"]
    assert search["runs"][0]["global_nash_value"] == pytest.approx(0.35)


def test_deep_audit_round_trip_checks_species_and_parent_delete_cleans_cache(
    user_db: OTSRosterDatabase,
) -> None:
    """Deep-audit cache round-trips by mode identity and is removed with its run."""
    saved = user_db.save_lead_lab_run(
        t1_name="Local Player Team",
        t2_name="Rival Team",
        t1_paste=SAMPLE_T1,
        t2_paste=SAMPLE_T2,
        preset="balanced",
        result_payload=_lead_lab_payload(0.2, "matrix"),
    )
    matchup_hash = saved["matchup_hash"]
    lead_1 = ("Charizard", "Pelipper")
    bench_1 = ("Archaludon", "Garchomp")
    lead_2 = ("Camerupt", "Indeedee")
    bench_2 = ("Incineroar", "Primarina")
    t1_mode_key = canonical_mode_key(lead_1, bench_1)
    t2_mode_key = canonical_mode_key(lead_2, bench_2)
    audit_payload = {
        "mode_1": {"lead_species": list(lead_1), "bench_species": list(bench_1)},
        "mode_2": {"lead_species": list(lead_2), "bench_species": list(bench_2)},
        "num_mc": 32,
        "top_actions": [{"desc": "test action"}],
    }

    assert user_db.save_cached_deep_audit(
        matchup_hash=matchup_hash,
        t1_mode_key=t1_mode_key,
        t2_mode_key=t2_mode_key,
        payload=audit_payload,
    ) == f"{t1_mode_key}__{t2_mode_key}"

    cached = user_db.get_cached_deep_audit(
        matchup_hash=matchup_hash,
        t1_mode_key=t1_mode_key,
        t2_mode_key=t2_mode_key,
        expected_lead_1=lead_1,
        expected_bench_1=bench_1,
        expected_lead_2=lead_2,
        expected_bench_2=bench_2,
    )
    assert cached is not None
    assert cached["from_vault_cache"] is True
    assert cached["num_mc"] == 32

    wrong_species = user_db.get_cached_deep_audit(
        matchup_hash=matchup_hash,
        t1_mode_key=t1_mode_key,
        t2_mode_key=t2_mode_key,
        expected_lead_1=("Charizard", "Garchomp"),
        expected_bench_1=bench_1,
        expected_lead_2=lead_2,
        expected_bench_2=bench_2,
    )
    assert wrong_species is None
    assert user_db.list_cached_deep_audit_keys(matchup_hash) == [
        f"{t1_mode_key}__{t2_mode_key}"
    ]

    assert user_db.delete_lead_lab_run(saved["run_id"]) is True
    assert user_db.load_lead_lab_run(saved["run_id"]) is None
    assert user_db.list_cached_deep_audit_keys(matchup_hash) == []
    assert user_db.get_cached_deep_audit(
        matchup_hash=matchup_hash,
        t1_mode_key=t1_mode_key,
        t2_mode_key=t2_mode_key,
    ) is None


def test_matchup_hash_is_stable_for_same_teams_preset_and_engine() -> None:
    """Current cache identity is deterministic for the same canonical matchup inputs."""
    first = compute_lead_lab_matchup_hash(SAMPLE_T1, SAMPLE_T2, "fast")
    same_inputs = compute_lead_lab_matchup_hash(SAMPLE_T1, SAMPLE_T2, "FAST")
    other_preset = compute_lead_lab_matchup_hash(SAMPLE_T1, SAMPLE_T2, "balanced")

    assert first == same_inputs
    assert first != other_preset
    assert len(first) == 32


def test_roster_rows_survive_database_reopen(tmp_path: Path) -> None:
    """User roster data persists across closing and reopening the DuckDB file."""
    db_path = tmp_path / "reopen.duckdb"
    first = OTSRosterDatabase(db_path=db_path)
    try:
        first.save_roster(
            roster_id="persistent_characterization_team",
            display_name="Persistent Team",
            trainer_hint="Local Player",
            paste_text=SAMPLE_T1,
        )
    finally:
        first.conn.close()

    reopened = OTSRosterDatabase(db_path=db_path)
    try:
        row = reopened.get_roster("persistent_characterization_team")
        assert row is not None
        assert row["display_name"] == "Persistent Team"
        assert row["paste_text"] == SAMPLE_T1.strip()
    finally:
        reopened.conn.close()
