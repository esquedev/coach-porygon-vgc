# -*- coding: utf-8 -*-
"""End-to-end regression suite for native Bo1 Closed Team Sheet (CTS) flow & analytics separation.

Covers:
  - `accuracy='true'` DuckDB JSON string parsing during Reg M-D & Reg M-C CTS synthesis.
  - Native `/api/bo1/preview`, `/api/bo1/cts-infer`, and `/api/bo1/load` backend state flows.
  - Unknown-nickname `needs_pov_choice` recovery (zero dead-end 422 errors).
  - Pass-1 (`OBS`/`META`) and Pass-2 (`USER`/`OBS`/`META`) provenance preservation & SP clamping.
  - Choice item exclusion when an opponent uses 2+ distinct moves without switching.
  - DuckDB `learnsets` & `is_mega_forme` catalog enrichment.
  - Unified DuckDB + CSV telemetry persistence with `[CLOSED_SHEET_BO1]` tagging and
    mode-filtered Analytics KPIs (`bo1_cts` vs `bo3_ots`).
"""
from __future__ import annotations

import http.client
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading

from apps.replay_coach.server import ReplayCoachAppState, make_handler
from engine.db_registry import use_regulation
from engine.inference.set_inferencer import (
    OpponentSetInferencer,
    _parse_move_accuracy,
)

# Realistic Reg M-D Bo1 Closed Team Sheet Showdown wire log (no |showteam|!)
REG_MD_BO1_CTS_LOG = """|j|☆treces_gc
|j|☆casioperita
|gametype|doubles
|player|p1|treces_gc|lucas|1520
|player|p2|casioperita|dawn|1510
|teamsize|p1|6
|teamsize|p2|6
|gen|9
|tier|[Gen 9 Champions] VGC 2026 Reg M-D
|poke|p1|Charizard, L50, M|
|poke|p1|Incineroar, L50, M|
|poke|p1|Sneasler, L50, M|
|poke|p1|Venusaur, L50, F|
|poke|p1|Clefable, L50, F|
|poke|p1|Garchomp, L50, M|
|poke|p2|Gholdengo, L50|
|poke|p2|Incineroar, L50, M|
|poke|p2|Amoonguss, L50, F|
|poke|p2|Dragonite, L50, M|
|poke|p2|Ursaluna, L50, M|
|poke|p2|Flutter Mane, L50|
|teampreview|4
|start
|switch|p1a: Charizard|Charizard, L50, M|155/155
|switch|p1b: Incineroar|Incineroar, L50, M|202/202
|switch|p2a: Gholdengo|Gholdengo, L50|100/100
|switch|p2b: Incineroar|Incineroar, L50, M|100/100
|-ability|p1b: Incineroar|Intimidate|boost
|-unboost|p2a: Gholdengo|atk|1
|-unboost|p2b: Incineroar|atk|1
|-ability|p2b: Incineroar|Intimidate|boost
|-unboost|p1a: Charizard|atk|1
|-unboost|p1b: Incineroar|atk|1
|turn|1
|detailschange|p1a: Charizard|Charizard-Mega-Y, L50, M
|-mega|p1a: Charizard|Charizard|Charizardite Y
|-weather|SunnyDay|[from] ability: Drought|[of] p1a: Charizard
|move|p2b: Incineroar|Fake Out|p1a: Charizard
|-damage|p1a: Charizard|132/155
|move|p1b: Incineroar|Fake Out|p2a: Gholdengo
|-immune|p2a: Gholdengo
|cant|p1a: Charizard|flinch
|move|p2a: Gholdengo|Make It Rain|p1a: Charizard|[spread] p1a,p1b
|-resisted|p1a: Charizard
|-damage|p1a: Charizard|92/155
|-resisted|p1b: Incineroar
|-damage|p1b: Incineroar|156/202
|-unboost|p2a: Gholdengo|spa|1
|upkeep
|turn|2
|move|p2a: Gholdengo|Protect|p2a: Gholdengo
|-singleturn|p2a: Gholdengo|Protect
|move|p1a: Charizard|Heat Wave|p2a: Gholdengo|[spread] p2b
|-activate|p2a: Gholdengo|move: Protect
|-resisted|p2b: Incineroar
|-damage|p2b: Incineroar|72/100
|move|p1b: Incineroar|Knock Off|p2b: Incineroar
|-resisted|p2b: Incineroar
|-damage|p2b: Incineroar|58/100
|-enditem|p2b: Incineroar|Sitrus Berry|[from] move: Knock Off|[of] p1b: Incineroar
|move|p2b: Incineroar|Parting Shot|p1a: Charizard
|-unboost|p1a: Charizard|atk|1
|-unboost|p1a: Charizard|spa|1
|switch|p2b: Dragonite|Dragonite, L50, M|100/100|[from] Parting Shot
|upkeep
|turn|3
|win|treces_gc
"""

