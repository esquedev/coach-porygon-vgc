# -*- coding: utf-8 -*-
"""Coach Porygon VGC — Player Habit, Luck-vs-Skill & 7-Tag Telemetry Analytics Engine.

Provides pure-domain post-match and cross-match telemetry analytics:
  1. **7-Tag Mistake & Process Taxonomy**:
     Categorizes every turn into standardized Coach Porygon telemetry tags
     (`[LEAD_EVAL]`, `[MEGA_DECISION]`, `[SPEED_INITIATIVE]`, `[ITEM_TRIGGER]`,
     `[WEATHER_TERRAIN]`, `[VARIANCE_AUDIT]`, `[NASH_REGRET]`) with frequency
     and cumulative Nash regret attribution.
  2. **Player Habit Profile**:
     Tracks Protect usage rate, switch/pivot frequency, Mega Evolution timing,
     Strict-IEDS survival discipline, Nash support hit rate, and speed control uptime.
  3. **Luck vs. Decision Skill Decomposition**:
     Separates each turn's equity swing into `trainer_1` decision regret vs Nash,
     `trainer_2` suboptimality gift, and discrete-RNG downside tail exposure (`CVaR_0.10`).
  4. **Telemetry CSV Corpus Discovery & Aggregation**:
     Discovers and aggregates `battles_telemetry.csv` across `data/telemetry/`
     (including per-team subdirectories such as `data/telemetry/char_y_v4/`).

Pure domain module: ZERO web framework, HTTP, or UI dependencies.
Strictly adheres to `trainer_1` and `trainer_2` naming conventions and GFM table formatting.
"""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from engine.vgc_tensor_core.turn_fidelity import (
    TurnFidelityConfig,
    aggregate_match_fidelity,
)

CANONICAL_TELEMETRY_TAGS: Tuple[str, ...] = (
    "[LEAD_EVAL]",
    "[MEGA_DECISION]",
    "[SPEED_INITIATIVE]",
    "[ITEM_TRIGGER]",
    "[WEATHER_TERRAIN]",
    "[VARIANCE_AUDIT]",
    "[NASH_REGRET]",
)

PROTECT_KEYWORDS: Tuple[str, ...] = (
    "protect",
    "detect",
    "spiky shield",
    "baneful bunker",
    "burning bulwark",
    "silktrap",
    "silk trap",
    "wide guard",
    "quick guard",
)


@dataclass(frozen=True)
class TelemetryAnalyticsConfig:
    """Named configuration thresholds for telemetry tagging and habit diagnostics.

    Attributes:
        regret_mistake_threshold: Nash regret (`>= 0.08`) that triggers `[NASH_REGRET]`.
        regret_critical_threshold: Nash regret (`>= 0.25`) classified as critical blunder.
        variance_cvar_gap_threshold: `Mean_EV - CVaR_0.10` gap (`>= 0.15`) triggering `[VARIANCE_AUDIT]`.
        pillar_driver_threshold: Minimum 8-pillar equity magnitude (`>= 0.04`) for domain tag attribution.
        protect_overuse_warn_rate: Protect turn ratio (`>= 0.45`) triggering predictable-shield advisory.
        low_switch_warn_rate: Switch turn ratio (`<= 0.10`) when malposition regret is high.
    """

    regret_mistake_threshold: float = 0.08
    regret_critical_threshold: float = 0.25
    variance_cvar_gap_threshold: float = 0.15
    pillar_driver_threshold: float = 0.04
    protect_overuse_warn_rate: float = 0.45
    low_switch_warn_rate: float = 0.10


def _action_uses_protect(desc: str) -> Tuple[bool, bool]:
    """Return `(any_protect, double_protect)` from a decoded joint action string `'A + B'`."""
    if not desc:
        return False, False
    parts = [p.strip().lower() for p in str(desc).split(" + ")]
    hits = [any(kw in p for kw in PROTECT_KEYWORDS) for p in parts]
    return any(hits), (len(hits) >= 2 and all(hits[:2]))


def _action_uses_switch(desc: str) -> bool:
    """Return True if a decoded joint action string includes a manual bench switch."""
    low = str(desc or "").lower()
    return "switch ->" in low or "switch→" in low or "cambio ->" in low


