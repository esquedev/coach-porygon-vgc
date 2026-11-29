# -*- coding: utf-8 -*-
"""Coach Porygon VGC — Tensor-Core Turn Reality Fidelity & Calibration Engine.

Quantifies how closely `VgcTensorStateMachine` discrete-RNG turn simulations match
real-world Pokémon Showdown turn outcomes across 4 mathematical dimensions:
  1. **Post-Turn HP & 16-Roll Support Coverage (`hp_fidelity_score`)**:
     Compares observed post-turn HP fractions against the empirical discrete-RNG
     distribution across all `K` simulated threads (`[min, max]` support envelope,
     Probability Integral Transform quantile, and closest timeline L-infinity distance).
  2. **KO / Faint Probability Calibration (`ko_fidelity_score` & `ko_brier_score`)**:
     Evaluates multi-slot Brier Score `(p_faint_sim - y_faint_obs)^2` across active slots.
  3. **Field, Weather, Terrain & Speed-Control Fidelity (`field_fidelity_score`)**:
     Checks post-turn Weather, Terrain, Trick Room, and Tailwind parity.
  4. **Major Status Condition Fidelity (`status_fidelity_score`)**:
     Checks post-turn Burn, Paralysis, Sleep, Poison, and Freeze survival/application.

Pure domain module: ZERO web framework, HTTP, or UI dependencies.
Strictly adheres to `trainer_1` and `trainer_2` naming conventions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from .compiler import CHOICE_SWITCH_BENCH1, CHOICE_SWITCH_BENCH2
from .schema_and_tables import FieldIdx, HAS_TORCH, MonIdx

if HAS_TORCH:
    import torch


@dataclass(frozen=True)
class TurnFidelityConfig:
    """Named configuration parameters for Turn Reality Fidelity scoring.

    Attributes:
        weight_hp_distribution: Composite weight for post-turn HP distribution coverage.
        weight_ko_calibration: Composite weight for KO/faint Brier calibration.
        weight_field_state: Composite weight for post-turn weather/terrain/speed-control state.
        weight_status_state: Composite weight for post-turn major status parity.
        hp_decay_rate: Exponential decay factor applied to HP support gap outside `[min, max]`.
        support_tolerance_hp_frac: Rounding tolerance (`±1.5%` HP) for Showdown integer/pct logs.
        discrepancy_gap_threshold: HP support gap (`8%`) above which a discrepancy flag is emitted.
        min_corpus_turns_sufficient: Minimum evaluated turns required for `"sufficient"` sample status.
    """

    weight_hp_distribution: float = 0.45
    weight_ko_calibration: float = 0.25
    weight_field_state: float = 0.20
    weight_status_state: float = 0.10
    hp_decay_rate: float = 2.5
    support_tolerance_hp_frac: float = 0.015
    discrepancy_gap_threshold: float = 0.08
    min_corpus_turns_sufficient: int = 10


@dataclass(frozen=True)
class ObservedSlotPostState:
    """Observed real-world post-turn state for one Pokémon slot."""

    trainer_id: str
    species: str
    observed_hp_frac: float
    observed_fainted: bool
    observed_status: Optional[str] = None


@dataclass(frozen=True)
class ObservedTurnOutcome:
    """Observed real-world post-turn board outcome extracted from a Showdown replay."""

    turn: int
    slots: List[ObservedSlotPostState] = field(default_factory=list)
    observed_weather: Optional[str] = None
    observed_terrain: Optional[str] = None
    observed_trick_room_active: Optional[bool] = None
    observed_trainer_1_tailwind: Optional[bool] = None
    observed_trainer_2_tailwind: Optional[bool] = None
    had_crit: bool = False
    had_miss: bool = False
    had_flinch: bool = False
    ots_spread_inferred: bool = False


@dataclass(frozen=True)
class SlotFidelityAudit:
    """Per-slot comparison of simulated discrete-RNG distribution vs observed post-turn state."""

    trainer_id: str
    species: str
    tensor_slot: int
    sim_hp_mean_pct: float
    sim_hp_min_pct: float
    sim_hp_max_pct: float
    sim_hp_p10_pct: float
    sim_hp_p90_pct: float
    obs_hp_pct: float
    support_gap_pct: float
    in_rng_support: bool
    pit_quantile: float
    sim_faint_prob_pct: float
    obs_fainted: bool
    ko_brier_error: float
    slot_fidelity_pct: float
    discrepancy_tag: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize slot fidelity audit to a JSON-compatible dictionary."""
        return asdict(self)


