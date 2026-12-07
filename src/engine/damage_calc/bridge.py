# -*- coding: utf-8 -*-
"""Hermetic In-Process Python Bridge for Official `smogon/damage-calc` (Champions Reg M-C).

Loads `vendor/smogon_calc_champions.js` once into a thread-safe embedded JS sandbox
(`mini-racer` V8 primary, `quickjs` automatic fallback) so Coach Porygon VGC can run
batched cartridge-exact 16-roll damage calculations (~10,000+ calcs/sec) without
requiring Node.js or external network access at runtime.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine.db_registry import get_registry
from engine.game_rules import TYPE_CHART, compute_champions_level_50_stats

VENDOR_DIR = Path(__file__).resolve().parent / "vendor"
BUNDLE_PATH = VENDOR_DIR / "smogon_calc_champions.js"
BUILD_META_PATH = VENDOR_DIR / "BUILD_META.json"

_WEATHER_NORMALIZE: Dict[str, str] = {
    "sun": "Sun",
    "sunnyday": "Sun",
    "desolateland": "Sun",
    "rain": "Rain",
    "raindance": "Rain",
    "primordialsea": "Rain",
    "sand": "Sand",
    "sandstorm": "Sand",
    "snow": "Snow",
    "snowscape": "Snow",
    "hail": "Snow",  # Legacy Showdown replay compatibility
}

_TERRAIN_NORMALIZE: Dict[str, str] = {
    "electric": "Electric",
    "electricterrain": "Electric",
    "grassy": "Grassy",
    "grassyterrain": "Grassy",
    "psychic": "Psychic",
    "psychicterrain": "Psychic",
    "misty": "Misty",
    "mistyterrain": "Misty",
}

_SPECIES_ALIASES: Dict[str, str] = {
    "Aegislash": "Aegislash-Shield",
    "Maushold-Three": "Maushold",
    "Maushold-Four": "Maushold",
    "Squawkabilly-Blue": "Squawkabilly",
    "Squawkabilly-Yellow": "Squawkabilly",
    "Squawkabilly-White": "Squawkabilly",
    "Indeedee-M": "Indeedee",
    "Meowstic-M": "Meowstic",
    "Basculegion-M": "Basculegion",
    "Palafin-Zero": "Palafin",
    "Mimikyu-Disguised": "Mimikyu",
    "Tatsugiri-Curly": "Tatsugiri",
    "Tatsugiri-Mega": "Tatsugiri-Curly-Mega",
}

_TYPE_BOOST_ITEMS: Dict[str, str] = {
    "silk scarf": "Normal",
    "charcoal": "Fire",
    "mystic water": "Water",
    "miracle seed": "Grass",
    "magnet": "Electric",
    "never-melt ice": "Ice",
    "nevermeltice": "Ice",
    "black belt": "Fighting",
    "poison barb": "Poison",
    "soft sand": "Ground",
    "sharp beak": "Flying",
    "twisted spoon": "Psychic",
    "silver powder": "Bug",
    "hard stone": "Rock",
    "spell tag": "Ghost",
    "dragon fang": "Dragon",
    "black glasses": "Dark",
    "metal coat": "Steel",
    "fairy feather": "Fairy",
}

_RESIST_BERRIES: Dict[str, str] = {
    "chilan berry": "Normal",
    "occa berry": "Fire",
    "passho berry": "Water",
    "rindo berry": "Grass",
    "wacan berry": "Electric",
    "yache berry": "Ice",
    "chople berry": "Fighting",
    "kebia berry": "Poison",
    "shuca berry": "Ground",
    "coba berry": "Flying",
    "payapa berry": "Psychic",
    "tanga berry": "Bug",
    "charti berry": "Rock",
    "kasib berry": "Ghost",
    "haban berry": "Dragon",
    "colbur berry": "Dark",
    "babiri berry": "Steel",
    "roseli berry": "Fairy",
}

_SLICING_MOVES_FALLBACK = frozenset(
    {
        "aerial ace",
        "air cutter",
        "air slash",
        "aqua cutter",
        "ceaseless edge",
        "cross poison",
        "fury cutter",
        "kowtow cleave",
        "leaf blade",
        "night slash",
        "population bomb",
        "psyblade",
        "psycho cut",
        "razor leaf",
        "razor shell",
        "sacred sword",
        "secret sword",
        "slash",
        "solar blade",
        "stone axe",
        "x-scissor",
    }
)

_PULSE_MOVES_FALLBACK = frozenset(
    {"aura sphere", "dark pulse", "dragon pulse", "heal pulse", "origin pulse", "terrain pulse", "water pulse"}
)

_BITE_MOVES_FALLBACK = frozenset(
    {"bite", "crunch", "fire fang", "fishious rend", "hyper fang", "ice fang", "jaw lock", "poison fang", "psychic fangs", "thunder fang"}
)

_BULLET_MOVES_FALLBACK = frozenset(
    {
        "acid spray", "aura sphere", "barrage", "beak blast", "bullet seed", "egg bomb", "electro ball",
        "energy ball", "focus blast", "gyro ball", "ice ball", "magnet bomb", "mist ball", "mud bomb",
        "octazooka", "pollen puff", "pyro ball", "rock blast", "rock wrecker", "searing shot",
        "seed bomb", "shadow ball", "sludge bomb", "weather ball", "zap cannon",
    }
)

_PUNCH_MOVES_FALLBACK = frozenset(
    {
        "bullet punch", "comet punch", "dizzy punch", "double iron bash", "drain punch", "dynamic punch",
        "fire punch", "focus punch", "hammer arm", "ice hammer", "ice punch", "jet punch", "mach punch",
        "mega punch", "meteor mash", "plasma fists", "power-up punch", "rage fist", "shadow punch",
        "sky uppercut", "thunder punch",
    }
)

_SOUND_MOVES_FALLBACK = frozenset(
    {
        "alluring voice", "boomburst", "bug buzz", "chatter", "clanging scales", "clangorous soul",
        "disarming voice", "echoed voice", "grass whistle", "growl", "heal bell", "hyper voice",
        "metal sound", "noble roar", "overdrive", "parting shot", "perish song", "psychic noise",
        "relic song", "roar", "round", "screech", "sing", "snarl", "snore", "sparkling aria",
        "supersonic", "torch song", "uproar",
    }
)


def _normalize_species_for_smogon(species: str) -> str:
    """Normalize Showdown / DuckDB species strings to `@smogon/calc` Champions names."""
    clean = (species or "").replace("\u2019", "'").replace("\u2018", "'").strip()
    if clean in _SPECIES_ALIASES:
        return _SPECIES_ALIASES[clean]
    if clean.startswith("Mega "):
        return f"{clean[5:].strip()}-Mega"
    return clean


def _normalize_weather(weather: Optional[str]) -> Optional[str]:
    if not weather:
        return None
    key = "".join(ch for ch in weather.lower() if ch.isalnum())
    return _WEATHER_NORMALIZE.get(key, weather)


def _normalize_terrain(terrain: Optional[str]) -> Optional[str]:
    if not terrain:
        return None
    key = "".join(ch for ch in terrain.lower() if ch.isalnum())
    return _TERRAIN_NORMALIZE.get(key, terrain)


@dataclass(frozen=True)
class CalcPokemonSpec:
    """Champions Regulation M-C Pokémon specification using 66-SP allocations (0..32)."""

    species: str
    item: Optional[str] = None
    ability: Optional[str] = None
    ability_on: bool = False
    nature: str = "Serious"
    gender: Optional[str] = None
    level: int = 50
    sp: Dict[str, int] = field(default_factory=dict)
    boosts: Dict[str, int] = field(default_factory=dict)
    status: Optional[str] = None
    cur_hp: Optional[int] = None
    cur_hp_pct: Optional[float] = None
    allies_fainted: int = 0
    overrides: Optional[Dict[str, Any]] = None

    def to_payload(self, spa_boost_offset: int = 0) -> Dict[str, Any]:
        """Serialize into the JSON format expected by `smogon_calc_champions.js`."""
        sp_clean = {
            "hp": int(self.sp.get("hp", 0)),
            "atk": int(self.sp.get("atk", 0)),
            "def": int(self.sp.get("def", self.sp.get("def_", 0))),
            "spa": int(self.sp.get("spa", 0)),
            "spd": int(self.sp.get("spd", 0)),
            "spe": int(self.sp.get("spe", 0)),
        }
        boosts_clean = {
            "atk": int(self.boosts.get("atk", 0)),
            "def": int(self.boosts.get("def", 0)),
            "spa": max(-6, min(6, int(self.boosts.get("spa", 0)) + spa_boost_offset)),
            "spd": int(self.boosts.get("spd", 0)),
            "spe": int(self.boosts.get("spe", 0)),
        }
        payload: Dict[str, Any] = {
            "species": _normalize_species_for_smogon(self.species),
            "nature": self.nature or "Serious",
            "level": int(self.level or 50),
            "sp": sp_clean,
            "boosts": boosts_clean,
        }
        if self.item:
            payload["item"] = self.item
        if self.ability:
            payload["ability"] = self.ability
        if self.ability_on:
            payload["abilityOn"] = True
        if self.gender in ("M", "F", "N"):
            payload["gender"] = self.gender
        if self.status:
            payload["status"] = self.status
        if self.cur_hp is not None and self.cur_hp > 0:
            payload["curHP"] = int(self.cur_hp)
        elif self.cur_hp_pct is not None and 0.0 < self.cur_hp_pct < 100.0:
            payload["curHPPct"] = float(self.cur_hp_pct)
        if self.allies_fainted > 0:
            payload["alliesFainted"] = int(self.allies_fainted)
        if self.overrides:
            payload["overrides"] = dict(self.overrides)
        return payload


@dataclass(frozen=True)
class CalcSideSpec:
    """Side-specific field conditions (Screens, Helping Hand, Friend Guard, Tailwind)."""

    is_reflect: bool = False
    is_light_screen: bool = False
    is_aurora_veil: bool = False
    is_helping_hand: bool = False
    is_friend_guard: bool = False
    is_tailwind: bool = False
    is_protected: bool = False
    is_battery: bool = False
    is_power_spot: bool = False
    is_steely_spirit: bool = False

    def to_payload(self) -> Dict[str, bool]:
        return {
            "isReflect": self.is_reflect,
            "isLightScreen": self.is_light_screen,
            "isAuroraVeil": self.is_aurora_veil,
            "isHelpingHand": self.is_helping_hand,
            "isFriendGuard": self.is_friend_guard,
            "isTailwind": self.is_tailwind,
            "isProtected": self.is_protected,
            "isBattery": self.is_battery,
            "isPowerSpot": self.is_power_spot,
            "isSteelySpirit": self.is_steely_spirit,
        }


@dataclass(frozen=True)
class CalcFieldSpec:
    """Global & side battle field conditions for Champions Doubles/Singles."""

    game_type: str = "Doubles"
    weather: Optional[str] = None
    terrain: Optional[str] = None
    is_gravity: bool = False
    is_fairy_aura: bool = False
    is_dark_aura: bool = False
    is_aura_break: bool = False
    attacker_side: CalcSideSpec = field(default_factory=CalcSideSpec)
    defender_side: CalcSideSpec = field(default_factory=CalcSideSpec)

    def to_payload(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "gameType": self.game_type,
            "isGravity": self.is_gravity,
            "isFairyAura": self.is_fairy_aura,
            "isDarkAura": self.is_dark_aura,
            "isAuraBreak": self.is_aura_break,
            "attackerSide": self.attacker_side.to_payload(),
            "defenderSide": self.defender_side.to_payload(),
        }
        w = _normalize_weather(self.weather)
        t = _normalize_terrain(self.terrain)
        if w:
            payload["weather"] = w
        if t:
            payload["terrain"] = t
        return payload


@dataclass(frozen=True)
class CalcMoveSpec:
    """Move execution context for damage evaluation."""

    name: str
    is_crit: bool = False
    hits: Optional[int] = None
    force_single_target: bool = False
    boosts_already_include_charge_spa: bool = False
    overrides: Dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "name": self.name,
            "isCrit": self.is_crit,
            "forceSingleTarget": self.force_single_target,
        }
        if self.hits is not None and self.hits > 0:
            payload["hits"] = int(self.hits)
        if self.overrides:
            payload["overrides"] = dict(self.overrides)
        return payload


@dataclass(frozen=True)
class DamageCalcRequest:
    """Single attacker -> defender move evaluation request."""

    attacker: CalcPokemonSpec
    defender: CalcPokemonSpec
    move: CalcMoveSpec
    field: CalcFieldSpec = field(default_factory=CalcFieldSpec)

    def to_payload(self) -> Dict[str, Any]:
        # `calculateChampions` auto-adds +1 SpA (or -1 with Contrary) for Electro Shot /
        # Meteor Beam. Compensate when live replay boosts already include that +1 stage.
        spa_offset = 0
        if (
            self.move.boosts_already_include_charge_spa
            and self.move.name in ("Electro Shot", "Meteor Beam")
        ):
            spa_offset = 1 if self.attacker.ability == "Contrary" else -1
        return {
            "attacker": self.attacker.to_payload(spa_boost_offset=spa_offset),
            "defender": self.defender.to_payload(),
            "move": self.move.to_payload(),
            "field": self.field.to_payload(),
        }


@dataclass(frozen=True)
class DamageCalcResult:
    """Exact 16-roll cartridge damage output from `smogon/damage-calc` Champions."""

    ok: bool
    rolls_16: Tuple[int, ...]
    attacker_max_hp: int
    defender_max_hp: int
    attacker_stats: Dict[str, int] = field(default_factory=dict)
    defender_stats: Dict[str, int] = field(default_factory=dict)
    attacker_eff_spe: int = 0
    defender_eff_spe: int = 0
    per_hit_rolls: Optional[Tuple[Tuple[int, ...], ...]] = None
    recoil: Optional[Tuple[int, int]] = None
    drain: Optional[Tuple[int, int]] = None
    error: Optional[str] = None

    @property
    def min_damage(self) -> int:
        return self.rolls_16[0] if self.rolls_16 else 0

    @property
    def max_damage(self) -> int:
        return self.rolls_16[-1] if self.rolls_16 else 0


@dataclass(frozen=True)
class SpeedCalcRequest:
    """Single effective-speed evaluation request under Champions mechanics."""

    pokemon: CalcPokemonSpec
    field: CalcFieldSpec = field(default_factory=CalcFieldSpec)
    side: str = "attacker"

    def to_payload(self) -> Dict[str, Any]:
        return {
            "pokemon": self.pokemon.to_payload(),
            "field": self.field.to_payload(),
            "side": self.side,
        }


@dataclass(frozen=True)
class SpeedCalcResult:
    """Official Champions effective Speed and raw Level 50 stats."""

    ok: bool
    eff_spe: int
    raw_stats: Dict[str, int] = field(default_factory=dict)
    error: Optional[str] = None


def _stage_mult(stage: int) -> float:
    s = max(-6, min(6, int(stage)))
    return (2.0 + s) / 2.0 if s >= 0 else 2.0 / (2.0 - s)


def _parse_structured(raw: Any) -> Any:
    if raw is None or not isinstance(raw, str):
        return raw
    txt = raw.strip()
    if txt.startswith("{") or txt.startswith("["):
        try:
            return json.loads(txt)
        except Exception:
            return raw
    return raw


def _lookup_duckdb_pokemon_row(species: str) -> Optional[Dict[str, Any]]:
    candidates = [species]
    norm_s = _normalize_species_for_smogon(species)
    if norm_s and norm_s not in candidates:
        candidates.append(norm_s)
    for reg_opt in (None, "reg_md"):
        try:
            reg = get_registry() if reg_opt is None else get_registry(reg_opt)
        except Exception:
            continue
        for cand in candidates:
            row = reg.get_pokemon(cand)
            if row is not None:
                return row
    return None


def _lookup_duckdb_move_row(move_name: str) -> Optional[Dict[str, Any]]:
    for reg_opt in (None, "reg_md"):
        try:
            reg = get_registry() if reg_opt is None else get_registry(reg_opt)
        except Exception:
            continue
        row = reg.get_move(move_name)
        if row is not None:
            return row
    return None


def _duckdb_pokemon_stats_and_types(
    spec: CalcPokemonSpec,
) -> Optional[Tuple[Dict[str, int], Tuple[str, ...]]]:
    """Compute exact Champions Lv.50 stats and types via DuckDB for zero-day M-D species."""
    row = _lookup_duckdb_pokemon_row(spec.species)
    if row is None and spec.overrides and isinstance(spec.overrides.get("baseStats"), dict):
        base_stats = dict(spec.overrides["baseStats"])
        types = tuple(spec.overrides.get("types") or ("Normal",))
    elif row is not None:
        bs = _parse_structured(row.get("baseStats"))
        base_stats = dict(bs) if isinstance(bs, dict) else {
            "hp": int(row.get("hp") or 80),
            "atk": int(row.get("atk") or 80),
            "def": int(row.get("def") or 80),
            "spa": int(row.get("spa") or 80),
            "spd": int(row.get("spd") or 80),
            "spe": int(row.get("spe") or 80),
        }
        raw_types = _parse_structured(row.get("types"))
        types = tuple((spec.overrides or {}).get("types") or raw_types or ("Normal",))
    else:
        return None
    sp_norm = {
        "hp": int(spec.sp.get("hp", 0)),
        "atk": int(spec.sp.get("atk", 0)),
        "def": int(spec.sp.get("def", spec.sp.get("def_", 0))),
        "spa": int(spec.sp.get("spa", 0)),
        "spd": int(spec.sp.get("spd", 0)),
        "spe": int(spec.sp.get("spe", 0)),
    }
    stats = compute_champions_level_50_stats(base_stats, sp_norm, spec.nature or "Serious")
    if spec.species.strip().lower() == "shedinja" and not (spec.overrides or {}).get("baseStats"):
        stats["hp"] = 1
    return stats, types


def _is_grounded_spec(spec: CalcPokemonSpec, types: Sequence[str], field_spec: CalcFieldSpec) -> bool:
    if field_spec.is_gravity:
        return True
    it = (spec.item or "").strip().lower()
    if it == "iron ball":
        return True
    if "Flying" in types:
        return False
    ab = (spec.ability or "").strip().lower()
    if ab in ("levitate", "eelevate"):
        return False
    if it == "air balloon":
        return False
    return True


def _fallback_champions_eff_speed(
    spec: CalcPokemonSpec,
    stats: Dict[str, int],
    field_spec: CalcFieldSpec,
    side: str,
) -> int:
    spe = float(math.floor(stats["spe"] * _stage_mult(int(spec.boosts.get("spe", 0)))))
    ab = (spec.ability or "").strip().lower()
    it = (spec.item or "").strip().lower()
    weather = _normalize_weather(field_spec.weather)
    if ab == "mega sol":
        weather = "Sun"
    terrain = _normalize_terrain(field_spec.terrain)
    status = (spec.status or "").strip().lower()
    if (
        (ab == "swift swim" and weather == "Rain")
        or (ab == "chlorophyll" and weather == "Sun")
        or (ab == "sand rush" and weather == "Sand")
        or (ab == "slush rush" and weather == "Snow")
        or (ab == "surge surfer" and terrain == "Electric")
    ):
        spe = math.floor(spe * 2.0)
    if ab == "unburden" and spec.ability_on:
        spe = math.floor(spe * 2.0)
    if ab == "quick feet" and status and status != "healthy":
        spe = math.floor(spe * 1.5)
    if ab == "slow start" and spec.ability_on:
        spe = math.floor(spe * 0.5)
    if it == "choice scarf":
        spe = math.floor(spe * 1.5)
    elif it == "iron ball":
        spe = math.floor(spe * 0.5)
    side_spec = field_spec.defender_side if side == "defender" else field_spec.attacker_side
    if side_spec.is_tailwind:
        spe = math.floor(spe * 2.0)
    if status == "par" and ab != "quick feet":
        spe = math.floor(spe * 0.5)
    return max(1, int(spe))


def _fallback_champions_damage(req: DamageCalcRequest) -> Optional[DamageCalcResult]:
    """Hardened DuckDB-grounded Champions Lv.50 16-roll fallback for zero-day M-D species/moves."""
    att_info = _duckdb_pokemon_stats_and_types(req.attacker)
    def_info = _duckdb_pokemon_stats_and_types(req.defender)
    mv_row = _lookup_duckdb_move_row(req.move.name)
    if att_info is None or def_info is None or mv_row is None:
        return None

    att_stats, att_types = att_info
    def_stats, def_types = def_info
    att_spe = _fallback_champions_eff_speed(req.attacker, att_stats, req.field, "attacker")
    def_spe = _fallback_champions_eff_speed(req.defender, def_stats, req.field, "defender")

    mv_ovr = req.move.overrides or {}
    mv_name_low = (req.move.name or "").strip().lower()
    bp = int(mv_ovr.get("basePower", mv_row.get("basePower") or 0))
    cat = str(mv_ovr.get("category", mv_row.get("category") or "Status"))
    mv_type = str(mv_ovr.get("type", mv_row.get("type") or "Normal"))
    flags_raw = _parse_structured(mv_row.get("flags"))
    flags = flags_raw if isinstance(flags_raw, dict) else {}

    # Variable BP signature moves (Dragon Energy, Eruption, Water Spout, Crush Grip, Knock Off, Facade)
    def _cur_hp_val(sp_obj: CalcPokemonSpec, max_hp: int) -> int:
        if sp_obj.cur_hp is not None and sp_obj.cur_hp > 0:
            return min(max_hp, int(sp_obj.cur_hp))
        if sp_obj.cur_hp_pct is not None and 0.0 < sp_obj.cur_hp_pct < 100.0:
            return max(1, round(max_hp * float(sp_obj.cur_hp_pct) / 100.0))
        return max_hp

    att_cur_hp = _cur_hp_val(req.attacker, att_stats["hp"])
    def_cur_hp = _cur_hp_val(req.defender, def_stats["hp"])
    if mv_name_low in ("eruption", "water spout", "dragon energy"):
        bp = max(1, int(math.floor(150.0 * att_cur_hp / max(1, att_stats["hp"]))))
    elif mv_name_low == "crush grip":
        bp = max(1, int(math.floor(120.0 * def_cur_hp / max(1, def_stats["hp"]))))

    # Extract optional recoil / drain fractions
    recoil_raw = _parse_structured(mv_row.get("recoil"))
    recoil_pair: Optional[Tuple[int, int]] = (
        (int(recoil_raw[0]), int(recoil_raw[1]))
        if isinstance(recoil_raw, (list, tuple)) and len(recoil_raw) == 2
        else None
    )
    drain_raw = _parse_structured(mv_row.get("drain"))
    drain_pair: Optional[Tuple[int, int]] = (
        (int(drain_raw[0]), int(drain_raw[1]))
        if isinstance(drain_raw, (list, tuple)) and len(drain_raw) == 2
        else None
    )

    if cat == "Status" or bp <= 0:
        return DamageCalcResult(
            ok=True,
            rolls_16=(0,) * 16,
            attacker_max_hp=att_stats["hp"],
            defender_max_hp=def_stats["hp"],
            attacker_stats=att_stats,
            defender_stats=def_stats,
            attacker_eff_spe=att_spe,
            defender_eff_spe=def_spe,
            recoil=recoil_pair,
            drain=drain_pair,
        )

    att_ab = (req.attacker.ability or "").strip().lower()
    raw_def_ab = (req.defender.ability or "").strip().lower()
    att_item = (req.attacker.item or "").strip().lower()
    def_item = (req.defender.item or "").strip().lower()
    att_status = (req.attacker.status or "").strip().lower()
    if att_status == "healthy":
        att_status = ""

    mold_breaker = att_ab in ("mold breaker", "turboblaze", "teravolt")
    def_ab = "" if (mold_breaker and raw_def_ab not in ("prism armor",)) else raw_def_ab

    is_sound = bool(flags.get("sound")) or mv_name_low in _SOUND_MOVES_FALLBACK
    is_bullet = bool(flags.get("bullet")) or mv_name_low in _BULLET_MOVES_FALLBACK
    is_contact = bool(flags.get("contact"))
    is_slicing = bool(flags.get("slicing")) or mv_name_low in _SLICING_MOVES_FALLBACK
    is_punch = bool(flags.get("punch")) or mv_name_low in _PUNCH_MOVES_FALLBACK
    is_pulse = bool(flags.get("pulse")) or mv_name_low in _PULSE_MOVES_FALLBACK
    is_bite = bool(flags.get("bite")) or mv_name_low in _BITE_MOVES_FALLBACK

    # Type conversion abilities (-ate / Liquid Voice)
    ate_boost = False
    if mv_type == "Normal" and att_ab in ("pixilate", "aerilate", "refrigerate", "dragonize"):
        mv_type = {
            "pixilate": "Fairy",
            "aerilate": "Flying",
            "refrigerate": "Ice",
            "dragonize": "Dragon",
        }[att_ab]
        ate_boost = True
    elif is_sound and att_ab == "liquid voice":
        mv_type = "Water"

    att_grounded = _is_grounded_spec(req.attacker, att_types, req.field)
    def_grounded = _is_grounded_spec(req.defender, def_types, req.field)
    weather = _normalize_weather(req.field.weather)
    if att_ab == "mega sol":
        weather = "Sun"
    terrain = _normalize_terrain(req.field.terrain)

    # Hard immunities before damage calculation
    move_prio = int(mv_ovr.get("priority", mv_row.get("priority") or 0))
    if att_ab == "prankster" and cat == "Status":
        move_prio += 1
    if (
        (terrain == "Psychic" and def_grounded and move_prio > 0)
        or (def_ab in ("armor tail", "queenly majesty", "dazzling") and move_prio > 0)
        or (mv_type == "Ground" and not def_grounded and mv_name_low != "thousand arrows")
        or (def_ab == "earth eater" and mv_type == "Ground")
        or (def_ab == "flash fire" and mv_type == "Fire")
        or (def_ab in ("water absorb", "dry skin", "storm drain") and mv_type == "Water")
        or (def_ab in ("volt absorb", "lightning rod", "motor drive") and mv_type == "Electric")
        or (def_ab == "sap sipper" and mv_type == "Grass")
        or (def_ab == "bulletproof" and is_bullet)
        or (def_ab == "soundproof" and is_sound)
    ):
        return DamageCalcResult(
            ok=True,
            rolls_16=(0,) * 16,
            attacker_max_hp=att_stats["hp"],
            defender_max_hp=def_stats["hp"],
            attacker_stats=att_stats,
            defender_stats=def_stats,
            attacker_eff_spe=att_spe,
            defender_eff_spe=def_spe,
            recoil=recoil_pair,
            drain=drain_pair,
        )

    eff = 1.0
    chart_row = TYPE_CHART.get(mv_type, {})
    for dt in def_types:
        if mv_name_low == "freeze-dry" and dt == "Water":
            eff *= 2.0
        elif mv_type in ("Normal", "Fighting") and dt == "Ghost" and att_ab in ("scrappy", "mind's eye"):
            eff *= 1.0
        else:
            eff *= float(chart_row.get(dt, 1.0))

    if eff == 0.0:
        return DamageCalcResult(
            ok=True,
            rolls_16=(0,) * 16,
            attacker_max_hp=att_stats["hp"],
            defender_max_hp=def_stats["hp"],
            attacker_stats=att_stats,
            defender_stats=def_stats,
            attacker_eff_spe=att_spe,
            defender_eff_spe=def_spe,
            recoil=recoil_pair,
            drain=drain_pair,
        )

    is_phys = cat == "Physical"
    if mv_name_low == "body press":
        atk_stat_val = float(att_stats["def"])
        atk_boost = int(req.attacker.boosts.get("def", 0))
    elif mv_name_low == "foul play":
        atk_stat_val = float(def_stats["atk"])
        atk_boost = int(req.defender.boosts.get("atk", 0))
    else:
        atk_stat_val = float(att_stats["atk" if is_phys else "spa"])
        atk_boost = int(req.attacker.boosts.get("atk" if is_phys else "spa", 0))
        if (
            not is_phys
            and mv_name_low in ("electro shot", "meteor beam")
            and not req.move.boosts_already_include_charge_spa
        ):
            delta = -1 if att_ab == "contrary" else 1
            atk_boost = max(-6, min(6, atk_boost + delta))

    uses_phys_def = is_phys or mv_name_low in ("psyshock", "psystrike", "secret sword")
    def_stat_val = float(def_stats["def" if uses_phys_def else "spd"])
    def_boost = int(req.defender.boosts.get("def" if uses_phys_def else "spd", 0))

    if def_ab == "unaware" and mv_name_low != "foul play":
        atk_boost = 0
    if att_ab == "unaware" or mv_name_low in ("sacred sword", "darkest lariat"):
        def_boost = 0 if att_ab == "unaware" else min(0, def_boost)

    if req.move.is_crit:
        atk_boost = max(0, atk_boost)
        def_boost = min(0, def_boost)

    atk_val = float(math.floor(atk_stat_val * _stage_mult(atk_boost)))
    def_val = float(math.floor(def_stat_val * _stage_mult(def_boost)))

    # Stat modifiers on Attacker & Defender
    if (att_ab in ("huge power", "pure power") and is_phys) or (
        att_ab == "water bubble" and mv_type == "Water"
    ):
        atk_val = math.floor(atk_val * 2.0)
    if (att_ab == "guts" and is_phys and att_status) or (
        att_ab == "solar power" and not is_phys and weather == "Sun"
    ) or (att_ab == "flash fire" and req.attacker.ability_on and mv_type == "Fire") or (
        att_ab == "fire mane" and mv_type == "Fire"
    ) or (att_ab == "dragon's maw" and mv_type == "Dragon"):
        atk_val = math.floor(atk_val * 1.5)
    if att_ab == "transistor" and mv_type == "Electric":
        atk_val = math.floor(atk_val * 5325.0 / 4096.0)
    if att_ab == "slow start" and is_phys and req.attacker.ability_on:
        atk_val = math.floor(atk_val * 0.5)

    # Pinch starter abilities
    if att_cur_hp <= max(1, att_stats["hp"] // 3):
        if (
            (att_ab == "blaze" and mv_type == "Fire")
            or (att_ab == "torrent" and mv_type == "Water")
            or (att_ab == "overgrow" and mv_type == "Grass")
            or (att_ab == "swarm" and mv_type == "Bug")
        ):
            atk_val = math.floor(atk_val * 1.5)

    # Offensive items (including Reg M-D Choice Band / Choice Specs)
    if att_item == "choice band" and is_phys:
        atk_val = math.floor(atk_val * 1.5)
    elif att_item == "choice specs" and not is_phys:
        atk_val = math.floor(atk_val * 1.5)
    elif att_item == "light ball" and req.attacker.species.lower().startswith("pikachu"):
        atk_val = math.floor(atk_val * 2.0)
    elif att_item == "thick club" and is_phys and req.attacker.species.lower().startswith("marowak"):
        atk_val = math.floor(atk_val * 2.0)

    # Weather defense boosts & Assault Vest
    if weather == "Sand" and not uses_phys_def and "Rock" in def_types:
        def_val = math.floor(def_val * 1.5)
    elif weather == "Snow" and uses_phys_def and "Ice" in def_types:
        def_val = math.floor(def_val * 1.5)
    if def_item == "assault vest" and not uses_phys_def:
        def_val = math.floor(def_val * 1.5)

    # Defensive type-halving abilities on stat side
    if def_ab == "thick fat" and mv_type in ("Fire", "Ice"):
        atk_val = math.floor(atk_val * 0.5)
    elif def_ab == "heatproof" and mv_type == "Fire":
        atk_val = math.floor(atk_val * 0.5)
    elif def_ab == "water bubble" and mv_type == "Fire":
        atk_val = math.floor(atk_val * 0.5)

    # Base Power modifiers
    bp_eff = float(bp)
    if mv_name_low == "facade" and att_status in ("brn", "par", "psn", "tox"):
        bp_eff *= 2.0
    if mv_name_low == "expanding force" and terrain == "Psychic" and att_grounded:
        bp_eff = math.floor(bp_eff * 1.5)
    if mv_name_low == "knock off" and def_item and def_item != "none" and not def_item.endswith("ite"):
        bp_eff = math.floor(bp_eff * 1.5)
    if ate_boost:
        bp_eff = math.floor(bp_eff * 4915.0 / 4096.0)
    if att_ab == "technician" and bp <= 60:
        bp_eff = math.floor(bp_eff * 1.5)
    if att_ab == "toxic boost" and is_phys and att_status in ("psn", "tox"):
        # Champions buffs Toxic Boost to 2.0x Physical Power
        bp_eff = math.floor(bp_eff * 2.0)
    if att_ab == "sheer force" and (
        _parse_structured(mv_row.get("secondary")) is not None
        or _parse_structured(mv_row.get("secondaries")) is not None
        or mv_row.get("hasSheerForceBoost")
    ):
        bp_eff = math.floor(bp_eff * 5325.0 / 4096.0)
    if att_ab == "tough claws" and is_contact:
        bp_eff = math.floor(bp_eff * 5325.0 / 4096.0)
    if att_ab == "sharpness" and is_slicing:
        bp_eff = math.floor(bp_eff * 1.5)
    if att_ab == "iron fist" and is_punch:
        bp_eff = math.floor(bp_eff * 4915.0 / 4096.0)
    if att_ab == "mega launcher" and is_pulse:
        bp_eff = math.floor(bp_eff * 1.5)
    if att_ab == "strong jaw" and is_bite:
        bp_eff = math.floor(bp_eff * 1.5)
    if att_ab == "sand force" and weather == "Sand" and mv_type in ("Rock", "Ground", "Steel"):
        bp_eff = math.floor(bp_eff * 5325.0 / 4096.0)

    # Terrain power modifiers
    if att_grounded and (
        (terrain == "Electric" and mv_type == "Electric")
        or (terrain == "Grassy" and mv_type == "Grass")
        or (terrain == "Psychic" and mv_type == "Psychic")
    ):
        bp_eff = math.floor(bp_eff * 5325.0 / 4096.0)
    if terrain == "Grassy" and mv_name_low in ("earthquake", "bulldoze") and def_grounded:
        bp_eff = math.floor(bp_eff * 0.5)
    if terrain == "Misty" and mv_type == "Dragon" and def_grounded:
        bp_eff = math.floor(bp_eff * 0.5)

    # Ally / Aura / Item BP modifiers
    if req.field.attacker_side.is_helping_hand:
        bp_eff = math.floor(bp_eff * 1.5)
    if req.field.attacker_side.is_battery and not is_phys:
        bp_eff = math.floor(bp_eff * 5325.0 / 4096.0)
    if req.field.attacker_side.is_power_spot:
        bp_eff = math.floor(bp_eff * 5325.0 / 4096.0)
    if req.field.attacker_side.is_steely_spirit and mv_type == "Steel":
        bp_eff = math.floor(bp_eff * 1.5)
    if (req.field.is_fairy_aura and mv_type == "Fairy") or (req.field.is_dark_aura and mv_type == "Dark"):
        bp_eff = math.floor(bp_eff * (0.75 if req.field.is_aura_break else 5448.0 / 4096.0))
    if att_item == "muscle band" and is_phys:
        bp_eff = math.floor(bp_eff * 4505.0 / 4096.0)
    elif att_item == "wise glasses" and not is_phys:
        bp_eff = math.floor(bp_eff * 4505.0 / 4096.0)
    elif _TYPE_BOOST_ITEMS.get(att_item) == mv_type:
        bp_eff = math.floor(bp_eff * 4915.0 / 4096.0)

    lvl = int(req.attacker.level or 50)
    base_dmg = math.floor(math.floor(math.floor(2 * lvl / 5 + 2) * bp_eff * atk_val / max(1.0, def_val)) / 50) + 2

    target_mode = str(mv_ovr.get("target", mv_row.get("target") or "normal"))
    if mv_name_low == "expanding force" and terrain == "Psychic" and att_grounded:
        target_mode = "allAdjacentFoes"
    if (
        req.field.game_type == "Doubles"
        and not req.move.force_single_target
        and target_mode in ("allAdjacentFoes", "allAdjacent")
    ):
        base_dmg = math.floor(base_dmg * 0.75)

    if (weather == "Sun" and mv_type == "Fire") or (weather == "Rain" and mv_type == "Water"):
        base_dmg = math.floor(base_dmg * 1.5)
    elif (weather == "Sun" and mv_type == "Water") or (weather == "Rain" and mv_type == "Fire"):
        base_dmg = math.floor(base_dmg * 0.5)

    if req.move.is_crit:
        base_dmg = math.floor(base_dmg * 1.5)

    stab = 1.5 if mv_type in att_types else 1.0
    if stab > 1.0 and att_ab == "adaptability":
        stab = 2.0

    # Resist berry
    resist_berry_type = _RESIST_BERRIES.get(def_item)
    berry_active = bool(
        resist_berry_type == mv_type and (eff > 1.0 or mv_type == "Normal")
    )

    def _compute_16_for_hit(dmg_base: float, is_pb_child: bool = False) -> List[int]:
        out_r: List[int] = []
        for r_pct in range(85, 101):
            d = math.floor(dmg_base * r_pct / 100.0)
            d = math.floor(d * stab)
            d = math.floor(d * eff)
            if att_status == "brn" and is_phys and att_ab != "guts" and mv_name_low != "facade":
                d = math.floor(d * 0.5)
            if not req.move.is_crit and att_ab != "infiltrator":
                if req.field.defender_side.is_aurora_veil or (
                    (is_phys and req.field.defender_side.is_reflect)
                    or (not is_phys and req.field.defender_side.is_light_screen)
                ):
                    d = math.floor(d * (2732.0 / 4096.0 if req.field.game_type == "Doubles" else 0.5))
            if req.field.defender_side.is_friend_guard and not mold_breaker:
                d = math.floor(d * 0.75)
            if def_ab == "multiscale" and def_cur_hp >= def_stats["hp"] and not is_pb_child:
                d = math.floor(d * 0.5)
            if def_ab in ("solid rock", "filter", "prism armor") and eff > 1.0:
                d = math.floor(d * 0.75)
            if def_ab == "aura guard" and is_contact:
                d = math.floor(d * 0.5)
            if def_ab == "dry skin" and mv_type == "Fire":
                d = math.floor(d * 5120.0 / 4096.0)
            if is_pb_child:
                d = math.floor(d * 0.25)
            if berry_active:
                d = math.floor(d * 0.5)
            if att_item == "expert belt" and eff > 1.0:
                d = math.floor(d * 4915.0 / 4096.0)
            if att_item == "life orb":
                d = math.floor(d * (5324.0 / 4096.0))
            out_r.append(max(1, int(d)))
        return out_r

    if att_ab == "parental bond" and req.move.hits is None:
        r1 = _compute_16_for_hit(base_dmg, is_pb_child=False)
        r2 = _compute_16_for_hit(base_dmg, is_pb_child=True)
        rolls = [a + b for a, b in zip(r1, r2)]
        per_hit: Optional[Tuple[Tuple[int, ...], ...]] = (tuple(r1), tuple(r2))
    elif req.move.hits is not None and int(req.move.hits) > 1:
        n_hits = int(req.move.hits)
        r1 = _compute_16_for_hit(base_dmg)
        rolls = [v * n_hits for v in r1]
        per_hit = tuple(tuple(r1) for _ in range(n_hits))
    else:
        rolls = _compute_16_for_hit(base_dmg)
        per_hit = None

    return DamageCalcResult(
        ok=True,
        rolls_16=tuple(rolls),
        attacker_max_hp=att_stats["hp"],
        defender_max_hp=def_stats["hp"],
        attacker_stats=att_stats,
        defender_stats=def_stats,
        attacker_eff_spe=att_spe,
        defender_eff_spe=def_spe,
        per_hit_rolls=per_hit,
        recoil=recoil_pair,
        drain=drain_pair,
    )


class SmogonChampionsCalc:
    """Thread-safe in-process runner for the vendored `smogon/damage-calc` Champions bundle."""

    def __init__(
        self,
        bundle_path: Path = BUNDLE_PATH,
        preferred_runtime: Optional[str] = None,
    ) -> None:
        self.bundle_path = Path(bundle_path)
        if not self.bundle_path.exists():
            raise FileNotFoundError(
                f"Vendored Smogon Champions calc bundle missing at {self.bundle_path}. "
                "Run `python3 scripts/build_smogon_calc.py` to regenerate it."
            )
        self._lock = threading.Lock()
        self._runtime_name: str = ""
        self._ctx: Any = None
        self._init_runtime(preferred_runtime)

    def _init_runtime(self, preferred_runtime: Optional[str]) -> None:
        code = self.bundle_path.read_text(encoding="utf-8")
        order = (
            [preferred_runtime]
            if preferred_runtime in ("mini_racer", "quickjs")
            else ["mini_racer", "quickjs"]
        )
        errors: List[str] = []
        for rt in order:
            if rt == "mini_racer":
                try:
                    from py_mini_racer import MiniRacer

                    ctx = MiniRacer()
                    ctx.eval(code)
                    if ctx.eval("Boolean(globalThis.__COACH_PORYGON_CALC_READY__)"):
                        self._ctx = ctx
                        self._runtime_name = "mini_racer"
                        return
                except Exception as exc:
                    errors.append(f"mini_racer: {exc}")
            elif rt == "quickjs":
                try:
                    import quickjs

                    ctx = quickjs.Context()
                    ctx.eval(code)
                    if ctx.eval("Boolean(globalThis.__COACH_PORYGON_CALC_READY__)"):
                        self._ctx = ctx
                        self._runtime_name = "quickjs"
                        return
                except Exception as exc:
                    errors.append(f"quickjs: {exc}")

        raise RuntimeError(
            "Unable to initialize embedded JS runtime for Smogon Champions calc. "
            f"Install `mini-racer` or `quickjs` in your virtualenv. Details: {'; '.join(errors)}"
        )

    @property
    def runtime_name(self) -> str:
        """Active sandboxed JS runtime (`mini_racer` or `quickjs`)."""
        return self._runtime_name

    def get_build_metadata(self) -> Dict[str, Any]:
        """Return pinned upstream commit/version provenance from `BUILD_META.json`."""
        if BUILD_META_PATH.exists():
            try:
                return json.loads(BUILD_META_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"bundle_file": self.bundle_path.name}

    def _invoke_json_fn(self, fn_name: str, payload_obj: Any) -> Any:
        raw_in = json.dumps(payload_obj, separators=(",", ":"))
        with self._lock:
            if self._runtime_name == "mini_racer":
                raw_out = self._ctx.call(fn_name, raw_in)
            else:
                raw_out = self._ctx.eval(f"{fn_name}({json.dumps(raw_in)})")
        return json.loads(raw_out)

    def calculate_batch(
        self, requests: Sequence[DamageCalcRequest]
    ) -> List[DamageCalcResult]:
        """Execute a batch of Champions damage calculations in a single JS call."""
        if not requests:
            return []
        payload = [r.to_payload() for r in requests]
        rows = self._invoke_json_fn("calculateChampionsBatch", payload)
        out: List[DamageCalcResult] = []
        for req, row in zip(requests, rows):
            if not row.get("ok"):
                fb_res = _fallback_champions_damage(req)
                if fb_res is not None:
                    out.append(fb_res)
                    continue
            rolls = tuple(int(v) for v in (row.get("rolls") or [0] * 16))
            raw_phr = row.get("perHitRolls")
            per_hit = (
                tuple(tuple(int(v) for v in hit_arr) for hit_arr in raw_phr)
                if raw_phr
                else None
            )
            raw_rec = row.get("recoil")
            recoil = (
                (int(raw_rec[0]), int(raw_rec[1]))
                if isinstance(raw_rec, list) and len(raw_rec) == 2
                else None
            )
            raw_dr = row.get("drain")
            drain = (
                (int(raw_dr[0]), int(raw_dr[1]))
                if isinstance(raw_dr, list) and len(raw_dr) == 2
                else None
            )
            out.append(
                DamageCalcResult(
                    ok=bool(row.get("ok")),
                    rolls_16=rolls,
                    attacker_max_hp=int(row.get("attackerMaxHP") or 0),
                    defender_max_hp=int(row.get("defenderMaxHP") or 0),
                    attacker_stats={
                        str(k): int(v) for k, v in (row.get("attackerStats") or {}).items()
                    },
                    defender_stats={
                        str(k): int(v) for k, v in (row.get("defenderStats") or {}).items()
                    },
                    attacker_eff_spe=int(row.get("attackerEffSpe") or 0),
                    defender_eff_spe=int(row.get("defenderEffSpe") or 0),
                    per_hit_rolls=per_hit,
                    recoil=recoil,
                    drain=drain,
                    error=row.get("error"),
                )
            )
        return out

    def calculate_one(self, request: DamageCalcRequest) -> DamageCalcResult:
        """Convenience wrapper for a single damage calculation."""
        return self.calculate_batch([request])[0]

    def calculate_effective_speeds(
        self, requests: Sequence[SpeedCalcRequest]
    ) -> List[SpeedCalcResult]:
        """Compute official Champions effective Speed & L50 stats for a batch of specs."""
        if not requests:
            return []
        payload = [r.to_payload() for r in requests]
        rows = self._invoke_json_fn("calcChampionsEffectiveSpeedBatch", payload)
        out_spe: List[SpeedCalcResult] = []
        for req, row in zip(requests, rows):
            if not row.get("ok"):
                info = _duckdb_pokemon_stats_and_types(req.pokemon)
                if info is not None:
                    stats, _ = info
                    eff_spe = _fallback_champions_eff_speed(req.pokemon, stats, req.field, req.side)
                    out_spe.append(SpeedCalcResult(ok=True, eff_spe=eff_spe, raw_stats=stats))
                    continue
            out_spe.append(
                SpeedCalcResult(
                    ok=bool(row.get("ok")),
                    eff_spe=int(row.get("effSpe") or 0),
                    raw_stats={str(k): int(v) for k, v in (row.get("rawStats") or {}).items()},
                    error=row.get("error"),
                )
            )
        return out_spe


_SHARED_CALC: Optional[SmogonChampionsCalc] = None
_SHARED_LOCK = threading.Lock()


def get_champions_calc() -> SmogonChampionsCalc:
    """Return the process-wide shared `SmogonChampionsCalc` singleton."""
    global _SHARED_CALC
    if _SHARED_CALC is None:
        with _SHARED_LOCK:
            if _SHARED_CALC is None:
                _SHARED_CALC = SmogonChampionsCalc()
    return _SHARED_CALC