def _action_uses_mega(desc: str, events: Dict[str, Any]) -> bool:
    """Return True if `trainer_1` triggered Mega Evolution on this turn."""
    low = str(desc or "").lower()
    if "[mega]" in low or "mega+" in low:
        return True
    megas = (events or {}).get("megas") or []
    return len(megas) > 0


def classify_turn_telemetry_tags(
    turn_result: Dict[str, Any],
    config: Optional[TelemetryAnalyticsConfig] = None,
) -> List[Dict[str, Any]]:
    """Assign standardized Coach Porygon telemetry tags to an analyzed turn.

    Args:
        turn_result: Single turn dictionary produced by `GPUReplayCoachEngine.analyze_turn`.
        config: Optional `TelemetryAnalyticsConfig` thresholds.

    Returns:
        List of tag records `{tag, turn, regret_cost, severity, summary_en, summary_es}`.
    """
    cfg = config or TelemetryAnalyticsConfig()
    turn_num = int(turn_result.get("turn", 1))
    act = turn_result.get("actual_action") or {}
    top_actions = turn_result.get("top_actions") or []
    best = top_actions[0] if top_actions else act
    regret = max(0.0, float(act.get("nash_regret", 0.0)))
    mean_ev = float(act.get("mean_ev", act.get("risk_ev", 0.0)))
    cvar10 = float(act.get("cvar10", mean_ev))
    cvar_gap = max(0.0, mean_ev - cvar10)
    desc = str(act.get("desc", ""))
    best_desc = str(best.get("desc", desc))
    events = turn_result.get("events") or {}
    field_ctx = turn_result.get("field") or {}
    eq_bd = turn_result.get("equity_breakdown") or {}
    delta_pillars = eq_bd.get("delta_pillars") or {}
    nash_pillars = eq_bd.get("nash_pillars") or {}

    tags: List[Dict[str, Any]] = []
    sev = (
        "critical"
        if regret >= cfg.regret_critical_threshold
        else ("warning" if regret >= cfg.regret_mistake_threshold else "info")
    )

    # 1. [LEAD_EVAL] — Turn 1 opening & lead matchup evaluation
    if turn_num == 1:
        tags.append(
            {
                "tag": "[LEAD_EVAL]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": sev,
                "summary_en": (
                    f"Turn 1 opening audit: played '{desc}' (Nash v*={float(turn_result.get('nash_value', 0.0)):+.2f}, regret={regret:.2f})."
                ),
                "summary_es": (
                    f"Auditoría de apertura Turno 1: jugaste '{desc}' (Nash v*={float(turn_result.get('nash_value', 0.0)):+.2f}, costo={regret:.2f})."
                ),
            }
        )

    # 2. [MEGA_DECISION] — Turn where Mega Evolution was executed or recommended by #1 Nash line
    if _action_uses_mega(desc, events) or "[mega]" in best_desc.lower():
        tags.append(
            {
                "tag": "[MEGA_DECISION]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": sev,
                "summary_en": (
                    f"Priority +5.5 Mega timing check: played '{desc}' vs optimal '{best_desc}' (regret={regret:.2f})."
                ),
                "summary_es": (
                    f"Decisión de Mega (+5.5 prioridad): jugaste '{desc}' vs óptima '{best_desc}' (costo={regret:.2f})."
                ),
            }
        )

    # 3. [SPEED_INITIATIVE] — Active Tailwind / Trick Room or large threat/field_tempo pillar delta
    tr_turns = int(field_ctx.get("trick_room_turns") or 0)
    tw1 = int(field_ctx.get("t1_tailwind") or 0)
    tw2 = int(field_ctx.get("t2_tailwind") or 0)
    threat_mag = max(
        abs(float(delta_pillars.get("threat", 0.0))),
        abs(float(nash_pillars.get("threat", 0.0))),
    )
    if tr_turns > 0 or tw1 > 0 or tw2 > 0 or threat_mag >= cfg.pillar_driver_threshold:
        tags.append(
            {
                "tag": "[SPEED_INITIATIVE]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": sev,
                "summary_en": (
                    f"Speed order & lethal initiative (TR={tr_turns}t, TW={tw1}/{tw2}t, threat={threat_mag:.2f})."
                ),
                "summary_es": (
                    f"Iniciativa de velocidad y amenaza letal (TR={tr_turns}t, TW={tw1}/{tw2}t, amenaza={threat_mag:.2f})."
                ),
            }
        )

    # 4. [ITEM_TRIGGER] — Resource / shield / item pillar shift (Focus Sash, Sitrus, White Herb, Protect)
    res_mag = max(
        abs(float(delta_pillars.get("resources", 0.0))),
        abs(float(nash_pillars.get("resources", 0.0))),
    )
    if res_mag >= cfg.pillar_driver_threshold:
        tags.append(
            {
                "tag": "[ITEM_TRIGGER]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": sev,
                "summary_en": f"Item & shield resource economy shift ({res_mag:+.2f} equity impact).",
                "summary_es": f"Economía de objetos, Sash y escudos ({res_mag:+.2f} impacto en equidad).",
            }
        )

    # 5. [WEATHER_TERRAIN] — Active weather/terrain or weather change on turn
    w_name = field_ctx.get("weather")
    t_name = field_ctx.get("terrain")
    w_changes = events.get("weather_changes") or []
    if w_name or t_name or w_changes:
        tags.append(
            {
                "tag": "[WEATHER_TERRAIN]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": "warning" if (w_changes and regret >= cfg.regret_mistake_threshold) else "info",
                "summary_en": f"Field control state: Weather={w_name or 'None'}, Terrain={t_name or 'None'}.",
                "summary_es": f"Control de clima y terreno: Clima={w_name or 'Ninguno'}, Terreno={t_name or 'Ninguno'}.",
            }
        )

    # 6. [VARIANCE_AUDIT] — Discrete RNG event (crit, miss, flinch) or high CVaR_0.10 downside gap
    n_crits = len(events.get("crits") or [])
    n_misses = len(events.get("misses") or [])
    n_flinches = len(events.get("flinches") or [])
    if n_crits > 0 or n_misses > 0 or n_flinches > 0 or cvar_gap >= cfg.variance_cvar_gap_threshold:
        tags.append(
            {
                "tag": "[VARIANCE_AUDIT]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": "warning" if cvar_gap >= cfg.variance_cvar_gap_threshold else "info",
                "summary_en": (
                    f"Variance & CVaR_0.10 floor={cvar10:+.2f} (spread={cvar_gap:.2f}, crits={n_crits}, misses={n_misses}, flinches={n_flinches})."
                ),
                "summary_es": (
                    f"Varianza y piso CVaR_0.10={cvar10:+.2f} (brecha={cvar_gap:.2f}, crits={n_crits}, fallos={n_misses}, flinches={n_flinches})."
                ),
            }
        )

    # 7. [NASH_REGRET] — Suboptimal decision or IEDS-dominated action selected
    if regret >= cfg.regret_mistake_threshold or not bool(act.get("survived_strict_ieds", True)):
        dom_rec = act.get("strict_dominated_by")
        dom_txt_en = f", strictly dominated by '{dom_rec['desc']}'" if dom_rec else ""
        dom_txt_es = f", estrictamente dominada por '{dom_rec['desc']}'" if dom_rec else ""
        tags.append(
            {
                "tag": "[NASH_REGRET]",
                "turn": turn_num,
                "regret_cost": round(regret, 4),
                "severity": "critical" if (dom_rec or regret >= cfg.regret_critical_threshold) else "warning",
                "summary_en": (
                    f"Nash utility loss of {regret:.3f} on '{desc}' vs optimal '{best_desc}'{dom_txt_en}."
                ),
                "summary_es": (
                    f"Pérdida de utilidad Nash de {regret:.3f} en '{desc}' vs óptima '{best_desc}'{dom_txt_es}."
                ),
            }
        )

    return tags


