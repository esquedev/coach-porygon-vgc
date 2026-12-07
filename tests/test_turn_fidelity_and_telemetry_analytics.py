# -*- coding: utf-8 -*-
"""Unit and integration tests for Turn Reality Fidelity, Telemetry Analytics, Lead Lab Dual-End Scheduling, and Slider Fixes.

Strictly adheres to `trainer_1` and `trainer_2` naming conventions.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List

import numpy as np

from engine.solver.lead_matchup_solver import (
    LEAD_LAB_PRESET_CONFIGS,
    LeadMatchupConfig,
)
from engine.telemetry import (
    CANONICAL_TELEMETRY_TAGS,
    TelemetryAnalyticsConfig,
    TurnTelemetryRecord,
    build_match_telemetry_analytics,
    classify_turn_telemetry_tags,
    compute_turn_luck_vs_skill,
    discover_telemetry_csv_files,
    format_gfm_telemetry_audit_table,
    save_telemetry_to_csv,
    summarize_telemetry_csv_corpus,
)
from engine.vgc_tensor_core import (
    CHOICE_SWITCH_BENCH1,
    FIELD_DIM,
    FieldIdx,
    MON_DIM,
    MonIdx,
    ObservedSlotPostState,
    ObservedTurnOutcome,
    ROSTER_SLOTS,
    TurnFidelityConfig,
    aggregate_match_fidelity,
    evaluate_turn_fidelity,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _build_synthetic_step_result(k_samples: int = 32) -> Any:
    """Create a deterministic synthetic `StepResult` with `K` discrete-RNG timelines."""
    f_post = np.zeros((1, 1, k_samples, FIELD_DIM), dtype=np.float32)
    p_post = np.zeros((1, 1, k_samples, ROSTER_SLOTS, MON_DIM), dtype=np.float32)

    # Active Sun weather and trainer_1 Tailwind
    f_post[:, :, :, FieldIdx.WEATHER_START + 1] = 1.0
    f_post[:, :, :, FieldIdx.WEATHER_TURNS] = 4.0
    f_post[:, :, :, FieldIdx.TRAINER_1_TAILWIND_TURNS] = 3.0

    for s in range(ROSTER_SLOTS):
        p_post[:, :, :, s, MonIdx.HP_MAX] = 200.0
        p_post[:, :, :, s, MonIdx.HP_CUR] = 200.0
        p_post[:, :, :, s, MonIdx.ALIVE_FLAG] = 1.0
        p_post[:, :, :, s, MonIdx.STATUS_HEALTHY] = 1.0

    # Slot 0 (Charizard-Mega-Y) takes a 16-roll damage bracket: 60%..70% remaining HP
    rolls_0 = np.linspace(120.0, 140.0, k_samples, dtype=np.float32)
    p_post[0, 0, :, 0, MonIdx.HP_CUR] = rolls_0

    # Slot 4 (Incineroar) takes heavy damage: 25% of timelines KO, 75% survive at 10% HP
    hp_4 = np.where(np.arange(k_samples) < (k_samples // 4), 0.0, 20.0).astype(np.float32)
    alive_4 = (hp_4 > 0.0).astype(np.float32)
    p_post[0, 0, :, 4, MonIdx.HP_CUR] = hp_4
    p_post[0, 0, :, 4, MonIdx.ALIVE_FLAG] = alive_4

    return SimpleNamespace(F=f_post, P=p_post)


def test_turn_fidelity_in_support_and_switch_permutation() -> None:
    """Verify `evaluate_turn_fidelity` handles 16-roll support brackets and switch permutations."""
    step_res = _build_synthetic_step_result(k_samples=32)
    slot_species = [
        "Charizard-Mega-Y",
        "Garchomp",
        "Pelipper",
        "Whimsicott",
        "Incineroar",
        "Excadrill",
        "Dragapult",
        "Snorlax",
    ]
    obs = ObservedTurnOutcome(
        turn=1,
        slots=[
            ObservedSlotPostState(
                trainer_id="trainer_1",
                species="Charizard",
                observed_hp_frac=0.65,
                observed_fainted=False,
                observed_status="healthy",
            ),
            ObservedSlotPostState(
                trainer_id="trainer_2",
                species="Incineroar",
                observed_hp_frac=0.10,
                observed_fainted=False,
                observed_status="healthy",
            ),
        ],
        observed_weather="Sun",
        observed_terrain="None",
        observed_trick_room_active=False,
        observed_trainer_1_tailwind=True,
        observed_trainer_2_tailwind=False,
    )

    rep = evaluate_turn_fidelity(
        step_res=step_res,
        slot_species=slot_species,
        trainer_1_choices=(0, 0),
        trainer_2_choices=(0, 0),
        observed=obs,
    )
    assert rep.hp_fidelity_pct == 100.0
    assert rep.rng_support_coverage_pct == 100.0
    assert rep.field_fidelity_pct == 100.0
    assert rep.fidelity_score_pct >= 95.0
    assert len(rep.discrepancy_flags) == 0

    # Verify switch permutation: if trainer_1_a switched to bench 1 (Pelipper, choice 24),
    # Charizard moved to post-turn tensor slot 2 while Pelipper moved to post-turn tensor slot 0.
    step_sw = _build_synthetic_step_result(k_samples=16)
    step_sw.P[0, 0, :, 0, MonIdx.HP_CUR] = 150.0  # Pelipper now in active slot 0 at 75% HP
    step_sw.P[0, 0, :, 2, MonIdx.HP_CUR] = 200.0  # Charizard safe on bench slot 2 at 100% HP
    obs_sw = ObservedTurnOutcome(
        turn=2,
        slots=[
            ObservedSlotPostState("trainer_1", "Pelipper", 0.75, False, "healthy"),
            ObservedSlotPostState("trainer_1", "Charizard", 1.00, False, "healthy"),
        ],
    )
    rep_sw = evaluate_turn_fidelity(
        step_res=step_sw,
        slot_species=slot_species,
        trainer_1_choices=(CHOICE_SWITCH_BENCH1, 0),
        trainer_2_choices=(0, 0),
        observed=obs_sw,
    )
    assert rep_sw.hp_fidelity_pct == 100.0
    assert rep_sw.slot_audits[0].tensor_slot == 0
    assert rep_sw.slot_audits[1].tensor_slot == 2


def test_turn_fidelity_discrepancy_classification_and_corpus_sufficiency() -> None:
    """Verify out-of-support discrepancy tags and low-sample guard in `aggregate_match_fidelity`."""
    step_res = _build_synthetic_step_result(k_samples=16)
    slot_species = [
        "Charizard-Mega-Y", "Garchomp", "Pelipper", "Whimsicott",
        "Incineroar", "Excadrill", "Dragapult", "Snorlax",
    ]
    obs_gap = ObservedTurnOutcome(
        turn=3,
        slots=[
            ObservedSlotPostState("trainer_1", "Charizard", 0.15, False, "healthy"),
        ],
        had_crit=False,
        ots_spread_inferred=True,
    )
    rep_gap = evaluate_turn_fidelity(
        step_res=step_res,
        slot_species=slot_species,
        trainer_1_choices=(0, 0),
        trainer_2_choices=(0, 0),
        observed=obs_gap,
    )
    assert rep_gap.slot_audits[0].in_rng_support is False
    assert rep_gap.slot_audits[0].discrepancy_tag == "[SP_SPREAD_GAP]"
    assert len(rep_gap.discrepancy_flags) == 1

    # Empty corpus must return "insufficient_data" and None scores (never fabricated)
    empty_agg = aggregate_match_fidelity([])
    assert empty_agg["sample_sufficiency"] == "insufficient_data"
    assert empty_agg["mean_fidelity_pct"] is None

    # 2 turns (< 10 threshold) must report "low_sample"
    low_agg = aggregate_match_fidelity([rep_gap.to_dict(), rep_gap.to_dict()])
    assert low_agg["sample_sufficiency"] == "low_sample"
    assert low_agg["evaluated_turns"] == 2
    assert low_agg["discrepancy_counts"]["[SP_SPREAD_GAP]"] == 2

    # 10 turns (>= threshold) must report "sufficient"
    suff_agg = aggregate_match_fidelity(
        [rep_gap.to_dict() for _ in range(10)],
        config=TurnFidelityConfig(min_corpus_turns_sufficient=10),
    )
    assert suff_agg["sample_sufficiency"] == "sufficient"


def test_telemetry_analytics_habits_taxonomy_and_gfm_output(tmp_path: Path) -> None:
    """Verify 7-tag telemetry classification, habit profiling, luck-vs-skill, and GFM table formatting."""
    sample_turns: List[Dict[str, Any]] = [
        {
            "turn": 1,
            "nash_value": 0.25,
            "actual_action": {
                "desc": "Charizard: [MEGA] Heat Wave + Garchomp: Protect",
                "opp_actual_desc": "Incineroar: Fake Out -> Garchomp + Excadrill: Rock Slide",
                "risk_ev": 0.10,
                "mean_ev": 0.30,
                "cvar10": 0.05,
                "vs_actual_opp_u": 0.22,
                "nash_regret": 0.15,
                "nash_pct": 0.0,
                "survived_strict_ieds": False,
                "strict_dominated_by": {"desc": "Charizard: [MEGA] Protect + Garchomp: Stomping Tantrum", "round": 1},
            },
            "top_actions": [
                {"desc": "Charizard: [MEGA] Protect + Garchomp: Stomping Tantrum", "risk_ev": 0.25}
            ],
            "events": {
                "crits": [{"species": "Excadrill"}],
                "misses": [],
                "flinches": [],
                "megas": [{"species": "Charizard"}],
                "weather_changes": ["Sun"],
            },
            "field": {
                "weather": "Sun",
                "terrain": None,
                "trick_room_turns": 0,
                "t1_tailwind": 3,
                "t2_tailwind": 0,
            },
            "equity_breakdown": {
                "delta_pillars": {"threat": -0.09, "resources": -0.06},
                "nash_pillars": {"threat": 0.12, "resources": 0.08},
            },
            "board": {
                "trainer_1": [{"species": "Charizard", "role": "Active", "hp_pct": 100.0}],
                "trainer_2": [{"species": "Incineroar", "role": "Active", "hp_pct": 100.0}],
            },
            "turn_fidelity": {
                "fidelity_score_pct": 96.5,
                "rng_support_coverage_pct": 100.0,
                "ko_brier_score": 0.01,
                "field_fidelity_pct": 100.0,
                "discrepancy_flags": [],
            },
        },
        {
            "turn": 2,
            "nash_value": 0.40,
            "actual_action": {
                "desc": "Charizard: Protect + Garchomp: Protect",
                "opp_actual_desc": "Incineroar: Parting Shot + Excadrill: High Horsepower",
                "risk_ev": 0.40,
                "mean_ev": 0.42,
                "cvar10": 0.36,
                "vs_actual_opp_u": 0.45,
                "nash_regret": 0.0,
                "nash_pct": 65.0,
                "survived_strict_ieds": True,
                "strict_dominated_by": None,
            },
            "top_actions": [
                {"desc": "Charizard: Protect + Garchomp: Protect", "risk_ev": 0.40}
            ],
            "events": {"crits": [], "misses": [], "flinches": [], "megas": [], "weather_changes": []},
            "field": {"weather": "Sun", "terrain": None, "trick_room_turns": 0, "t1_tailwind": 2, "t2_tailwind": 0},
            "equity_breakdown": {"delta_pillars": {}, "nash_pillars": {}},
            "board": {
                "trainer_1": [{"species": "Charizard", "role": "Active", "hp_pct": 68.0}],
                "trainer_2": [{"species": "Incineroar", "role": "Active", "hp_pct": 52.0}],
            },
            "turn_fidelity": {
                "fidelity_score_pct": 98.0,
                "rng_support_coverage_pct": 100.0,
                "ko_brier_score": 0.0,
                "field_fidelity_pct": 100.0,
                "discrepancy_flags": [],
            },
        },
    ]

    t1_tags = classify_turn_telemetry_tags(sample_turns[0], config=TelemetryAnalyticsConfig())
    tag_names = {t["tag"] for t in t1_tags}
    assert set(CANONICAL_TELEMETRY_TAGS).issubset(tag_names)

    ls1 = compute_turn_luck_vs_skill(sample_turns[0])
    assert ls1["decision_skill_delta"] == -0.15
    assert abs(ls1["opponent_suboptimality_gain"] - 0.12) < 1e-6
    assert abs(ls1["rng_downside_exposure"] - 0.25) < 1e-6

    analytics = build_match_telemetry_analytics(sample_turns)
    hab = analytics["habit_profile"]
    assert hab["protect_rate_pct"] == 100.0
    assert hab["double_protect_turns"] == [2]
    assert hab["mega_evolution_turn"] == 1
    assert hab["ieds_discipline_pct"] == 50.0
    assert len(hab["habit_advisories"]) >= 1
    assert analytics["turn_fidelity_summary"]["mean_fidelity_pct"] == 97.2

    gfm = format_gfm_telemetry_audit_table(sample_turns, lang="en")
    assert "| Turn | Board State | Actions Executed | Tactical & Process Audit |" in gfm
    assert not any(box_ch in gfm for box_ch in ("┌", "┬", "┐", "├", "┼", "┤", "└", "┴", "┘", "│", "─"))

    team_dir = tmp_path / "telemetry" / "char_y_v4"
    save_telemetry_to_csv(
        records=[
            TurnTelemetryRecord(
                match_id="match-ci0000000001",
                timestamp="2026-12-01 22:00:00",
                turn=1,
                trainer_1="treces_gc",
                trainer_2="rival_vgc",
                trainer_1_active_1="Charizard",
                trainer_1_active_2="Garchomp",
                trainer_2_active_1="Incineroar",
                trainer_2_active_2="Excadrill",
                trainer_1_moves="[MEGA] Heat Wave; Protect",
                trainer_2_moves="Fake Out; Rock Slide",
                damage_dealt_to_trainer_2=48.0,
                damage_dealt_to_trainer_1=32.0,
                faints_this_turn="None",
                variance_events="Crit:Excadrill",
                weather="Sun",
                terrain="None",
                field_conditions="T1_Tailwind",
                winner="treces_gc",
                comment="[LEAD_EVAL] [NASH_REGRET] Opening test row",
            )
        ],
        csv_path=team_dir / "battles_telemetry.csv",
        append=False,
    )
    csv_files = discover_telemetry_csv_files(tmp_path / "telemetry")
    corpus = summarize_telemetry_csv_corpus(csv_files)
    assert corpus["total_turns"] == 1
    assert corpus["total_matches"] == 1


def test_centralized_configs_and_slider_ui_hooks() -> None:
    """Verify solver preset configs and UI slider hooks exist without magic numbers."""
    for preset_name in ("fast", "balanced", "tournament"):
        assert preset_name in LEAD_LAB_PRESET_CONFIGS
        cfg_cuda = LeadMatchupConfig.from_preset(preset_name, device="cuda")
        cfg_cpu = LeadMatchupConfig.from_preset(preset_name, device="cpu")
        assert cfg_cuda.num_rng_samples == LEAD_LAB_PRESET_CONFIGS[preset_name]["rng_cuda"]
        assert cfg_cpu.num_rng_samples == LEAD_LAB_PRESET_CONFIGS[preset_name]["rng_cpu"]

    app_js = (REPO_ROOT / "apps" / "replay_coach" / "static" / "app.js").read_text(encoding="utf-8")
    index_html = (REPO_ROOT / "apps" / "replay_coach" / "static" / "index.html").read_text(encoding="utf-8")
    assert "const UI_CONFIG =" in app_js
    assert "function applyClamped66SpSliderMove(" in app_js
    assert "function syncQreBetaBarInPlace(" in app_js
    assert 'id="tab-btn-telemetry"' in index_html
