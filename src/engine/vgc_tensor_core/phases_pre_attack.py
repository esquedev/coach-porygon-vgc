# -*- coding: utf-8 -*-
"""
Coach Porygon VGC — Phases 1–3 Pre-Attack Vectorized Synchronization Engine
===========================================================================

Implements the first three synchronization barriers of an official Pokémon VGC 4v4
Doubles turn (Regulation M-C) across a `[B1, B2]` joint action grid (`trainer_1` vs `trainer_2`)
using pure matrix/tensor operations:

1. **Optional Lead Entry Ability Pass (`resolve_lead_entry_abilities=True`)**:
   - Sorts all 4 initial active leads (`0: trainer_1_a`, `1: trainer_1_b`, `4: trainer_2_a`, `5: trainer_2_b`)
     by `TrickRoomSign * EffectiveSpeed` and fires their switch-in abilities (`Weather`, `Terrain`,
     `Intimidate -> Defiant/Competitive`, `Hospitality`) before Turn 1 choices execute.
2. **Phase 1 — Barrier 1: Voluntary Switches & Speed-Ordered Switch-In Abilities (`+6`)**:
   - Resets outgoing stat boosts (`8..14`) and volatile states (`58..66`) on switching active slots
     via Hadamard multiplication with `tables.switch_persist_mask`.
   - Swaps the active slot and bench slot in both Roster Tensor `P` (`[..., 8, 87]`) and Move Tensor
     `M_moves` (`[..., 8, 4, 59]`).
   - Sorts all newly switched-in slots by `TrickRoomSign * EffectiveSpeed` and fires their entry abilities.
3. **Phase 2 — Barrier 2: Mega Evolution & Instantaneous Speed/Type/Ability Recalibration (`+5.5`)**:
   - Identifies active slots choosing Mega Evolution (`choice_idx in 12..23`) that have
     `CAN_MEGA == 1.0`, `IS_MEGA == 0.0`, and `SIDE_MEGA_USED == 0.0`.
   - Transforms all 5 Level-50 stats (`STAT_ATK..STAT_SPE` <- `MEGA_ATK..MEGA_SPE`), updates secondary typing
     (`TYPE2_START..TYPE2_END` <- `MEGA_TYPE_START..MEGA_TYPE_END` when present), updates
     `ABILITY_ID` <- `MEGA_ABILITY_ID`, sets `IS_MEGA = 1.0`, `CAN_MEGA = 0.0`, and locks
     `TRAINER_1_MEGA_USED` / `TRAINER_2_MEGA_USED = 1.0`.
   - Sorts newly Mega-Evolved slots by their post-Mega `TrickRoomSign * EffectiveSpeed` and fires Mega
     entry abilities (`Charizard-Mega-Y` Drought, `Raichu-Mega-X` Electric Surge, `Manectric-Mega` /
     `Gyarados-Mega` Intimidate, etc.).
4. **Phase 3 — Barrier 3: Effective Speed, Priority Bracket & Per-Thread Spinning-Wheel Speed-Tie Sort**:
   - Computes Effective Speed $S_{\text{eff}}$ accounting for stat stage ratio, `Tailwind` ($2.0\times$),
     `Paralysis` ($0.5\times$), `Choice Scarf` ($1.5\times$), `Unburden` ($2.0\times$), and weather speed
     abilities (`Swift Swim`, `Chlorophyll`, `Sand Rush`, `Slush Rush` $2.0\times$).
   - Computes Effective Priority $p_{\text{eff}}$ accounting for Switch priority (`+6.0`),
     `Prankster` ($+1.0$ on Status moves), and `Grassy Glide` ($+1.0$ when Grounded in Grassy Terrain).
   - Detects exact intra-bracket speed ties (`speed_tie_alert [B1, B2]`) and generates both deterministic
     baseline `execution_order [B1, B2, 4]` and per-simulation-thread `execution_order_k [B1, B2, K, 4]`
     where every tied pair is resolved via a 50/50 Dual-Draw Spinning-Wheel coinflip per thread `k`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union

import numpy as np

from .compiler import (
    CHOICE_SWITCH_BENCH1,
    CHOICE_SWITCH_BENCH2,
)
from .rng_engine import (
    RNGEventID,
    counter_uniform_0_100_numpy,
    counter_uniform_0_100_torch,
    spin_wheel_gate,
)
from .schema_and_tables import (
    AbilityID,
    BilinearLookupTables,
    FIELD_DIM,
    FieldIdx,
    HAS_TORCH,
    ItemID,
    MON_DIM,
    MOVE_DIM,
    MOVES_PER_MON,
    MonIdx,
    MoveIdx,
    NUM_TYPES,
    ROSTER_SLOTS,
    SLOT_TRAINER_1_A,
    SLOT_TRAINER_1_B,
    SLOT_TRAINER_1_BENCH1,
    SLOT_TRAINER_1_BENCH2,
    SLOT_TRAINER_2_A,
    SLOT_TRAINER_2_B,
    SLOT_TRAINER_2_BENCH1,
    SLOT_TRAINER_2_BENCH2,
    STATUS_TO_IDX,
    TERRAIN_TO_IDX,
    TYPE_TO_IDX,
    WEATHER_TO_IDX,
    build_bilinear_lookup_tables,
)

if HAS_TORCH:
    import torch
    TensorOrArray = Union["torch.Tensor", np.ndarray]
else:
    TensorOrArray = np.ndarray


W_CLEAR: int = WEATHER_TO_IDX["clear"]      # 0
W_SUN: int = WEATHER_TO_IDX["sun"]          # 1
W_RAIN: int = WEATHER_TO_IDX["rain"]        # 2
W_SAND: int = WEATHER_TO_IDX["sand"]        # 3
W_SNOW: int = WEATHER_TO_IDX["snow"]        # 4

T_NONE: int = TERRAIN_TO_IDX["none"]          # 0
T_ELECTRIC: int = TERRAIN_TO_IDX["electric"]  # 1
T_GRASSY: int = TERRAIN_TO_IDX["grassy"]      # 2
T_PSYCHIC: int = TERRAIN_TO_IDX["psychic"]    # 3
T_MISTY: int = TERRAIN_TO_IDX["misty"]        # 4

ACTIVE_SLOTS: Tuple[int, int, int, int] = (
    SLOT_TRAINER_1_A,
    SLOT_TRAINER_1_B,
    SLOT_TRAINER_2_A,
    SLOT_TRAINER_2_B,
)
ACTIVE_SLOT_NAMES: Dict[int, str] = {
    SLOT_TRAINER_1_A: "trainer_1_a(Slot0)",
    SLOT_TRAINER_1_B: "trainer_1_b(Slot1)",
    SLOT_TRAINER_2_A: "trainer_2_a(Slot4)",
    SLOT_TRAINER_2_B: "trainer_2_b(Slot5)",
}


@dataclass(frozen=True)
class PreAttackPhaseResult:
    """Structured output of Phases 1–3 (`execute_pre_attack_phases`) across a `[B1, B2]` action grid.

    Attributes:
        F: Updated Field Tensor of shape `[B1, B2, 24]`.
        P: Updated 8-Slot Roster Tensor of shape `[B1, B2, 8, 87]`.
        M_moves: Updated 8-Slot Move Tensor of shape `[B1, B2, 8, 4, 59]`.
        effective_speeds: Effective Speed tensor for the 4 active slots `[B1, B2, 4]`
            ordered as `(trainer_1_a=0, trainer_1_b=1, trainer_2_a=4, trainer_2_b=5)`.
        effective_priorities: Effective Move/Action Priority tensor `[B1, B2, 4]`.
        jitter_applied: Representative tie-break jitter tensor `[B1, B2, 4]`.
        sort_scores: Composite turn-order sort keys `[B1, B2, 4]`.
        execution_order: Integer permutation tensor `[B1, B2, 4]` with values in `{0, 1, 2, 3}`
            (mapping to active slots `(0, 1, 4, 5)`) for representative timeline 0.
        switched_mask: Binary mask `[B1, B2, 4]` (`1.0` where active slot `k` voluntarily switched).
        mega_evolved_mask: Binary mask `[B1, B2, 4]` (`1.0` where active slot `k` Mega Evolved).
        speed_tie_alert: Binary mask `[B1, B2]` (`1.0` where at least two active slots shared
            identical priority and effective speed).
        speed_tie_notes: Human-readable list of speed tie alerts and tie-break resolutions.
    """

    F: TensorOrArray
    P: TensorOrArray
    M_moves: TensorOrArray
    effective_speeds: TensorOrArray
    effective_priorities: TensorOrArray
    jitter_applied: TensorOrArray
    sort_scores: TensorOrArray
    execution_order: TensorOrArray
    switched_mask: TensorOrArray
    mega_evolved_mask: TensorOrArray
    speed_tie_alert: TensorOrArray
    speed_tie_notes: List[str]


# =====================================================================
# 1. TENSOR HELPER UTILITIES (TORCH CUDA/CPU & NUMPY)
# =====================================================================

def _clone(x: TensorOrArray) -> TensorOrArray:
    if HAS_TORCH and isinstance(x, torch.Tensor):
        return x.clone()
    return np.array(x, copy=True)


def _clamp(x: TensorOrArray, min_val: float, max_val: float) -> TensorOrArray:
    if HAS_TORCH and isinstance(x, torch.Tensor):
        return torch.clamp(x, min=min_val, max=max_val)
    return np.clip(x, min_val, max_val).astype(np.float32)


def _floor(x: TensorOrArray) -> TensorOrArray:
    if HAS_TORCH and isinstance(x, torch.Tensor):
        return torch.floor(x)
    return np.floor(x).astype(np.float32)


def _matmul(a: TensorOrArray, b: TensorOrArray) -> TensorOrArray:
    if HAS_TORCH and isinstance(a, torch.Tensor):
        return torch.matmul(a, b)
    return np.matmul(a, b)


def _einsum(equation: str, *operands: TensorOrArray) -> TensorOrArray:
    if HAS_TORCH and isinstance(operands[0], torch.Tensor):
        return torch.einsum(equation, *operands)
    return np.einsum(equation, *operands)


def _argsort_desc(scores: TensorOrArray, axis: int = -1) -> TensorOrArray:
    if HAS_TORCH and isinstance(scores, torch.Tensor):
        return torch.argsort(scores, dim=axis, descending=True)
    return np.argsort(-scores, axis=axis)


# =====================================================================
# 2. VECTORIZED EFFECTIVE SPEED ENGINE
# =====================================================================

def compute_active_effective_speeds(
    F: TensorOrArray,
    P: TensorOrArray,
) -> TensorOrArray:
    """Compute exact Cartridge Level-50 Effective Speed $S_{\\text{eff}}$ for the 4 active slots
    (`0: trainer_1_a`, `1: trainer_1_b`, `4: trainer_2_a`, `5: trainer_2_b`) across `[..., 4]`.
    """
    active_indices = [SLOT_TRAINER_1_A, SLOT_TRAINER_1_B, SLOT_TRAINER_2_A, SLOT_TRAINER_2_B]
    P_act = P[..., active_indices, :]  # [..., 4, 87]

    base_spe = P_act[..., MonIdx.STAT_SPE]
    boost_spe = _clamp(P_act[..., MonIdx.BOOST_SPE], -6.0, 6.0)

    if HAS_TORCH and isinstance(P, torch.Tensor):
        two = torch.tensor(2.0, dtype=torch.float32, device=P.device)
        num = torch.maximum(two, two + boost_spe)
        den = torch.maximum(two, two - boost_spe)
    else:
        num = np.maximum(2.0, 2.0 + boost_spe)
        den = np.maximum(2.0, 2.0 - boost_spe)

    s1 = _floor(base_spe * (num / den))

    # Weather speed abilities: Swift Swim (Rain), Chlorophyll (Sun), Sand Rush (Sand), Slush Rush (Snow)
    abil_id = P_act[..., MonIdx.ABILITY_ID]
    w_sun = F[..., FieldIdx.WEATHER_START + W_SUN][..., None]
    w_rain = F[..., FieldIdx.WEATHER_START + W_RAIN][..., None]
    w_sand = F[..., FieldIdx.WEATHER_START + W_SAND][..., None]
    w_snow = F[..., FieldIdx.WEATHER_START + W_SNOW][..., None]

    # Weather suppression (Cloud Nine) across all active slots
    if HAS_TORCH and isinstance(P, torch.Tensor):
        is_cloud_nine = torch.any(
            (P_act[..., MonIdx.ALIVE_FLAG] > 0.5) & (P_act[..., MonIdx.ABILITY_ID] == float(AbilityID.CLOUD_NINE)),
            dim=-1,
            keepdim=True,
        )
        zero = torch.zeros_like(w_sun)
        w_sun = torch.where(is_cloud_nine, zero, w_sun)
        w_rain = torch.where(is_cloud_nine, zero, w_rain)
        w_sand = torch.where(is_cloud_nine, zero, w_sand)
        w_snow = torch.where(is_cloud_nine, zero, w_snow)
    else:
        is_cloud_nine = np.any(
            (P_act[..., MonIdx.ALIVE_FLAG] > 0.5) & (P_act[..., MonIdx.ABILITY_ID] == float(AbilityID.CLOUD_NINE)),
            axis=-1,
            keepdims=True,
        )
        zero = np.zeros_like(w_sun)
        w_sun = np.where(is_cloud_nine, zero, w_sun)
        w_rain = np.where(is_cloud_nine, zero, w_rain)
        w_sand = np.where(is_cloud_nine, zero, w_sand)
        w_snow = np.where(is_cloud_nine, zero, w_snow)

    is_chlorophyll = ((abil_id == float(AbilityID.CHLOROPHYLL)) * 1.0) * w_sun
    is_swift_swim = ((abil_id == float(AbilityID.SWIFT_SWIM)) * 1.0) * w_rain
    is_sand_rush = ((abil_id == float(AbilityID.SAND_RUSH)) * 1.0) * w_sand
    is_slush_rush = ((abil_id == float(AbilityID.SLUSH_RUSH)) * 1.0) * w_snow
    t_elec = F[..., FieldIdx.TERRAIN_START + T_ELECTRIC][..., None]
    is_surge_surfer = ((abil_id == float(AbilityID.SURGE_SURFER)) * 1.0) * t_elec

    weather_spe_gate = _clamp(
        is_chlorophyll + is_swift_swim + is_sand_rush + is_slush_rush + is_surge_surfer, 0.0, 1.0
    )
    unburden_gate = P_act[..., MonIdx.UNBURDEN_ACTIVE]
    has_status = _clamp(1.0 - P_act[..., MonIdx.STATUS_HEALTHY], 0.0, 1.0)
    is_quick_feet = ((abil_id == float(AbilityID.QUICK_FEET)) * 1.0) * has_status
    is_slow_start = ((abil_id == float(AbilityID.SLOW_START)) * 1.0) * ((P_act[..., MonIdx.ACTIVE_TURNS] < 5.0) * 1.0)
    m_abil = (1.0 + weather_spe_gate) * (1.0 + unburden_gate) * (1.0 + 0.5 * is_quick_feet) * (1.0 - 0.5 * is_slow_start)
    s2 = _floor(s1 * m_abil)

    # Choice Scarf (1.5x) & Iron Ball (0.5x) when item_active == 1.0
    item_active = P_act[..., MonIdx.ITEM_ACTIVE]
    is_scarf = ((P_act[..., MonIdx.ITEM_ID] == float(ItemID.CHOICE_SCARF)) * 1.0) * item_active
    is_iron_ball = ((P_act[..., MonIdx.ITEM_ID] == float(ItemID.IRON_BALL)) * 1.0) * item_active
    m_item = (1.0 + 0.5 * is_scarf) * (1.0 - 0.5 * is_iron_ball)
    s3 = _floor(s2 * m_item)

    # Side Tailwind (Slots 0,1 use TRAINER_1_TAILWIND_TURNS; Slots 2,3 use TRAINER_2_TAILWIND_TURNS)
    t1_tw = (F[..., FieldIdx.TRAINER_1_TAILWIND_TURNS] > 0.0) * 1.0
    t2_tw = (F[..., FieldIdx.TRAINER_2_TAILWIND_TURNS] > 0.0) * 1.0
    if HAS_TORCH and isinstance(F, torch.Tensor):
        tw_vec = torch.stack([t1_tw, t1_tw, t2_tw, t2_tw], dim=-1)
    else:
        tw_vec = np.stack([t1_tw, t1_tw, t2_tw, t2_tw], axis=-1).astype(np.float32)

    m_tw = 1.0 + tw_vec
    s4 = _floor(s3 * m_tw)

    # Paralysis (0.5x when STATUS_PARALYZE == 1.0, unless Quick Feet is active)
    is_para = P_act[..., MonIdx.STATUS_PARALYZE] * (1.0 - is_quick_feet)
    m_para = 1.0 - 0.5 * is_para
    s_eff = _floor(s4 * m_para)

    return s_eff


# =====================================================================
# 3. SPEED-ORDERED ENTRY ABILITY ENGINE (WEATHER, TERRAIN, INTIMIDATE)
# =====================================================================

def _execute_speed_sorted_entry_abilities(
    F: TensorOrArray,
    P: TensorOrArray,
    trigger_mask: TensorOrArray,
    tables: BilinearLookupTables,
) -> Tuple[TensorOrArray, TensorOrArray]:
    """Execute entry abilities (`Weather`, `Terrain`, `Intimidate -> Defiant/Competitive`, `Hospitality`)
    for any active slots (`0: trainer_1_a`, `1: trainer_1_b`, `2: trainer_2_a(slot 4)`, `3: trainer_2_b(slot 5)`)
    where `trigger_mask[..., k] == 1.0`, sorted by `TrickRoomSign * EffectiveSpeed`.
    """
    active_roster_slots = (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B, SLOT_TRAINER_2_A, SLOT_TRAINER_2_B)
    eff_speeds = compute_active_effective_speeds(F, P)  # [..., 4]

    tr_active = (F[..., FieldIdx.TRICK_ROOM_TURNS] > 0.0) * 1.0
    tr_sign = (1.0 - 2.0 * tr_active)[..., None]  # [..., 1]

    alive_act = P[..., list(active_roster_slots), MonIdx.ALIVE_FLAG]
    active_trig = trigger_mask * alive_act

    if HAS_TORCH and isinstance(active_trig, torch.Tensor):
        if float(active_trig.max().item()) <= 0.0:
            return F, P
        slot_tie_offset = torch.tensor(
            [0.0004, 0.0003, 0.0002, 0.0001], dtype=torch.float32, device=P.device
        )
    else:
        if float(np.max(active_trig)) <= 0.0:
            return F, P
        slot_tie_offset = np.array([0.0004, 0.0003, 0.0002, 0.0001], dtype=np.float32)

    entry_scores = active_trig * 100000.0 + (tr_sign * eff_speeds) + slot_tie_offset
    entry_order = _argsort_desc(entry_scores, axis=-1)

    T_w = tables.t_set_weather
    T_t = tables.t_set_terrain
    if not (HAS_TORCH and isinstance(F, torch.Tensor)):
        if hasattr(T_w, "detach"):
            T_w = T_w.detach().cpu().numpy()
        else:
            T_w = np.asarray(T_w)
        if hasattr(T_t, "detach"):
            T_t = T_t.detach().cpu().numpy()
        else:
            T_t = np.asarray(T_t)
    else:
        if not isinstance(T_w, torch.Tensor):
            T_w = torch.from_numpy(T_w).to(F.device)
        else:
            T_w = T_w.to(F.device)
        if not isinstance(T_t, torch.Tensor):
            T_t = torch.from_numpy(T_t).to(F.device)
        else:
            T_t = T_t.to(F.device)

    for step_idx in range(4):
        actor_k = entry_order[..., step_idx]

        for k_idx, r_slot in enumerate(active_roster_slots):
            is_actor = ((actor_k == k_idx) * 1.0) * active_trig[..., k_idx]
            if HAS_TORCH and isinstance(is_actor, torch.Tensor):
                if float(is_actor.max().item()) <= 0.0:
                    continue
            else:
                if float(np.max(is_actor)) <= 0.0:
                    continue

            abil_id = P[..., r_slot, MonIdx.ABILITY_ID]

            # 0. Trace (copies an alive opposing active Pokémon's traceable ability on entry)
            fire_trace = is_actor * ((abil_id == float(AbilityID.TRACE)) * 1.0)
            has_any_trace = (
                float(fire_trace.max().item()) > 0.0
                if (HAS_TORCH and isinstance(fire_trace, torch.Tensor))
                else float(np.max(fire_trace)) > 0.0
            )
            if has_any_trace:
                opp_a_s, opp_b_s = (
                    (SLOT_TRAINER_2_A, SLOT_TRAINER_2_B)
                    if r_slot in (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
                    else (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
                )
                opp_a_ab = P[..., opp_a_s, MonIdx.ABILITY_ID]
                opp_b_ab = P[..., opp_b_s, MonIdx.ABILITY_ID]
                opp_a_ok = (
                    P[..., opp_a_s, MonIdx.ALIVE_FLAG]
                    * ((opp_a_ab > 0.0) * 1.0)
                    * ((opp_a_ab != float(AbilityID.TRACE)) * 1.0)
                    * ((opp_a_ab != float(AbilityID.GOOD_AS_GOLD)) * 1.0)
                )
                opp_b_ok = (
                    P[..., opp_b_s, MonIdx.ALIVE_FLAG]
                    * ((opp_b_ab > 0.0) * 1.0)
                    * ((opp_b_ab != float(AbilityID.TRACE)) * 1.0)
                    * ((opp_b_ab != float(AbilityID.GOOD_AS_GOLD)) * 1.0)
                )
                pick_a = fire_trace * opp_a_ok
                pick_b = fire_trace * (1.0 - opp_a_ok) * opp_b_ok
                traced_ab = (1.0 - pick_a - pick_b) * abil_id + pick_a * opp_a_ab + pick_b * opp_b_ab
                P[..., r_slot, MonIdx.ABILITY_ID] = traced_ab
                abil_id = traced_ab

            # A. Weather-Setting Abilities (Drought, Drizzle, Sand Stream, Snow Warning)
            weather_ability_map = (
                (AbilityID.DROUGHT, W_SUN, ItemID.HEAT_ROCK),
                (AbilityID.DRIZZLE, W_RAIN, ItemID.DAMP_ROCK),
                (AbilityID.SAND_STREAM, W_SAND, ItemID.SMOOTH_ROCK),
                (AbilityID.SNOW_WARNING, W_SNOW, ItemID.ICY_ROCK),
            )
            for target_abil, target_w_idx, rock_item in weather_ability_map:
                has_w_abil = (abil_id == float(target_abil)) * 1.0
                already_w = F[..., FieldIdx.WEATHER_START + target_w_idx]
                fire_w = is_actor * has_w_abil * (1.0 - already_w)
                if HAS_TORCH and isinstance(fire_w, torch.Tensor):
                    if float(fire_w.max().item()) <= 0.0:
                        continue
                else:
                    if float(np.max(fire_w)) <= 0.0:
                        continue
                fire_w_exp = fire_w[..., None]

                has_rock = (
                    (P[..., r_slot, MonIdx.ITEM_ID] == float(rock_item)) * 1.0
                ) * P[..., r_slot, MonIdx.ITEM_ACTIVE]
                w_turns_val = 5.0 + 3.0 * has_rock

                w_old = F[..., FieldIdx.WEATHER_START:FieldIdx.WEATHER_END]
                w_overwritten = _matmul(w_old, T_w[target_w_idx])
                F[..., FieldIdx.WEATHER_START:FieldIdx.WEATHER_END] = (
                    (1.0 - fire_w_exp) * w_old + fire_w_exp * w_overwritten
                )
                F[..., FieldIdx.WEATHER_TURNS] = (
                    (1.0 - fire_w) * F[..., FieldIdx.WEATHER_TURNS] + fire_w * w_turns_val
                )

            # B. Terrain-Setting Abilities (Electric, Grassy, Psychic Surge)
            terrain_ability_map = (
                (AbilityID.ELECTRIC_SURGE, T_ELECTRIC),
                (AbilityID.GRASSY_SURGE, T_GRASSY),
                (AbilityID.PSYCHIC_SURGE, T_PSYCHIC),
            )
            for target_abil, target_t_idx in terrain_ability_map:
                has_t_abil = (abil_id == float(target_abil)) * 1.0
                already_t = F[..., FieldIdx.TERRAIN_START + target_t_idx]
                fire_t = is_actor * has_t_abil * (1.0 - already_t)
                if HAS_TORCH and isinstance(fire_t, torch.Tensor):
                    if float(fire_t.max().item()) <= 0.0:
                        continue
                else:
                    if float(np.max(fire_t)) <= 0.0:
                        continue
                fire_t_exp = fire_t[..., None]

                has_terrain_ext = (
                    (P[..., r_slot, MonIdx.ITEM_ID] == float(ItemID.TERRAIN_EXTENDER)) * 1.0
                ) * P[..., r_slot, MonIdx.ITEM_ACTIVE]
                t_turns_val = 5.0 + 3.0 * has_terrain_ext

                t_old = F[..., FieldIdx.TERRAIN_START:FieldIdx.TERRAIN_END]
                t_overwritten = _matmul(t_old, T_t[target_t_idx])
                F[..., FieldIdx.TERRAIN_START:FieldIdx.TERRAIN_END] = (
                    (1.0 - fire_t_exp) * t_old + fire_t_exp * t_overwritten
                )
                F[..., FieldIdx.TERRAIN_TURNS] = (
                    (1.0 - fire_t) * F[..., FieldIdx.TERRAIN_TURNS] + fire_t * t_turns_val
                )

            # C. Intimidate (-1 Atk to both opposing active slots + Mirror Armor / Defiant / Competitive / White Herb)
            fire_intim = is_actor * ((abil_id == float(AbilityID.INTIMIDATE)) * 1.0)
            has_any_intim = (
                float(fire_intim.max().item()) > 0.0
                if (HAS_TORCH and isinstance(fire_intim, torch.Tensor))
                else float(np.max(fire_intim)) > 0.0
            )
            if has_any_intim:
                opp_slots = (
                    (SLOT_TRAINER_2_A, SLOT_TRAINER_2_B)
                    if r_slot in (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
                    else (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
                )

                for opp_slot in opp_slots:
                    opp_partner_slot = (
                        opp_slots[1] if opp_slot == opp_slots[0] else opp_slots[0]
                    )
                    opp_alive = P[..., opp_slot, MonIdx.ALIVE_FLAG]
                    opp_sub = (P[..., opp_slot, MonIdx.SUBSTITUTE_HP] > 0.0) * 1.0
                    opp_abil = P[..., opp_slot, MonIdx.ABILITY_ID]
                    opp_partner_abil = (
                        P[..., opp_partner_slot, MonIdx.ABILITY_ID]
                        * P[..., opp_partner_slot, MonIdx.ALIVE_FLAG]
                    )
                    opp_is_grass = _clamp(
                        P[..., opp_slot, MonIdx.TYPE1_START + TYPE_TO_IDX["grass"]]
                        + P[..., opp_slot, MonIdx.TYPE2_START + TYPE_TO_IDX["grass"]],
                        0.0,
                        1.0,
                    )
                    flower_veil_protects = opp_is_grass * _clamp(
                        ((opp_abil == float(AbilityID.FLOWER_VEIL)) * 1.0)
                        + ((opp_partner_abil == float(AbilityID.FLOWER_VEIL)) * 1.0),
                        0.0,
                        1.0,
                    )
                    is_mirror_armor = (opp_abil == float(AbilityID.MIRROR_ARMOR)) * 1.0
                    opp_abil_immune = _clamp(
                        ((opp_abil == float(AbilityID.INNER_FOCUS)) * 1.0)
                        + ((opp_abil == float(AbilityID.OBLIVIOUS)) * 1.0)
                        + ((opp_abil == float(AbilityID.SCRAPPY)) * 1.0)
                        + ((opp_abil == float(AbilityID.GOOD_AS_GOLD)) * 1.0)
                        + ((opp_abil == float(AbilityID.CLEAR_BODY)) * 1.0)
                        + ((opp_abil == float(AbilityID.HYPER_CUTTER)) * 1.0)
                        + flower_veil_protects
                        + is_mirror_armor,
                        0.0,
                        1.0,
                    )

                    # Mirror Armor reflects Intimidate back onto the intimidator (r_slot)
                    mirror_reflect = fire_intim * opp_alive * (1.0 - opp_sub) * is_mirror_armor
                    P[..., r_slot, MonIdx.BOOST_ATK] = _clamp(
                        P[..., r_slot, MonIdx.BOOST_ATK] - mirror_reflect * 1.0, -6.0, 6.0
                    )

                    intim_lands = (
                        fire_intim
                        * opp_alive
                        * (1.0 - opp_sub)
                        * (1.0 - opp_abil_immune)
                    )

                    old_atk_boost = P[..., opp_slot, MonIdx.BOOST_ATK]
                    is_contrary = (opp_abil == float(AbilityID.CONTRARY)) * 1.0
                    # Contrary inverts Intimidate from -1 Atk to +1 Atk (does not trigger Defiant/Competitive/White Herb)
                    atk_delta = intim_lands * (2.0 * is_contrary - 1.0)
                    actually_lowered = (
                        intim_lands * (1.0 - is_contrary) * ((old_atk_boost > -6.0) * 1.0)
                    )
                    new_atk_boost = _clamp(old_atk_boost + atk_delta, -6.0, 6.0)

                    is_defiant = (opp_abil == float(AbilityID.DEFIANT)) * 1.0
                    new_atk_boost = _clamp(
                        new_atk_boost + actually_lowered * is_defiant * 2.0, -6.0, 6.0
                    )
                    P[..., opp_slot, MonIdx.BOOST_ATK] = new_atk_boost

                    is_competitive = (opp_abil == float(AbilityID.COMPETITIVE)) * 1.0
                    old_spa_boost = P[..., opp_slot, MonIdx.BOOST_SPA]
                    P[..., opp_slot, MonIdx.BOOST_SPA] = _clamp(
                        old_spa_boost + actually_lowered * is_competitive * 2.0, -6.0, 6.0
                    )

                    # White Herb restoration + Unburden trigger on opp_slot
                    has_white_herb = (
                        (P[..., opp_slot, MonIdx.ITEM_ID] == float(ItemID.WHITE_HERB)) * 1.0
                    ) * P[..., opp_slot, MonIdx.ITEM_ACTIVE]
                    wh_fires = has_white_herb * ((P[..., opp_slot, MonIdx.BOOST_ATK] < 0.0) * 1.0)
                    for b_offset in range(7):
                        b_col = MonIdx.BOOST_START + b_offset
                        cur_b = P[..., opp_slot, b_col]
                        restored_b = _clamp(cur_b, 0.0, 6.0)
                        P[..., opp_slot, b_col] = (1.0 - wh_fires) * cur_b + wh_fires * restored_b
                    P[..., opp_slot, MonIdx.ITEM_ACTIVE] = (
                        P[..., opp_slot, MonIdx.ITEM_ACTIVE] * (1.0 - wh_fires)
                    )
                    opp_is_unburden = (opp_abil == float(AbilityID.UNBURDEN)) * 1.0
                    P[..., opp_slot, MonIdx.UNBURDEN_ACTIVE] = _clamp(
                        P[..., opp_slot, MonIdx.UNBURDEN_ACTIVE] + wh_fires * opp_is_unburden,
                        0.0,
                        1.0,
                    )

                    # Adrenaline Orb (+1 Spe when hit by Intimidate, consumed + triggers Unburden)
                    has_adren = (
                        (P[..., opp_slot, MonIdx.ITEM_ID] == float(ItemID.ADRENALINE_ORB)) * 1.0
                    ) * P[..., opp_slot, MonIdx.ITEM_ACTIVE]
                    adren_fires = has_adren * actually_lowered * ((P[..., opp_slot, MonIdx.BOOST_SPE] < 6.0) * 1.0)
                    P[..., opp_slot, MonIdx.BOOST_SPE] = _clamp(
                        P[..., opp_slot, MonIdx.BOOST_SPE] + adren_fires * 1.0, -6.0, 6.0
                    )
                    P[..., opp_slot, MonIdx.ITEM_ACTIVE] = (
                        P[..., opp_slot, MonIdx.ITEM_ACTIVE] * (1.0 - adren_fires)
                    )
                    P[..., opp_slot, MonIdx.UNBURDEN_ACTIVE] = _clamp(
                        P[..., opp_slot, MonIdx.UNBURDEN_ACTIVE] + adren_fires * opp_is_unburden,
                        0.0,
                        1.0,
                    )

            # C2. Special Order (Tatsugiri-Mega: +1 SpA on entry / Mega Evolution)
            fire_sp_order = is_actor * ((abil_id == float(AbilityID.SPECIAL_ORDER)) * 1.0)
            has_any_sp_order = (
                float(fire_sp_order.max().item()) > 0.0
                if (HAS_TORCH and isinstance(fire_sp_order, torch.Tensor))
                else float(np.max(fire_sp_order)) > 0.0
            )
            if has_any_sp_order:
                P[..., r_slot, MonIdx.BOOST_SPA] = _clamp(
                    P[..., r_slot, MonIdx.BOOST_SPA] + fire_sp_order * 1.0, -6.0, 6.0
                )

            # C3. Download (+1 Atk if total foe Def < total foe SpD, else +1 SpA)
            fire_dl = is_actor * ((abil_id == float(AbilityID.DOWNLOAD)) * 1.0)
            has_any_dl = (
                float(fire_dl.max().item()) > 0.0
                if (HAS_TORCH and isinstance(fire_dl, torch.Tensor))
                else float(np.max(fire_dl)) > 0.0
            )
            if has_any_dl:
                opp_a_s, opp_b_s = (
                    (SLOT_TRAINER_2_A, SLOT_TRAINER_2_B)
                    if r_slot in (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
                    else (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
                )
                opp_a_al = P[..., opp_a_s, MonIdx.ALIVE_FLAG]
                opp_b_al = P[..., opp_b_s, MonIdx.ALIVE_FLAG]
                any_foe = _clamp(opp_a_al + opp_b_al, 0.0, 1.0) * fire_dl
                sum_def = (
                    P[..., opp_a_s, MonIdx.STAT_DEF] * opp_a_al
                    + P[..., opp_b_s, MonIdx.STAT_DEF] * opp_b_al
                )
                sum_spd = (
                    P[..., opp_a_s, MonIdx.STAT_SPD] * opp_a_al
                    + P[..., opp_b_s, MonIdx.STAT_SPD] * opp_b_al
                )
                boost_atk = any_foe * ((sum_def < sum_spd) * 1.0)
                boost_spa = any_foe * (1.0 - ((sum_def < sum_spd) * 1.0))
                P[..., r_slot, MonIdx.BOOST_ATK] = _clamp(
                    P[..., r_slot, MonIdx.BOOST_ATK] + boost_atk * 1.0, -6.0, 6.0
                )
                P[..., r_slot, MonIdx.BOOST_SPA] = _clamp(
                    P[..., r_slot, MonIdx.BOOST_SPA] + boost_spa * 1.0, -6.0, 6.0
                )

            # C4. Costar (Flamigo: copies active partner's 7 stat stages on entry)
            fire_costar = is_actor * ((abil_id == float(AbilityID.COSTAR)) * 1.0)
            has_any_costar = (
                float(fire_costar.max().item()) > 0.0
                if (HAS_TORCH and isinstance(fire_costar, torch.Tensor))
                else float(np.max(fire_costar)) > 0.0
            )
            if has_any_costar:
                ally_slot = (
                    SLOT_TRAINER_1_B if r_slot == SLOT_TRAINER_1_A else
                    SLOT_TRAINER_1_A if r_slot == SLOT_TRAINER_1_B else
                    SLOT_TRAINER_2_B if r_slot == SLOT_TRAINER_2_A else
                    SLOT_TRAINER_2_A
                )
                c_gate = fire_costar * P[..., ally_slot, MonIdx.ALIVE_FLAG]
                for b_offset in range(7):
                    b_col = MonIdx.BOOST_START + b_offset
                    P[..., r_slot, b_col] = (
                        (1.0 - c_gate) * P[..., r_slot, b_col]
                        + c_gate * P[..., ally_slot, b_col]
                    )

            # D. Hospitality (Heals ally active slot by floor(HP_MAX * 0.25))
            fire_hosp = is_actor * ((abil_id == float(AbilityID.HOSPITALITY)) * 1.0)
            has_any_hosp = (
                float(fire_hosp.max().item()) > 0.0
                if (HAS_TORCH and isinstance(fire_hosp, torch.Tensor))
                else float(np.max(fire_hosp)) > 0.0
            )
            if has_any_hosp:
                ally_slot = (
                    SLOT_TRAINER_1_B if r_slot == SLOT_TRAINER_1_A else
                    SLOT_TRAINER_1_A if r_slot == SLOT_TRAINER_1_B else
                    SLOT_TRAINER_2_B if r_slot == SLOT_TRAINER_2_A else
                    SLOT_TRAINER_2_A
                )
                ally_alive = P[..., ally_slot, MonIdx.ALIVE_FLAG]
                ally_hp_cur = P[..., ally_slot, MonIdx.HP_CUR]
                ally_hp_max = P[..., ally_slot, MonIdx.HP_MAX]
                heal_amt = _floor(ally_hp_max * 0.25) * fire_hosp * ally_alive
                P[..., ally_slot, MonIdx.HP_CUR] = _clamp(ally_hp_cur + heal_amt, 0.0, 9999.0)
                if HAS_TORCH and isinstance(P, torch.Tensor):
                    P[..., ally_slot, MonIdx.HP_CUR] = torch.minimum(
                        P[..., ally_slot, MonIdx.HP_CUR], ally_hp_max
                    )
                else:
                    P[..., ally_slot, MonIdx.HP_CUR] = np.minimum(
                        P[..., ally_slot, MonIdx.HP_CUR], ally_hp_max
                    )

    # E. Terrain Seeds (Electric Seed, Grassy Seed, Psychic Seed, Misty Seed) -> +1 Def/SpD + Unburden
    seed_specs = (
        (ItemID.ELECTRIC_SEED, T_ELECTRIC, MonIdx.BOOST_DEF),
        (ItemID.GRASSY_SEED, T_GRASSY, MonIdx.BOOST_DEF),
        (ItemID.PSYCHIC_SEED, T_PSYCHIC, MonIdx.BOOST_SPD),
        (ItemID.MISTY_SEED, T_MISTY, MonIdx.BOOST_SPD),
    )
    for r_slot in active_roster_slots:
        s_alive = P[..., r_slot, MonIdx.ALIVE_FLAG]
        s_item = P[..., r_slot, MonIdx.ITEM_ID]
        s_abil = P[..., r_slot, MonIdx.ABILITY_ID]
        for seed_item, seed_t_idx, boost_col in seed_specs:
            t_active = F[..., FieldIdx.TERRAIN_START + seed_t_idx]
            seed_fires = (
                s_alive
                * P[..., r_slot, MonIdx.ITEM_ACTIVE]
                * ((s_item == float(seed_item)) * 1.0)
                * t_active
            )
            P[..., r_slot, boost_col] = _clamp(
                P[..., r_slot, boost_col] + seed_fires * 1.0, -6.0, 6.0
            )
            P[..., r_slot, MonIdx.ITEM_ACTIVE] = (
                P[..., r_slot, MonIdx.ITEM_ACTIVE] * (1.0 - seed_fires)
            )
            is_unb = (s_abil == float(AbilityID.UNBURDEN)) * 1.0
            P[..., r_slot, MonIdx.UNBURDEN_ACTIVE] = _clamp(
                P[..., r_slot, MonIdx.UNBURDEN_ACTIVE] + seed_fires * is_unb, 0.0, 1.0
            )

    P = _resolve_commander_pairings(P)
    return F, P


def _resolve_commander_pairings(P: TensorOrArray) -> TensorOrArray:
    """Resolve Gen 9 Commander (Tatsugiri + Dondozo) entry pairings and faint releases.

    When an alive uncommanded Dondozo host (`COMMANDED_FORM < -0.5`) shares the active
    side with an alive Tatsugiri (`ABILITY_ID == AbilityID.COMMANDER` and `COMMANDING_FLAG < 0.5`),
    Tatsugiri enters Dondozo (`COMMANDING_FLAG = 1.0`), transfers its form code (`1/2/3`)
    to Dondozo's `COMMANDED_FORM`, and grants Dondozo a `+2` omniboost (`Atk/Def/SpA/SpD/Spe`).
    If a commanded Dondozo host has fainted, releases Tatsugiri (`COMMANDING_FLAG = 0.0`).
    """
    side_pairs = (
        (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B),
        (SLOT_TRAINER_2_A, SLOT_TRAINER_2_B),
    )
    boost_cols = (
        MonIdx.BOOST_ATK,
        MonIdx.BOOST_DEF,
        MonIdx.BOOST_SPA,
        MonIdx.BOOST_SPD,
        MonIdx.BOOST_SPE,
    )
    for slot_a, slot_b in side_pairs:
        for host_slot, tatsu_slot in ((slot_a, slot_b), (slot_b, slot_a)):
            host_alive = P[..., host_slot, MonIdx.ALIVE_FLAG]
            tatsu_alive = P[..., tatsu_slot, MonIdx.ALIVE_FLAG]
            host_uncommanded = (P[..., host_slot, MonIdx.COMMANDED_FORM] < -0.5) * 1.0
            tatsu_has_commander = (
                (P[..., tatsu_slot, MonIdx.ABILITY_ID] == float(AbilityID.COMMANDER)) * 1.0
            )
            tatsu_not_commanding = (
                (P[..., tatsu_slot, MonIdx.COMMANDING_FLAG] < 0.5) * 1.0
            )
            pair_gate = (
                host_alive
                * tatsu_alive
                * host_uncommanded
                * tatsu_has_commander
                * tatsu_not_commanding
            )
            tatsu_form_raw = P[..., tatsu_slot, MonIdx.COMMANDED_FORM]
            tatsu_form = ((tatsu_form_raw > 0.5) * 1.0) * tatsu_form_raw + (
                (tatsu_form_raw <= 0.5) * 1.0
            )
            P[..., tatsu_slot, MonIdx.COMMANDING_FLAG] = _clamp(
                P[..., tatsu_slot, MonIdx.COMMANDING_FLAG] + pair_gate, 0.0, 1.0
            )
            P[..., host_slot, MonIdx.COMMANDED_FORM] = (
                (1.0 - pair_gate) * P[..., host_slot, MonIdx.COMMANDED_FORM]
                + pair_gate * tatsu_form
            )
            for b_col in boost_cols:
                P[..., host_slot, b_col] = _clamp(
                    P[..., host_slot, b_col] + pair_gate * 2.0, -6.0, 6.0
                )

            # Release Tatsugiri if its partner Dondozo host fainted
            tatsu_was_cmd = (P[..., tatsu_slot, MonIdx.COMMANDING_FLAG] > 0.5) * 1.0
            host_is_commanded_fainted = (
                (P[..., host_slot, MonIdx.ALIVE_FLAG] < 0.5)
                * ((P[..., host_slot, MonIdx.COMMANDED_FORM] > 0.5) * 1.0)
                * ((P[..., host_slot, MonIdx.ABILITY_ID] != float(AbilityID.COMMANDER)) * 1.0)
            )
            release_gate = tatsu_was_cmd * host_is_commanded_fainted
            P[..., tatsu_slot, MonIdx.COMMANDING_FLAG] = (
                P[..., tatsu_slot, MonIdx.COMMANDING_FLAG] * (1.0 - release_gate)
            )

    return P


# =====================================================================
# 4. BARRIER 1: VOLUNTARY SWITCHES (+6) & SWITCH-IN ABILITIES
# =====================================================================

def execute_barrier1_switches(
    F: TensorOrArray,
    P: TensorOrArray,
    M_moves: TensorOrArray,
    trainer_1_choices: TensorOrArray,
    trainer_2_choices: TensorOrArray,
    tables: BilinearLookupTables,
) -> Tuple[TensorOrArray, TensorOrArray, TensorOrArray, TensorOrArray]:
    """Execute Phase 1 (Barrier 1: Voluntary Switches at Priority `+6` + Speed-Sorted Entry Abilities)
    across the `[B1, B2]` joint action grid.
    """
    if HAS_TORCH and isinstance(P, torch.Tensor):
        if not isinstance(trainer_1_choices, torch.Tensor):
            trainer_1_choices = torch.from_numpy(np.asarray(trainer_1_choices)).to(P.device)
        if not isinstance(trainer_2_choices, torch.Tensor):
            trainer_2_choices = torch.from_numpy(np.asarray(trainer_2_choices)).to(P.device)

    c_t1a = trainer_1_choices[:, None, 0] if trainer_1_choices.ndim == 2 else trainer_1_choices[:, :, 0]
    c_t1b = trainer_1_choices[:, None, 1] if trainer_1_choices.ndim == 2 else trainer_1_choices[:, :, 1]
    c_t2a = trainer_2_choices[None, :, 0] if trainer_2_choices.ndim == 2 else trainer_2_choices[:, :, 0]
    c_t2b = trainer_2_choices[None, :, 1] if trainer_2_choices.ndim == 2 else trainer_2_choices[:, :, 1]

    B1 = P.shape[0]
    B2 = P.shape[1]

    if HAS_TORCH and isinstance(P, torch.Tensor):
        c_t1a = c_t1a.expand(B1, B2)
        c_t1b = c_t1b.expand(B1, B2)
        c_t2a = c_t2a.expand(B1, B2)
        c_t2b = c_t2b.expand(B1, B2)
    else:
        c_t1a = np.broadcast_to(c_t1a, (B1, B2))
        c_t1b = np.broadcast_to(c_t1b, (B1, B2))
        c_t2a = np.broadcast_to(c_t2a, (B1, B2))
        c_t2b = np.broadcast_to(c_t2b, (B1, B2))

    switch_specs = (
        (SLOT_TRAINER_1_A, SLOT_TRAINER_1_BENCH1, c_t1a, CHOICE_SWITCH_BENCH1),
        (SLOT_TRAINER_1_A, SLOT_TRAINER_1_BENCH2, c_t1a, CHOICE_SWITCH_BENCH2),
        (SLOT_TRAINER_1_B, SLOT_TRAINER_1_BENCH1, c_t1b, CHOICE_SWITCH_BENCH1),
        (SLOT_TRAINER_1_B, SLOT_TRAINER_1_BENCH2, c_t1b, CHOICE_SWITCH_BENCH2),
        (SLOT_TRAINER_2_A, SLOT_TRAINER_2_BENCH1, c_t2a, CHOICE_SWITCH_BENCH1),
        (SLOT_TRAINER_2_A, SLOT_TRAINER_2_BENCH2, c_t2a, CHOICE_SWITCH_BENCH2),
        (SLOT_TRAINER_2_B, SLOT_TRAINER_2_BENCH1, c_t2b, CHOICE_SWITCH_BENCH1),
        (SLOT_TRAINER_2_B, SLOT_TRAINER_2_BENCH2, c_t2b, CHOICE_SWITCH_BENCH2),
    )

    persist_mask = tables.switch_persist_mask  # [84]
    if not (HAS_TORCH and isinstance(P, torch.Tensor)):
        if hasattr(persist_mask, "detach"):
            persist_mask = persist_mask.detach().cpu().numpy()
        else:
            persist_mask = np.asarray(persist_mask)
    else:
        if not isinstance(persist_mask, torch.Tensor):
            persist_mask = torch.from_numpy(persist_mask).to(P.device)
        else:
            persist_mask = persist_mask.to(P.device)

    for act_slot, bench_slot, c_grid, target_c in switch_specs:
        is_cmd_host = (
            (P[..., act_slot, MonIdx.COMMANDED_FORM] > 0.5)
            & (P[..., act_slot, MonIdx.ABILITY_ID] != float(AbilityID.COMMANDER))
        ) * 1.0
        sw_gate = (
            ((c_grid == target_c) * 1.0)
            * P[..., act_slot, MonIdx.ALIVE_FLAG]
            * P[..., bench_slot, MonIdx.ALIVE_FLAG]
            * (1.0 - P[..., act_slot, MonIdx.MUST_RECHARGE])
            * (1.0 - P[..., act_slot, MonIdx.COMMANDING_FLAG])
            * (1.0 - is_cmd_host)
        )
        if HAS_TORCH and isinstance(sw_gate, torch.Tensor):
            if float(sw_gate.max().item()) <= 0.0:
                continue
        else:
            if float(np.max(sw_gate)) <= 0.0:
                continue

        sw_gate_mon = sw_gate[..., None]
        effective_persist = (1.0 - sw_gate_mon) + sw_gate_mon * persist_mask
        P[..., act_slot, :] = P[..., act_slot, :] * effective_persist

        P[..., act_slot, MonIdx.UNBURDEN_ACTIVE] = P[..., act_slot, MonIdx.UNBURDEN_ACTIVE] * (1.0 - sw_gate)
        P[..., act_slot, MonIdx.CHOICE_LOCKED_MOVE] = (
            P[..., act_slot, MonIdx.CHOICE_LOCKED_MOVE] * (1.0 - sw_gate) + (-1.0) * sw_gate
        )
        P[..., act_slot, MonIdx.LAST_MOVE_IDX] = (
            P[..., act_slot, MonIdx.LAST_MOVE_IDX] * (1.0 - sw_gate) + (-1.0) * sw_gate
        )
        P[..., act_slot, MonIdx.TOXIC_COUNTER] = (
            P[..., act_slot, MonIdx.TOXIC_COUNTER] * (1.0 - sw_gate) + 1.0 * sw_gate
        )

        # Regenerator heals 1/3 Max HP upon switching out
        is_regen = ((P[..., act_slot, MonIdx.ABILITY_ID] == float(AbilityID.REGENERATOR)) * 1.0) * sw_gate
        regen_heal = _floor(P[..., act_slot, MonIdx.HP_MAX] / 3.0) * is_regen
        new_hp = P[..., act_slot, MonIdx.HP_CUR] + regen_heal
        if HAS_TORCH and isinstance(P, torch.Tensor):
            P[..., act_slot, MonIdx.HP_CUR] = torch.minimum(new_hp, P[..., act_slot, MonIdx.HP_MAX])
        else:
            P[..., act_slot, MonIdx.HP_CUR] = np.minimum(new_hp, P[..., act_slot, MonIdx.HP_MAX])

        p_act = P[..., act_slot, :].clone() if (HAS_TORCH and isinstance(P, torch.Tensor)) else P[..., act_slot, :].copy()
        p_bench = P[..., bench_slot, :].clone() if (HAS_TORCH and isinstance(P, torch.Tensor)) else P[..., bench_slot, :].copy()
        P[..., act_slot, :] = (1.0 - sw_gate_mon) * p_act + sw_gate_mon * p_bench
        P[..., bench_slot, :] = (1.0 - sw_gate_mon) * p_bench + sw_gate_mon * p_act

        sw_gate_m2 = sw_gate[..., None, None]
        m_act = M_moves[..., act_slot, :, :].clone() if (HAS_TORCH and isinstance(M_moves, torch.Tensor)) else M_moves[..., act_slot, :, :].copy()
        m_bench = M_moves[..., bench_slot, :, :].clone() if (HAS_TORCH and isinstance(M_moves, torch.Tensor)) else M_moves[..., bench_slot, :, :].copy()
        M_moves[..., act_slot, :, :] = (1.0 - sw_gate_m2) * m_act + sw_gate_m2 * m_bench
        M_moves[..., bench_slot, :, :] = (1.0 - sw_gate_m2) * m_bench + sw_gate_m2 * m_act

        P[..., act_slot, MonIdx.ACTIVE_TURNS] = P[..., act_slot, MonIdx.ACTIVE_TURNS] * (1.0 - sw_gate)

        # Entry Hazard: Toxic Spikes resolution on newly switched-in active slot
        _apply_toxic_spikes_to_fixed_slot(F, P, act_slot, sw_gate)

    def _slot_can_voluntary_switch(slot: int) -> TensorOrArray:
        is_cmd_host = (
            (P[..., slot, MonIdx.COMMANDED_FORM] > 0.5)
            & (P[..., slot, MonIdx.ABILITY_ID] != float(AbilityID.COMMANDER))
        ) * 1.0
        return (
            (1.0 - P[..., slot, MonIdx.MUST_RECHARGE])
            * (1.0 - P[..., slot, MonIdx.COMMANDING_FLAG])
            * (1.0 - is_cmd_host)
        )

    sw_t1a = (((c_t1a == CHOICE_SWITCH_BENCH1) | (c_t1a == CHOICE_SWITCH_BENCH2)) * 1.0) * _slot_can_voluntary_switch(SLOT_TRAINER_1_A)
    sw_t1b = (((c_t1b == CHOICE_SWITCH_BENCH1) | (c_t1b == CHOICE_SWITCH_BENCH2)) * 1.0) * _slot_can_voluntary_switch(SLOT_TRAINER_1_B)
    sw_t2a = (((c_t2a == CHOICE_SWITCH_BENCH1) | (c_t2a == CHOICE_SWITCH_BENCH2)) * 1.0) * _slot_can_voluntary_switch(SLOT_TRAINER_2_A)
    sw_t2b = (((c_t2b == CHOICE_SWITCH_BENCH1) | (c_t2b == CHOICE_SWITCH_BENCH2)) * 1.0) * _slot_can_voluntary_switch(SLOT_TRAINER_2_B)

    if HAS_TORCH and isinstance(P, torch.Tensor):
        switched_mask = torch.stack([sw_t1a, sw_t1b, sw_t2a, sw_t2b], dim=-1)
    else:
        switched_mask = np.stack([sw_t1a, sw_t1b, sw_t2a, sw_t2b], axis=-1).astype(np.float32)

    F, P = _execute_speed_sorted_entry_abilities(F, P, switched_mask, tables)

    return F, P, M_moves, switched_mask


# =====================================================================
# 5. BARRIER 2: MEGA EVOLUTION (+5.5) & INSTANTANEOUS SPEED RECALIBRATION
# =====================================================================

def execute_barrier2_mega_evolution(
    F: TensorOrArray,
    P: TensorOrArray,
    trainer_1_choices: TensorOrArray,
    trainer_2_choices: TensorOrArray,
    tables: BilinearLookupTables,
) -> Tuple[TensorOrArray, TensorOrArray, TensorOrArray]:
    """Execute Phase 2 (Barrier 2: Mega Evolution at Priority `+5.5`, Instantaneous Regulation M-C
    5-Stat Transformation, Secondary Type Transformation, and Speed-Sorted Mega Entry Abilities).
    """
    B1 = P.shape[0]
    B2 = P.shape[1]

    if HAS_TORCH and isinstance(P, torch.Tensor):
        if not isinstance(trainer_1_choices, torch.Tensor):
            trainer_1_choices = torch.from_numpy(np.asarray(trainer_1_choices)).to(P.device)
        if not isinstance(trainer_2_choices, torch.Tensor):
            trainer_2_choices = torch.from_numpy(np.asarray(trainer_2_choices)).to(P.device)

    c_t1a = trainer_1_choices[:, None, 0] if trainer_1_choices.ndim == 2 else trainer_1_choices[:, :, 0]
    c_t1b = trainer_1_choices[:, None, 1] if trainer_1_choices.ndim == 2 else trainer_1_choices[:, :, 1]
    c_t2a = trainer_2_choices[None, :, 0] if trainer_2_choices.ndim == 2 else trainer_2_choices[:, :, 0]
    c_t2b = trainer_2_choices[None, :, 1] if trainer_2_choices.ndim == 2 else trainer_2_choices[:, :, 1]

    if HAS_TORCH and isinstance(P, torch.Tensor):
        c_t1a = c_t1a.expand(B1, B2)
        c_t1b = c_t1b.expand(B1, B2)
        c_t2a = c_t2a.expand(B1, B2)
        c_t2b = c_t2b.expand(B1, B2)
    else:
        c_t1a = np.broadcast_to(c_t1a, (B1, B2))
        c_t1b = np.broadcast_to(c_t1b, (B1, B2))
        c_t2a = np.broadcast_to(c_t2a, (B1, B2))
        c_t2b = np.broadcast_to(c_t2b, (B1, B2))

    slot_specs = (
        (0, SLOT_TRAINER_1_A, c_t1a, FieldIdx.TRAINER_1_MEGA_USED),
        (1, SLOT_TRAINER_1_B, c_t1b, FieldIdx.TRAINER_1_MEGA_USED),
        (2, SLOT_TRAINER_2_A, c_t2a, FieldIdx.TRAINER_2_MEGA_USED),
        (3, SLOT_TRAINER_2_B, c_t2b, FieldIdx.TRAINER_2_MEGA_USED),
    )

    mega_masks = []
    for _, r_slot, c_grid, side_mega_idx in slot_specs:
        wants_mega = ((c_grid >= 12) & (c_grid <= 23)) * 1.0
        alive = P[..., r_slot, MonIdx.ALIVE_FLAG]
        can_mega = P[..., r_slot, MonIdx.CAN_MEGA]
        not_mega = 1.0 - P[..., r_slot, MonIdx.IS_MEGA]
        not_recharging = 1.0 - P[..., r_slot, MonIdx.MUST_RECHARGE]
        side_avail = 1.0 - F[..., side_mega_idx]

        m_gate = wants_mega * alive * can_mega * not_mega * not_recharging * side_avail
        m_gate_exp = m_gate[..., None]

        # Transform all 5 active stats (ATK, DEF, SPA, SPD, SPE) -> MEGA_ATK..MEGA_SPE (78..82)
        base_stats = P[..., r_slot, MonIdx.STAT_ATK:MonIdx.STAT_SPE + 1]
        mega_stats = P[..., r_slot, MonIdx.MEGA_ATK:MonIdx.MEGA_SPE + 1]
        P[..., r_slot, MonIdx.STAT_ATK:MonIdx.STAT_SPE + 1] = (
            (1.0 - m_gate_exp) * base_stats + m_gate_exp * mega_stats
        )

        # Transform Ability ID -> MEGA_ABILITY_ID (83)
        base_abil = P[..., r_slot, MonIdx.ABILITY_ID]
        mega_abil = P[..., r_slot, MonIdx.MEGA_ABILITY_ID]
        P[..., r_slot, MonIdx.ABILITY_ID] = (1.0 - m_gate) * base_abil + m_gate * mega_abil

        # Transform Primary & Secondary Types when MEGA_TYPE1 >= 0.0 (84, 85)
        mt1_val = P[..., r_slot, MonIdx.MEGA_TYPE1]
        mt2_val = P[..., r_slot, MonIdx.MEGA_TYPE2]
        has_mt1 = m_gate * ((mt1_val >= 0.0) * 1.0)
        has_mt1_exp = has_mt1[..., None]

        if HAS_TORCH and isinstance(P, torch.Tensor):
            mt1_idx = torch.clamp(mt1_val.long(), 0, NUM_TYPES - 1)
            mt1_oh = torch.nn.functional.one_hot(mt1_idx, num_classes=NUM_TYPES).to(torch.float32)
            has_mt2 = ((mt2_val >= 0.0) * 1.0)[..., None]
            mt2_idx = torch.clamp(mt2_val.long(), 0, NUM_TYPES - 1)
            mt2_oh = torch.nn.functional.one_hot(mt2_idx, num_classes=NUM_TYPES).to(torch.float32) * has_mt2
        else:
            mt1_idx = np.clip(mt1_val.astype(np.int64), 0, NUM_TYPES - 1)
            mt1_oh = np.eye(NUM_TYPES, dtype=np.float32)[mt1_idx]
            has_mt2 = ((mt2_val >= 0.0) * 1.0)[..., None]
            mt2_idx = np.clip(mt2_val.astype(np.int64), 0, NUM_TYPES - 1)
            mt2_oh = np.eye(NUM_TYPES, dtype=np.float32)[mt2_idx] * has_mt2

        P[..., r_slot, MonIdx.TYPE1_START:MonIdx.TYPE1_END] = (
            (1.0 - has_mt1_exp) * P[..., r_slot, MonIdx.TYPE1_START:MonIdx.TYPE1_END]
            + has_mt1_exp * mt1_oh
        )
        P[..., r_slot, MonIdx.TYPE2_START:MonIdx.TYPE2_END] = (
            (1.0 - has_mt1_exp) * P[..., r_slot, MonIdx.TYPE2_START:MonIdx.TYPE2_END]
            + has_mt1_exp * mt2_oh
        )

        # Recalculate GROUNDED_FLAG after Mega type/ability transformation
        is_flying_now = _clamp(
            P[..., r_slot, MonIdx.TYPE1_START + TYPE_TO_IDX["flying"]]
            + P[..., r_slot, MonIdx.TYPE2_START + TYPE_TO_IDX["flying"]],
            0.0,
            1.0,
        )
        is_levitate_now = _clamp(
            ((P[..., r_slot, MonIdx.ABILITY_ID] == float(AbilityID.LEVITATE)) * 1.0)
            + ((P[..., r_slot, MonIdx.ABILITY_ID] == float(AbilityID.EELEVATE)) * 1.0),
            0.0,
            1.0,
        )
        is_balloon_now = (
            ((P[..., r_slot, MonIdx.ITEM_ID] == float(ItemID.AIR_BALLOON)) * 1.0)
            * P[..., r_slot, MonIdx.ITEM_ACTIVE]
        )
        is_iron_ball_now = (
            ((P[..., r_slot, MonIdx.ITEM_ID] == float(ItemID.IRON_BALL)) * 1.0)
            * P[..., r_slot, MonIdx.ITEM_ACTIVE]
        )
        new_grounded = _clamp(
            (1.0 - _clamp(is_flying_now + is_levitate_now + is_balloon_now, 0.0, 1.0)) + is_iron_ball_now,
            0.0,
            1.0,
        )
        P[..., r_slot, MonIdx.GROUNDED_FLAG] = (
            (1.0 - m_gate) * P[..., r_slot, MonIdx.GROUNDED_FLAG] + m_gate * new_grounded
        )

        # Update IS_MEGA, CAN_MEGA, and SIDE_MEGA_USED
        P[..., r_slot, MonIdx.IS_MEGA] = _clamp(P[..., r_slot, MonIdx.IS_MEGA] + m_gate, 0.0, 1.0)
        P[..., r_slot, MonIdx.CAN_MEGA] = P[..., r_slot, MonIdx.CAN_MEGA] * (1.0 - m_gate)
        F[..., side_mega_idx] = _clamp(F[..., side_mega_idx] + m_gate, 0.0, 1.0)

        mega_masks.append(m_gate)

    if HAS_TORCH and isinstance(P, torch.Tensor):
        mega_evolved_mask = torch.stack(mega_masks, dim=-1)
    else:
        mega_evolved_mask = np.stack(mega_masks, axis=-1).astype(np.float32)

    F, P = _execute_speed_sorted_entry_abilities(F, P, mega_evolved_mask, tables)

    return F, P, mega_evolved_mask


# =====================================================================
# 6. BARRIER 3: PRIORITY BRACKET, EFFECTIVE SPEED & SPINNING-WHEEL TIE SORT
# =====================================================================

def execute_barrier3_turn_order_sort(
    F: TensorOrArray,
    P: TensorOrArray,
    M_moves: TensorOrArray,
    trainer_1_choices: TensorOrArray,
    trainer_2_choices: TensorOrArray,
    rng_seed: int = 42,
) -> Tuple[TensorOrArray, TensorOrArray, TensorOrArray, TensorOrArray, TensorOrArray, TensorOrArray, List[str]]:
    """Execute Phase 3 (Barrier 3: Effective Priority + Effective Speed + Spinning-Wheel Tie-Break Jitter
    + `Speed_Tie_Alert` Detection) across the `[B1, B2]` joint action grid.
    """
    B1 = P.shape[0]
    B2 = P.shape[1]

    if HAS_TORCH and isinstance(P, torch.Tensor):
        if not isinstance(trainer_1_choices, torch.Tensor):
            trainer_1_choices = torch.from_numpy(np.asarray(trainer_1_choices)).to(P.device)
        if not isinstance(trainer_2_choices, torch.Tensor):
            trainer_2_choices = torch.from_numpy(np.asarray(trainer_2_choices)).to(P.device)

    c_t1a = trainer_1_choices[:, None, 0] if trainer_1_choices.ndim == 2 else trainer_1_choices[:, :, 0]
    c_t1b = trainer_1_choices[:, None, 1] if trainer_1_choices.ndim == 2 else trainer_1_choices[:, :, 1]
    c_t2a = trainer_2_choices[None, :, 0] if trainer_2_choices.ndim == 2 else trainer_2_choices[:, :, 0]
    c_t2b = trainer_2_choices[None, :, 1] if trainer_2_choices.ndim == 2 else trainer_2_choices[:, :, 1]

    if HAS_TORCH and isinstance(P, torch.Tensor):
        c_t1a = c_t1a.expand(B1, B2)
        c_t1b = c_t1b.expand(B1, B2)
        c_t2a = c_t2a.expand(B1, B2)
        c_t2b = c_t2b.expand(B1, B2)
        choices_grid = torch.stack([c_t1a, c_t1b, c_t2a, c_t2b], dim=-1)
    else:
        c_t1a = np.broadcast_to(c_t1a, (B1, B2))
        c_t1b = np.broadcast_to(c_t1b, (B1, B2))
        c_t2a = np.broadcast_to(c_t2a, (B1, B2))
        c_t2b = np.broadcast_to(c_t2b, (B1, B2))
        choices_grid = np.stack([c_t1a, c_t1b, c_t2a, c_t2b], axis=-1)

    eff_speeds = compute_active_effective_speeds(F, P)  # [B1, B2, 4]

    active_roster_slots = (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B, SLOT_TRAINER_2_A, SLOT_TRAINER_2_B)
    prio_list = []

    t_grassy = F[..., FieldIdx.TERRAIN_START + T_GRASSY]

    for k_idx, r_slot in enumerate(active_roster_slots):
        c_slot = choices_grid[..., k_idx]
        is_sw = ((c_slot >= CHOICE_SWITCH_BENCH1) * 1.0)
        move_idx = (c_slot % 12) % 4

        slot_moves = M_moves[..., r_slot, :, :]  # [B1, B2, 4, 59]
        if HAS_TORCH and isinstance(P, torch.Tensor):
            m_oh = torch.nn.functional.one_hot(move_idx.long(), num_classes=4).to(torch.float32)
        else:
            m_oh = np.eye(4, dtype=np.float32)[move_idx.astype(np.int64)]

        sel_move = _einsum("...m,...mf->...f", m_oh, slot_moves)

        base_prio = sel_move[..., MoveIdx.PRIORITY]
        is_status = sel_move[..., MoveIdx.CAT_STATUS]
        is_grassy_glide = sel_move[..., MoveIdx.GRASSY_PRIO_BOOST]

        abil_id = P[..., r_slot, MonIdx.ABILITY_ID]
        is_prankster = (abil_id == float(AbilityID.PRANKSTER)) * 1.0
        is_gale_wings = (
            ((abil_id == float(AbilityID.GALE_WINGS)) * 1.0)
            * sel_move[..., MoveIdx.TYPE_START + TYPE_TO_IDX["flying"]]
            * ((P[..., r_slot, MonIdx.HP_CUR] >= P[..., r_slot, MonIdx.HP_MAX]) * 1.0)
        )
        grounded = P[..., r_slot, MonIdx.GROUNDED_FLAG]

        move_prio = (
            base_prio
            + is_prankster * is_status * 1.0
            + is_gale_wings * 1.0
            + is_grassy_glide * t_grassy * grounded * 1.0
        )
        eff_p = is_sw * 6.0 + (1.0 - is_sw) * move_prio
        prio_list.append(eff_p)

    if HAS_TORCH and isinstance(P, torch.Tensor):
        eff_priorities = torch.stack(prio_list, dim=-1)
    else:
        eff_priorities = np.stack(prio_list, axis=-1).astype(np.float32)

    alive_act = P[..., list(active_roster_slots), MonIdx.ALIVE_FLAG]
    not_sw_act = ((choices_grid < CHOICE_SWITCH_BENCH1) * 1.0) * alive_act

    # Use Counter-Based Spinning-Wheel Jitter in [-0.01, +0.01] for timeline 0
    w_start = counter_uniform_0_100_numpy(
        (B1, B2, 4), rng_seed, int(RNGEventID.SPEED_TIE_JITTER), step_idx=0, sub_draw=0
    )
    dart = counter_uniform_0_100_numpy(
        (B1, B2, 4), rng_seed, int(RNGEventID.SPEED_TIE_JITTER), step_idx=0, sub_draw=1
    )
    cyclic_u = np.mod(dart - w_start + 100.0, 100.0) / 100.0  # [0.0, 1.0)
    raw_jitter = ((cyclic_u * 0.02) - 0.01).astype(np.float32)

    if HAS_TORCH and isinstance(P, torch.Tensor):
        jitter_tensor = torch.from_numpy(raw_jitter).to(P.device)
        speed_tie_alert = torch.zeros((B1, B2), dtype=torch.float32, device=P.device)
    else:
        jitter_tensor = raw_jitter
        speed_tie_alert = np.zeros((B1, B2), dtype=np.float32)

    speed_tie_notes: List[str] = []
    slot_labels = (
        "trainer_1_a(Slot0)",
        "trainer_1_b(Slot1)",
        "trainer_2_a(Slot4)",
        "trainer_2_b(Slot5)",
    )

    for i in range(4):
        for j in range(i + 1, 4):
            pair_active = not_sw_act[..., i] * not_sw_act[..., j]
            same_prio = (eff_priorities[..., i] == eff_priorities[..., j]) * 1.0
            same_speed = (eff_speeds[..., i] == eff_speeds[..., j]) * 1.0
            pair_tie = pair_active * same_prio * same_speed
            speed_tie_alert = _clamp(speed_tie_alert + pair_tie, 0.0, 1.0)

            if len(speed_tie_notes) < 8:
                if HAS_TORCH and isinstance(pair_tie, torch.Tensor):
                    tie_coords = torch.nonzero(pair_tie > 0.5, as_tuple=False).detach().cpu().numpy()
                else:
                    tie_coords = np.argwhere(pair_tie > 0.5)

                for coord in tie_coords:
                    if len(speed_tie_notes) >= 8:
                        break
                    r_idx, c_idx = int(coord[0]), int(coord[1])
                    spd_val = float(
                        eff_speeds[r_idx, c_idx, i].item()
                        if hasattr(eff_speeds[r_idx, c_idx, i], "item")
                        else eff_speeds[r_idx, c_idx, i]
                    )
                    prio_val = float(
                        eff_priorities[r_idx, c_idx, i].item()
                        if hasattr(eff_priorities[r_idx, c_idx, i], "item")
                        else eff_priorities[r_idx, c_idx, i]
                    )
                    jit_i = float(raw_jitter[r_idx, c_idx, i])
                    jit_j = float(raw_jitter[r_idx, c_idx, j])
                    winner = slot_labels[i] if jit_i > jit_j else slot_labels[j]
                    note = (
                        f"[SPEED_TIE_ALERT cell=({r_idx},{c_idx})] {slot_labels[i]} vs {slot_labels[j]} "
                        f"tied at Priority={prio_val:+.0f}, EffectiveSpeed={spd_val:.0f} | "
                        f"Spinning-Wheel Jitter ({slot_labels[i]}={jit_i:+.4f}, {slot_labels[j]}={jit_j:+.4f}) "
                        f"-> {winner} wins tie-break (50/50 coinflip per simulation thread)"
                    )
                    speed_tie_notes.append(note)

    tr_active = (F[..., FieldIdx.TRICK_ROOM_TURNS] > 0.0) * 1.0
    tr_sign = (1.0 - 2.0 * tr_active)[..., None]  # [B1, B2, 1]

    sort_scores = (eff_priorities * 10000.0) + (tr_sign * eff_speeds) + jitter_tensor
    execution_order = _argsort_desc(sort_scores, axis=-1)

    return (
        eff_speeds,
        eff_priorities,
        jitter_tensor,
        sort_scores,
        execution_order,
        speed_tie_alert,
        speed_tie_notes,
    )


def _apply_toxic_spikes_to_fixed_slot(
    F: TensorOrArray,
    P: TensorOrArray,
    act_slot: int,
    sw_gate: TensorOrArray,
) -> None:
    """Resolve Toxic Spikes entry hazard (`0`, `1`, or `2` layers) on a newly switched-in slot.

    - Grounded Poison-types absorb and clear the side's Toxic Spikes (`-> 0.0`).
    - Grounded Healthy non-Poison, non-Steel Pokémon receive Poison (1 layer) or Toxic (2 layers),
      blocked by Misty Terrain or Leaf Guard in Sun, and cured immediately by Lum Berry (+ Unburden).
    """
    side_idx = (
        FieldIdx.TRAINER_1_TOXIC_SPIKES
        if act_slot in (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
        else FieldIdx.TRAINER_2_TOXIC_SPIKES
    )
    layers = F[..., side_idx]
    has_layers = (
        float(layers.max().item()) > 0.0
        if (HAS_TORCH and isinstance(layers, torch.Tensor))
        else float(np.max(layers)) > 0.0
    )
    if not has_layers:
        return

    alive = P[..., act_slot, MonIdx.ALIVE_FLAG]
    grav_on = (F[..., FieldIdx.GRAVITY_TURNS] > 0.0) * 1.0
    grounded = _clamp(P[..., act_slot, MonIdx.GROUNDED_FLAG] + grav_on, 0.0, 1.0)
    active_entry = sw_gate * alive * grounded * ((layers > 0.0) * 1.0)

    is_poison = _clamp(
        P[..., act_slot, MonIdx.TYPE1_START + TYPE_TO_IDX["poison"]]
        + P[..., act_slot, MonIdx.TYPE2_START + TYPE_TO_IDX["poison"]],
        0.0,
        1.0,
    )
    is_steel = _clamp(
        P[..., act_slot, MonIdx.TYPE1_START + TYPE_TO_IDX["steel"]]
        + P[..., act_slot, MonIdx.TYPE2_START + TYPE_TO_IDX["steel"]],
        0.0,
        1.0,
    )

    # 1. Grounded Poison-type absorbs Toxic Spikes on entry
    absorbs = active_entry * is_poison
    F[..., side_idx] = F[..., side_idx] * (1.0 - absorbs)

    # 2. Grounded non-Poison, non-Steel Healthy Pokémon takes Poison (1 layer) or Toxic (2 layers)
    healthy = (P[..., act_slot, MonIdx.STATUS_HEALTHY] > 0.5) * 1.0
    misty_on = (F[..., FieldIdx.TERRAIN_START + T_MISTY] > 0.5) * 1.0
    sun_on = (F[..., FieldIdx.WEATHER_START + W_SUN] > 0.5) * 1.0
    leaf_guard = ((P[..., act_slot, MonIdx.ABILITY_ID] == float(AbilityID.LEAF_GUARD)) * 1.0) * sun_on

    afflicted = active_entry * (1.0 - is_poison) * (1.0 - is_steel) * healthy * (1.0 - misty_on) * (1.0 - leaf_guard)
    has_afflicted = (
        float(afflicted.max().item()) > 0.0
        if (HAS_TORCH and isinstance(afflicted, torch.Tensor))
        else float(np.max(afflicted)) > 0.0
    )
    if not has_afflicted:
        return

    is_tox = afflicted * ((layers >= 2.0) * 1.0)
    is_psn = afflicted * (1.0 - ((layers >= 2.0) * 1.0))

    # Immediate Lum Berry check (suppressed by active opposing Unnerve)
    opp_slots = (
        (SLOT_TRAINER_2_A, SLOT_TRAINER_2_B)
        if act_slot in (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
        else (SLOT_TRAINER_1_A, SLOT_TRAINER_1_B)
    )
    opp_unnerve = _clamp(
        ((P[..., opp_slots[0], MonIdx.ABILITY_ID] == float(AbilityID.UNNERVE)) * 1.0)
        * P[..., opp_slots[0], MonIdx.ALIVE_FLAG]
        + ((P[..., opp_slots[1], MonIdx.ABILITY_ID] == float(AbilityID.UNNERVE)) * 1.0)
        * P[..., opp_slots[1], MonIdx.ALIVE_FLAG],
        0.0,
        1.0,
    )
    has_lum = (
        ((P[..., act_slot, MonIdx.ITEM_ID] == float(ItemID.LUM_BERRY)) * 1.0)
        * P[..., act_slot, MonIdx.ITEM_ACTIVE]
        * (1.0 - opp_unnerve)
    )
    lum_cures = afflicted * has_lum
    status_sticks = afflicted * (1.0 - has_lum)

    P[..., act_slot, MonIdx.STATUS_HEALTHY] = P[..., act_slot, MonIdx.STATUS_HEALTHY] * (1.0 - status_sticks)
    P[..., act_slot, MonIdx.STATUS_POISON] = _clamp(
        P[..., act_slot, MonIdx.STATUS_POISON] + is_psn * (1.0 - has_lum), 0.0, 1.0
    )
    P[..., act_slot, MonIdx.STATUS_TOXIC] = _clamp(
        P[..., act_slot, MonIdx.STATUS_TOXIC] + is_tox * (1.0 - has_lum), 0.0, 1.0
    )
    P[..., act_slot, MonIdx.TOXIC_COUNTER] = (
        P[..., act_slot, MonIdx.TOXIC_COUNTER] * (1.0 - is_tox * (1.0 - has_lum))
        + 1.0 * (is_tox * (1.0 - has_lum))
    )
    P[..., act_slot, MonIdx.ITEM_ACTIVE] = P[..., act_slot, MonIdx.ITEM_ACTIVE] * (1.0 - lum_cures)
    is_unb = (P[..., act_slot, MonIdx.ABILITY_ID] == float(AbilityID.UNBURDEN)) * 1.0
    P[..., act_slot, MonIdx.UNBURDEN_ACTIVE] = _clamp(
        P[..., act_slot, MonIdx.UNBURDEN_ACTIVE] + lum_cures * is_unb, 0.0, 1.0
    )


def compute_quick_claw_bonus_torch(
    P_mc: "torch.Tensor",
    rng_seed: int = 42,
) -> "torch.Tensor":
    """Return `[B1, B2, K, 4]` intra-bracket `+5000.0` priority bonus when Quick Claw procs (20%)."""
    dev = P_mc.device
    B1, B2, K = P_mc.shape[0], P_mc.shape[1], P_mc.shape[2]
    act_item_id = P_mc[:, :, :, list(ACTIVE_SLOTS), MonIdx.ITEM_ID]
    act_item_on = P_mc[:, :, :, list(ACTIVE_SLOTS), MonIdx.ITEM_ACTIVE] > 0.5
    act_alive = P_mc[:, :, :, list(ACTIVE_SLOTS), MonIdx.HP_CUR] > 0.0
    has_qc = act_alive & act_item_on & (act_item_id == float(ItemID.QUICK_CLAW))
    if not torch.any(has_qc):
        return torch.zeros((B1, B2, K, 4), dtype=torch.float32, device=dev)
    qc_thresh = torch.where(has_qc, torch.full_like(act_item_id, 20.0), torch.zeros_like(act_item_id))
    qc_procs = has_qc & spin_wheel_gate(
        qc_thresh, seed=int(rng_seed), event_id=int(RNGEventID.QUICK_CLAW), step_idx=1
    )
    return torch.where(qc_procs, torch.full_like(act_item_id, 5000.0), torch.zeros_like(act_item_id))


def compute_per_thread_execution_orders(
    F_mc: TensorOrArray,
    eff_speeds: TensorOrArray,
    eff_priorities: TensorOrArray,
    num_sim_threads: int,
    rng_seed: int = 42,
    P_mc: Optional[TensorOrArray] = None,
) -> TensorOrArray:
    """Compute `[B1, B2, K, 4]` turn-order permutations where every simulation thread `k in 0..K-1`
    spins an independent 50/50 wheel to break exact intra-bracket speed ties and evaluates Quick Claw (20%).
    """
    B1, B2 = eff_speeds.shape[0], eff_speeds.shape[1]
    K = num_sim_threads

    if HAS_TORCH and isinstance(eff_speeds, torch.Tensor):
        dev = eff_speeds.device
        tr_active = (F_mc[:, :, :, FieldIdx.TRICK_ROOM_TURNS] > 0.0).float()
        tr_sign = (1.0 - 2.0 * tr_active).unsqueeze(-1)  # [B1, B2, K, 1]

        w_start = counter_uniform_0_100_torch(
            (B1, B2, K, 4), dev, rng_seed, int(RNGEventID.SPEED_TIE_JITTER), step_idx=1, sub_draw=0
        )
        dart = counter_uniform_0_100_torch(
            (B1, B2, K, 4), dev, rng_seed, int(RNGEventID.SPEED_TIE_JITTER), step_idx=1, sub_draw=1
        )
        cyclic_u = torch.remainder(dart - w_start + 100.0, 100.0) / 100.0
        jitter_k = (cyclic_u * 0.02) - 0.01

        prio_k = eff_priorities.unsqueeze(2).expand(B1, B2, K, 4)
        spe_k = torch.clamp(eff_speeds.unsqueeze(2).expand(B1, B2, K, 4), min=0.0, max=4900.0)
        qc_bonus = (
            compute_quick_claw_bonus_torch(P_mc, rng_seed=rng_seed)
            if (P_mc is not None and isinstance(P_mc, torch.Tensor))
            else 0.0
        )
        scores_k = (prio_k * 10000.0) + qc_bonus + (tr_sign * spe_k) + jitter_k
        return torch.argsort(scores_k, dim=-1, descending=True)

    tr_active = (F_mc[:, :, :, FieldIdx.TRICK_ROOM_TURNS] > 0.0).astype(np.float32)
    tr_sign = (1.0 - 2.0 * tr_active)[..., None]  # [B1, B2, K, 1]

    w_start = counter_uniform_0_100_numpy(
        (B1, B2, K, 4), rng_seed, int(RNGEventID.SPEED_TIE_JITTER), step_idx=1, sub_draw=0
    )
    dart = counter_uniform_0_100_numpy(
        (B1, B2, K, 4), rng_seed, int(RNGEventID.SPEED_TIE_JITTER), step_idx=1, sub_draw=1
    )
    cyclic_u = np.mod(dart - w_start + 100.0, 100.0) / 100.0
    jitter_k = ((cyclic_u * 0.02) - 0.01).astype(np.float32)

    prio_k = np.broadcast_to(eff_priorities[:, :, None, :], (B1, B2, K, 4))
    spe_k = np.clip(np.broadcast_to(eff_speeds[:, :, None, :], (B1, B2, K, 4)), 0.0, 4900.0)
    scores_k = (prio_k * 10000.0) + (tr_sign * spe_k) + jitter_k
    return np.argsort(-scores_k, axis=-1)


# =====================================================================
# 7. TURN-0 LEAD ENTRY HELPER & UNIFIED PRE-ATTACK PHASES (BARRIERS 1–3)
# =====================================================================

def resolve_turn_zero_lead_entry(
    F_init: TensorOrArray,
    P_init: TensorOrArray,
    tables: Optional[BilinearLookupTables] = None,
) -> Tuple[TensorOrArray, TensorOrArray]:
    """Execute ONLY Turn-0 speed-ordered lead entry abilities on active slots `(0, 1, 4, 5)`.

    Resolves lead Weather (`Drought`, `Drizzle`, `Sand Stream`, `Snow Warning`),
    Terrain (`Electric/Grassy/Psychic Surge`), `Intimidate` (`Defiant`, `Competitive`,
    `Mirror Armor`, `Flower Veil`, `Contrary`, `White Herb + Unburden`), `Trace`,
    `Hospitality`, and Terrain Seeds in Champions Speed Order with ZERO Barrier 1–3
    (Switch / Mega / Turn-Order) side effects.

    Accepts either unbatched `(F[24], P[8, 87])` or batched `(F[..., 24], P[..., 8, 87])`
    tensors/arrays and returns cloned tensors of the exact input shape.
    """
    is_torch = HAS_TORCH and isinstance(P_init, torch.Tensor)
    if tables is None:
        dev = P_init.device if is_torch else "cpu"
        tables = build_bilinear_lookup_tables(device=dev)

    unbatched = F_init.ndim == 1
    if unbatched:
        if is_torch:
            F = F_init[None, None, :].clone()
            P = P_init[None, None, :, :].clone()
        else:
            F = np.array(F_init[None, None, :], dtype=np.float32, copy=True)
            P = np.array(P_init[None, None, :, :], dtype=np.float32, copy=True)
    else:
        F = _clone(F_init)
        P = _clone(P_init)

    lead_shape = F.shape[:-1] + (4,)
    if is_torch:
        lead_trig = torch.ones(lead_shape, dtype=torch.float32, device=P.device)
    else:
        lead_trig = np.ones(lead_shape, dtype=np.float32)

    F, P = _execute_speed_sorted_entry_abilities(F, P, lead_trig, tables)
    if unbatched:
        return F[0, 0], P[0, 0]
    return F, P


def execute_pre_attack_phases(
    F_init: TensorOrArray,
    P_init: TensorOrArray,
    M_moves_init: TensorOrArray,
    trainer_1_choices: TensorOrArray,
    trainer_2_choices: TensorOrArray,
    tables: Optional[BilinearLookupTables] = None,
    rng_seed: int = 42,
    resolve_lead_entry_abilities: bool = False,
) -> PreAttackPhaseResult:
    """Execute Phases 1, 2, and 3 (Voluntary Switches -> Mega Evolution -> Speed/Priority Turn-Order Sort)
    across a `[B1, B2]` joint action grid (`trainer_1` vs `trainer_2`).
    """
    is_torch = HAS_TORCH and isinstance(P_init, torch.Tensor)
    if tables is None:
        dev = P_init.device if is_torch else "cpu"
        tables = build_bilinear_lookup_tables(device=dev)

    B1 = int(trainer_1_choices.shape[0])
    B2 = int(trainer_2_choices.shape[0] if trainer_2_choices.ndim == 2 else trainer_2_choices.shape[1])

    if is_torch:
        if not isinstance(trainer_1_choices, torch.Tensor):
            trainer_1_choices = torch.from_numpy(np.asarray(trainer_1_choices)).to(P_init.device)
        if not isinstance(trainer_2_choices, torch.Tensor):
            trainer_2_choices = torch.from_numpy(np.asarray(trainer_2_choices)).to(P_init.device)
    else:
        if hasattr(trainer_1_choices, "detach"):
            trainer_1_choices = trainer_1_choices.detach().cpu().numpy()
        if hasattr(trainer_2_choices, "detach"):
            trainer_2_choices = trainer_2_choices.detach().cpu().numpy()

    if F_init.ndim == 1:
        if is_torch:
            F = F_init[None, None, :].expand(B1, B2, FIELD_DIM).clone()
        else:
            F = np.broadcast_to(F_init[None, None, :], (B1, B2, FIELD_DIM)).copy()
    else:
        F = _clone(F_init)

    if P_init.ndim == 2:
        if is_torch:
            P = P_init[None, None, :, :].expand(B1, B2, ROSTER_SLOTS, MON_DIM).clone()
        else:
            P = np.broadcast_to(P_init[None, None, :, :], (B1, B2, ROSTER_SLOTS, MON_DIM)).copy()
    else:
        P = _clone(P_init)

    if M_moves_init.ndim == 3:
        if is_torch:
            M_moves = M_moves_init[None, None, :, :, :].expand(
                B1, B2, ROSTER_SLOTS, MOVES_PER_MON, MOVE_DIM
            ).clone()
        else:
            M_moves = np.broadcast_to(
                M_moves_init[None, None, :, :, :], (B1, B2, ROSTER_SLOTS, MOVES_PER_MON, MOVE_DIM)
            ).copy()
    else:
        M_moves = _clone(M_moves_init)

    if resolve_lead_entry_abilities:
        if is_torch:
            lead_trig = torch.ones((B1, B2, 4), dtype=torch.float32, device=P.device)
        else:
            lead_trig = np.ones((B1, B2, 4), dtype=np.float32)
        F, P = _execute_speed_sorted_entry_abilities(F, P, lead_trig, tables)
    else:
        P = _resolve_commander_pairings(P)

    F, P, M_moves, switched_mask = execute_barrier1_switches(
        F, P, M_moves, trainer_1_choices, trainer_2_choices, tables
    )

    F, P, mega_evolved_mask = execute_barrier2_mega_evolution(
        F, P, trainer_1_choices, trainer_2_choices, tables
    )

    (
        eff_speeds,
        eff_priorities,
        jitter_applied,
        sort_scores,
        execution_order,
        speed_tie_alert,
        speed_tie_notes,
    ) = execute_barrier3_turn_order_sort(
        F, P, M_moves, trainer_1_choices, trainer_2_choices, rng_seed=rng_seed
    )

    return PreAttackPhaseResult(
        F=F,
        P=P,
        M_moves=M_moves,
        effective_speeds=eff_speeds,
        effective_priorities=eff_priorities,
        jitter_applied=jitter_applied,
        sort_scores=sort_scores,
        execution_order=execution_order,
        switched_mask=switched_mask,
        mega_evolved_mask=mega_evolved_mask,
        speed_tie_alert=speed_tie_alert,
        speed_tie_notes=speed_tie_notes,
    )