def compute_turn_luck_vs_skill(turn_result: Dict[str, Any]) -> Dict[str, Any]:
    """Decompose a single turn's performance into decision skill, opponent gift, and RNG variance exposure."""
    turn_num = int(turn_result.get("turn", 1))
    nash_val = float(turn_result.get("nash_value", 0.0))
    act = turn_result.get("actual_action") or {}
    risk_ev = float(act.get("risk_ev", nash_val))
    mean_ev = float(act.get("mean_ev", risk_ev))
    cvar10 = float(act.get("cvar10", risk_ev))
    vs_actual_opp = float(act.get("vs_actual_opp_u", risk_ev))
    regret = max(0.0, float(act.get("nash_regret", max(0.0, nash_val - risk_ev))))

    decision_skill_delta = -regret
    opponent_suboptimality_gain = vs_actual_opp - risk_ev
    rng_downside_exposure = max(0.0, mean_ev - cvar10)

    events = turn_result.get("events") or {}
    n_crits = len(events.get("crits") or [])
    n_misses = len(events.get("misses") or [])
    n_flinches = len(events.get("flinches") or [])

    return {
        "turn": turn_num,
        "nash_value": round(nash_val, 4),
        "played_ev_vs_nash": round(risk_ev, 4),
        "played_u_vs_actual_opp": round(vs_actual_opp, 4),
        "decision_skill_delta": round(decision_skill_delta, 4),
        "opponent_suboptimality_gain": round(opponent_suboptimality_gain, 4),
        "cvar10_floor": round(cvar10, 4),
        "rng_downside_exposure": round(rng_downside_exposure, 4),
        "discrete_rng_events": {
            "crits": n_crits,
            "misses": n_misses,
            "flinches": n_flinches,
            "total": n_crits + n_misses + n_flinches,
        },
    }