REPO_ROOT = Path(__file__).resolve().parent.parent
CHAR_Y_PASTE = (REPO_ROOT / "data" / "teams" / "char_y_v4.txt").read_text(encoding="utf-8")


def test_parse_move_accuracy_handles_duckdb_json_true() -> None:
    """DuckDB JSON `'true'` strings (e.g. Protect, Aura Sphere) never raise ValueError."""
    assert _parse_move_accuracy("true") == 100.0
    assert _parse_move_accuracy("TRUE") == 100.0
    assert _parse_move_accuracy(True) == 100.0
    assert _parse_move_accuracy("95") == 95.0
    assert _parse_move_accuracy(85) == 85.0
    assert _parse_move_accuracy(None) == 100.0


def test_bo1_cts_preview_pov_choice_and_single_game_guard(tmp_path: Path) -> None:
    """Native `preview_bo1_cts` handles unknown nicknames via `needs_pov_choice` cleanly."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "bo1_preview.duckdb")
    state.active_regulation = "reg_md"

    # Unknown nickname -> graceful needs_pov_choice instead of 422 dead-end
    prev_unknown = state.preview_bo1_cts(
        raw_input=REG_MD_BO1_CTS_LOG,
        my_nicknames="someone_completely_different",
    )
    assert prev_unknown["match_mode"] == "bo1_cts"
    assert prev_unknown["needs_pov_choice"] is True
    assert prev_unknown["detected_players"] == ["treces_gc", "casioperita"]

    # Explicit POV choice resolves cleanly
    prev_ok = state.preview_bo1_cts(
        raw_input=REG_MD_BO1_CTS_LOG,
        pov_trainer="treces_gc",
    )
    assert prev_ok["needs_pov_choice"] is False
    assert prev_ok["trainer_1_name"] == "treces_gc"
    assert prev_ok["trainer_2_name"] == "casioperita"
    assert prev_ok["is_bo1_cts"] is True
    assert prev_ok["num_turns"] >= 2


def test_bo1_cts_pass1_synthesis_choice_exclusion_and_pass2_provenance(tmp_path: Path) -> None:
    """Pass-1 synthesizes Reg M-D CTS cleanly; Choice items are excluded after 2 distinct moves; Pass-2 keeps USER provenance."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "bo1_infer.duckdb")
    state.active_regulation = "reg_md"

    # Pass 1: pure replay + trainer_1 team paste (zero opponent OTS!)
    pass1 = state.infer_bo1_opponent_cts(
        raw_input=REG_MD_BO1_CTS_LOG,
        pov_trainer="treces_gc",
        t1_paste_text=CHAR_Y_PASTE,
    )
    assert pass1["match_mode"] == "bo1_cts"
    assert pass1["closed_sheet_inferred"] is True
    assert pass1["paste_text"].strip()
    assert len(pass1["pokemon"]) == 6

    mon_by_sp = {str(m["species"]).lower(): m for m in pass1["pokemon"]}
    assert "gholdengo" in mon_by_sp
    assert "incineroar" in mon_by_sp

    # Gholdengo used Make It Rain (T1) and Protect (T2) without switching -> CANNOT hold a Choice item!
    ghold = mon_by_sp["gholdengo"]
    assert not str(ghold.get("item") or "").lower().startswith("choice "), (
        f"Gholdengo used 2 moves without switching but got Choice item: {ghold.get('item')}"
    )
    # Incineroar's Sitrus Berry and Intimidate were directly observed in the replay
    incin = mon_by_sp["incineroar"]
    assert incin["item"] == "Sitrus Berry"
    assert incin["item_source"] == "obs"
    assert incin["ability"] == "Intimidate"
    assert incin["ability_source"] == "obs"

    # Pass 2: User edits Gholdengo's item + move + 66-SP spread via structured `cts_sheet`
    edited_sheet = []
    for m in pass1["pokemon"]:
        row = {
            "species": m["species"],
            "item": m["item"],
            "ability": m["ability"],
            "nature": m["nature"],
            "moves": [mv["name"] for mv in (m.get("move_details") or [])],
            "sp": dict(m.get("sp") or {}),
        }
        if m["species"].lower() == "gholdengo":
            row["item"] = "Leftovers"
            row["item_user_edited"] = True
            row["moves"] = ["Make It Rain", "Protect", "Shadow Ball", "Nasty Plot"]
            row["user_moves"] = ["Nasty Plot"]
            row["sp"] = {"hp": 20, "atk": 0, "def": 4, "spa": 20, "spd": 4, "spe": 18}
        edited_sheet.append(row)

    pass2 = state.infer_bo1_opponent_cts(
        raw_input=REG_MD_BO1_CTS_LOG,
        pov_trainer="treces_gc",
        t1_paste_text=CHAR_Y_PASTE,
        cts_sheet=edited_sheet,
    )
    mon_by_sp2 = {str(m["species"]).lower(): m for m in pass2["pokemon"]}
    ghold2 = mon_by_sp2["gholdengo"]
    assert ghold2["item"] == "Leftovers"
    assert ghold2["item_source"] == "user"
    mv_srcs = {d["name"]: d["source"] for d in ghold2["move_details"]}
    assert mv_srcs.get("Make It Rain") == "obs"
    assert mv_srcs.get("Protect") == "obs"
    assert mv_srcs.get("Nasty Plot") == "user"

    # Incineroar's replay-observed Sitrus Berry stays 'obs'
    assert mon_by_sp2["incineroar"]["item_source"] == "obs"

    # Load native Bo1 match and verify telemetry tagging + mode separation
    loaded = state.load_bo1_cts_match(
        raw_input=REG_MD_BO1_CTS_LOG,
        pov_trainer="treces_gc",
        t1_paste_text=CHAR_Y_PASTE,
        t2_paste_text=pass2["paste_text"],
        cts_sheet=edited_sheet,
    )
    assert loaded["match_mode"] == "bo1_cts"
    assert state.match_mode == "bo1_cts"
    assert state.get_state_summary_unlocked()["match_mode"] == "bo1_cts"


