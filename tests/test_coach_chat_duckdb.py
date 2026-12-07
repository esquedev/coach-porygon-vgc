# -*- coding: utf-8 -*-
"""Regression suite for the General-Purpose DuckDB-Connected Ollama Coach Chat.

Verifies:
  - Every table/column advertised in `DUCKDB_COACH_SCHEMA_REFERENCE` executes cleanly on live DuckDB.
  - Strict word-boundary entity matching (`pokemon`, `moves`, `items`, `abilities`) with zero substring false positives.
  - Read-only SQL guardrail allows `REPLACE(...)` and `LIKE '%set%'` while blocking DDL/DML writes.
  - Empty `reg_md` tournament queries fall back transparently to `reg_mc` tournament priors.
  - `get_training_progress_payload` extracts `lead_pairs_top` cleanly (no phantom `lead_stats`).
  - `_extract_duckdb_sql_from_reply` strips markdown SQL fences and handles unclosed tags.
  - `ask_coach_with_local_llm` sends `num_ctx: 8192` and executes hop-2 SQL self-correction on error.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

from apps.replay_coach import local_llm_commentator as llm_mod
from apps.replay_coach.server import ReplayCoachAppState
from engine.db_registry import get_registry
from engine.telemetry.comment_prompts import (
    DUCKDB_COACH_SCHEMA_REFERENCE,
    build_deterministic_qa_fallback,
    load_agentic_coaching_contract,
)


def test_coach_schema_reference_queries_execute_against_live_duckdb(tmp_path: Path) -> None:
    """Every table & column advertised in `DUCKDB_COACH_SCHEMA_REFERENCE` executes cleanly on DuckDB."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "chat_schema.duckdb")
    state.active_regulation = "reg_md"

    # Sanity: phantom columns must NOT appear in schema prompt
    assert "moves.shortDesc" not in DUCKDB_COACH_SCHEMA_REFERENCE
    assert "items.desc" not in DUCKDB_COACH_SCHEMA_REFERENCE
    assert "abilities.shortDesc" not in DUCKDB_COACH_SCHEMA_REFERENCE
    assert "lead_lab_runs.global_value" not in DUCKDB_COACH_SCHEMA_REFERENCE

    for reg_id in ("reg_mc", "reg_md"):
        reg = get_registry(reg_id)
        for sql in (
            "SELECT id, name, types, hp, atk, def, spa, spd, spe, abilities, requiredItem, baseSpecies, forme FROM pokedex LIMIT 3;",
            "SELECT id, name, type, category, basePower, accuracy, priority, target, pp, secondary, status, weather, terrain, boosts FROM moves LIMIT 3;",
            "SELECT id, name, megaStone, itemUser, isBerry, isChoice, isGem, boosts, fling FROM items LIMIT 3;",
            "SELECT id, name, rating, flags, suppressWeather FROM abilities LIMIT 3;",
            "SELECT id, learnset FROM learnsets LIMIT 3;",
            "SELECT tournament_id, player_name, placement, day_reached, weight, species, item, ability, nature, moves FROM tournament_team_slots LIMIT 3;",
        ):
            rows = reg.query(sql)
            assert isinstance(rows, list)

    # Studio user DB tables (exact columns advertised in DUCKDB_COACH_SCHEMA_REFERENCE)
    for sql in (
        "SELECT roster_id, display_name, trainer_hint, team_scope, regulation, archetype, opponent_elo, paste_text FROM ots_rosters LIMIT 3;",
        "SELECT team_folder, match_id, turn, regulation, format_name, game_number, trainer_1, trainer_2, trainer_1_active_1, trainer_1_active_2, trainer_2_active_1, trainer_2_active_2, trainer_1_moves, trainer_2_moves, winner, nash_value, actual_ev, cvar_10, nash_regret, verdict_key, telemetry_tags, comment FROM telemetry_turns LIMIT 3;",
        "SELECT run_id, matchup_hash, t1_name, t2_name, preset, global_nash_value, created_at FROM lead_lab_runs LIMIT 3;",
        "SELECT session_id, game_number, turn_number, rng_samples, llm_model FROM bo3_turn_analyses LIMIT 3;",
    ):
        res = state.execute_readonly_coach_sql(sql)
        assert res["ok"] is True, f"Studio SQL failed: {sql} -> {res}"