def format_gfm_telemetry_audit_table(
    turn_results: Sequence[Dict[str, Any]],
    lang: str = "en",
) -> str:
    """Format a responsive GitHub Flavored Markdown (GFM) turn-by-turn telemetry table.

    Strictly uses native GFM (`| Turn | Board State | Actions Executed | Tactical & Process Audit |`)
    and never uses fixed-width ASCII/Unicode box-drawing tables.
    """
    is_es = str(lang or "en").lower().startswith("es")
    header = (
        "| Turno | Estado del Tablero | Acciones Ejecutadas | Auditoría Táctica y de Proceso |"
        if is_es
        else "| Turn | Board State | Actions Executed | Tactical & Process Audit |"
    )
    sep = "| :---: | :--- | :--- | :--- |"
    rows: List[str] = [header, sep]

    for tr in sorted(turn_results, key=lambda x: int(x.get("turn", 0))):
        t_num = int(tr.get("turn", 1))
        board = tr.get("board") or {}
        t1_act_mons = [
            f"{m.get('species')} ({m.get('hp_pct', 100)}%)"
            for m in (board.get("trainer_1") or [])
            if m.get("role") == "Active" and m.get("species")
        ]
        t2_act_mons = [
            f"{m.get('species')} ({m.get('hp_pct', 100)}%)"
            for m in (board.get("trainer_2") or [])
            if m.get("role") == "Active" and m.get("species")
        ]
        board_cell = f"**T1:** {', '.join(t1_act_mons) or '—'} <br> **T2:** {', '.join(t2_act_mons) or '—'}"

        act = tr.get("actual_action") or {}
        t1_play = str(act.get("desc", "—")).replace("|", "/")
        t2_play = str(act.get("opp_actual_desc", "—")).replace("|", "/")
        actions_cell = f"**T1:** `{t1_play}` <br> **T2:** `{t2_play}`"

        tags = tr.get("telemetry_tags") or classify_turn_telemetry_tags(tr)
        tag_Badges = " ".join(f"`{t['tag']}`" for t in tags)
        fid = tr.get("turn_fidelity") or {}
        fid_str = (
            f" · Fidelity: **{fid.get('fidelity_score_pct')}%**"
            if fid.get("fidelity_score_pct") is not None
            else ""
        )
        reg = float(act.get("nash_regret", 0.0))
        cvar10 = float(act.get("cvar10", 0.0))
        audit_cell = (
            f"{tag_Badges} <br> Nash $v^*={float(tr.get('nash_value', 0.0)):+.2f}$ · "
            f"Regret: **{reg:.3f}** · $CVaR_{{0.10}}={cvar10:+.2f}${fid_str}"
        )
        rows.append(f"| **T{t_num}** | {board_cell} | {actions_cell} | {audit_cell} |")

    return "\n".join(rows)


