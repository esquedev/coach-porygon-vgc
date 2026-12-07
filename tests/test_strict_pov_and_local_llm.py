# -*- coding: utf-8 -*-
"""End-to-End Tests for Strict Multi-Nickname POV Resolution & Local LLM Telemetry Commentator."""
from __future__ import annotations

import csv
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading

import pytest

from apps.replay_coach.local_llm_commentator import (
    ask_coach_with_local_llm,
    comment_telemetry_csv,
    comment_turn_with_local_llm,
    probe_local_llm,
    resolve_local_llm_endpoint,
)
from apps.replay_coach.ots_db import (
    DEFAULT_OPPONENT_PASTE,
    DEFAULT_TRAINER_1_PASTE,
    compute_lead_lab_matchup_hash,
)
from apps.replay_coach.protocol_parser import PovResolutionError, parse_showdown_replay
from apps.replay_coach.server import ReplayCoachAppState, SAMPLE_REPLAY_PATH, make_handler
from engine.telemetry import (
    build_deterministic_fallback_comment,
    build_deterministic_qa_fallback,
    build_game_theory_comment_messages,
    build_training_qa_messages,
    build_turn_witness_payload,
    load_agentic_coaching_contract,
    save_telemetry_to_csv,
    TurnTelemetryRecord,
)
from engine.telemetry.extractor import CSV_COLUMNS, _generate_match_id


def _swap_wires_html(raw_html: str) -> str:
    """Flip the |player| wire slots so G1 and G2 place the user on opposite sides."""
    out_lines = []
    for ln in raw_html.splitlines():
        if ln.startswith("|player|p1|"):
            out_lines.append(ln.replace("|player|p1|", "|player|__WIRE_TWO__|", 1))
        elif ln.startswith("|player|p2|"):
            out_lines.append(ln.replace("|player|p2|", "|player|p1|", 1))
        else:
            out_lines.append(ln)
    return "\n".join(ln.replace("|player|__WIRE_TWO__|", "|player|p2|", 1) for ln in out_lines)


def test_strict_fail_closed_pov_multi_nickname_and_wire_flip(tmp_path: Path) -> None:
    """Verify strict multi-nickname POV across G1/G2 wire flips, HTTP 422 preservation, and /api/profile."""
    raw_g1 = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
    raw_g2 = _swap_wires_html(raw_g1)

    # Multi-nickname support with wire flip between G1 and G2
    p1_g1 = parse_showdown_replay(raw_g1, pov_nicknames="MyLadderAlt, treces_gc", strict_pov=True, game_index=1)
    p1_g2 = parse_showdown_replay(raw_g2, pov_nicknames=["MyLadderAlt", "treces_gc"], strict_pov=True, game_index=2)
    assert p1_g1.trainer_1_name == "treces_gc"
    assert p1_g1.trainer_2_name == "MatchaGotMe"
    assert p1_g2.trainer_1_name == "treces_gc"
    assert p1_g2.trainer_2_name == "MatchaGotMe"
    assert p1_g1.pov_is_right_side != p1_g2.pov_is_right_side

    # Fail closed on empty or unmatched nickname
    with pytest.raises(PovResolutionError):
        parse_showdown_replay(raw_g1, pov_nicknames="", strict_pov=True)
    with pytest.raises(PovResolutionError):
        parse_showdown_replay(raw_g1, pov_nicknames="SomeoneElse", strict_pov=True)

    # HTTP server check: HTTP 422 on mismatch, preserves prior state, and persists /api/profile
    st = ReplayCoachAppState(preload_sample=False, db_path=tmp_path / "strict_pov.duckdb", device="cpu")
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
    port = httpd.server_address[1]
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}

        # Preload sample state to check preservation on failed upload
        st.load_bo3_bundle(
            replays=[{"filename": "sample_g1.html", "raw_input": raw_g1}],
            pov_trainer="treces_gc",
            t1_paste_text=DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8"),
            t2_paste_text=DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8"),
        )
        prior_replay_id = st.replay.replay_id

        # Upload with non-matching nickname -> MUST fail closed with 422 and NOT clobber state
        bad_payload = json.dumps({"replays": [{"filename": "g1.html", "raw_input": raw_g1}], "my_nicknames": "WrongNick"})
        conn.request("POST", "/api/bo3/preview", body=bad_payload, headers=headers)
        r_422 = conn.getresponse()
        body_422 = json.loads(r_422.read().decode("utf-8"))
        assert r_422.status == 422
        assert body_422["error_code"] == "POV_NICKNAME_MISMATCH"
        assert set(body_422["detected_players"]) == {"treces_gc", "MatchaGotMe"}
        assert st.replay.replay_id == prior_replay_id

        # Save multi-nickname profile & Reg M-C/M-D toggle
        conn.request(
            "POST",
            "/api/profile",
            body=json.dumps({"showdown_nicknames": "AltOne, treces_gc", "active_regulation": "reg_mc"}),
            headers=headers,
        )
        r_prof = conn.getresponse()
        body_prof = json.loads(r_prof.read().decode("utf-8"))
        assert r_prof.status == 200
        assert body_prof["active_regulation"] == "reg_mc"
        assert "treces_gc" in body_prof["nicknames"]

        # Preview G1+G2 using persisted profile nicknames cleanly
        conn.request(
            "POST",
            "/api/bo3/preview",
            body=json.dumps({"replays": [{"filename": "g1.html", "raw_input": raw_g1}, {"filename": "g2.html", "raw_input": raw_g2}]}),
            headers=headers,
        )
        r_ok = conn.getresponse()
        body_ok = json.loads(r_ok.read().decode("utf-8"))
        assert r_ok.status == 200
        assert body_ok["trainer_1_name"] == "treces_gc"
        assert body_ok["trainer_2_name"] == "MatchaGotMe"
    finally:
        httpd.shutdown()
        httpd.server_close()
        st.close()