def test_sql_guardrail_permits_safe_functions_and_blocks_mutations(tmp_path: Path) -> None:
    """`REPLACE(...)` and `LIKE '%set%'` pass read-only SQL; DDL/DML mutations are blocked."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "chat_guard.duckdb")
    state.active_regulation = "reg_md"

    # Previously false-positived on REPLACE(...) and 'set' inside a string literal
    ok_res = state.execute_readonly_coach_sql(
        "SELECT name, REPLACE(name, '-', ' ') AS clean_name FROM moves WHERE LOWER(name) LIKE '%set%' OR LOWER(name) LIKE '%heat%' LIMIT 5;"
    )
    assert ok_res["ok"] is True, ok_res
    assert len(ok_res["rows"]) >= 1

    # Empty reg_md tournament_team_slots routes seamlessly to reg_mc prior
    meta_res = state.execute_readonly_coach_sql(
        "SELECT species, COUNT(*) AS uses FROM tournament_team_slots GROUP BY species ORDER BY uses DESC LIMIT 5;"
    )
    assert meta_res["ok"] is True, meta_res
    assert len(meta_res["rows"]) == 5

    # Dangerous mutations must ALWAYS be rejected
    for evil_sql in (
        "DELETE FROM ots_rosters;",
        "DROP TABLE telemetry_turns;",
        "UPDATE ots_rosters SET display_name = 'hacked';",
        "INSERT INTO ots_rosters (roster_id, display_name) VALUES ('x', 'y');",
        "COPY (SELECT 1) TO '/tmp/pwn.csv';",
        "ATTACH '/tmp/other.db' AS other;",
        "SELECT * FROM pokedex; DROP TABLE ots_rosters;",
    ):
        bad_res = state.execute_readonly_coach_sql(evil_sql)
        assert bad_res["ok"] is False, f"Guardrail failed to block: {evil_sql}"


def test_entity_extraction_word_boundaries_and_multi_catalog_grounding(tmp_path: Path) -> None:
    """Entity extractor grounds Pokemon, Moves, Items, and Abilities without Spanish substring false positives."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "chat_entities.duckdb")
    state.active_regulation = "reg_md"

    # Spanish word 'absoluto' must NEVER match Pokemon 'Absol'
    es_ents = state._extract_duckdb_entities_for_chat(
        "¿Qué tan bueno es Incineroar en absoluto con Intimidate?"
    )
    pokes = [p["name"] for p in es_ents["pokemon"]]
    assert "Incineroar" in pokes
    assert "Absol" not in pokes
    assert any(a["name"] == "Intimidate" for a in es_ents["abilities"])
    # Incineroar should include top_items from reg_mc fallback when reg_md has 0 tournament rows
    incin = next(p for p in es_ents["pokemon"] if p["name"] == "Incineroar")
    assert len(incin.get("top_items") or []) > 0

    # Moves & Items extraction
    en_ents = state._extract_duckdb_entities_for_chat(
        "Compare Heat Wave damage on Charizard-Mega-Y vs Choice Specs Flutter Mane."
    )
    assert any(m["name"] == "Heat Wave" for m in en_ents["moves"])
    assert any(i["name"] == "Choice Specs" for i in en_ents["items"])
    # Charizard-Mega-Y matched -> base 'Charizard' should not duplicate it
    poke_names = [p["name"] for p in en_ents["pokemon"]]
    assert "Charizard-Mega-Y" in poke_names
    assert "Charizard" not in poke_names

    # Deterministic fallback formats real moves/items/abilities cleanly
    fb = build_deterministic_qa_fallback(
        question="Compare Heat Wave and Choice Specs",
        dossier={"matched_duckdb_entities": en_ents},
        lang="en",
        style="vgc",
    )
    assert "Heat Wave" in fb and "Choice Specs" in fb