def build_match_telemetry_analytics(
    turn_results: Sequence[Dict[str, Any]],
    config: Optional[TelemetryAnalyticsConfig] = None,
    fidelity_config: Optional[TurnFidelityConfig] = None,
) -> Dict[str, Any]:
    """Compute comprehensive match-wide telemetry analytics, habit profile, mistake taxonomy, and fidelity summary."""
    cfg = config or TelemetryAnalyticsConfig()
    ordered = sorted(turn_results, key=lambda x: int(x.get("turn", 0)))
    n_turns = len(ordered)

    tag_stats: Dict[str, Dict[str, Any]] = {
        tag: {
            "tag": tag,
            "count": 0,
            "total_regret": 0.0,
            "mean_regret": 0.0,
            "worst_turn": None,
            "worst_regret": 0.0,
            "turns": [],
        }
        for tag in CANONICAL_TELEMETRY_TAGS
    }

    if n_turns == 0:
        return {
            "total_turns": 0,
            "habit_profile": {
                "protect_rate_pct": 0.0,
                "double_protect_turns": [],
                "switch_rate_pct": 0.0,
                "mega_evolution_turn": None,
                "speed_control_turns_pct": 0.0,
                "ieds_discipline_pct": 100.0,
                "nash_support_hit_rate_pct": 100.0,
                "habit_advisories": [],
            },
            "mistake_taxonomy": list(tag_stats.values()),
            "luck_vs_skill_summary": {
                "cumulative_decision_loss": 0.0,
                "mean_decision_loss_per_turn": 0.0,
                "cumulative_opponent_gift": 0.0,
                "mean_cvar10_floor": 0.0,
                "worst_cvar10_floor": 0.0,
                "worst_cvar10_turn": 1,
                "total_crits": 0,
                "total_misses": 0,
                "total_flinches": 0,
                "primary_outcome_driver": "decision_discipline",
                "per_turn_breakdown": [],
            },
            "turn_fidelity_summary": aggregate_match_fidelity([], config=fidelity_config),
            "gfm_markdown_en": "",
            "gfm_markdown_es": "",
        }

    protect_turns = 0
    double_protect_turns: List[int] = []
    switch_turns = 0
    mega_turn: Optional[int] = None
    speed_ctrl_turns = 0
    ieds_surv_turns = 0
    nash_mix_turns = 0

    luck_skill_rows: List[Dict[str, Any]] = []
    fidelity_reports: List[Dict[str, Any]] = []

    for tr in ordered:
        t_num = int(tr.get("turn", 1))
        act = tr.get("actual_action") or {}
        desc = str(act.get("desc", ""))
        events = tr.get("events") or {}
        field_ctx = tr.get("field") or {}

        used_prot, used_dbl_prot = _action_uses_protect(desc)
        if used_prot:
            protect_turns += 1
        if used_dbl_prot:
            double_protect_turns.append(t_num)
        if _action_uses_switch(desc):
            switch_turns += 1
        if mega_turn is None and _action_uses_mega(desc, events):
            mega_turn = t_num

        if (
            int(field_ctx.get("trick_room_turns") or 0) > 0
            or int(field_ctx.get("t1_tailwind") or 0) > 0
            or int(field_ctx.get("t2_tailwind") or 0) > 0
        ):
            speed_ctrl_turns += 1

        if bool(act.get("survived_strict_ieds", True)):
            ieds_surv_turns += 1
        if float(act.get("nash_pct", 0.0)) >= 0.5 or float(act.get("nash_regret", 0.0)) <= 0.02:
            nash_mix_turns += 1

        t_tags = tr.get("telemetry_tags") or classify_turn_telemetry_tags(tr, config=cfg)
        for tg in t_tags:
            t_key = str(tg.get("tag", ""))
            if t_key not in tag_stats:
                continue
            entry = tag_stats[t_key]
            reg_c = float(tg.get("regret_cost", 0.0))
            entry["count"] += 1
            entry["total_regret"] = round(float(entry["total_regret"]) + reg_c, 4)
            entry["turns"].append(t_num)
            if entry["worst_turn"] is None or reg_c >= float(entry["worst_regret"]):
                entry["worst_turn"] = t_num
                entry["worst_regret"] = round(reg_c, 4)

        ls_row = tr.get("luck_vs_skill") or compute_turn_luck_vs_skill(tr)
        luck_skill_rows.append(ls_row)

        if isinstance(tr.get("turn_fidelity"), dict):
            fidelity_reports.append(tr["turn_fidelity"])

    for entry in tag_stats.values():
        cnt = int(entry["count"])
        entry["mean_regret"] = round(float(entry["total_regret"]) / cnt, 4) if cnt > 0 else 0.0

    prot_rate = protect_turns / n_turns
    sw_rate = switch_turns / n_turns
    spd_rate = speed_ctrl_turns / n_turns
    ieds_rate = ieds_surv_turns / n_turns
    nash_hit_rate = nash_mix_turns / n_turns

    advisories: List[Dict[str, str]] = []
    if prot_rate >= cfg.protect_overuse_warn_rate or double_protect_turns:
        advisories.append(
            {
                "tag": "[ITEM_TRIGGER]",
                "tone": "warn",
                "text_en": (
                    f"High shield reliance ({prot_rate * 100:.0f}% of turns; double-Protect on T{double_protect_turns or '—'}). Watch for opponent setup/Encore punishes."
                ),
                "text_es": (
                    f"Alta dependencia de Protect ({prot_rate * 100:.0f}% de turnos; doble Protect en T{double_protect_turns or '—'}). Cuidado con castigos de setup o Encore rival."
                ),
            }
        )
    if ieds_rate < 0.85:
        advisories.append(
            {
                "tag": "[NASH_REGRET]",
                "tone": "bad",
                "text_en": (
                    f"Strict-IEDS survival rate is {ieds_rate * 100:.0f}%. Eliminate strictly dominated lines before committing to reads."
                ),
                "text_es": (
                    f"Disciplina IEDS Estricta de {ieds_rate * 100:.0f}%. Descarta jugadas estrictamente dominadas antes de hacer lecturas."
                ),
            }
        )
    if sw_rate <= cfg.low_switch_warn_rate and tag_stats["[NASH_REGRET]"]["count"] >= 2:
        advisories.append(
            {
                "tag": "[SPEED_INITIATIVE]",
                "tone": "info",
                "text_en": (
                    f"Low bench pivot frequency ({sw_rate * 100:.0f}%). Consider defensive bench pivots to reset Intimidate/Fake Out pressure."
                ),
                "text_es": (
                    f"Baja frecuencia de rotación a banca ({sw_rate * 100:.0f}%). Evalúa pivotes defensivos para reiniciar presión de Intimidate/Fake Out."
                ),
            }
        )
    if not advisories:
        advisories.append(
            {
                "tag": "[NASH_REGRET]",
                "tone": "good",
                "text_en": (
                    f"Strong game-theoretic discipline: {ieds_rate * 100:.0f}% Strict-IEDS survival and {nash_hit_rate * 100:.0f}% Nash support alignment."
                ),
                "text_es": (
                    f"Sólida disciplina teórica: {ieds_rate * 100:.0f}% supervivencia IEDS y {nash_hit_rate * 100:.0f}% alineación con el soporte Nash."
                ),
            }
        )

    cum_loss = sum(max(0.0, -float(r["decision_skill_delta"])) for r in luck_skill_rows)
    cum_gift = sum(max(0.0, float(r["opponent_suboptimality_gain"])) for r in luck_skill_rows)
    cvar_vals = [float(r["cvar10_floor"]) for r in luck_skill_rows]
    worst_cvar_idx = int(np.argmin(cvar_vals))
    tot_crits = sum(int(r["discrete_rng_events"]["crits"]) for r in luck_skill_rows)
    tot_misses = sum(int(r["discrete_rng_events"]["misses"]) for r in luck_skill_rows)
    tot_flinches = sum(int(r["discrete_rng_events"]["flinches"]) for r in luck_skill_rows)
    rng_tot = tot_crits + tot_misses + tot_flinches

    if rng_tot >= 3 and rng_tot * 0.15 > max(cum_loss, cum_gift):
        primary_driver = "rng_variance"
    elif cum_gift > cum_loss + 0.15:
        primary_driver = "opponent_mistakes"
    else:
        primary_driver = "decision_discipline"

    taxonomy_sorted = sorted(
        tag_stats.values(),
        key=lambda d: (-float(d["total_regret"]), -int(d["count"])),
    )

    return {
        "total_turns": n_turns,
        "habit_profile": {
            "protect_rate_pct": round(prot_rate * 100.0, 1),
            "double_protect_turns": double_protect_turns,
            "switch_rate_pct": round(sw_rate * 100.0, 1),
            "mega_evolution_turn": mega_turn,
            "speed_control_turns_pct": round(spd_rate * 100.0, 1),
            "ieds_discipline_pct": round(ieds_rate * 100.0, 1),
            "nash_support_hit_rate_pct": round(nash_hit_rate * 100.0, 1),
            "habit_advisories": advisories,
        },
        "mistake_taxonomy": taxonomy_sorted,
        "luck_vs_skill_summary": {
            "cumulative_decision_loss": round(cum_loss, 4),
            "mean_decision_loss_per_turn": round(cum_loss / n_turns, 4),
            "cumulative_opponent_gift": round(cum_gift, 4),
            "mean_cvar10_floor": round(float(np.mean(cvar_vals)), 4),
            "worst_cvar10_floor": round(float(cvar_vals[worst_cvar_idx]), 4),
            "worst_cvar10_turn": int(luck_skill_rows[worst_cvar_idx]["turn"]),
            "total_crits": tot_crits,
            "total_misses": tot_misses,
            "total_flinches": tot_flinches,
            "primary_outcome_driver": primary_driver,
            "per_turn_breakdown": luck_skill_rows,
        },
        "turn_fidelity_summary": aggregate_match_fidelity(fidelity_reports, config=fidelity_config),
        "gfm_markdown_en": format_gfm_telemetry_audit_table(ordered, lang="en"),
        "gfm_markdown_es": format_gfm_telemetry_audit_table(ordered, lang="es"),
    }