@dataclass(frozen=True)
class TurnFidelityReport:
    """Complete mathematical fidelity report comparing one simulated turn against reality."""

    turn: int
    num_rng_samples: int
    fidelity_score_pct: float
    hp_fidelity_pct: float
    ko_fidelity_pct: float
    field_fidelity_pct: float
    status_fidelity_pct: float
    ko_brier_score: float
    rng_support_coverage_pct: float
    closest_timeline_linf_pct: float
    slot_audits: List[SlotFidelityAudit] = field(default_factory=list)
    discrepancy_flags: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize turn fidelity report to a JSON-compatible dictionary."""
        return {
            "turn": self.turn,
            "num_rng_samples": self.num_rng_samples,
            "fidelity_score_pct": self.fidelity_score_pct,
            "hp_fidelity_pct": self.hp_fidelity_pct,
            "ko_fidelity_pct": self.ko_fidelity_pct,
            "field_fidelity_pct": self.field_fidelity_pct,
            "status_fidelity_pct": self.status_fidelity_pct,
            "ko_brier_score": self.ko_brier_score,
            "rng_support_coverage_pct": self.rng_support_coverage_pct,
            "closest_timeline_linf_pct": self.closest_timeline_linf_pct,
            "slot_audits": [s.to_dict() for s in self.slot_audits],
            "discrepancy_flags": list(self.discrepancy_flags),
        }


def _norm_species_key(name: str) -> str:
    """Normalize species name to lowercase base key for post-Mega/form slot matching."""
    if not name:
        return ""
    base = str(name).split("-Mega")[0].strip().lower()
    return "".join(ch for ch in base if ch.isalnum())


def _resolve_post_switch_slot_map(
    slot_species: Sequence[str],
    trainer_1_choices: Tuple[int, int],
    trainer_2_choices: Tuple[int, int],
) -> Dict[Tuple[str, str], int]:
    """Map `(trainer_id, normalized_species_key)` to its post-switch tensor slot index `0..7`."""
    perm1 = [0, 1, 2, 3]
    c1_a, c1_b = int(trainer_1_choices[0]), int(trainer_1_choices[1])
    if c1_a in (CHOICE_SWITCH_BENCH1, CHOICE_SWITCH_BENCH2):
        b_idx = 2 if c1_a == CHOICE_SWITCH_BENCH1 else 3
        perm1[0], perm1[b_idx] = perm1[b_idx], perm1[0]
    if c1_b in (CHOICE_SWITCH_BENCH1, CHOICE_SWITCH_BENCH2) and c1_b != c1_a:
        b_idx = 2 if c1_b == CHOICE_SWITCH_BENCH1 else 3
        perm1[1], perm1[b_idx] = perm1[b_idx], perm1[1]

    perm2 = [4, 5, 6, 7]
    c2_a, c2_b = int(trainer_2_choices[0]), int(trainer_2_choices[1])
    if c2_a in (CHOICE_SWITCH_BENCH1, CHOICE_SWITCH_BENCH2):
        b_idx = 2 if c2_a == CHOICE_SWITCH_BENCH1 else 3
        perm2[0], perm2[b_idx] = perm2[b_idx], perm2[0]
    if c2_b in (CHOICE_SWITCH_BENCH1, CHOICE_SWITCH_BENCH2) and c2_b != c2_a:
        b_idx = 2 if c2_b == CHOICE_SWITCH_BENCH1 else 3
        perm2[1], perm2[b_idx] = perm2[b_idx], perm2[1]

    mapping: Dict[Tuple[str, str], int] = {}
    for post_slot, orig_slot in enumerate(perm1):
        if orig_slot < len(slot_species) and slot_species[orig_slot]:
            sp_full = str(slot_species[orig_slot]).strip().lower()
            sp_base = _norm_species_key(slot_species[orig_slot])
            mapping[("trainer_1", sp_full)] = post_slot
            mapping[("trainer_1", sp_base)] = post_slot
    for offset, orig_slot in enumerate(perm2):
        post_slot = 4 + offset
        if orig_slot < len(slot_species) and slot_species[orig_slot]:
            sp_full = str(slot_species[orig_slot]).strip().lower()
            sp_base = _norm_species_key(slot_species[orig_slot])
            mapping[("trainer_2", sp_full)] = post_slot
            mapping[("trainer_2", sp_base)] = post_slot
    return mapping


def _to_numpy_post_tensors(step_res: Any) -> Tuple[np.ndarray, np.ndarray]:
    """Extract `(F_post [K, FIELD_DIM], P_post [K, 8, MON_DIM])` numpy arrays from `StepResult`."""
    f_raw = step_res.F
    p_raw = step_res.P
    if HAS_TORCH and isinstance(f_raw, torch.Tensor):
        f_np = f_raw.detach().cpu().numpy().astype(np.float64)
    else:
        f_np = np.asarray(f_raw, dtype=np.float64)
    if HAS_TORCH and isinstance(p_raw, torch.Tensor):
        p_np = p_raw.detach().cpu().numpy().astype(np.float64)
    else:
        p_np = np.asarray(p_raw, dtype=np.float64)

    f_dim = f_np.shape[-1]
    f_flat = f_np.reshape(-1, f_dim)
    p_flat = p_np.reshape(-1, p_np.shape[-2], p_np.shape[-1])
    return f_flat, p_flat


def evaluate_turn_fidelity(
    step_res: Any,
    slot_species: Sequence[str],
    trainer_1_choices: Tuple[int, int],
    trainer_2_choices: Tuple[int, int],
    observed: ObservedTurnOutcome,
    config: Optional[TurnFidelityConfig] = None,
) -> TurnFidelityReport:
    """Evaluate how closely a `VgcTensorStateMachine` turn rollout distribution matches reality.

    Args:
        step_res: `StepResult` returned by `VgcTensorStateMachine.step(...)` on the played joint action.
        slot_species: Length-8 sequence of pre-turn slot species (`0..3` trainer_1, `4..7` trainer_2).
        trainer_1_choices: Executed `(slot_a, slot_b)` action codes for `trainer_1`.
        trainer_2_choices: Executed `(slot_a, slot_b)` action codes for `trainer_2`.
        observed: Real-world post-turn outcome observed in the Showdown replay.
        config: Optional `TurnFidelityConfig` weights and tolerances.

    Returns:
        `TurnFidelityReport` with sub-scores, Brier calibration, PIT quantiles, and discrepancy flags.
    """
    cfg = config or TurnFidelityConfig()
    f_post, p_post = _to_numpy_post_tensors(step_res)
    k_samples = max(1, int(p_post.shape[0]))
    slot_lookup = _resolve_post_switch_slot_map(slot_species, trainer_1_choices, trainer_2_choices)

    slot_audits: List[SlotFidelityAudit] = []
    discrepancy_flags: List[Dict[str, Any]] = []
    per_timeline_max_err = np.zeros(k_samples, dtype=np.float64)

    for obs_slot in observed.slots:
        tid = "trainer_1" if str(obs_slot.trainer_id) == "trainer_1" else "trainer_2"
        sp_raw = str(obs_slot.species or "").strip()
        if not sp_raw or sp_raw == "None":
            continue
        t_slot = slot_lookup.get((tid, sp_raw.lower()))
        if t_slot is None:
            t_slot = slot_lookup.get((tid, _norm_species_key(sp_raw)))
        if t_slot is None or not (0 <= t_slot < p_post.shape[1]):
            continue

        hp_cur_k = p_post[:, t_slot, MonIdx.HP_CUR]
        hp_max_k = np.maximum(1.0, p_post[:, t_slot, MonIdx.HP_MAX])
        alive_k = p_post[:, t_slot, MonIdx.ALIVE_FLAG] > 0.5
        hp_frac_k = np.where(alive_k, np.clip(hp_cur_k / hp_max_k, 0.0, 1.0), 0.0)
        faint_k = (~alive_k) | (hp_frac_k <= 1e-6)

        obs_frac = 0.0 if obs_slot.observed_fainted else float(np.clip(obs_slot.observed_hp_frac, 0.0, 1.0))
        sim_min = float(np.min(hp_frac_k))
        sim_max = float(np.max(hp_frac_k))
        sim_mean = float(np.mean(hp_frac_k))
        sim_p10 = float(np.percentile(hp_frac_k, 10))
        sim_p90 = float(np.percentile(hp_frac_k, 90))

        tol = float(cfg.support_tolerance_hp_frac)
        low_gap = max(0.0, (sim_min - tol) - obs_frac)
        high_gap = max(0.0, obs_frac - (sim_max + tol))
        support_gap = max(low_gap, high_gap)
        in_support = bool(support_gap <= 1e-9)

        # Empirical CDF / PIT percentile rank within [0, 1]
        less_count = float(np.mean(hp_frac_k < obs_frac - tol))
        leq_count = float(np.mean(hp_frac_k <= obs_frac + tol))
        pit_q = 0.5 * (less_count + leq_count)

        per_timeline_err = np.maximum(0.0, np.abs(hp_frac_k - obs_frac) - tol)
        per_timeline_max_err = np.maximum(per_timeline_max_err, per_timeline_err)

        sim_faint_prob = float(np.mean(faint_k.astype(np.float64)))
        obs_faint_val = 1.0 if (obs_slot.observed_fainted or obs_frac <= 1e-6) else 0.0
        ko_brier = float((sim_faint_prob - obs_faint_val) ** 2)

        slot_fid = 100.0 * math.exp(-float(cfg.hp_decay_rate) * support_gap)
        disc_tag: Optional[str] = None
        if support_gap > float(cfg.discrepancy_gap_threshold):
            if observed.had_crit or observed.had_miss or observed.had_flinch:
                disc_tag = "[RNG_TAIL_EVENT]"
            elif observed.ots_spread_inferred:
                disc_tag = "[SP_SPREAD_GAP]"
            else:
                disc_tag = "[MECHANIC_DISCREPANCY]"
            discrepancy_flags.append(
                {
                    "turn": int(observed.turn),
                    "trainer_id": tid,
                    "species": sp_raw,
                    "tag": disc_tag,
                    "sim_range_pct": [round(sim_min * 100.0, 1), round(sim_max * 100.0, 1)],
                    "obs_hp_pct": round(obs_frac * 100.0, 1),
                    "gap_pct": round(support_gap * 100.0, 1),
                }
            )

        slot_audits.append(
            SlotFidelityAudit(
                trainer_id=tid,
                species=sp_raw,
                tensor_slot=int(t_slot),
                sim_hp_mean_pct=round(sim_mean * 100.0, 1),
                sim_hp_min_pct=round(sim_min * 100.0, 1),
                sim_hp_max_pct=round(sim_max * 100.0, 1),
                sim_hp_p10_pct=round(sim_p10 * 100.0, 1),
                sim_hp_p90_pct=round(sim_p90 * 100.0, 1),
                obs_hp_pct=round(obs_frac * 100.0, 1),
                support_gap_pct=round(support_gap * 100.0, 1),
                in_rng_support=in_support,
                pit_quantile=round(pit_q, 3),
                sim_faint_prob_pct=round(sim_faint_prob * 100.0, 1),
                obs_fainted=bool(obs_faint_val > 0.5),
                ko_brier_error=round(ko_brier, 4),
                slot_fidelity_pct=round(slot_fid, 1),
                discrepancy_tag=disc_tag,
            )
        )

    if slot_audits:
        hp_fidelity_pct = float(np.mean([s.slot_fidelity_pct for s in slot_audits]))
        ko_brier_score = float(np.mean([s.ko_brier_error for s in slot_audits]))
        ko_fidelity_pct = max(0.0, min(100.0, 100.0 * (1.0 - ko_brier_score)))
        support_cov_pct = 100.0 * float(np.mean([1.0 if s.in_rng_support else 0.0 for s in slot_audits]))
        closest_linf_pct = round(float(np.min(per_timeline_max_err)) * 100.0, 1)
    else:
        hp_fidelity_pct = 100.0
        ko_brier_score = 0.0
        ko_fidelity_pct = 100.0
        support_cov_pct = 100.0
        closest_linf_pct = 0.0

    # Evaluate Field State Fidelity (Weather, Terrain, Trick Room, Tailwind)
    field_checks: List[float] = []
    weather_map = {"none": 0, "sun": 1, "rain": 2, "sand": 3, "snow": 4}
    if observed.observed_weather is not None:
        w_key = str(observed.observed_weather or "none").strip().lower()
        w_idx = weather_map.get(w_key)
        if w_idx is not None:
            if w_idx == 0:
                active_w = np.sum(
                    f_post[:, FieldIdx.WEATHER_START + 1 : FieldIdx.WEATHER_START + 5],
                    axis=-1,
                )
                w_match = float(np.mean((f_post[:, FieldIdx.WEATHER_START] > 0.5) | (active_w < 0.5)))
            else:
                w_match = float(np.mean(f_post[:, FieldIdx.WEATHER_START + w_idx] > 0.5))
            field_checks.append(w_match)

    terrain_map = {"none": 0, "electric": 1, "grassy": 2, "psychic": 3, "misty": 4}
    if observed.observed_terrain is not None:
        t_key = str(observed.observed_terrain or "none").strip().lower()
        t_idx = terrain_map.get(t_key)
        if t_idx is not None:
            if t_idx == 0:
                active_t = np.sum(
                    f_post[:, FieldIdx.TERRAIN_START + 1 : FieldIdx.TERRAIN_START + 5],
                    axis=-1,
                )
                t_match = float(np.mean((f_post[:, FieldIdx.TERRAIN_START] > 0.5) | (active_t < 0.5)))
            else:
                t_match = float(np.mean(f_post[:, FieldIdx.TERRAIN_START + t_idx] > 0.5))
            field_checks.append(t_match)

    if observed.observed_trick_room_active is not None:
        tr_sim = f_post[:, FieldIdx.TRICK_ROOM_TURNS] > 0.5
        tr_match = float(np.mean(tr_sim == bool(observed.observed_trick_room_active)))
        field_checks.append(tr_match)

    if observed.observed_trainer_1_tailwind is not None:
        tw1_sim = f_post[:, FieldIdx.TRAINER_1_TAILWIND_TURNS] > 0.5
        field_checks.append(float(np.mean(tw1_sim == bool(observed.observed_trainer_1_tailwind))))

    if observed.observed_trainer_2_tailwind is not None:
        tw2_sim = f_post[:, FieldIdx.TRAINER_2_TAILWIND_TURNS] > 0.5
        field_checks.append(float(np.mean(tw2_sim == bool(observed.observed_trainer_2_tailwind))))

    field_fidelity_pct = 100.0 * float(np.mean(field_checks)) if field_checks else 100.0

    # Evaluate Status Fidelity where observed_status is provided
    status_idx_map = {
        "healthy": MonIdx.STATUS_HEALTHY,
        "none": MonIdx.STATUS_HEALTHY,
        "brn": MonIdx.STATUS_BURN,
        "burn": MonIdx.STATUS_BURN,
        "par": MonIdx.STATUS_PARALYZE,
        "paralysis": MonIdx.STATUS_PARALYZE,
        "slp": MonIdx.STATUS_SLEEP,
        "sleep": MonIdx.STATUS_SLEEP,
        "psn": MonIdx.STATUS_POISON,
        "tox": MonIdx.STATUS_TOXIC,
        "poison": MonIdx.STATUS_POISON,
        "frz": MonIdx.STATUS_FREEZE,
        "freeze": MonIdx.STATUS_FREEZE,
    }
    status_checks: List[float] = []
    for obs_slot, s_aud in zip(observed.slots, slot_audits):
        if obs_slot.observed_fainted or not obs_slot.observed_status:
            continue
        st_idx = status_idx_map.get(str(obs_slot.observed_status).strip().lower())
        if st_idx is not None:
            st_prob = float(np.mean(p_post[:, s_aud.tensor_slot, st_idx] > 0.5))
            status_checks.append(1.0 if st_prob >= 0.05 else st_prob)
    status_fidelity_pct = 100.0 * float(np.mean(status_checks)) if status_checks else 100.0

    w_sum = (
        cfg.weight_hp_distribution
        + cfg.weight_ko_calibration
        + cfg.weight_field_state
        + cfg.weight_status_state
    )
    composite = (
        cfg.weight_hp_distribution * hp_fidelity_pct
        + cfg.weight_ko_calibration * ko_fidelity_pct
        + cfg.weight_field_state * field_fidelity_pct
        + cfg.weight_status_state * status_fidelity_pct
    ) / max(1e-9, w_sum)

    return TurnFidelityReport(
        turn=int(observed.turn),
        num_rng_samples=k_samples,
        fidelity_score_pct=round(float(composite), 1),
        hp_fidelity_pct=round(float(hp_fidelity_pct), 1),
        ko_fidelity_pct=round(float(ko_fidelity_pct), 1),
        field_fidelity_pct=round(float(field_fidelity_pct), 1),
        status_fidelity_pct=round(float(status_fidelity_pct), 1),
        ko_brier_score=round(float(ko_brier_score), 4),
        rng_support_coverage_pct=round(float(support_cov_pct), 1),
        closest_timeline_linf_pct=closest_linf_pct,
        slot_audits=slot_audits,
        discrepancy_flags=discrepancy_flags,
    )


def aggregate_match_fidelity(
    turn_reports: Sequence[Dict[str, Any]],
    config: Optional[TurnFidelityConfig] = None,
) -> Dict[str, Any]:
    """Aggregate turn-level fidelity reports across a match or multi-replay tournament corpus.

    Reports `"insufficient_data"` when `turn_reports` is empty and `"low_sample"` when
    fewer than `config.min_corpus_turns_sufficient` turns are available (never fabricates a score).
    """
    cfg = config or TurnFidelityConfig()
    valid = [r for r in turn_reports if isinstance(r, dict) and r.get("fidelity_score_pct") is not None]
    n_turns = len(valid)
    if n_turns == 0:
        return {
            "sample_sufficiency": "insufficient_data",
            "evaluated_turns": 0,
            "min_turns_for_sufficient": int(cfg.min_corpus_turns_sufficient),
            "mean_fidelity_pct": None,
            "median_fidelity_pct": None,
            "min_fidelity_pct": None,
            "min_fidelity_turn": None,
            "rng_support_coverage_pct": None,
            "mean_ko_brier_score": None,
            "ko_calibration_pct": None,
            "field_fidelity_pct": None,
            "discrepancy_counts": {
                "[RNG_TAIL_EVENT]": 0,
                "[SP_SPREAD_GAP]": 0,
                "[MECHANIC_DISCREPANCY]": 0,
            },
            "discrepancy_flags": [],
        }

    fid_vals = [float(r["fidelity_score_pct"]) for r in valid]
    cov_vals = [float(r.get("rng_support_coverage_pct", 100.0)) for r in valid]
    brier_vals = [float(r.get("ko_brier_score", 0.0)) for r in valid]
    field_vals = [float(r.get("field_fidelity_pct", 100.0)) for r in valid]

    min_idx = int(np.argmin(fid_vals))
    disc_counts: Dict[str, int] = {
        "[RNG_TAIL_EVENT]": 0,
        "[SP_SPREAD_GAP]": 0,
        "[MECHANIC_DISCREPANCY]": 0,
    }
    all_flags: List[Dict[str, Any]] = []
    for r in valid:
        for fl in r.get("discrepancy_flags") or []:
            tag = str(fl.get("tag", "[MECHANIC_DISCREPANCY]"))
            disc_counts[tag] = disc_counts.get(tag, 0) + 1
            all_flags.append(fl)

    sufficiency = (
        "sufficient" if n_turns >= int(cfg.min_corpus_turns_sufficient) else "low_sample"
    )
    mean_brier = float(np.mean(brier_vals))
    return {
        "sample_sufficiency": sufficiency,
        "evaluated_turns": n_turns,
        "min_turns_for_sufficient": int(cfg.min_corpus_turns_sufficient),
        "mean_fidelity_pct": round(float(np.mean(fid_vals)), 1),
        "median_fidelity_pct": round(float(np.median(fid_vals)), 1),
        "min_fidelity_pct": round(float(fid_vals[min_idx]), 1),
        "min_fidelity_turn": int(valid[min_idx].get("turn", 1)),
        "rng_support_coverage_pct": round(float(np.mean(cov_vals)), 1),
        "mean_ko_brier_score": round(mean_brier, 4),
        "ko_calibration_pct": round(max(0.0, min(100.0, 100.0 * (1.0 - mean_brier))), 1),
        "field_fidelity_pct": round(float(np.mean(field_vals)), 1),
        "discrepancy_counts": disc_counts,
        "discrepancy_flags": all_flags[:16],
    }