def test_local_llm_prompt_witness_mock_ollama_and_offline_fallback(tmp_path: Path) -> None:
    """Verify domain witness grounding, mock Ollama HTTP commentator, CSV round-trip, and Studio routes."""
    sample_turn = {
        "turn": 2,
        "nash_value": 0.18,
        "qre_value": 0.12,
        "actual_action": {
            "desc": "Charizard: Protect + Archaludon: Electro Shot -> Incineroar",
            "opp_actual_desc": "Incineroar: Fake Out + Ursaluna: Protect",
            "risk_ev": 0.04,
            "cvar10": -0.25,
            "nash_regret": 0.14,
            "nash_pct": 12.0,
            "survived_strict_ieds": True,
        },
        "top_actions": [{"desc": "Charizard: [MEGA] Heat Wave + Archaludon: Draco Meteor"}],
        "telemetry_tags": [{"tag": "[NASH_REGRET]"}, {"tag": "[VARIANCE_AUDIT]"}],
        "events": {"crits": [], "misses": [], "flinches": [{"species": "Charizard"}], "megas": []},
        "field": {"weather": "Rain", "terrain": None},
    }
    witness = build_turn_witness_payload(sample_turn)
    assert witness["turn"] == 2
    assert witness["nash_regret"] == 0.14
    assert "[NASH_REGRET]" in witness["tags"]
    msgs = build_game_theory_comment_messages(witness, lang="en")
    assert len(msgs) == 2 and msgs[0]["role"] == "system" and "[NASH_REGRET]" in msgs[1]["content"]
    fb = build_deterministic_fallback_comment(witness, lang="en")
    assert "[NASH_REGRET]" in fb and "0.14" in fb

    # Mock Ollama endpoint
    class _MockOllama(BaseHTTPRequestHandler):
        def log_message(self, format, *args) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/api/tags":
                payload = json.dumps({"models": [{"name": "qwen2.5:3b-instruct"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            if self.path == "/api/chat":
                length = int(self.headers.get("Content-Length", "0") or "0")
                _ = self.rfile.read(length)
                payload = json.dumps(
                    {
                        "model": "qwen2.5:3b-instruct",
                        "message": {
                            "role": "assistant",
                            "content": "[NASH_REGRET] [VARIANCE_AUDIT] T2 lost 0.14 EV vs Mega Heat Wave equilibrium; CVaR10=-0.250.",
                        },
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(404)
            self.end_headers()

    ollama_srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockOllama)
    o_port = ollama_srv.server_address[1]
    o_th = threading.Thread(target=ollama_srv.serve_forever, daemon=True)
    o_th.start()
    try:
        endpoint = f"http://127.0.0.1:{o_port}"
        probe = probe_local_llm(endpoint)
        assert probe["available"] is True
        assert probe["backend"] == "ollama"

        res_live = comment_turn_with_local_llm(sample_turn, base_url=endpoint, lang="en")
        assert res_live["source"] == "local_llm"
        assert "[NASH_REGRET]" in res_live["comment"]

        # CSV round-trip via comment_telemetry_csv
        csv_path = tmp_path / "battles_telemetry.csv"
        save_telemetry_to_csv(
            [
                TurnTelemetryRecord(
                    match_id="match-llm01",
                    timestamp="2026-12-02T00:00:00Z",
                    turn=2,
                    trainer_1="treces_gc",
                    trainer_2="MatchaGotMe",
                    trainer_1_active_1="Charizard",
                    trainer_1_active_2="Archaludon",
                    trainer_2_active_1="Incineroar",
                    trainer_2_active_2="Ursaluna",
                    trainer_1_moves="Protect; Electro Shot",
                    trainer_2_moves="Fake Out; Protect",
                    damage_dealt_to_trainer_2=0.0,
                    damage_dealt_to_trainer_1=5.0,
                    faints_this_turn="",
                    variance_events="Charizard flinched",
                    weather="Rain",
                    terrain="None",
                    field_conditions="",
                    winner="treces_gc",
                    comment="",
                )
            ],
            csv_path,
        )
        csv_out = comment_telemetry_csv(csv_path, match_id="match-llm01", base_url=endpoint, lang="en")
        assert csv_out["updated_rows"] == 1
        assert csv_out["source_counts"]["local_llm"] == 1
        with open(csv_path, mode="r", newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert "[NASH_REGRET]" in rows[0]["comment"]

        # Studio HTTP /api/telemetry/llm-status & /api/telemetry/comment-match
        st = ReplayCoachAppState(preload_sample=False, db_path=tmp_path / "llm_studio.duckdb", device="cpu")
        st_srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
        s_port = st_srv.server_address[1]
        s_th = threading.Thread(target=st_srv.serve_forever, daemon=True)
        s_th.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", s_port, timeout=10)
            headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{s_port}"}
            conn.request("GET", f"/api/telemetry/llm-status?endpoint=http://127.0.0.1:{o_port}")
            rs = conn.getresponse()
            ds = json.loads(rs.read().decode("utf-8"))
            assert rs.status == 200 and ds["available"] is True

            conn.request(
                "POST",
                "/api/telemetry/comment-match",
                body=json.dumps({"turns": [sample_turn], "endpoint": endpoint, "lang": "en"}),
                headers=headers,
            )
            rc = conn.getresponse()
            dc = json.loads(rc.read().decode("utf-8"))
            assert rc.status == 200 and dc["ok"] is True
            assert dc["comments_by_turn"]["2"]
            assert dc["source_counts"]["local_llm"] == 1
        finally:
            st_srv.shutdown()
            st_srv.server_close()
            st.close()
    finally:
        ollama_srv.shutdown()
        ollama_srv.server_close()

    # Offline fallback check once mock server stops (port refuses connection)
    res_off = comment_turn_with_local_llm(sample_turn, base_url=f"http://127.0.0.1:{o_port}", lang="en")
    assert res_off["source"] == "deterministic_fallback"
    assert "[NASH_REGRET]" in res_off["comment"]


def test_telemetry_v2_duckdb_one_row_per_turn_csv_export_and_skill_contract(tmp_path: Path) -> None:
    """Verify Migration 003 `telemetry_turns` (1 row = 1 turn), expanded CSV schema, no summary double-counting,
    skill-grounded coaching contract, and single-turn `/api/telemetry/comment-turn` persistence."""
    contract_md = load_agentic_coaching_contract("reg_md")
    assert "[NASH_REGRET]" in contract_md
    assert "66 total SP" in contract_md
    assert "Commander" in contract_md
    assert "CLARITY MANDATE" in contract_md

    raw_g1 = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
    st = ReplayCoachAppState(preload_sample=False, db_path=tmp_path / "telemetry_v2.duckdb", device="cpu")
    try:
        st.load_bo3_bundle(
            replays=[{"filename": "sample_g1.html", "raw_input": raw_g1}],
            pov_trainer="treces_gc",
            t1_paste_text=DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8"),
            t2_paste_text=DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8"),
        )
        assert st.replay is not None
        expected_turns = len(st.replay.turns)
        assert expected_turns > 1

        # Verify Migration 003 applied and hardware_topology exposes accurate SuperBatch bounds
        ver_rows = st.storage.connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version ASC;"
        ).fetchall()
        assert 3 in [int(r[0]) for r in ver_rows]
        app_payload = st.get_state_summary_unlocked()
        assert app_payload["hardware_topology"]["superbatch_max_cells"] == 9
        assert app_payload["hardware_topology"]["superbatch_cpu_lp_workers"] >= 1

        # Build synthetic analyzed turn payloads for every turn of the match and auto-persist
        turn_results = {}
        for snap in st.replay.turns:
            tn = int(snap.turn_number)
            turn_results[tn] = {
                "turn": tn,
                "num_mc": 16,
                "nash_value": 0.125,
                "qre_value": 0.08,
                "verdict_key": "optimal" if tn == 1 else "good",
                "actual_action": {
                    "desc": f"T{tn} Recorded Play",
                    "opp_actual_desc": f"T{tn} Opp Play",
                    "risk_ev": 0.11,
                    "cvar10": -0.18,
                    "nash_regret": 0.015,
                    "nash_pct": 85.0,
                    "survived_strict_ieds": True,
                    "worst_counter_desc": "Charizard: Heat Wave",
                },
                "top_actions": [{"desc": f"T{tn} Optimal Line", "risk_ev": 0.125, "nash_pct": 100.0}],
                "luck_vs_skill": {"decision_skill_delta": -0.015, "rng_downside_exposure": 0.04},
                "telemetry_tags": [{"tag": "[LEAD_EVAL]" if tn == 1 else "[NASH_REGRET]"}],
                "events": {"crits": [], "misses": [], "flinches": [], "megas": []},
                "field": {"weather": snap.weather, "terrain": snap.terrain},
            }

        written = st.persist_analyzed_turns_to_duckdb(st.replay, turn_results, team_folder="v2_test_team")
        assert written == expected_turns
        db_rows = st.ots_db.list_telemetry_turn_rows(team_folder="v2_test_team")
        assert len(db_rows) == expected_turns
        assert [int(r["turn"]) for r in db_rows] == [int(s.turn_number) for s in st.replay.turns]
        assert db_rows[0]["nash_regret"] == pytest.approx(0.015, abs=1e-4)
        assert db_rows[0]["cvar_10"] == pytest.approx(-0.18, abs=1e-4)

        # Regenerate single-turn insight via /api/telemetry/comment-turn and verify DuckDB update
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}
            conn.request(
                "POST",
                "/api/telemetry/comment-turn",
                body=json.dumps(
                    {
                        "turn_data": turn_results[1],
                        "lang": "en",
                        "endpoint": "http://127.0.0.1:9",  # deterministic witness fallback
                        "team_folder": "v2_test_team",
                    }
                ),
                headers=headers,
            )
            r_ct = conn.getresponse()
            d_ct = json.loads(r_ct.read().decode("utf-8"))
            assert r_ct.status == 200 and d_ct["ok"] is True
            assert d_ct["turn"] == 1
            assert "[lead_eval]" in d_ct["comment"].lower() and "board value" in d_ct["comment"].lower()
            conn.request(
                "POST",
                "/api/telemetry/comment-turn",
                body=json.dumps(
                    {
                        "turn_data": turn_results[1],
                        "lang": "en",
                        "style": "scientific",
                        "endpoint": "http://127.0.0.1:9",
                        "team_folder": "v2_test_team",
                    }
                ),
                headers=headers,
            )
            r_sci = conn.getresponse()
            d_sci = json.loads(r_sci.read().decode("utf-8"))
            assert r_sci.status == 200 and "nash" in d_sci["comment"].lower()
            # Also verify enriched graphical OTS specifics (items, item_sprite_url, typed moves) in list_rosters()
            rosters_list = st.ots_db.list_rosters()
            assert rosters_list and rosters_list[0].get("species_sprites")
            first_mon = rosters_list[0]["species_sprites"][0]
            assert "item" in first_mon and "item_sprite_url" in first_mon
            assert isinstance(first_mon.get("moves"), list) and len(first_mon["moves"]) > 0
            assert "name" in first_mon["moves"][0] and "type" in first_mon["moves"][0]
        finally:
            httpd.shutdown()
            httpd.server_close()

        # Verify summary aggregates DuckDB turns without needing any CSV file, AND doesn't double count after CSV export
        sum_db_only = st.get_telemetry_session_summary(team_folder="v2_test_team")
        assert sum_db_only["total_matches"] == 1
        assert sum_db_only["total_turns"] == expected_turns

        csv_out_path = tmp_path / "export_v2.csv"
        records = st._build_turn_telemetry_records(st.replay, turn_results, lang="en", style="vgc")
        save_telemetry_to_csv(records, csv_out_path, append=False)
        with open(csv_out_path, mode="r", newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            assert list(reader.fieldnames or []) == CSV_COLUMNS
            exported_rows = list(reader)
        assert len(exported_rows) == expected_turns
        assert exported_rows[0]["verdict_key"] == "optimal"
        assert exported_rows[0]["match_id"] == _generate_match_id(st.replay.raw_log_text or st.replay.replay_id)

        # Verify Team DB <-> Analytics per-team CSV lifecycle (strictly read-only check until Bo3 sync or explicit create!)
        iso_tel_root = tmp_path / "telemetry_per_team"
        st.telemetry_root = iso_tel_root
        st.ots_db.save_roster(
            roster_id="char_y_custom_team",
            display_name="Char-Y Custom Team",
            trainer_hint="trainer_1",
            paste_text=DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8"),
            team_scope="own",
            regulation="Reg M-D",
        )
        # 1. Reading Analytics summary verifies CSV does NOT exist yet & NEVER creates files eagerly
        sum_before = st.get_telemetry_session_summary(team_folder="all")
        entry_before = next(e for e in sum_before["team_db_entries"] if e["roster_id"] == "char_y_custom_team")
        assert entry_before["csv_exists"] is False
        assert not (iso_tel_root / "char_y_custom_team" / "battles_telemetry.csv").exists()

        # 2. Explicit user CSV creation creates only that team's CSV and verifies idempotently
        res_create = st.create_telemetry_team("char_y_custom_team")
        assert res_create["ok"] is True and res_create["created"] is True
        assert (iso_tel_root / "char_y_custom_team" / "battles_telemetry.csv").is_file()
        res_verify = st.create_telemetry_team("char_y_custom_team")
        assert res_verify["created"] is False

        # 3. Bo3 analysis with sync_csv=True auto-creates CSV for the analyzed team ONLY
        st.ots_db.save_roster(
            roster_id="bo3_analyzed_team",
            display_name="Bo3 Analyzed Team",
            trainer_hint="trainer_1",
            paste_text=DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8"),
            team_scope="own",
            regulation="Reg M-D",
        )
        assert not (iso_tel_root / "bo3_analyzed_team" / "battles_telemetry.csv").exists()
        st.persist_analyzed_turns_to_duckdb(st.replay, turn_results, team_folder="bo3_analyzed_team", sync_csv=True)
        bo3_csv = iso_tel_root / "bo3_analyzed_team" / "battles_telemetry.csv"
        assert bo3_csv.is_file()
        with open(bo3_csv, mode="r", newline="", encoding="utf-8") as fh:
            assert len(list(csv.DictReader(fh))) == expected_turns
        sum_after = st.get_telemetry_session_summary(team_folder="all")
        entry_bo3 = next(e for e in sum_after["team_db_entries"] if e["roster_id"] == "bo3_analyzed_team")
        assert entry_bo3["csv_exists"] is True and entry_bo3["csv_rows"] == expected_turns
    finally:
        st.close()


def test_migration_004_llm_drawer_telemetry_turns_csv_export_and_team_analyzer_http(tmp_path: Path) -> None:
    """Verify Migration 004 settings persistence, `/api/telemetry/turns`, `/api/telemetry/export-csv`,
    `/api/telemetry/comment-saved-match`, `/api/telemetry/llm-test`, and `/api/team-analyzer/analyze`."""
    raw_g1 = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
    st = ReplayCoachAppState(preload_sample=False, db_path=tmp_path / "studio_v080.duckdb", device="cpu")
    try:
        ver_rows = st.storage.connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version ASC;"
        ).fetchall()
        assert 4 in [int(r[0]) for r in ver_rows]

        st.load_bo3_bundle(
            replays=[{"filename": "sample_g1.html", "raw_input": raw_g1}],
            pov_trainer="treces_gc",
            t1_paste_text=DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8"),
            t2_paste_text=DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8"),
        )
        assert st.replay is not None
        expected_turns = len(st.replay.turns)
        mid = _generate_match_id(st.replay.raw_log_text or st.replay.replay_id)
        turn_results = {
            int(s.turn_number): {
                "turn": int(s.turn_number),
                "num_mc": 16,
                "nash_value": 0.25,
                "qre_value": 0.21,
                "verdict_key": "inaccuracy" if s.turn_number == 1 else "good",
                "actual_action": {
                    "desc": f"Play T{s.turn_number}",
                    "opp_actual_desc": f"Opp T{s.turn_number}",
                    "risk_ev": 0.15,
                    "cvar10": -0.22,
                    "nash_regret": 0.18 if s.turn_number == 1 else 0.02,
                    "nash_pct": 40.0,
                    "survived_strict_ieds": True,
                },
                "top_actions": [{"desc": f"Optimal T{s.turn_number}", "risk_ev": 0.25, "nash_pct": 80.0}],
                "luck_vs_skill": {"decision_skill_delta": -0.1, "rng_downside_exposure": 0.05},
                "telemetry_tags": [{"tag": "[LEAD_EVAL]" if s.turn_number == 1 else "[NASH_REGRET]"}],
                "events": {"crits": [], "misses": [], "flinches": [], "megas": []},
                "field": {"weather": s.weather, "terrain": s.terrain},
            }
            for s in st.replay.turns
        }
        st.persist_analyzed_turns_to_duckdb(st.replay, turn_results, team_folder="drawer_team")

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}

            # 1. Persist custom LLM settings in DuckDB via POST /api/profile
            conn.request(
                "POST",
                "/api/profile",
                body=json.dumps(
                    {
                        "llm_endpoint": "http://127.0.0.1:11439",
                        "llm_model": "qwen2.5:3b-instruct",
                        "llm_auto_comment": False,
                    }
                ),
                headers=headers,
            )
            r_prof = conn.getresponse()
            d_prof = json.loads(r_prof.read().decode("utf-8"))
            assert r_prof.status == 200 and d_prof["ok"] is True
            assert d_prof["llm_endpoint"] == "http://127.0.0.1:11439"
            assert d_prof["llm_model"] == "qwen2.5:3b-instruct"
            assert d_prof["llm_auto_comment"] is False

            # 2. Fetch ordered 1-row-per-turn telemetry via GET /api/telemetry/turns
            conn.request("GET", f"/api/telemetry/turns?match_id={mid}&team=drawer_team&game_number=1")
            r_turns = conn.getresponse()
            d_turns = json.loads(r_turns.read().decode("utf-8"))
            assert r_turns.status == 200 and d_turns["ok"] is True
            assert d_turns["total_turns"] == expected_turns
            assert len(d_turns["turns"]) == expected_turns

            # 3. Generate AI insights directly on saved DuckDB match (falls back to grounded witness cleanly)
            conn.request(
                "POST",
                "/api/telemetry/comment-saved-match",
                body=json.dumps(
                    {
                        "match_id": mid,
                        "team_folder": "drawer_team",
                        "game_number": 1,
                        "lang": "en",
                        "endpoint": "http://127.0.0.1:9",
                    }
                ),
                headers=headers,
            )
            r_ai = conn.getresponse()
            d_ai = json.loads(r_ai.read().decode("utf-8"))
            assert r_ai.status == 200 and d_ai["ok"] is True
            assert d_ai["turns_commented"] == expected_turns

            # 4. 1-click CSV export directly from DuckDB
            conn.request("GET", f"/api/telemetry/export-csv?team=drawer_team&match_id={mid}")
            r_csv = conn.getresponse()
            csv_body = r_csv.read().decode("utf-8-sig")
            assert r_csv.status == 200
            csv_rows = list(csv.DictReader(csv_body.splitlines()))
            assert len(csv_rows) == expected_turns

            # 5. Live LLM Test endpoint & Team Analyzer HTTP endpoint
            conn.request(
                "POST",
                "/api/telemetry/llm-test",
                body=json.dumps({"endpoint": "http://127.0.0.1:9", "model": "qwen2.5:3b-instruct", "lang": "es"}),
                headers=headers,
            )
            r_test = conn.getresponse()
            d_test = json.loads(r_test.read().decode("utf-8"))
            assert r_test.status == 200 and d_test["ok"] is True
            assert d_test["sample_comment"]

            conn.request(
                "POST",
                "/api/team-analyzer/analyze",
                body=json.dumps({"paste_text": DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8"), "top_n": 20}),
                headers=headers,
            )
            r_ta = conn.getresponse()
            d_ta = json.loads(r_ta.read().decode("utf-8"))
            assert r_ta.status == 200 and d_ta["ok"] is True
            assert len(d_ta["defensive_matrix"]) == 18
            assert len(d_ta["offensive_matrix"]) == 18
        finally:
            httpd.shutdown()
            httpd.server_close()
    finally:
        st.close()


def test_v0_8_0_guided_training_4mode_llm_coach_qa_and_reg_vault(tmp_path: Path) -> None:
    """Verify v0.8.0 Migration 005 active team, 5-stage progress, 4-mode concise prompts,
    Live RAG Coach Q&A (Ollama + deterministic fallback), URL scheme guard, and Reg-isolated Vault."""
    # 1. URL scheme validation rejects file:// and non-HTTP schemes
    with pytest.raises(ValueError):
        resolve_local_llm_endpoint("file:///etc/passwd")
    assert resolve_local_llm_endpoint("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"

    # 2. 4-Mode (en/es x vgc/scientific) concise turn prompts & deterministic fallbacks
    sample_witness = build_turn_witness_payload(
        {
            "turn": 3,
            "nash_value": 0.22,
            "qre_value": 0.19,
            "actual_action": {
                "desc": "Charizard: Air Slash + Rillaboom: Wood Hammer",
                "opp_actual_desc": "Incineroar: Flare Blitz + Pelipper: Hurricane",
                "risk_ev": -0.05,
                "cvar10": -0.38,
                "nash_regret": 0.27,
                "nash_pct": 0.0,
                "survived_strict_ieds": False,
                "strict_dominated_by": "Charizard: Protect + Rillaboom: Fake Out",
            },
            "top_actions": [{"desc": "Charizard: Protect + Rillaboom: Fake Out"}],
            "telemetry_tags": [{"tag": "[NASH_REGRET]"}, {"tag": "[WEATHER_TERRAIN]"}],
            "events": {"crits": [], "misses": [], "flinches": [], "megas": []},
            "field": {"weather": "Rain", "terrain": "Grassy"},
        }
    )
    for lang in ("en", "es"):
        fb_vgc = build_deterministic_fallback_comment(sample_witness, lang=lang, style="vgc")
        assert len(fb_vgc.split()) <= 45
        for jargon in ("IEDS", "LQRE", "QRE", "CVaR", "Minimax"):
            assert jargon not in fb_vgc
        msg_vgc = build_game_theory_comment_messages(sample_witness, lang=lang, regulation="reg_md", style="vgc")
        assert "<= 45" in msg_vgc[0]["content"] or "45" in msg_vgc[0]["content"]

        fb_sci = build_deterministic_fallback_comment(sample_witness, lang=lang, style="scientific")
        assert len(fb_sci.split()) <= 45
        assert "Nash" in fb_sci and "CVaR_10" in fb_sci

    # 3. Regulation-isolated Lead Lab Vault hash
    t1_txt = DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8")
    t2_txt = DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8")
    hash_mc = compute_lead_lab_matchup_hash(t1_txt, t2_txt, preset="balanced", regulation="reg_mc")
    hash_md = compute_lead_lab_matchup_hash(t1_txt, t2_txt, preset="balanced", regulation="reg_md")
    assert hash_mc != hash_md

    # 4. Studio HTTP: Migration 005 Active Team, 5-Stage Training Progress & Ask Coach Q&A
    st = ReplayCoachAppState(preload_sample=True, db_path=tmp_path / "v080_studio.duckdb", device="cpu")
    try:
        rosters = st.ots_db.list_rosters(team_scope="own")
        assert len(rosters) >= 1
        active_rid = rosters[0]["roster_id"]

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
        port = httpd.server_address[1]
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}

            # Save active_team_roster_id via POST /api/profile
            conn.request(
                "POST",
                "/api/profile",
                body=json.dumps({"nicknames": ["treces_gc"], "active_team_roster_id": active_rid}),
                headers=headers,
            )
            rp = conn.getresponse()
            dp = json.loads(rp.read().decode("utf-8"))
            assert rp.status == 200 and dp["ok"] is True
            assert dp["active_team_roster_id"] == active_rid

            # Fetch Guided 5-Stage Training Progress
            conn.request("GET", "/api/training/progress")
            rt = conn.getresponse()
            dt = json.loads(rt.read().decode("utf-8"))
            assert rt.status == 200 and dt["ok"] is True
            assert len(dt["stages"]) == 5
            assert dt["active_team_roster_id"] == active_rid
            assert "stage" in dt["recommended_next"]

            # Ask Coach Porygon Q&A (offline deterministic fallback when port 9 refuses)
            conn.request(
                "POST",
                "/api/coach/ask",
                body=json.dumps(
                    {
                        "question": "What are my active team's biggest type weaknesses and best leads?",
                        "lang": "en",
                        "style": "vgc",
                        "endpoint": "http://127.0.0.1:9",
                        "turn_data": sample_witness,
                    }
                ),
                headers=headers,
            )
            rq = conn.getresponse()
            dq = json.loads(rq.read().decode("utf-8"))
            assert rq.status == 200 and dq["ok"] is True
            assert dq["source"] == "deterministic_fallback"
            assert dq["answer"]
            assert dq["dossier_meta"]["active_team_name"]
            conn.close()
        finally:
            httpd.shutdown()
            httpd.server_close()

        # Verify Q&A builder messages + offline fallback across EN/ES & VGC/Scientific
        sample_dossier = {
            "active_team": {"name": dt["active_team_name"], "species": dt["active_team_species"]},
            "team_weaknesses": [{"type": "Rock", "weak_count": 3}],
            "session_kpis": {"total_matches": 4, "win_rate_pct": 75.0, "avg_accuracy_pct": 88.0},
            "mistakes_by_phase": {"lead": 2, "midgame": 1, "endgame": 0},
            "lead_pairs": [{"pair": "Charizard + Rillaboom", "win_rate_pct": 80.0, "uses": 5}],
            "top_regret_turns": [],
            "vault_matchups": [],
            "current_turn_witness": sample_witness,
        }
        qa_msgs = build_training_qa_messages("¿Cuál es mi mejor lead?", sample_dossier, lang="es", style="vgc")
        assert len(qa_msgs) == 2 and qa_msgs[0]["role"] == "system"
        qa_fb_es = build_deterministic_qa_fallback("¿Cuál es mi mejor lead?", sample_dossier, lang="es", style="vgc")
        assert qa_fb_es
        qa_off = ask_coach_with_local_llm("Best lead?", sample_dossier, base_url="http://127.0.0.1:9", lang="en", style="scientific")
        assert qa_off["source"] == "deterministic_fallback"
    finally:
        st.close()

    # 5. Guided Hub & Coach Q&A DOM IDs exist in index.html
    repo_root = Path(__file__).resolve().parent.parent
    index_html = (repo_root / "apps" / "replay_coach" / "static" / "index.html").read_text(encoding="utf-8")
    for dom_id in (
        "topbar-active-team-select",
        "btn-open-coach-qa",
        "home-training-roadmap",
        "coach-qa-modal",
        "btn-review-drill-lead-lab",
    ):
        assert f'id="{dom_id}"' in index_html, f"Missing v0.8.0 Guided UX DOM id: {dom_id}"


def test_general_duckdb_sql_chat_cts_builder_and_zero_emoji_ui(tmp_path: Path) -> None:
    """Verify read-only DuckDB SQL tool-calling in Coach Chat, catalog options for CTS Builder,
    Bo1 CTS vs Bo3 OTS telemetry filtering, and zero decorative UI emojis / Bo3-only labels."""
    import re as _re

    st = ReplayCoachAppState(preload_sample=True, db_path=tmp_path / "sql_chat.duckdb", device="cpu")
    try:
        # 1. Read-only DuckDB SQL executor works on Mechanics DB & Studio DB and blocks mutations/file-reads
        r_mech = st.execute_readonly_coach_sql("SELECT name, spe FROM pokedex WHERE name = 'Regieleki'")
        assert r_mech["ok"] is True and r_mech["rows"][0]["spe"] == 200
        r_stud = st.execute_readonly_coach_sql("SELECT roster_id, team_scope FROM ots_rosters")
        assert r_stud["ok"] is True and len(r_stud["rows"]) >= 1

        for bad_sql in (
            "DROP TABLE ots_rosters",
            "INSERT INTO ots_rosters VALUES ('x')",
            "SELECT * FROM read_csv_auto('/etc/passwd')",
            "SELECT 1; SELECT 2",
            "PRAGMA database_list",
        ):
            r_bad = st.execute_readonly_coach_sql(bad_sql)
            assert r_bad["ok"] is False

        # 2. Catalog options endpoint payload for visual Opponent CTS Builder
        cat = st.get_catalog_options_payload()
        assert cat["ok"] is True
        assert any(s["name"] == "Regieleki" for s in cat["species"])
        assert len(cat["natures"]) == 25
        assert len(cat["moves"]) >= 400

        # 3. 2-Pass Ollama <duckdb_query> SQL Tool-Calling + Multi-Turn History via HTTP
        call_counter = {"n": 0}

        class _MockSqlOllama(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or "0")
                req_body = json.loads(self.rfile.read(length).decode("utf-8"))
                call_counter["n"] += 1
                if call_counter["n"] == 1:
                    reply = "<duckdb_query>SELECT name, hp, spe FROM pokedex WHERE name = 'Regieleki'</duckdb_query>"
                else:
                    last_obs = req_body["messages"][-1]["content"]
                    assert "200" in last_obs
                    reply = "**Regieleki** has **200 Base Speed** and 80 Base HP in DuckDB."
                payload = json.dumps({"model": "qwen2.5:7b", "message": {"role": "assistant", "content": reply}}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        ollama_srv = ThreadingHTTPServer(("127.0.0.1", 0), _MockSqlOllama)
        o_port = ollama_srv.server_address[1]
        threading.Thread(target=ollama_srv.serve_forever, daemon=True).start()

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            headers = {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"}
            conn.request(
                "POST",
                "/api/coach/ask",
                body=json.dumps(
                    {
                        "question": "Check Regieleki exact base speed in DuckDB",
                        "history": [{"role": "user", "content": "Hi Coach"}, {"role": "assistant", "content": "Ready."}],
                        "scope": "all",
                        "lang": "en",
                        "style": "vgc",
                        "endpoint": f"http://127.0.0.1:{o_port}",
                    }
                ),
                headers=headers,
            )
            r_ask = conn.getresponse()
            d_ask = json.loads(r_ask.read().decode("utf-8"))
            assert r_ask.status == 200 and d_ask["ok"] is True
            assert d_ask["source"] == "local_llm"
            assert "200" in d_ask["answer"]
            assert len(d_ask["sql_queries"]) == 1
            assert d_ask["sql_queries"][0]["ok"] is True
            assert "Regieleki" in d_ask["dossier_meta"]["matched_pokemon"]

            # Offline general Pokédex fallback (zero Ollama required)
            conn.request(
                "POST",
                "/api/coach/ask",
                body=json.dumps(
                    {
                        "question": "What are Incineroar stats and top items?",
                        "scope": "all",
                        "lang": "en",
                        "endpoint": "http://127.0.0.1:9",
                    }
                ),
                headers=headers,
            )
            r_off = conn.getresponse()
            d_off = json.loads(r_off.read().decode("utf-8"))
            assert r_off.status == 200 and d_off["source"] == "deterministic_fallback"
            assert "Incineroar" in d_off["answer"]

            conn.request("GET", "/api/catalog/options")
            r_cat = conn.getresponse()
            d_cat = json.loads(r_cat.read().decode("utf-8"))
            assert r_cat.status == 200 and d_cat["ok"] is True

            # Verify Bo1 CTS vs Bo3 OTS unified telemetry + mode filter
            assert st.replay is not None
            sample_res = {
                1: {
                    "turn": 1,
                    "num_mc": 16,
                    "nash_value": 0.1,
                    "qre_value": 0.1,
                    "verdict_key": "optimal",
                    "actual_action": {"desc": "Play 1", "opp_actual_desc": "Opp 1", "risk_ev": 0.1, "cvar10": 0.0, "nash_regret": 0.0, "nash_pct": 100.0},
                    "top_actions": [{"desc": "Play 1", "risk_ev": 0.1, "nash_pct": 100.0}],
                    "telemetry_tags": [{"tag": "[CLOSED_SHEET_BO1]"}],
                }
            }
            st.persist_analyzed_turns_to_duckdb(st.replay, sample_res, team_folder="cts_flow_team")
            conn.request("GET", "/api/telemetry/summary?team=cts_flow_team&mode=bo1_cts")
            r_cts = conn.getresponse()
            d_cts = json.loads(r_cts.read().decode("utf-8"))
            assert r_cts.status == 200 and d_cts["total_matches"] == 1 and d_cts["bo1_cts_matches"] == 1

            conn.request("GET", "/api/telemetry/summary?team=cts_flow_team&mode=bo3_ots")
            r_ots = conn.getresponse()
            d_ots = json.loads(r_ots.read().decode("utf-8"))
            assert r_ots.status == 200 and d_ots["total_matches"] == 0 and d_ots["bo1_cts_matches"] == 1
            conn.close()
        finally:
            httpd.shutdown()
            httpd.server_close()
            ollama_srv.shutdown()
            ollama_srv.server_close()
    finally:
        st.close()

    # 4. UI Contracts: Bo1 CTS / Bo3 OTS flow tabs, resizable drawer, zero astral emojis, zero 'Bo3 Coach'
    repo_root = Path(__file__).resolve().parent.parent
    html_txt = (repo_root / "apps" / "replay_coach" / "static" / "index.html").read_text(encoding="utf-8")
    js_txt = (repo_root / "apps" / "replay_coach" / "static" / "app.js").read_text(encoding="utf-8")
    for dom_id in (
        "btn-setup-mode-bo1",
        "btn-setup-mode-bo3",
        "btn-t2-cts-visual-toggle",
        "btn-t2-reclamp-cts",
        "t2-cts-add-row",
        "analytics-mode-tabs",
        "qa-resize-handle",
        "qa-scope-select",
    ):
        assert f'id="{dom_id}"' in html_txt, f"Missing DOM id: {dom_id}"
    assert _re.search(r"[\U0001F300-\U0001FAFF]", html_txt) is None
    assert _re.search(r"[\U0001F300-\U0001FAFF]", js_txt) is None
    assert "Bo3 Coach" not in html_txt and "Bo3 Coach" not in js_txt