def discover_telemetry_csv_files(base_dir: Path = Path("data/telemetry")) -> List[Path]:
    """Discover all `battles_telemetry.csv` files under `data/telemetry/` and team subfolders."""
    if not base_dir.exists():
        return []
    found = sorted(base_dir.rglob("battles_telemetry.csv"))
    return [p for p in found if p.is_file()]


def summarize_telemetry_csv_corpus(
    csv_paths: Optional[Sequence[Path]] = None,
    base_dir: Path = Path("data/telemetry"),
) -> Dict[str, Any]:
    """Aggregate historical match & turn telemetry across discovered `battles_telemetry.csv` files."""
    paths = list(csv_paths) if csv_paths is not None else discover_telemetry_csv_files(base_dir)
    matches: set[str] = set()
    match_winners: Dict[str, Tuple[str, str, str]] = {}
    lead_pairs_counter: Dict[str, int] = {}
    tag_counts: Dict[str, int] = {t: 0 for t in CANONICAL_TELEMETRY_TAGS}
    total_turns = 0
    variance_turns = 0

    for p in paths:
        if not p.is_file():
            continue
        try:
            with p.open("r", encoding="utf-8", errors="replace") as fh:
                reader = csv.DictReader(fh)
                for row in reader:
                    total_turns += 1
                    m_id = str(row.get("match_id") or "").strip()
                    t1_name = str(row.get("trainer_1") or "trainer_1").strip()
                    t2_name = str(row.get("trainer_2") or "trainer_2").strip()
                    win_name = str(row.get("winner") or "").strip()
                    if m_id:
                        matches.add(m_id)
                        match_winners[m_id] = (t1_name, t2_name, win_name)
                    if str(row.get("turn") or "") == "1":
                        a1 = str(row.get("trainer_1_active_1") or "").strip()
                        a2 = str(row.get("trainer_1_active_2") or "").strip()
                        if a1 or a2:
                            pair_lbl = " + ".join(sorted(x for x in (a1, a2) if x))
                            lead_pairs_counter[pair_lbl] = lead_pairs_counter.get(pair_lbl, 0) + 1
                    var_ev = str(row.get("variance_events") or "").strip()
                    if var_ev and var_ev.lower() != "none":
                        variance_turns += 1
                    comment = str(row.get("comment") or "")
                    row_tags = str(row.get("telemetry_tags") or "")
                    combined_tags_text = f"{row_tags} {comment}"
                    for tg in CANONICAL_TELEMETRY_TAGS:
                        if tg in combined_tags_text:
                            tag_counts[tg] = tag_counts.get(tg, 0) + 1
        except Exception:
            continue

    t1_wins = sum(
        1 for (t1, _t2, w) in match_winners.values() if w and w.lower() == t1.lower()
    )
    top_leads = [
        {"lead_pair": k, "matches": v}
        for k, v in sorted(lead_pairs_counter.items(), key=lambda kv: (-kv[1], kv[0]))[:6]
    ]
    return {
        "csv_files": [str(p) for p in paths],
        "total_matches": len(matches),
        "total_turns": total_turns,
        "trainer_1_wins": t1_wins,
        "trainer_1_win_rate_pct": round((t1_wins / len(matches)) * 100.0, 1) if matches else 0.0,
        "variance_turn_rate_pct": round((variance_turns / total_turns) * 100.0, 1) if total_turns else 0.0,
        "top_trainer_1_leads": top_leads,
        "tag_counts": tag_counts,
    }