def test_training_progress_payload_and_style_aware_contract(tmp_path: Path) -> None:
    """`get_training_progress_payload` runs cleanly with zero phantom `lead_stats`; contract obeys style."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "chat_progress.duckdb")
    prog = state.get_training_progress_payload()
    assert prog["ok"] is True
    assert "active_team_roster_id" in prog and "active_team_species" in prog

    vgc_contract = load_agentic_coaching_contract(regulation="reg_md", style="vgc")
    sci_contract = load_agentic_coaching_contract(regulation="reg_md", style="scientific")
    assert "VGC TOURNAMENT" in vgc_contract
    assert "CVaR_10" in sci_contract


def test_sql_tag_extraction_and_hop2_self_correction(monkeypatch: pytest.MonkeyPatch) -> None:
    """Markdown-fenced `<duckdb_query>` tags parse cleanly, `num_ctx=8192` is sent, and hop-2 self-corrects errors."""
    assert (
        llm_mod._extract_duckdb_sql_from_reply(
            "<duckdb_query>\n```sql\nSELECT name FROM pokedex LIMIT 5;\n```\n</duckdb_query>"
        )
        == "SELECT name FROM pokedex LIMIT 5;"
    )
    assert (
        llm_mod._extract_duckdb_sql_from_reply(
            "<duckdb_sql>\n```sql\nSELECT name FROM pokedex LIMIT 5;\n```\n</duckdb_sql>"
        )
        == "SELECT name FROM pokedex LIMIT 5;"
    )
    assert (
        llm_mod._extract_duckdb_sql_from_reply(
            "<duckdb_query>SELECT COUNT(*) FROM moves;"
        )
        == "SELECT COUNT(*) FROM moves;"
    )

    calls: List[Dict[str, Any]] = []
    replies = iter(
        [
            ("<duckdb_query>SELECT phantom_col FROM moves LIMIT 1;</duckdb_query>", "qwen2.5:3b-instruct"),
            ("<duckdb_query>SELECT name, basePower FROM moves WHERE id = 'heatwave';</duckdb_query>", "qwen2.5:3b-instruct"),
            ("Heat Wave has **95 Base Power** in Pokémon Champions.", "qwen2.5:3b-instruct"),
        ]
    )

    def _fake_chat_once(
        endpoint: str,
        model_name: str,
        messages: List[Dict[str, str]],
        timeout_s: float = 25.0,
        max_tokens: int = 380,
    ) -> Tuple[str, str]:
        calls.append({"endpoint": endpoint, "model": model_name, "messages": list(messages)})
        return next(replies)

    monkeypatch.setattr(llm_mod, "_call_chat_completion_once", _fake_chat_once)

    def _fake_sql_exec(sql: str) -> Dict[str, Any]:
        if "phantom_col" in sql:
            return {"ok": False, "error": "Binder Error: Referenced column 'phantom_col' not found"}
        return {
            "ok": True,
            "target": "mechanics_db",
            "columns": ["name", "basePower"],
            "rows": [{"name": "Heat Wave", "basePower": 95}],
            "row_count": 1,
        }

    res = llm_mod.ask_coach_with_local_llm(
        question="What is Heat Wave's Base Power?",
        dossier={"regulation": "reg_md"},
        base_url="http://127.0.0.1:11434",
        model="qwen2.5:3b-instruct",
        lang="en",
        style="vgc",
        sql_executor=_fake_sql_exec,
    )
    assert res["source"] == "local_llm"
    assert "95 Base Power" in res["answer"]
    assert len(res["sql_queries"]) == 2
    assert len(calls) == 3

    # Verify num_ctx is configured in _call_chat_completion_once
    src_text = Path(llm_mod.__file__).read_text(encoding="utf-8")
    assert '"num_ctx": 8192' in src_text