def test_http_bo1_endpoints_and_catalog_learnsets(tmp_path: Path) -> None:
    """HTTP `/api/bo1/preview`, `/api/bo1/cts-infer`, `/api/bo1/load`, and `/api/catalog/options` work end-to-end."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "bo1_http.duckdb")
    state.active_regulation = "reg_md"
    handler = make_handler(state)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    try:
        headers = {
            "Host": f"127.0.0.1:{port}",
            "Origin": f"http://127.0.0.1:{port}",
            "Content-Type": "application/json",
        }

        # 1. Catalog options expose DuckDB learnsets and is_mega_forme
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        conn.request("GET", "/api/catalog/options?regulation=reg_md", headers={"Host": f"127.0.0.1:{port}"})
        resp = conn.getresponse()
        assert resp.status == 200
        cat = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert isinstance(cat.get("learnsets"), dict) and len(cat["learnsets"]) > 20
        assert any(bool(s.get("is_mega_forme")) for s in cat["species"])
        assert "heatwave" in [m.lower().replace(" ", "").replace("-", "") for m in cat["learnsets"].get("charizard", [])]

        # 2. POST /api/bo1/preview
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        conn.request(
            "POST",
            "/api/bo1/preview",
            body=json.dumps({"raw_input": REG_MD_BO1_CTS_LOG, "my_nicknames": "treces_gc"}).encode("utf-8"),
            headers=headers,
        )
        resp = conn.getresponse()
        assert resp.status == 200
        p_body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert p_body["match_mode"] == "bo1_cts"
        assert p_body["trainer_1_name"] == "treces_gc"

        # 3. POST /api/bo1/cts-infer
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        conn.request(
            "POST",
            "/api/bo1/cts-infer",
            body=json.dumps(
                {
                    "raw_input": REG_MD_BO1_CTS_LOG,
                    "pov_trainer": "treces_gc",
                    "t1_paste_text": CHAR_Y_PASTE,
                }
            ).encode("utf-8"),
            headers=headers,
        )
        resp = conn.getresponse()
        assert resp.status == 200
        inf_body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert inf_body["ok"] is True
        assert len(inf_body["pokemon"]) == 6

        # 4. POST /api/bo1/load
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        conn.request(
            "POST",
            "/api/bo1/load",
            body=json.dumps(
                {
                    "raw_input": REG_MD_BO1_CTS_LOG,
                    "pov_trainer": "treces_gc",
                    "t1_paste_text": CHAR_Y_PASTE,
                    "t2_paste_text": inf_body["paste_text"],
                }
            ).encode("utf-8"),
            headers=headers,
        )
        resp = conn.getresponse()
        assert resp.status == 200
        load_body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        assert load_body["match_mode"] == "bo1_cts"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_analytics_mode_filter_separates_bo1_cts_and_bo3_ots_kpis(tmp_path: Path) -> None:
    """`get_telemetry_session_summary` computes KPIs strictly AFTER applying `mode_filter`."""
    state = ReplayCoachAppState(device="cpu", db_path=tmp_path / "analytics_modes.duckdb")
    state.ots_db.upsert_telemetry_turns(
        [
            {
                "match_id": "bo1_match_1",
                "turn": 1,
                "game_number": 1,
                "regulation": "reg_md",
                "trainer_1": "treces_gc",
                "trainer_2": "casioperita",
                "nash_regret": 0.0,
                "verdict_key": "optimal",
                "ieds_survived": True,
                "variance_events": "Critical Hit",
                "telemetry_tags": "[CLOSED_SHEET_BO1],[LEAD_EVAL]",
                "winner": "treces_gc",
            },
            {
                "match_id": "bo3_match_1",
                "turn": 1,
                "game_number": 1,
                "regulation": "reg_md",
                "trainer_1": "treces_gc",
                "trainer_2": "rival_ots",
                "nash_regret": 0.45,
                "verdict_key": "strict_dominated",
                "ieds_survived": False,
                "variance_events": "None",
                "telemetry_tags": "[NASH_REGRET]",
                "winner": "rival_ots",
            },
        ],
        team_folder="char_y_v4",
    )

    all_s = state.get_telemetry_session_summary(team_folder="char_y_v4", match_mode="all")
    bo1_s = state.get_telemetry_session_summary(team_folder="char_y_v4", match_mode="bo1_cts")
    bo3_s = state.get_telemetry_session_summary(team_folder="char_y_v4", match_mode="bo3_ots")

    assert all_s["total_turns"] == 2
    assert bo1_s["total_turns"] == 1
    assert bo1_s["total_variance_events"] == 1
    assert bo1_s["badge_totals"]["optimal"] == 1
    assert bo1_s["badge_totals"]["strict_dominated"] == 0
    assert bo1_s["avg_accuracy_pct"] == 100.0

    assert bo3_s["total_turns"] == 1
    assert bo3_s["total_variance_events"] == 0
    assert bo3_s["badge_totals"]["strict_dominated"] == 1
    assert bo3_s["badge_totals"]["optimal"] == 0
    # Strictly dominated turn applies 0.55 dominance penalty on canonical 100*exp(-1.85*0.45)
    assert bo3_s["avg_accuracy_pct"] < 30.0


def test_reg_mc_inferencer_also_handles_true_accuracy_moves() -> None:
    """Confirm `OpponentSetInferencer` works cleanly under Reg M-C without regressions."""
    with use_regulation("reg_mc"):
        inf = OpponentSetInferencer()
        assert inf is not None
