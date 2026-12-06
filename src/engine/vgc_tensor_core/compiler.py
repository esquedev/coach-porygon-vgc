# -*- coding: utf-8 -*-
"""Programmatic Showdown-to-Tensor Compiler & 26x26 Matrix Action Pruner.

Compiles any Pokémon Showdown move, roster slot, or `TurnState` (`trainer_1`
and `trainer_2`) on the fly into aligned tensors (`Field` `[24]`, `Roster`
`[8, 87]`, and `Moves` `[8, 4, 59]`) directly from the in-memory DuckDB
`VGCDataRegistry` (`moves`, `pokedex`, `items`, `abilities` views) — with
ZERO hardcoded move catalog.

Also implements the vectorized `26x26` (`676`) Matrix Action Pruner for
`trainer_1` and `trainer_2`:
- `0..3`   : Base Move `0..3` -> Opponent Slot A (or canonical slot for Spread/Self/Field moves)
- `4..7`   : Base Move `0..3` -> Opponent Slot B
- `8..11`  : Base Move `0..3` -> Partner Slot (Helping Hand, Coaching, Beat Up + Justified, Stomping Tantrum fail-double)
- `12..15` : Mega Evolve + Move `0..3` -> Opponent Slot A
- `16..19` : Mega Evolve + Move `0..3` -> Opponent Slot B
- `20..23` : Mega Evolve + Move `0..3` -> Partner Slot
- `24`     : Switch -> Bench Slot 1
- `25`     : Switch -> Bench Slot 2
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from engine.db_registry import VGCDataRegistry, get_registry
from engine.state.models import CompiledMove, CompiledPokemonState, TurnState

from .schema_and_tables import (
    AbilityID,
    BilinearLookupTables,
    CATEGORY_TO_IDX,
    FIELD_DIM,
    FieldIdx,
    FieldOpID,
    HAS_TORCH,
    ItemID,
    MON_DIM,
    MOVES_PER_MON,
    MOVE_DIM,
    MonIdx,
    MoveIdx,
    OverrideDefStat,
    OverrideOffStat,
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
    TYPE_BOOST_ITEM_TO_TYPE_IDX,
    TYPE_TO_IDX,
    TargetType,
    WEATHER_TO_IDX,
    build_bilinear_lookup_tables,
)

if HAS_TORCH:
    import torch
else:
    torch = None  # type: ignore


# =============================================================================
# 1. CANONICAL 26-CHOICE SLOT GEOMETRY CONSTANTS
# =============================================================================

SLOT_CHOICES: int = 26
SIDE_ACTIONS: int = SLOT_CHOICES * SLOT_CHOICES  # 26 x 26 = 676

CHOICE_BASE_OPP_A_START: int = 0    # 0..3:   Move 0..3 -> Opp Slot A
CHOICE_BASE_OPP_B_START: int = 4    # 4..7:   Move 0..3 -> Opp Slot B
CHOICE_BASE_ALLY_START: int = 8     # 8..11:  Move 0..3 -> Partner
CHOICE_MEGA_OPP_A_START: int = 12   # 12..15: Mega + Move 0..3 -> Opp Slot A
CHOICE_MEGA_OPP_B_START: int = 16   # 16..19: Mega + Move 0..3 -> Opp Slot B
CHOICE_MEGA_ALLY_START: int = 20    # 20..23: Mega + Move 0..3 -> Partner
CHOICE_SWITCH_BENCH1: int = 24      # 24:     Switch -> Bench 1
CHOICE_SWITCH_BENCH2: int = 25      # 25:     Switch -> Bench 2


# =============================================================================
# 2. ITEM & ABILITY ID MAPPINGS
# =============================================================================

ITEM_NAME_TO_ID: Dict[str, ItemID] = {
    "none": ItemID.NONE,
    "": ItemID.NONE,
    "focus sash": ItemID.FOCUS_SASH,
    "focussash": ItemID.FOCUS_SASH,
    "life orb": ItemID.LIFE_ORB,
    "lifeorb": ItemID.LIFE_ORB,
    "sitrus berry": ItemID.SITRUS_BERRY,
    "sitrusberry": ItemID.SITRUS_BERRY,
    "white herb": ItemID.WHITE_HERB,
    "whiteherb": ItemID.WHITE_HERB,
    "grassy seed": ItemID.GRASSY_SEED,
    "grassyseed": ItemID.GRASSY_SEED,
    "psychic seed": ItemID.PSYCHIC_SEED,
    "psychicseed": ItemID.PSYCHIC_SEED,
    "choice scarf": ItemID.CHOICE_SCARF,
    "choicescarf": ItemID.CHOICE_SCARF,
    "eject button": ItemID.EJECT_BUTTON,
    "ejectbutton": ItemID.EJECT_BUTTON,
    "electric seed": ItemID.ELECTRIC_SEED,
    "electricseed": ItemID.ELECTRIC_SEED,
    "red card": ItemID.RED_CARD,
    "redcard": ItemID.RED_CARD,
    "misty seed": ItemID.MISTY_SEED,
    "mistyseed": ItemID.MISTY_SEED,
    "leftovers": ItemID.LEFTOVERS,
    "lum berry": ItemID.LUM_BERRY,
    "lumberry": ItemID.LUM_BERRY,
    "rocky helmet": ItemID.ROCKY_HELMET,
    "rockyhelmet": ItemID.ROCKY_HELMET,
    "light clay": ItemID.LIGHT_CLAY,
    "lightclay": ItemID.LIGHT_CLAY,
    "mega stone": ItemID.MEGA_STONE,
    "megastone": ItemID.MEGA_STONE,
    "mental herb": ItemID.MENTAL_HERB,
    "mentalherb": ItemID.MENTAL_HERB,
    "air balloon": ItemID.AIR_BALLOON,
    "airballoon": ItemID.AIR_BALLOON,
    "expert belt": ItemID.EXPERT_BELT,
    "expertbelt": ItemID.EXPERT_BELT,
    "wide lens": ItemID.WIDE_LENS,
    "widelens": ItemID.WIDE_LENS,
    "damp rock": ItemID.DAMP_ROCK,
    "damprock": ItemID.DAMP_ROCK,
    "heat rock": ItemID.HEAT_ROCK,
    "heatrock": ItemID.HEAT_ROCK,
    "smooth rock": ItemID.SMOOTH_ROCK,
    "smoothrock": ItemID.SMOOTH_ROCK,
    "icy rock": ItemID.ICY_ROCK,
    "icyrock": ItemID.ICY_ROCK,
    "chilan berry": ItemID.CHILAN_BERRY,
    "chilanberry": ItemID.CHILAN_BERRY,
    "occa berry": ItemID.OCCA_BERRY,
    "occaberry": ItemID.OCCA_BERRY,
    "passho berry": ItemID.PASSHO_BERRY,
    "passhoberry": ItemID.PASSHO_BERRY,
    "wacan berry": ItemID.WACAN_BERRY,
    "wacanberry": ItemID.WACAN_BERRY,
    "rindo berry": ItemID.RINDO_BERRY,
    "rindoberry": ItemID.RINDO_BERRY,
    "yache berry": ItemID.YACHE_BERRY,
    "yacheberry": ItemID.YACHE_BERRY,
    "chople berry": ItemID.CHOPLE_BERRY,
    "chopleberry": ItemID.CHOPLE_BERRY,
    "kebia berry": ItemID.KEBIA_BERRY,
    "kebiaberry": ItemID.KEBIA_BERRY,
    "shuca berry": ItemID.SHUCA_BERRY,
    "shucaberry": ItemID.SHUCA_BERRY,
    "coba berry": ItemID.COBA_BERRY,
    "cobaberry": ItemID.COBA_BERRY,
    "payapa berry": ItemID.PAYAPA_BERRY,
    "payapaberry": ItemID.PAYAPA_BERRY,
    "tanga berry": ItemID.TANGA_BERRY,
    "tangaberry": ItemID.TANGA_BERRY,
    "charti berry": ItemID.CHARTI_BERRY,
    "chartiberry": ItemID.CHARTI_BERRY,
    "kasib berry": ItemID.KASIB_BERRY,
    "kasibberry": ItemID.KASIB_BERRY,
    "haban berry": ItemID.HABAN_BERRY,
    "habanberry": ItemID.HABAN_BERRY,
    "colbur berry": ItemID.COLBUR_BERRY,
    "colburberry": ItemID.COLBUR_BERRY,
    "babiri berry": ItemID.BABIRI_BERRY,
    "babiriberry": ItemID.BABIRI_BERRY,
    "roseli berry": ItemID.ROSELI_BERRY,
    "roseliberry": ItemID.ROSELI_BERRY,
    "scope lens": ItemID.SCOPE_LENS,
    "scopelens": ItemID.SCOPE_LENS,
    "muscle band": ItemID.MUSCLE_BAND,
    "muscleband": ItemID.MUSCLE_BAND,
    "wise glasses": ItemID.WISE_GLASSES,
    "wiseglasses": ItemID.WISE_GLASSES,
    "leek": ItemID.LEEK,
    "iron ball": ItemID.IRON_BALL,
    "ironball": ItemID.IRON_BALL,
    "terrain extender": ItemID.TERRAIN_EXTENDER,
    "terrainextender": ItemID.TERRAIN_EXTENDER,
    "chesto berry": ItemID.CHESTO_BERRY,
    "chestoberry": ItemID.CHESTO_BERRY,
    "shell bell": ItemID.SHELL_BELL,
    "shellbell": ItemID.SHELL_BELL,
    "bright powder": ItemID.BRIGHT_POWDER,
    "brightpowder": ItemID.BRIGHT_POWDER,
    "quick claw": ItemID.QUICK_CLAW,
    "quickclaw": ItemID.QUICK_CLAW,
    "choice band": ItemID.CHOICE_BAND,
    "choiceband": ItemID.CHOICE_BAND,
    "choice specs": ItemID.CHOICE_SPECS,
    "choicespecs": ItemID.CHOICE_SPECS,
    "assault vest": ItemID.ASSAULT_VEST,
    "assaultvest": ItemID.ASSAULT_VEST,
    "weakness policy": ItemID.WEAKNESS_POLICY,
    "weaknesspolicy": ItemID.WEAKNESS_POLICY,
    "flame orb": ItemID.FLAME_ORB,
    "flameorb": ItemID.FLAME_ORB,
    "toxic orb": ItemID.TOXIC_ORB,
    "toxicorb": ItemID.TOXIC_ORB,
    "adrenaline orb": ItemID.ADRENALINE_ORB,
    "adrenalineorb": ItemID.ADRENALINE_ORB,
    "mirror herb": ItemID.MIRROR_HERB,
    "mirrorherb": ItemID.MIRROR_HERB,
}
ITEM_NAME_TO_BOOST_TYPE: Dict[str, int] = {}
for _tb_item, _tb_type_idx in TYPE_BOOST_ITEM_TO_TYPE_IDX.items():
    _tb_low = _tb_item.lower()
    _tb_id = _tb_low.replace(" ", "").replace("-", "")
    ITEM_NAME_TO_ID[_tb_low] = ItemID.TYPE_BOOST_ITEM
    ITEM_NAME_TO_ID[_tb_id] = ItemID.TYPE_BOOST_ITEM
    ITEM_NAME_TO_BOOST_TYPE[_tb_low] = _tb_type_idx
    ITEM_NAME_TO_BOOST_TYPE[_tb_id] = _tb_type_idx


ABILITY_NAME_TO_ID: Dict[str, AbilityID] = {
    "none": AbilityID.NONE,
    "": AbilityID.NONE,
    "intimidate": AbilityID.INTIMIDATE,
    "defiant": AbilityID.DEFIANT,
    "competitive": AbilityID.COMPETITIVE,
    "drizzle": AbilityID.DRIZZLE,
    "drought": AbilityID.DROUGHT,
    "sand stream": AbilityID.SAND_STREAM,
    "sandstream": AbilityID.SAND_STREAM,
    "snow warning": AbilityID.SNOW_WARNING,
    "snowwarning": AbilityID.SNOW_WARNING,
    "electric surge": AbilityID.ELECTRIC_SURGE,
    "electricsurge": AbilityID.ELECTRIC_SURGE,
    "grassy surge": AbilityID.GRASSY_SURGE,
    "grassysurge": AbilityID.GRASSY_SURGE,
    "psychic surge": AbilityID.PSYCHIC_SURGE,
    "psychicsurge": AbilityID.PSYCHIC_SURGE,
    "fairy aura": AbilityID.FAIRY_AURA,
    "fairyaura": AbilityID.FAIRY_AURA,
    "stamina": AbilityID.STAMINA,
    "prankster": AbilityID.PRANKSTER,
    "unburden": AbilityID.UNBURDEN,
    "levitate": AbilityID.LEVITATE,
    "sturdy": AbilityID.STURDY,
    "inner focus": AbilityID.INNER_FOCUS,
    "innerfocus": AbilityID.INNER_FOCUS,
    "multiscale": AbilityID.MULTISCALE,
    "guts": AbilityID.GUTS,
    "adaptability": AbilityID.ADAPTABILITY,
    "huge power": AbilityID.HUGE_POWER,
    "hugepower": AbilityID.HUGE_POWER,
    "pure power": AbilityID.HUGE_POWER,
    "purepower": AbilityID.HUGE_POWER,
    "solar power": AbilityID.SOLAR_POWER,
    "solarpower": AbilityID.SOLAR_POWER,
    "swift swim": AbilityID.SWIFT_SWIM,
    "swiftswim": AbilityID.SWIFT_SWIM,
    "chlorophyll": AbilityID.CHLOROPHYLL,
    "sand rush": AbilityID.SAND_RUSH,
    "sandrush": AbilityID.SAND_RUSH,
    "slush rush": AbilityID.SLUSH_RUSH,
    "slushrush": AbilityID.SLUSH_RUSH,
    "lightning rod": AbilityID.LIGHTNING_ROD,
    "lightningrod": AbilityID.LIGHTNING_ROD,
    "blaze": AbilityID.BLAZE,
    "friend guard": AbilityID.FRIEND_GUARD,
    "friendguard": AbilityID.FRIEND_GUARD,
    "hospitality": AbilityID.HOSPITALITY,
    "armor tail": AbilityID.ARMOR_TAIL,
    "armortail": AbilityID.ARMOR_TAIL,
    "queenly majesty": AbilityID.QUEENLY_MAJESTY,
    "queenlymajesty": AbilityID.QUEENLY_MAJESTY,
    "good as gold": AbilityID.GOOD_AS_GOLD,
    "goodasgold": AbilityID.GOOD_AS_GOLD,
    "soundproof": AbilityID.SOUNDPROOF,
    "flash fire": AbilityID.FLASH_FIRE,
    "flashfire": AbilityID.FLASH_FIRE,
    "volt absorb": AbilityID.VOLT_ABSORB,
    "voltabsorb": AbilityID.VOLT_ABSORB,
    "motor drive": AbilityID.MOTOR_DRIVE,
    "motordrive": AbilityID.MOTOR_DRIVE,
    "water absorb": AbilityID.WATER_ABSORB,
    "waterabsorb": AbilityID.WATER_ABSORB,
    "dry skin": AbilityID.DRY_SKIN,
    "dryskin": AbilityID.DRY_SKIN,
    "sand force": AbilityID.SAND_FORCE,
    "sandforce": AbilityID.SAND_FORCE,
    "rain dish": AbilityID.RAIN_DISH,
    "raindish": AbilityID.RAIN_DISH,
    "ice body": AbilityID.ICE_BODY,
    "icebody": AbilityID.ICE_BODY,
    "sand veil": AbilityID.SAND_VEIL,
    "sandveil": AbilityID.SAND_VEIL,
    "snow cloak": AbilityID.SNOW_CLOAK,
    "snowcloak": AbilityID.SNOW_CLOAK,
    "leaf guard": AbilityID.LEAF_GUARD,
    "leafguard": AbilityID.LEAF_GUARD,
    "hydration": AbilityID.HYDRATION,
    "sap sipper": AbilityID.SAP_SIPPER,
    "sapsipper": AbilityID.SAP_SIPPER,
    "earth eater": AbilityID.EARTH_EATER,
    "eartheater": AbilityID.EARTH_EATER,
    "no guard": AbilityID.NO_GUARD,
    "noguard": AbilityID.NO_GUARD,
    "scrappy": AbilityID.SCRAPPY,
    "pixilate": AbilityID.PIXILATE,
    "rock head": AbilityID.ROCK_HEAD,
    "rockhead": AbilityID.ROCK_HEAD,
    "rough skin": AbilityID.ROUGH_SKIN,
    "roughskin": AbilityID.ROUGH_SKIN,
    "poison touch": AbilityID.POISON_TOUCH,
    "poisontouch": AbilityID.POISON_TOUCH,
    "clear body": AbilityID.CLEAR_BODY,
    "clearbody": AbilityID.CLEAR_BODY,
    "white smoke": AbilityID.CLEAR_BODY,
    "whitesmoke": AbilityID.CLEAR_BODY,
    "flower veil": AbilityID.FLOWER_VEIL,
    "flowerveil": AbilityID.FLOWER_VEIL,
    "emergency exit": AbilityID.EMERGENCY_EXIT,
    "emergencyexit": AbilityID.EMERGENCY_EXIT,
    "cloud nine": AbilityID.CLOUD_NINE,
    "cloudnine": AbilityID.CLOUD_NINE,
    "aerilate": AbilityID.AERILATE,
    "refrigerate": AbilityID.REFRIGERATE,
    "flame body": AbilityID.FLAME_BODY,
    "flamebody": AbilityID.FLAME_BODY,
    "cursed body": AbilityID.CURSED_BODY,
    "cursedbody": AbilityID.CURSED_BODY,
    "liquid voice": AbilityID.LIQUID_VOICE,
    "liquidvoice": AbilityID.LIQUID_VOICE,
    "toxic debris": AbilityID.TOXIC_DEBRIS,
    "toxicdebris": AbilityID.TOXIC_DEBRIS,
    "solid rock": AbilityID.SOLID_ROCK,
    "solidrock": AbilityID.SOLID_ROCK,
    "filter": AbilityID.SOLID_ROCK,
    "mirror armor": AbilityID.MIRROR_ARMOR,
    "mirrorarmor": AbilityID.MIRROR_ARMOR,
    "speed boost": AbilityID.SPEED_BOOST,
    "speedboost": AbilityID.SPEED_BOOST,
    "infiltrator": AbilityID.INFILTRATOR,
    "compound eyes": AbilityID.COMPOUND_EYES,
    "compoundeyes": AbilityID.COMPOUND_EYES,
    "regenerator": AbilityID.REGENERATOR,
    "magic bounce": AbilityID.MAGIC_BOUNCE,
    "magicbounce": AbilityID.MAGIC_BOUNCE,
    "sharpness": AbilityID.SHARPNESS,
    "gale wings": AbilityID.GALE_WINGS,
    "galewings": AbilityID.GALE_WINGS,
    "technician": AbilityID.TECHNICIAN,
    "tough claws": AbilityID.TOUGH_CLAWS,
    "toughclaws": AbilityID.TOUGH_CLAWS,
    "sheer force": AbilityID.SHEER_FORCE,
    "sheerforce": AbilityID.SHEER_FORCE,
    "mold breaker": AbilityID.MOLD_BREAKER,
    "moldbreaker": AbilityID.MOLD_BREAKER,
    "quick feet": AbilityID.QUICK_FEET,
    "quickfeet": AbilityID.QUICK_FEET,
    "overcoat": AbilityID.OVERCOAT,
    "torrent": AbilityID.TORRENT,
    "overgrow": AbilityID.OVERGROW,
    "swarm": AbilityID.SWARM,
    "surge surfer": AbilityID.SURGE_SURFER,
    "surgesurfer": AbilityID.SURGE_SURFER,
    "contrary": AbilityID.CONTRARY,
    "shadow tag": AbilityID.SHADOW_TAG,
    "shadowtag": AbilityID.SHADOW_TAG,
    "thick fat": AbilityID.THICK_FAT,
    "thickfat": AbilityID.THICK_FAT,
    "shell armor": AbilityID.SHELL_ARMOR,
    "shellarmor": AbilityID.SHELL_ARMOR,
    "battle armor": AbilityID.SHELL_ARMOR,
    "battlearmor": AbilityID.SHELL_ARMOR,
    "telepathy": AbilityID.TELEPATHY,
    "iron fist": AbilityID.IRON_FIST,
    "ironfist": AbilityID.IRON_FIST,
    "skill link": AbilityID.SKILL_LINK,
    "skilllink": AbilityID.SKILL_LINK,
    "justified": AbilityID.JUSTIFIED,
    "shield dust": AbilityID.SHIELD_DUST,
    "shielddust": AbilityID.SHIELD_DUST,
    "unnerve": AbilityID.UNNERVE,
    "trace": AbilityID.TRACE,
    "thermal exchange": AbilityID.THERMAL_EXCHANGE,
    "thermalexchange": AbilityID.THERMAL_EXCHANGE,
    "hyper cutter": AbilityID.HYPER_CUTTER,
    "hypercutter": AbilityID.HYPER_CUTTER,
    "bulletproof": AbilityID.BULLETPROOF,
    "damp": AbilityID.DAMP,
    "parental bond": AbilityID.PARENTAL_BOND,
    "parentalbond": AbilityID.PARENTAL_BOND,
    "mega launcher": AbilityID.MEGA_LAUNCHER,
    "megalauncher": AbilityID.MEGA_LAUNCHER,
    "strong jaw": AbilityID.STRONG_JAW,
    "strongjaw": AbilityID.STRONG_JAW,
    "protean": AbilityID.PROTEAN,
    "berserk": AbilityID.BERSERK,
    "unseen fist": AbilityID.UNSEEN_FIST,
    "unseenfist": AbilityID.UNSEEN_FIST,
    "dragonize": AbilityID.DRAGONIZE,
    "piercing drill": AbilityID.PIERCING_DRILL,
    "piercingdrill": AbilityID.PIERCING_DRILL,
    "mega sol": AbilityID.MEGA_SOL,
    "megasol": AbilityID.MEGA_SOL,
    "aura guard": AbilityID.AURA_GUARD,
    "auraguard": AbilityID.AURA_GUARD,
    "eelevate": AbilityID.EELEVATE,
    "fire mane": AbilityID.FIRE_MANE,
    "firemane": AbilityID.FIRE_MANE,
    "spicy spray": AbilityID.SPICY_SPRAY,
    "spicyspray": AbilityID.SPICY_SPRAY,
    "stalwart": AbilityID.STALWART,
    "innards out": AbilityID.INNARDS_OUT,
    "innardsout": AbilityID.INNARDS_OUT,
    "oblivious": AbilityID.OBLIVIOUS,
    "limber": AbilityID.LIMBER,
    "unaware": AbilityID.UNAWARE,
    "disguise": AbilityID.DISGUISE,
    "water bubble": AbilityID.WATER_BUBBLE,
    "waterbubble": AbilityID.WATER_BUBBLE,
    "commander": AbilityID.COMMANDER,
    "water compaction": AbilityID.WATER_COMPACTION,
    "watercompaction": AbilityID.WATER_COMPACTION,
    "special order": AbilityID.SPECIAL_ORDER,
    "specialorder": AbilityID.SPECIAL_ORDER,
    "costar": AbilityID.COSTAR,
    "transistor": AbilityID.TRANSISTOR,
    "dragon's maw": AbilityID.DRAGONS_MAW,
    "dragons maw": AbilityID.DRAGONS_MAW,
    "dragonsmaw": AbilityID.DRAGONS_MAW,
    "storm drain": AbilityID.STORM_DRAIN,
    "stormdrain": AbilityID.STORM_DRAIN,
    "download": AbilityID.DOWNLOAD,
    "toxic boost": AbilityID.TOXIC_BOOST,
    "toxicboost": AbilityID.TOXIC_BOOST,
    "water veil": AbilityID.WATER_VEIL,
    "waterveil": AbilityID.WATER_VEIL,
    "slow start": AbilityID.SLOW_START,
    "slowstart": AbilityID.SLOW_START,
    "supreme overlord": AbilityID.SUPREME_OVERLORD,
    "supremeoverlord": AbilityID.SUPREME_OVERLORD,
    "weak armor": AbilityID.WEAK_ARMOR,
    "weakarmor": AbilityID.WEAK_ARMOR,
    "heatproof": AbilityID.HEATPROOF,
    "reckless": AbilityID.RECKLESS,
    "magic guard": AbilityID.MAGIC_GUARD,
    "magicguard": AbilityID.MAGIC_GUARD,
    "cud chew": AbilityID.CUD_CHEW,
    "cudchew": AbilityID.CUD_CHEW,
}


def _infer_commanded_form_code(species_name: str) -> float:
    """Return Commander host/Tatsugiri form code (-1.0 Dondozo, 1/2/3 Curly/Droopy/Stretchy, 0.0 else)."""
    s_lower = str(species_name or "").lower()
    if "dondozo" in s_lower:
        return -1.0
    if "tatsugiri" in s_lower:
        if "droopy" in s_lower:
            return 2.0
        if "stretchy" in s_lower:
            return 3.0
        return 1.0
    return 0.0


# Variable-BP moves where Showdown stores basePower: 0 because BP depends on weight/speed
VARIABLE_BP_DEFAULTS: Dict[str, float] = {
    "lowkick": 80.0,
    "grassknot": 80.0,
    "heavyslam": 80.0,
    "heatcrash": 80.0,
    "gyroball": 80.0,
    "electroball": 80.0,
    "hardpress": 80.0,
    "beatup": 25.0,
}

# Moves whose stat stage changes live inside Showdown's TypeScript `onHit` function callback
# (which gets stripped when converting moves.ts -> moves.jsonl)
ONHIT_CALLBACK_BOOSTS: Dict[str, Tuple[Dict[str, float], float]] = {
    "partingshot": ({"atk": -1.0, "spa": -1.0}, 0.0),  # (boosts, stat_self=0.0 -> target)
    "bellydrum": ({"atk": 6.0}, 1.0),
    "clangoroussoul": ({"atk": 1.0, "def": 1.0, "spa": 1.0, "spd": 1.0, "spe": 1.0}, 1.0),
    "filletaway": ({"atk": 2.0, "spa": 2.0, "spe": 2.0}, 1.0),
}


def _to_id(text: str) -> str:
    """Convert any Showdown string to its canonical lowercase alphanumeric ID."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _parse_structured_field(val: Any) -> Any:
    """Parse a DuckDB column value that may be a Python dict/list or a JSON/JS string.

    DuckDB's `read_ndjson(..., union_by_name=True)` promotes a column to `VARCHAR`
    across all rows if even a single row in `moves.jsonl` had a string value.
    This helper transparently parses JSON strings and truncated JS object literals.
    """
    if val is None or isinstance(val, (dict, list, int, float, bool)):
        return val
    if not isinstance(val, str):
        return val
    s = val.strip()
    if not s or s == "null":
        return None
    if s in ("true", "True"):
        return True
    if s in ("false", "False"):
        return False
    if s.lstrip("+-").isdigit():
        return int(s)

    # 1. Try standard JSON decoding
    if s.startswith(("{", "[")):
        try:
            return json.loads(s)
        except Exception:
            # 2. Fallback for truncated JS object fragments like "{ protect: 1"
            kv_pairs = re.findall(r"([A-Za-z0-9_]+)\s*:\s*([A-Za-z0-9_'\"+-]+)", s)
            if kv_pairs:
                parsed_dict: Dict[str, Any] = {}
                for k, v in kv_pairs:
                    clean_v = v.strip("'\"")
                    if clean_v.lstrip("+-").isdigit():
                        parsed_dict[k] = int(clean_v)
                    else:
                        parsed_dict[k] = clean_v
                return parsed_dict
            return {}
    return s


# =============================================================================
# 3. COMPILED STATE & 26x26 ACTION MASK CONTAINERS
# =============================================================================

@dataclass
class CompiledBattleState:
    """Container for the compiled board state tensors.

    Attributes:
        field_tensor: Tensor/ndarray of shape `[24]` (`FieldIdx`).
        roster_tensor: Tensor/ndarray of shape `[8, 87]` (`MonIdx`).
        moves_tensor: Tensor/ndarray of shape `[8, 4, 59]` (`MoveIdx`).
        backend: 'torch' or 'numpy'.
        device: Active torch.device or 'cpu'.
        slot_species: Tuple of 8 species names corresponding to roster slots 0..7.
        slot_move_names: Tuple of 8 tuples of 4 move names corresponding to `[8, 4]`.
    """

    field_tensor: Any
    roster_tensor: Any
    moves_tensor: Any
    backend: str
    device: Any
    slot_species: Tuple[str, ...] = ()
    slot_move_names: Tuple[Tuple[str, ...], ...] = ()


@dataclass
class SideActionMaskResult:
    """Output of the 26x26 Matrix Action Pruner for `trainer_1` or `trainer_2`.

    Attributes:
        trainer_id: 'trainer_1' or 'trainer_2'.
        slot_a_valid_mask: 1D tensor `[26]` in `{0.0, 1.0}` for Active Slot A.
        slot_b_valid_mask: 1D tensor `[26]` in `{0.0, 1.0}` for Active Slot B.
        slot_a_prior_vec: 1D tensor `[26]` soft risk-reward prior scale for Slot A.
        slot_b_prior_vec: 1D tensor `[26]` soft risk-reward prior scale for Slot B.
        joint_valid_mask: 2D matrix `[26, 26]` in `{0.0, 1.0}` after cross-slot collision masks
                          (Simultaneous Double-Mega Lock + Simultaneous Bench Switch Crash).
        joint_prior_mat: 2D matrix `[26, 26]` = `(slot_a_prior[:, None] * slot_b_prior[None, :]) * joint_valid_mask`.
        valid_coords: 2D integer tensor `[N_valid, 2]` of surviving `(choice_a, choice_b)` coordinates.
    """

    trainer_id: str
    slot_a_valid_mask: Any
    slot_b_valid_mask: Any
    slot_a_prior_vec: Any
    slot_b_prior_vec: Any
    joint_valid_mask: Any
    joint_prior_mat: Any
    valid_coords: Any

    @property
    def num_valid_actions(self) -> int:
        """Return count `N_valid` of legal joint actions out of 676."""
        return int(self.valid_coords.shape[0])


# =============================================================================
# 4. PROGRAMMATIC SHOWDOWN-TO-TENSOR COMPILER (IN-MEMORY DUCKDB BACKED)
# =============================================================================

class ShowdownTensorCompiler:
    """Programmatically compiles moves, Pokémon slots, and `TurnState` into tensors via DuckDB."""

    def __init__(
        self,
        tables: Optional[BilinearLookupTables] = None,
        registry: Optional[VGCDataRegistry] = None,
        repo: Optional[Any] = None,
        device: Any = None,
        backend: Optional[str] = None,
    ) -> None:
        self.tables: BilinearLookupTables = tables or build_bilinear_lookup_tables(device=device)
        self.backend: str = backend or self.tables.backend
        self.device: Any = self.tables.device
        self._pinned_registry: Optional[VGCDataRegistry] = registry
        self.repo: Optional[Any] = repo
        self._sync_lock = threading.RLock()
        self._loaded_regulation: str = ""

        # Index all Showdown move rows and Mega Stones from in-memory DuckDB
        self._moves_by_id: Dict[str, Dict[str, Any]] = {}
        self._move_vector_cache: Dict[str, np.ndarray] = {}
        self._mega_stones_lower: set[str] = set()
        self._ensure_regulation_synced()

    @property
    def registry(self) -> VGCDataRegistry:
        """Return pinned or active-regulation `VGCDataRegistry`."""
        return self._pinned_registry or get_registry()

    def _ensure_regulation_synced(self) -> None:
        """Reload DuckDB move/Mega Stone caches if active regulation switched."""
        reg = self.registry
        reg_key = str(getattr(reg, "regulation", "reg_mc"))
        if reg_key == self._loaded_regulation:
            return
        with self._sync_lock:
            reg = self.registry
            reg_key = str(getattr(reg, "regulation", "reg_mc"))
            if reg_key == self._loaded_regulation:
                return
            self._moves_by_id.clear()
            self._move_vector_cache.clear()
            self._mega_stones_lower.clear()
            self._load_duckdb_moves()
            self._load_duckdb_mega_stones()
            self._loaded_regulation = reg_key

    def _load_duckdb_mega_stones(self) -> None:
        """Load legal Mega Stone names directly from DuckDB `pokedex` view (`requiredItem`)."""
        rows = self.registry.query(
            "SELECT DISTINCT requiredItem FROM pokedex WHERE requiredItem IS NOT NULL;"
        )
        for r in rows:
            req = str(r.get("requiredItem") or "").strip()
            if req and req.lower() != "null":
                self._mega_stones_lower.add(req.lower())
                self._mega_stones_lower.add(_to_id(req))

    def _is_mega_stone(self, item_raw: str) -> bool:
        """Return True if `item_raw` is a legal Mega Stone in DuckDB."""
        if not item_raw:
            return False
        self._ensure_regulation_synced()
        low = item_raw.strip().lower()
        return low in self._mega_stones_lower or _to_id(low) in self._mega_stones_lower

    def _load_duckdb_moves(self) -> None:
        """Load all move definitions from the in-memory DuckDB `moves` view."""
        rows = self.registry.query("SELECT * FROM moves;")
        for r in rows:
            m_id = _to_id(r.get("id") or r.get("name") or "")
            m_name = _to_id(r.get("name") or "")
            if m_id:
                self._moves_by_id[m_id] = dict(r)
            if m_name and m_name not in self._moves_by_id:
                self._moves_by_id[m_name] = dict(r)

    # -------------------------------------------------------------------------
    # Programmatic On-The-Fly Move Vector Compilation (`[56]` floats)
    # -------------------------------------------------------------------------

    def compile_move_vector(self, move_spec: Any) -> np.ndarray:
        """Compile any move name, `CompiledMove`, or dict into a 56-float `MoveIdx` vector on the fly.

        Queries Showdown's `moves` view in DuckDB and translates its structured
        fields (`basePower`, `accuracy`, `priority`, `type`, `category`, `target`,
        `flags`, `boosts`, `self`, `secondary`, `secondaries`, `status`,
        `volatileStatus`, `sideCondition`, `pseudoWeather`, `weather`, `terrain`,
        `selfSwitch`, `forceSwitch`, `drain`, `recoil`, `heal`, `critRatio`,
        `willCrit`, `stallingMove`, `multihit`, `overrideOffensiveStat`,
        `overrideDefensiveStat`) into the 56-channel `MoveIdx` representation.
        """
        self._ensure_regulation_synced()
        if isinstance(move_spec, CompiledMove):
            move_name = move_spec.name
            overrides: Dict[str, Any] = {}
        elif isinstance(move_spec, dict):
            move_name = str(move_spec.get("name") or move_spec.get("id") or "")
            overrides = move_spec
        elif isinstance(move_spec, str):
            move_name = move_spec
            overrides = {}
        else:
            move_name = ""
            overrides = {}

        move_id = _to_id(move_name)
        if not overrides and move_id in self._move_vector_cache:
            return self._move_vector_cache[move_id].copy()

        raw_row = self._moves_by_id.get(move_id)
        if raw_row is None and move_name:
            queried = self.registry.get_move(move_name)
            if queried:
                raw_row = dict(queried)
                self._moves_by_id[move_id] = raw_row

        row = dict(raw_row) if raw_row else {"id": move_id, "name": move_name}
        vec = self._compile_move_row_to_vector(row, overrides=overrides)

        if not overrides and move_id:
            self._move_vector_cache[move_id] = vec.copy()
        return vec

    def compile_all_showdown_moves(self) -> Dict[str, np.ndarray]:
        """Programmatically compile all Showdown moves in DuckDB into `MOVE_DIM`-float vectors."""
        self._ensure_regulation_synced()
        result: Dict[str, np.ndarray] = {}
        for m_id, row in self._moves_by_id.items():
            canonical_name = str(row.get("name") or m_id)
            result[canonical_name] = self.compile_move_vector(canonical_name)
        return result

    def _compile_move_row_to_vector(
        self,
        row: Dict[str, Any],
        overrides: Optional[Dict[str, Any]] = None,
    ) -> np.ndarray:
        """Programmatically construct the 56-float `MoveIdx` vector from a DuckDB `moves` row."""
        vec = np.zeros((MOVE_DIM,), dtype=np.float32)
        ovr = overrides or {}
        move_id = _to_id(row.get("id") or row.get("name") or "")

        # 1. Base Power (0)
        raw_bp = ovr.get("bp", ovr.get("basePower", row.get("basePower", 0)))
        bp_val = float(raw_bp or 0.0)
        if bp_val == 0.0 and move_id in VARIABLE_BP_DEFAULTS:
            bp_val = VARIABLE_BP_DEFAULTS[move_id]
        vec[MoveIdx.BASE_POWER] = bp_val

        # 2. Accuracy (1): 1.01 for `accuracy: true` (never-miss), else [0.0, 1.0]
        if "acc" in ovr:
            acc_val = float(ovr["acc"])
        else:
            raw_acc = _parse_structured_field(row.get("accuracy"))
            if raw_acc is True or str(raw_acc).lower() == "true":
                acc_val = 1.01
            else:
                try:
                    num_acc = float(raw_acc)
                    acc_val = num_acc / 100.0 if num_acc > 1.0 else num_acc
                except (TypeError, ValueError):
                    acc_val = 1.0
        vec[MoveIdx.ACCURACY] = acc_val

        # 3. Priority (2)
        raw_prio = ovr.get("prio", ovr.get("priority", row.get("priority", 0)))
        vec[MoveIdx.PRIORITY] = float(raw_prio or 0.0)

        # 4. Target Type (3)
        if "target" in ovr and isinstance(ovr["target"], (int, float, TargetType)):
            target_enum = TargetType(int(ovr["target"]))
        else:
            raw_target = str(ovr.get("target", row.get("target") or "normal"))
            target_enum = self._map_showdown_target(raw_target)
        vec[MoveIdx.TARGET_TYPE] = float(target_enum)

        # 5. Crit Stage (4): `willCrit: true` -> 3.0 (100% crit), `critRatio: N` -> N - 1
        will_crit = _parse_structured_field(row.get("willCrit"))
        if "crit_stage" in ovr:
            vec[MoveIdx.CRIT_STAGE] = float(ovr["crit_stage"])
        elif will_crit is True:
            vec[MoveIdx.CRIT_STAGE] = 3.0
        elif row.get("critRatio") is not None:
            try:
                vec[MoveIdx.CRIT_STAGE] = max(0.0, float(int(row["critRatio"]) - 1))
            except (TypeError, ValueError):
                vec[MoveIdx.CRIT_STAGE] = 0.0

        # 6. Move Type One-Hot (5..22)
        t_name = str(ovr.get("type", row.get("type") or "Normal")).lower()
        t_idx = TYPE_TO_IDX.get(t_name, 0)
        vec[MoveIdx.TYPE_START + t_idx] = 1.0

        # 7. Move Category One-Hot (23..25)
        c_name = str(ovr.get("cat", ovr.get("category", row.get("category") or "Status"))).lower()
        c_idx = CATEGORY_TO_IDX.get(c_name, 2)
        vec[MoveIdx.CAT_START + c_idx] = 1.0

        # Parse structured nested objects from DuckDB row
        flags_obj = _parse_structured_field(row.get("flags"))
        flags: Dict[str, Any] = flags_obj if isinstance(flags_obj, dict) else {}

        boosts_obj = _parse_structured_field(row.get("boosts"))
        primary_boosts: Dict[str, Any] = boosts_obj if isinstance(boosts_obj, dict) else {}

        self_obj = _parse_structured_field(row.get("self"))
        self_dict: Dict[str, Any] = self_obj if isinstance(self_obj, dict) else {}

        self_boost_obj = _parse_structured_field(row.get("selfBoost"))
        self_boost_dict: Dict[str, Any] = self_boost_obj if isinstance(self_boost_obj, dict) else {}

        sec_obj = _parse_structured_field(row.get("secondary"))
        secondary: Dict[str, Any] = sec_obj if isinstance(sec_obj, dict) else {}

        secs_obj = _parse_structured_field(row.get("secondaries"))
        secondaries_list: List[Dict[str, Any]] = (
            [s for s in secs_obj if isinstance(s, dict)]
            if isinstance(secs_obj, list)
            else ([] if not secondary else [secondary])
        )

        # 8. Stat Stage Deltas (26..34)
        stat_deltas: Dict[str, float] = {}
        stat_chance: float = 0.0
        stat_self: float = 0.0

        if "stat_deltas" in ovr and isinstance(ovr["stat_deltas"], dict):
            stat_deltas = {str(k): float(v) for k, v in ovr["stat_deltas"].items()}
            stat_chance = float(ovr.get("stat_chance", 1.0))
            stat_self = float(ovr.get("stat_self", 0.0))
        elif primary_boosts:
            stat_deltas = self._extract_stat_deltas_dict(primary_boosts)
            stat_chance = 1.0
            raw_t = str(row.get("target") or "normal")
            stat_self = 1.0 if raw_t in ("self", "allySide", "allyTeam", "allies") else 0.0
        elif isinstance(self_dict.get("boosts"), dict):
            stat_deltas = self._extract_stat_deltas_dict(self_dict["boosts"])
            stat_chance = 1.0
            stat_self = 1.0
        elif isinstance(self_boost_dict.get("boosts"), dict):
            stat_deltas = self._extract_stat_deltas_dict(self_boost_dict["boosts"])
            stat_chance = 1.0
            stat_self = 1.0
        elif move_id in ONHIT_CALLBACK_BOOSTS:
            cb_boosts, cb_self = ONHIT_CALLBACK_BOOSTS[move_id]
            stat_deltas = dict(cb_boosts)
            stat_chance = 1.0
            stat_self = cb_self
        else:
            for sec_item in secondaries_list:
                if isinstance(sec_item.get("boosts"), dict):
                    stat_deltas = self._extract_stat_deltas_dict(sec_item["boosts"])
                    stat_chance = float(sec_item.get("chance", 100)) / 100.0
                    stat_self = 0.0
                    break
                sec_self = _parse_structured_field(sec_item.get("self"))
                if isinstance(sec_self, dict) and isinstance(sec_self.get("boosts"), dict):
                    stat_deltas = self._extract_stat_deltas_dict(sec_self["boosts"])
                    stat_chance = float(sec_item.get("chance", 100)) / 100.0
                    stat_self = 1.0
                    break

        stat_keys = ("atk", "def", "spa", "spd", "spe", "acc", "eva")
        for s_i, s_k in enumerate(stat_keys):
            if s_k in stat_deltas:
                vec[MoveIdx.STAT_DELTA_START + s_i] = float(stat_deltas[s_k])
        vec[MoveIdx.STAT_DELTA_CHANCE] = stat_chance
        vec[MoveIdx.STAT_DELTA_SELF] = stat_self

        # 9. Status Infliction One-Hot (35..42)
        sec_status_name = "healthy"
        sec_status_chance = 0.0

        if "sec_status" in ovr:
            sec_status_name = str(ovr["sec_status"]).lower()
            sec_status_chance = float(ovr.get("sec_chance", 1.0))
        elif row.get("status"):
            sec_status_name = str(row["status"]).lower()
            sec_status_chance = 1.0
        else:
            for sec_item in secondaries_list:
                if sec_item.get("status"):
                    sec_status_name = str(sec_item["status"]).lower()
                    sec_status_chance = float(sec_item.get("chance", 100)) / 100.0
                    break

        st_idx = STATUS_TO_IDX.get(sec_status_name, 0)
        vec[MoveIdx.SEC_STATUS_START + st_idx] = 1.0
        vec[MoveIdx.SEC_STATUS_CHANCE] = sec_status_chance

        # 10. Recoil, Drain & Direct Heal (43)
        recoil_pct = 0.0
        if "recoil_pct" in ovr:
            recoil_pct = float(ovr["recoil_pct"])
        else:
            recoil_arr = _parse_structured_field(row.get("recoil"))
            drain_arr = _parse_structured_field(row.get("drain"))
            heal_arr = _parse_structured_field(row.get("heal"))
            if (
                isinstance(recoil_arr, (list, tuple))
                and len(recoil_arr) == 2
                and float(recoil_arr[1]) > 0
            ):
                recoil_pct = round(float(recoil_arr[0]) / float(recoil_arr[1]), 4)
            elif row.get("mindBlownRecoil") or move_id in ("mindblown", "steelbeam", "chloroblast"):
                recoil_pct = 0.50
            elif (
                isinstance(drain_arr, (list, tuple))
                and len(drain_arr) == 2
                and float(drain_arr[1]) > 0
            ):
                recoil_pct = -round(float(drain_arr[0]) / float(drain_arr[1]), 4)
            elif (
                isinstance(heal_arr, (list, tuple))
                and len(heal_arr) == 2
                and float(heal_arr[1]) > 0
            ):
                recoil_pct = -round(float(heal_arr[0]) / float(heal_arr[1]), 4)
            elif move_id in ("synthesis", "morningsun", "moonlight"):
                # Base Clear-weather recovery (50%); dynamically scaled in attack_cascade (2/3 Sun, 1/4 Rain/Sand/Snow)
                recoil_pct = -0.50
        vec[MoveIdx.RECOIL_PCT] = recoil_pct

        # 11. Flinch Chance (44)
        flinch_chance = 0.0
        if "flinch_chance" in ovr:
            flinch_chance = float(ovr["flinch_chance"])
        else:
            for sec_item in secondaries_list:
                if str(sec_item.get("volatileStatus") or "").lower() == "flinch":
                    flinch_chance = float(sec_item.get("chance", 100)) / 100.0
                    break
        vec[MoveIdx.FLINCH_CHANCE] = flinch_chance

        # 12. Protect Type (45): 1.0 Standard Protect, 2.0 Wide Guard, 3.0 Quick Guard
        side_cond = str(row.get("sideCondition") or "").lower()
        vol_status = str(row.get("volatileStatus") or "").lower()
        stalling = _parse_structured_field(row.get("stallingMove"))
        if "protect_type" in ovr:
            vec[MoveIdx.PROTECT_TYPE] = float(ovr["protect_type"])
        elif move_id == "wideguard" or side_cond == "wideguard":
            vec[MoveIdx.PROTECT_TYPE] = 2.0
        elif move_id == "quickguard" or side_cond == "quickguard":
            vec[MoveIdx.PROTECT_TYPE] = 3.0
        elif stalling is True or vol_status in (
            "protect",
            "detect",
            "spikyshield",
            "kingsshield",
            "banefulbunker",
            "endure",
        ):
            vec[MoveIdx.PROTECT_TYPE] = 1.0

        # 13. Switch Mode (46): 1.0 Self-Pivot, 2.0 Forced Foe Switch
        self_switch = _parse_structured_field(row.get("selfSwitch"))
        force_switch = _parse_structured_field(row.get("forceSwitch"))
        if "switch_mode" in ovr:
            vec[MoveIdx.SWITCH_MODE] = float(ovr["switch_mode"])
        elif self_switch is True or (isinstance(self_switch, str) and self_switch):
            vec[MoveIdx.SWITCH_MODE] = 1.0
        elif force_switch is True or (isinstance(force_switch, str) and force_switch):
            vec[MoveIdx.SWITCH_MODE] = 2.0

        # 14. Field Op ID (47)
        if "field_op" in ovr:
            vec[MoveIdx.FIELD_OP_ID] = float(ovr["field_op"])
        else:
            vec[MoveIdx.FIELD_OP_ID] = float(
                self._resolve_field_op_id(
                    move_id=move_id,
                    weather=str(row.get("weather") or "").lower(),
                    terrain=str(row.get("terrain") or "").lower(),
                    side_cond=side_cond,
                    pseudo_weather=str(row.get("pseudoWeather") or "").lower(),
                    vol_status=vol_status,
                    flags=flags,
                    breaks_protect=bool(row.get("breaksProtect")),
                )
            )

        # 15. First Turn Only (48), Sound Move (49), Weather Sure-Hit (50), Grassy Priority Boost (51)
        vec[MoveIdx.FIRST_TURN_ONLY] = float(
            ovr.get(
                "first_turn_only",
                1.0 if move_id in ("fakeout", "firstimpression") else 0.0,
            )
        )
        is_sound = 1.0 if flags.get("sound") else 0.0
        vec[MoveIdx.IS_SOUND_MOVE] = float(ovr.get("is_sound", is_sound))

        weather_op = 0.0
        if move_id in ("thunder", "hurricane"):
            weather_op = 2.0  # Rain sure-hit / Sun 50% accuracy
        elif move_id == "blizzard":
            weather_op = 4.0  # Snow sure-hit
        elif move_id in ("synthesis", "morningsun", "moonlight"):
            weather_op = 5.0  # Weather-scaling recovery (2/3 Sun, 1/2 Clear, 1/4 Rain/Sand/Snow)
        elif move_id == "weatherball":
            weather_op = 1.0  # Weather Ball adaptive
        elif flags.get("charge"):
            if move_id in ("solarbeam", "solarblade"):
                weather_op = 10.0  # Skips charge in Sun
            elif move_id == "electroshot":
                weather_op = 20.0  # Skips charge in Rain
            else:
                weather_op = 30.0  # General 2-turn move (charges on Turn 1)
        vec[MoveIdx.WEATHER_SURE_HIT] = float(ovr.get("weather_sure_hit", weather_op))

        vec[MoveIdx.GRASSY_PRIO_BOOST] = float(
            ovr.get("grassy_prio_boost", 1.0 if move_id == "grassyglide" else 0.0)
        )

        # 16. Expected Multi-Hit Count (52)
        multihit_val = _parse_structured_field(row.get("multihit"))
        expected_hits = 1.0
        if isinstance(multihit_val, int):
            expected_hits = float(multihit_val)
        elif isinstance(multihit_val, (list, tuple)) and len(multihit_val) == 2:
            lo, hi = int(multihit_val[0]), int(multihit_val[1])
            if lo == 2 and hi == 5:
                expected_hits = 3.1  # Exact cartridge EV: 0.35*2 + 0.35*3 + 0.15*4 + 0.15*5
            else:
                expected_hits = 0.5 * (lo + hi)
        elif move_id == "beatup":
            expected_hits = 4.0
        elif move_id == "populationbomb":
            expected_hits = 10.0
        vec[MoveIdx.EXPECTED_HITS] = float(ovr.get("expected_hits", expected_hits))

        # 17. Offensive & Defensive Stat Overrides (53, 54) & Bypass Substitute (55)
        off_stat = str(row.get("overrideOffensiveStat") or "").lower()
        off_pkm = str(row.get("overrideOffensivePokemon") or "").lower()
        if off_stat == "def" or move_id == "bodypress":
            vec[MoveIdx.OVERRIDE_OFF_STAT] = float(OverrideOffStat.USER_DEF)
        elif off_pkm == "target" or move_id == "foulplay":
            vec[MoveIdx.OVERRIDE_OFF_STAT] = float(OverrideOffStat.TARGET_ATK)
        else:
            vec[MoveIdx.OVERRIDE_OFF_STAT] = float(OverrideOffStat.STANDARD)

        def_stat = str(row.get("overrideDefensiveStat") or "").lower()
        if def_stat == "def" or move_id in ("psyshock", "psystrike", "secretsword"):
            vec[MoveIdx.OVERRIDE_DEF_STAT] = float(OverrideDefStat.TARGET_DEF)
        else:
            vec[MoveIdx.OVERRIDE_DEF_STAT] = float(OverrideDefStat.STANDARD)

        vec[MoveIdx.BYPASS_SUB] = 1.0 if (flags.get("bypasssub") or is_sound > 0.5) else 0.0
        vec[MoveIdx.IS_CONTACT] = float(ovr.get("is_contact", 1.0 if flags.get("contact") else 0.0))
        vec[MoveIdx.IS_SLICING] = float(ovr.get("is_slicing", 1.0 if flags.get("slicing") else 0.0))
        vec[MoveIdx.IS_PUNCH] = float(ovr.get("is_punch", 1.0 if flags.get("punch") else 0.0))
        vec[MoveIdx.IS_RECHARGE_MOVE] = float(ovr.get("is_recharge", 1.0 if flags.get("recharge") else 0.0))

        return vec

    @staticmethod
    def _map_showdown_target(raw_target: str) -> TargetType:
        """Map Showdown's `target` string to the canonical `TargetType` enum."""
        t = raw_target.strip()
        if t in ("normal", "any", "adjacentFoe", "randomNormal"):
            return TargetType.SINGLE_FOE
        if t == "allAdjacentFoes":
            return TargetType.ALL_ADJACENT_FOES
        if t == "allAdjacent":
            return TargetType.ALL_ADJACENT
        if t == "self":
            return TargetType.SELF
        if t in ("adjacentAlly", "adjacentAllyOrSelf"):
            return TargetType.ALLY
        if t in ("allySide", "allyTeam", "allies", "foeSide"):
            return TargetType.ALLY_SIDE
        return TargetType.GLOBAL_FIELD

    @staticmethod
    def _extract_stat_deltas_dict(boosts_dict: Dict[str, Any]) -> Dict[str, float]:
        """Normalize Showdown boost keys (`accuracy` -> `acc`, `evasion` -> `eva`)."""
        out: Dict[str, float] = {}
        key_map = {
            "atk": "atk",
            "def": "def",
            "spa": "spa",
            "spd": "spd",
            "spe": "spe",
            "accuracy": "acc",
            "acc": "acc",
            "evasion": "eva",
            "eva": "eva",
        }
        for k, v in boosts_dict.items():
            mapped = key_map.get(str(k).lower())
            if mapped and v is not None:
                try:
                    out[mapped] = float(v)
                except (TypeError, ValueError):
                    pass
        return out

    @staticmethod
    def _resolve_field_op_id(
        move_id: str,
        weather: str,
        terrain: str,
        side_cond: str,
        pseudo_weather: str,
        vol_status: str,
        flags: Optional[Dict[str, Any]] = None,
        breaks_protect: bool = False,
    ) -> FieldOpID:
        """Resolve `FieldOpID` programmatically from Showdown move attributes."""
        if move_id == "fakeout":
            return FieldOpID.FAKE_OUT
        if move_id == "feint":
            return FieldOpID.FEINT
        if move_id == "psychicfangs":
            return FieldOpID.BREAK_SCREENS_BITE
        if move_id in ("brickbreak", "ragingbull"):
            return FieldOpID.BREAK_SCREENS
        if move_id == "suckerpunch":
            return FieldOpID.SUCKER_PUNCH
        if move_id == "upperhand":
            return FieldOpID.UPPER_HAND
        if move_id == "taunt" or vol_status == "taunt":
            return FieldOpID.TAUNT
        if move_id == "expandingforce":
            return FieldOpID.EXPANDING_FORCE
        if move_id == "knockoff":
            return FieldOpID.KNOCK_OFF
        if move_id == "freezedry":
            return FieldOpID.FREEZE_DRY
        if move_id == "direclaw":
            return FieldOpID.DIRE_CLAW
        if side_cond == "toxicspikes" or move_id == "toxicspikes":
            return FieldOpID.TOXIC_SPIKES
        if move_id in ("mortalspin", "rapidspin"):
            return FieldOpID.HAZARD_CLEAR
        if move_id in ("stompingtantrum", "temperflare"):
            return FieldOpID.STOMPING_TANTRUM
        if move_id == "throatchop":
            return FieldOpID.THROAT_CHOP
        if move_id == "glaiverush":
            return FieldOpID.GLAIVE_RUSH
        if move_id == "orderup":
            return FieldOpID.ORDER_UP
        if move_id in ("eruption", "waterspout", "dragonenergy"):
            return FieldOpID.HP_SCALED_POWER
        if move_id == "charge":
            return FieldOpID.CHARGE
        if move_id in ("phantomforce", "shadowforce", "fly", "dig", "bounce", "dive"):
            return FieldOpID.PHANTOM_FORCE
        if breaks_protect:
            return FieldOpID.FEINT
        if vol_status in ("followme", "ragepowder") or move_id in ("followme", "ragepowder"):
            return FieldOpID.FOLLOW_ME
        if vol_status == "helpinghand" or move_id == "helpinghand":
            return FieldOpID.HELPING_HAND
        if side_cond == "reflect" or move_id == "reflect":
            return FieldOpID.REFLECT
        if side_cond == "lightscreen" or move_id == "lightscreen":
            return FieldOpID.LIGHT_SCREEN
        if side_cond == "auroraveil" or move_id == "auroraveil":
            return FieldOpID.AURORA_VEIL
        if side_cond == "tailwind" or move_id == "tailwind":
            return FieldOpID.TAILWIND
        if pseudo_weather == "trickroom" or move_id == "trickroom":
            return FieldOpID.TRICK_ROOM
        if pseudo_weather == "gravity" or move_id == "gravity":
            return FieldOpID.GRAVITY
        if move_id in ("haze", "clearsmog"):
            return FieldOpID.HAZE
        if move_id == "encore" or vol_status == "encore":
            return FieldOpID.ENCORE
        if move_id == "disable" or vol_status == "disable":
            return FieldOpID.DISABLE
        if move_id == "leechseed" or vol_status == "leechseed":
            return FieldOpID.LEECH_SEED
        if move_id == "saltcure":
            return FieldOpID.SALT_CURE
        if move_id == "yawn" or vol_status == "yawn":
            return FieldOpID.YAWN
        if move_id == "perishsong":
            return FieldOpID.PERISH_SONG
        if move_id in ("explosion", "selfdestruct", "mistyexplosion"):
            return FieldOpID.EXPLOSION
        if weather in ("sunnyday", "sun", "desolateland"):
            return FieldOpID.SET_SUN
        if weather in ("raindance", "rain", "primordialsea"):
            return FieldOpID.SET_RAIN
        if weather in ("sandstorm", "sand"):
            return FieldOpID.SET_SAND
        if weather in ("snow", "snowscape", "chillyreception") or move_id in ("snowscape", "chillyreception"):
            return FieldOpID.SET_SNOW
        if terrain in ("electricterrain", "electric"):
            return FieldOpID.SET_ELECTRIC_TERRAIN
        if terrain in ("grassyterrain", "grassy"):
            return FieldOpID.SET_GRASSY_TERRAIN
        if terrain in ("psychicterrain", "psychic"):
            return FieldOpID.SET_PSYCHIC_TERRAIN
        if terrain in ("mistyterrain", "misty"):
            return FieldOpID.SET_MISTY_TERRAIN
        if flags:
            is_pulse = bool(flags.get("pulse"))
            is_bullet = bool(flags.get("bullet"))
            is_bite = bool(flags.get("bite"))
            if is_pulse and is_bullet:
                return FieldOpID.FLAG_PULSE_BULLET
            if is_pulse:
                return FieldOpID.FLAG_PULSE
            if is_bite:
                return FieldOpID.FLAG_BITE
            if is_bullet:
                return FieldOpID.FLAG_BULLET
        return FieldOpID.NONE

    # -------------------------------------------------------------------------
    # Compilation from `TurnState` (`trainer_1` and `trainer_2`)
    # -------------------------------------------------------------------------

    def compile_turn_state(self, turn_state: TurnState) -> CompiledBattleState:
        """Compile a `TurnState` (`trainer_1` vs `trainer_2`) directly into `[24]`, `[8, 87]`, and `[8, 4, 59]` tensors."""
        self._ensure_regulation_synced()
        f_np = np.zeros((FIELD_DIM,), dtype=np.float32)

        # Weather & Terrain One-Hot
        w_key = str(turn_state.field.weather or "clear").lower()
        w_idx = WEATHER_TO_IDX.get(w_key, 0)
        f_np[FieldIdx.WEATHER_START + w_idx] = 1.0
        f_np[FieldIdx.WEATHER_TURNS] = 5.0 if w_idx > 0 else 0.0

        t_key = str(turn_state.field.terrain or "none").lower()
        t_idx = TERRAIN_TO_IDX.get(t_key, 0)
        f_np[FieldIdx.TERRAIN_START + t_idx] = 1.0
        f_np[FieldIdx.TERRAIN_TURNS] = 5.0 if t_idx > 0 else 0.0

        f_np[FieldIdx.TRICK_ROOM_TURNS] = 4.0 if turn_state.field.trick_room_active else 0.0
        f_np[FieldIdx.GRAVITY_TURNS] = 0.0

        # trainer_1 side conditions
        t1 = turn_state.trainer_1
        f_np[FieldIdx.TRAINER_1_TAILWIND_TURNS] = (
            float(t1.tailwind_turns or 4.0) if t1.tailwind_active else 0.0
        )
        f_np[FieldIdx.TRAINER_1_REFLECT_TURNS] = 5.0 if t1.reflect_active else 0.0
        f_np[FieldIdx.TRAINER_1_LIGHT_SCREEN_TURNS] = 5.0 if t1.light_screen_active else 0.0
        f_np[FieldIdx.TRAINER_1_AURORA_VEIL_TURNS] = 5.0 if t1.aurora_veil_active else 0.0
        f_np[FieldIdx.TRAINER_1_MEGA_USED] = 1.0 if t1.mega_used else 0.0

        # trainer_2 side conditions
        t2 = turn_state.trainer_2
        f_np[FieldIdx.TRAINER_2_TAILWIND_TURNS] = (
            float(t2.tailwind_turns or 4.0) if t2.tailwind_active else 0.0
        )
        f_np[FieldIdx.TRAINER_2_REFLECT_TURNS] = 5.0 if t2.reflect_active else 0.0
        f_np[FieldIdx.TRAINER_2_LIGHT_SCREEN_TURNS] = 5.0 if t2.light_screen_active else 0.0
        f_np[FieldIdx.TRAINER_2_AURORA_VEIL_TURNS] = 5.0 if t2.aurora_veil_active else 0.0
        f_np[FieldIdx.TRAINER_2_MEGA_USED] = 1.0 if t2.mega_used else 0.0

        # Assemble 8 slots: [trainer_1 A, trainer_1 B, trainer_1 Bench1, trainer_1 Bench2,
        #                    trainer_2 A, trainer_2 B, trainer_2 Bench1, trainer_2 Bench2]
        ordered_mons: List[Optional[CompiledPokemonState]] = [
            t1.active_slots[0],
            t1.active_slots[1],
            t1.bench_slots[0] if len(t1.bench_slots) > 0 else None,
            t1.bench_slots[1] if len(t1.bench_slots) > 1 else None,
            t2.active_slots[0],
            t2.active_slots[1],
            t2.bench_slots[0] if len(t2.bench_slots) > 0 else None,
            t2.bench_slots[1] if len(t2.bench_slots) > 1 else None,
        ]

        p_np = np.zeros((ROSTER_SLOTS, MON_DIM), dtype=np.float32)
        m_np = np.zeros((ROSTER_SLOTS, MOVES_PER_MON, MOVE_DIM), dtype=np.float32)
        slot_species_list: List[str] = []
        slot_moves_list: List[Tuple[str, ...]] = []

        for s_idx, mon in enumerate(ordered_mons):
            p_np[s_idx], m_np[s_idx], sp_name, mv_names = self.compile_pokemon_from_state(mon)
            slot_species_list.append(sp_name)
            slot_moves_list.append(mv_names)

        if self.backend == "torch" and torch is not None:
            return CompiledBattleState(
                field_tensor=torch.from_numpy(f_np).to(self.device),
                roster_tensor=torch.from_numpy(p_np).to(self.device),
                moves_tensor=torch.from_numpy(m_np).to(self.device),
                backend="torch",
                device=self.device,
                slot_species=tuple(slot_species_list),
                slot_move_names=tuple(slot_moves_list),
            )

        return CompiledBattleState(
            field_tensor=f_np,
            roster_tensor=p_np,
            moves_tensor=m_np,
            backend="numpy",
            device="cpu",
            slot_species=tuple(slot_species_list),
            slot_move_names=tuple(slot_moves_list),
        )

    def compile_pokemon_from_state(
        self,
        mon: Optional[CompiledPokemonState],
    ) -> Tuple[np.ndarray, np.ndarray, str, Tuple[str, ...]]:
        """Compile a `CompiledPokemonState` into its 87-float `MonIdx` vector and `[4, 59]` `MoveIdx` matrix."""
        self._ensure_regulation_synced()
        p_vec = np.zeros((MON_DIM,), dtype=np.float32)
        m_mat = np.zeros((MOVES_PER_MON, MOVE_DIM), dtype=np.float32)

        if mon is None or mon.fainted or mon.current_hp <= 0:
            p_vec[MonIdx.STATUS_HEALTHY] = 1.0
            p_vec[MonIdx.TYPE1_START] = 1.0
            p_vec[MonIdx.HELPING_HAND_MULT] = 1.0
            p_vec[MonIdx.CHOICE_LOCKED_MOVE] = -1.0
            p_vec[MonIdx.LAST_MOVE_IDX] = -1.0
            p_vec[MonIdx.MEGA_TYPE1] = -1.0
            p_vec[MonIdx.MEGA_TYPE2] = -1.0
            p_vec[MonIdx.ITEM_BOOST_TYPE] = -1.0
            return p_vec, m_mat, (mon.species if mon else "None"), ("Protect",) * 4

        p_vec[MonIdx.HP_CUR] = float(mon.current_hp)
        p_vec[MonIdx.HP_MAX] = float(max(1, mon.max_hp))
        p_vec[MonIdx.ALIVE_FLAG] = 1.0

        p_vec[MonIdx.STAT_ATK] = float(mon.level_50_stats.get("atk", 100))
        p_vec[MonIdx.STAT_DEF] = float(mon.level_50_stats.get("def", 100))
        p_vec[MonIdx.STAT_SPA] = float(mon.level_50_stats.get("spa", 100))
        p_vec[MonIdx.STAT_SPD] = float(mon.level_50_stats.get("spd", 100))
        p_vec[MonIdx.STAT_SPE] = float(mon.level_50_stats.get("spe", 100))

        boost_map = {
            "atk": mon.boosts.get("atk", 0),
            "def": mon.boosts.get("def", 0),
            "spa": mon.boosts.get("spa", 0),
            "spd": mon.boosts.get("spd", 0),
            "spe": mon.boosts.get("spe", 0),
            "acc": mon.boosts.get("accuracy", mon.boosts.get("acc", 0)),
            "eva": mon.boosts.get("evasion", mon.boosts.get("eva", 0)),
        }
        for b_i, b_k in enumerate(("atk", "def", "spa", "spd", "spe", "acc", "eva")):
            p_vec[MonIdx.BOOST_START + b_i] = float(boost_map[b_k])

        st_idx = STATUS_TO_IDX.get(str(mon.status or "healthy").lower(), 0)
        p_vec[MonIdx.STATUS_START + st_idx] = 1.0

        types = mon.types or ("Normal",)
        t1_idx = TYPE_TO_IDX.get(str(types[0]).lower(), 0)
        p_vec[MonIdx.TYPE1_START + t1_idx] = 1.0
        if len(types) >= 2 and str(types[1]).lower() != str(types[0]).lower():
            t2_idx = TYPE_TO_IDX.get(str(types[1]).lower(), 0)
            p_vec[MonIdx.TYPE2_START + t2_idx] = 1.0

        # Volatiles: note that in MonIdx, ACTIVE_TURNS == 0.0 represents Turn 1 on the field
        # (Whereas in CompiledPokemonState, active_turns == 1 represents Turn 1 on the field)
        p_vec[MonIdx.PROTECT_ACTIVE] = 0.0
        p_vec[MonIdx.PROTECT_COUNTER] = 1.0 if mon.used_protect_last_turn else 0.0
        p_vec[MonIdx.FLINCHED] = 0.0
        p_vec[MonIdx.ACTIVE_TURNS] = float(max(0, mon.active_turns - 1))
        p_vec[MonIdx.TAUNT_TURNS] = float(mon.taunt_turns)
        p_vec[MonIdx.ENCORE_TURNS] = 1.0 if mon.encore_move else 0.0
        p_vec[MonIdx.SUBSTITUTE_HP] = 0.0
        p_vec[MonIdx.HELPING_HAND_MULT] = 1.0
        p_vec[MonIdx.MUST_RECHARGE] = 1.0 if getattr(mon, "must_recharge", False) else 0.0

        # Item & Ability IDs
        item_raw = str(mon.item or "").strip()
        item_lower = item_raw.lower()
        if mon.mega_stone or self._is_mega_stone(item_raw):
            item_id = ItemID.MEGA_STONE
        else:
            item_id = ITEM_NAME_TO_ID.get(
                item_lower,
                ITEM_NAME_TO_ID.get(_to_id(item_lower), ItemID.NONE),
            )

        ability_lower = str(mon.ability or "none").strip().lower()
        ability_id = ABILITY_NAME_TO_ID.get(
            ability_lower,
            ABILITY_NAME_TO_ID.get(_to_id(ability_lower), AbilityID.NONE),
        )

        is_flying = any(str(t).lower() == "flying" for t in types)
        is_levitate = ability_id in (AbilityID.LEVITATE, AbilityID.EELEVATE)
        is_air_balloon = item_id == ItemID.AIR_BALLOON
        is_iron_ball = item_id == ItemID.IRON_BALL
        p_vec[MonIdx.GROUNDED_FLAG] = (
            1.0 if is_iron_ball else (0.0 if (is_flying or is_levitate or is_air_balloon) else 1.0)
        )
        p_vec[MonIdx.ITEM_ACTIVE] = 1.0 if item_id != ItemID.NONE else 0.0
        p_vec[MonIdx.ITEM_ID] = float(item_id)
        p_vec[MonIdx.ABILITY_ID] = float(ability_id)
        p_vec[MonIdx.UNBURDEN_ACTIVE] = 0.0
        p_vec[MonIdx.TOXIC_COUNTER] = 1.0
        p_vec[MonIdx.DISGUISE_INTACT] = (
            1.0
            if (ability_id == AbilityID.DISGUISE and "busted" not in str(mon.species or "").lower())
            else 0.0
        )
        p_vec[MonIdx.COMMANDING_FLAG] = 1.0 if getattr(mon, "commanding", False) else 0.0
        p_vec[MonIdx.COMMANDED_FORM] = float(
            getattr(mon, "commanded_form", _infer_commanded_form_code(str(mon.species or "")))
        )
        p_vec[MonIdx.ITEM_BOOST_TYPE] = float(
            ITEM_NAME_TO_BOOST_TYPE.get(
                item_lower,
                ITEM_NAME_TO_BOOST_TYPE.get(_to_id(item_lower), -1),
            )
        )

        # Compile up to 4 moves programmatically on the fly
        move_names: List[str] = []
        for m_i in range(MOVES_PER_MON):
            if m_i < len(mon.moves):
                mv_name = mon.moves[m_i].name
            else:
                mv_name = "Protect"
            move_names.append(mv_name)
            m_mat[m_i] = self.compile_move_vector(mv_name)

        # Resolve locked_move and last_move_used indices (0..3 or -1.0)
        locked_idx = -1.0
        if mon.locked_move:
            for idx, m_name in enumerate(move_names):
                if m_name.lower() == mon.locked_move.lower():
                    locked_idx = float(idx)
                    break
        last_idx = -1.0
        target_last = mon.encore_move or mon.last_move_used
        if target_last:
            for idx, m_name in enumerate(move_names):
                if m_name.lower() == target_last.lower():
                    last_idx = float(idx)
                    break

        p_vec[MonIdx.CHOICE_LOCKED_MOVE] = locked_idx
        p_vec[MonIdx.LAST_MOVE_IDX] = last_idx

        # Mega Evolution payload
        p_vec[MonIdx.CAN_MEGA] = 1.0 if mon.can_mega_evolve else 0.0
        p_vec[MonIdx.IS_MEGA] = 1.0 if mon.is_mega else 0.0

        mega_stats = mon.mega_level_50_stats or mon.level_50_stats
        p_vec[MonIdx.MEGA_ATK] = float(mega_stats.get("atk", p_vec[MonIdx.STAT_ATK]))
        p_vec[MonIdx.MEGA_DEF] = float(mega_stats.get("def", p_vec[MonIdx.STAT_DEF]))
        p_vec[MonIdx.MEGA_SPA] = float(mega_stats.get("spa", p_vec[MonIdx.STAT_SPA]))
        p_vec[MonIdx.MEGA_SPD] = float(mega_stats.get("spd", p_vec[MonIdx.STAT_SPD]))
        p_vec[MonIdx.MEGA_SPE] = float(mega_stats.get("spe", p_vec[MonIdx.STAT_SPE]))

        mega_ab_lower = str(mon.mega_ability or mon.ability or "none").strip().lower()
        p_vec[MonIdx.MEGA_ABILITY_ID] = float(
            ABILITY_NAME_TO_ID.get(
                mega_ab_lower,
                ABILITY_NAME_TO_ID.get(_to_id(mega_ab_lower), ability_id),
            )
        )

        if mon.mega_types and len(mon.mega_types) >= 1:
            mt1_idx = TYPE_TO_IDX.get(str(mon.mega_types[0]).lower(), t1_idx)
            p_vec[MonIdx.MEGA_TYPE1] = float(mt1_idx)
            if len(mon.mega_types) >= 2 and str(mon.mega_types[1]).lower() != str(mon.mega_types[0]).lower():
                mt2_idx = TYPE_TO_IDX.get(str(mon.mega_types[1]).lower(), -1)
                p_vec[MonIdx.MEGA_TYPE2] = float(mt2_idx)
            else:
                p_vec[MonIdx.MEGA_TYPE2] = -1.0
        else:
            p_vec[MonIdx.MEGA_TYPE1] = -1.0
            p_vec[MonIdx.MEGA_TYPE2] = -1.0

        return p_vec, m_mat, mon.species, tuple(move_names)

    def compile_pokemon_slot(self, mon_spec: Dict[str, Any]) -> Tuple[np.ndarray, np.ndarray]:
        """Compile a single Pokémon specification dictionary into its 87-float Roster Vector (`MonIdx`)
        and its [4, 59] Move Matrix (`MoveIdx`).
        """
        self._ensure_regulation_synced()
        p_vec = np.zeros((MON_DIM,), dtype=np.float32)
        m_mat = np.zeros((MOVES_PER_MON, MOVE_DIM), dtype=np.float32)

        if not mon_spec:
            p_vec[MonIdx.STATUS_HEALTHY] = 1.0
            p_vec[MonIdx.TYPE1_START] = 1.0
            p_vec[MonIdx.HELPING_HAND_MULT] = 1.0
            p_vec[MonIdx.CHOICE_LOCKED_MOVE] = -1.0
            p_vec[MonIdx.LAST_MOVE_IDX] = -1.0
            p_vec[MonIdx.MEGA_TYPE1] = -1.0
            p_vec[MonIdx.MEGA_TYPE2] = -1.0
            p_vec[MonIdx.ITEM_BOOST_TYPE] = -1.0
            return p_vec, m_mat

        hp_max = float(mon_spec.get("hp_max", 160.0))
        hp_cur = float(mon_spec.get("hp_cur", hp_max))
        p_vec[MonIdx.HP_CUR] = hp_cur
        p_vec[MonIdx.HP_MAX] = max(1.0, hp_max)
        p_vec[MonIdx.ALIVE_FLAG] = 1.0 if hp_cur > 0.0 else 0.0

        stats = mon_spec.get("stats", {})
        p_vec[MonIdx.STAT_ATK] = float(stats.get("atk", 120.0))
        p_vec[MonIdx.STAT_DEF] = float(stats.get("def", 100.0))
        p_vec[MonIdx.STAT_SPA] = float(stats.get("spa", 100.0))
        p_vec[MonIdx.STAT_SPD] = float(stats.get("spd", 100.0))
        p_vec[MonIdx.STAT_SPE] = float(stats.get("spe", 100.0))

        boosts = mon_spec.get("boosts", {})
        for b_i, b_k in enumerate(("atk", "def", "spa", "spd", "spe", "acc", "eva")):
            p_vec[MonIdx.BOOST_START + b_i] = float(boosts.get(b_k, 0.0))

        st_name = str(mon_spec.get("status", "Healthy")).lower()
        st_idx = STATUS_TO_IDX.get(st_name, 0)
        p_vec[MonIdx.STATUS_START + st_idx] = 1.0

        types = mon_spec.get("types", ["Normal"])
        t1_idx = TYPE_TO_IDX.get(str(types[0]).lower(), 0)
        p_vec[MonIdx.TYPE1_START + t1_idx] = 1.0
        if len(types) >= 2 and str(types[1]).lower() != str(types[0]).lower():
            t2_idx = TYPE_TO_IDX.get(str(types[1]).lower(), 0)
            p_vec[MonIdx.TYPE2_START + t2_idx] = 1.0

        # Volatiles
        p_vec[MonIdx.PROTECT_ACTIVE] = float(mon_spec.get("protect_active", 0.0))
        p_vec[MonIdx.PROTECT_COUNTER] = float(mon_spec.get("protect_counter", 0.0))
        p_vec[MonIdx.FLINCHED] = float(mon_spec.get("flinched", 0.0))
        p_vec[MonIdx.ACTIVE_TURNS] = float(mon_spec.get("active_turns", 0.0))
        p_vec[MonIdx.TAUNT_TURNS] = float(mon_spec.get("taunt_turns", 0.0))
        p_vec[MonIdx.ENCORE_TURNS] = float(mon_spec.get("encore_turns", 0.0))
        p_vec[MonIdx.SUBSTITUTE_HP] = float(mon_spec.get("substitute_hp", 0.0))
        p_vec[MonIdx.HELPING_HAND_MULT] = float(mon_spec.get("helping_hand_mult", 1.0))
        p_vec[MonIdx.MUST_RECHARGE] = float(mon_spec.get("must_recharge", 0.0))

        # Grounded, Item, Ability, Mega
        item_raw = str(mon_spec.get("item", "none")).strip()
        item_str = item_raw.lower()
        ability_str = str(mon_spec.get("ability", "none")).strip().lower()
        if self._is_mega_stone(item_raw):
            item_id = ItemID.MEGA_STONE
        else:
            item_id = ITEM_NAME_TO_ID.get(item_str, ITEM_NAME_TO_ID.get(_to_id(item_str), ItemID.NONE))
        ability_id = ABILITY_NAME_TO_ID.get(ability_str, ABILITY_NAME_TO_ID.get(_to_id(ability_str), AbilityID.NONE))

        is_flying = any(str(t).lower() == "flying" for t in types)
        is_levitate = ability_id in (AbilityID.LEVITATE, AbilityID.EELEVATE)
        is_air_balloon = (item_id == ItemID.AIR_BALLOON) and float(mon_spec.get("item_active", 1.0)) > 0.0
        is_iron_ball = (item_id == ItemID.IRON_BALL) and float(mon_spec.get("item_active", 1.0)) > 0.0
        grounded_default = (
            1.0 if is_iron_ball else (0.0 if (is_flying or is_levitate or is_air_balloon) else 1.0)
        )
        p_vec[MonIdx.GROUNDED_FLAG] = float(mon_spec.get("grounded", grounded_default))
        p_vec[MonIdx.ITEM_ACTIVE] = float(mon_spec.get("item_active", 1.0 if item_id != ItemID.NONE else 0.0))
        p_vec[MonIdx.ITEM_ID] = float(item_id)
        p_vec[MonIdx.ABILITY_ID] = float(ability_id)
        p_vec[MonIdx.UNBURDEN_ACTIVE] = float(mon_spec.get("unburden_active", 0.0))
        p_vec[MonIdx.CHOICE_LOCKED_MOVE] = float(mon_spec.get("choice_locked_move", -1.0))
        p_vec[MonIdx.LAST_MOVE_IDX] = float(mon_spec.get("last_move_idx", -1.0))
        p_vec[MonIdx.TOXIC_COUNTER] = float(mon_spec.get("toxic_counter", 1.0))
        disguise_default = (
            1.0
            if (ability_id == AbilityID.DISGUISE and "busted" not in str(mon_spec.get("species", "")).lower())
            else 0.0
        )
        p_vec[MonIdx.DISGUISE_INTACT] = float(mon_spec.get("disguise_intact", disguise_default))
        p_vec[MonIdx.LAST_MOVE_FAILED] = float(mon_spec.get("last_move_failed", 0.0))
        p_vec[MonIdx.COMMANDING_FLAG] = float(mon_spec.get("commanding_flag", 0.0))
        p_vec[MonIdx.COMMANDED_FORM] = float(
            mon_spec.get("commanded_form", _infer_commanded_form_code(str(mon_spec.get("species", ""))))
        )
        p_vec[MonIdx.CHARGED_MOVE_IDX] = float(mon_spec.get("charged_move_idx", 0.0))
        p_vec[MonIdx.SEMI_INVULN] = float(mon_spec.get("semi_invuln", 0.0))
        p_vec[MonIdx.THROAT_CHOP_TURNS] = float(mon_spec.get("throat_chop_turns", 0.0))
        p_vec[MonIdx.YAWN_ACTIVE] = float(mon_spec.get("yawn_active", 0.0))
        p_vec[MonIdx.GLAIVE_RUSH_VULN] = float(mon_spec.get("glaive_rush_vuln", 0.0))
        p_vec[MonIdx.CHARGE_ACTIVE] = float(mon_spec.get("charge_active", 0.0))
        p_vec[MonIdx.ITEM_BOOST_TYPE] = float(
            mon_spec.get(
                "item_boost_type",
                ITEM_NAME_TO_BOOST_TYPE.get(
                    item_str,
                    ITEM_NAME_TO_BOOST_TYPE.get(_to_id(item_str), -1),
                ),
            )
        )

        can_mega_default = 1.0 if item_id == ItemID.MEGA_STONE else 0.0
        p_vec[MonIdx.CAN_MEGA] = float(mon_spec.get("can_mega", can_mega_default))
        p_vec[MonIdx.IS_MEGA] = float(mon_spec.get("is_mega", 0.0))

        mega_stats = mon_spec.get("mega_stats", {})
        p_vec[MonIdx.MEGA_ATK] = float(mega_stats.get("atk", mon_spec.get("mega_atk", p_vec[MonIdx.STAT_ATK])))
        p_vec[MonIdx.MEGA_DEF] = float(mega_stats.get("def", mon_spec.get("mega_def", p_vec[MonIdx.STAT_DEF])))
        p_vec[MonIdx.MEGA_SPA] = float(mega_stats.get("spa", mon_spec.get("mega_spa", p_vec[MonIdx.STAT_SPA])))
        p_vec[MonIdx.MEGA_SPD] = float(mega_stats.get("spd", mon_spec.get("mega_spd", p_vec[MonIdx.STAT_SPD])))
        p_vec[MonIdx.MEGA_SPE] = float(mega_stats.get("spe", mon_spec.get("mega_spe", p_vec[MonIdx.STAT_SPE])))
        mega_ab_str = str(mon_spec.get("mega_ability", ability_str)).strip().lower()
        p_vec[MonIdx.MEGA_ABILITY_ID] = float(
            ABILITY_NAME_TO_ID.get(mega_ab_str, ABILITY_NAME_TO_ID.get(_to_id(mega_ab_str), ability_id))
        )

        mega_types = mon_spec.get("mega_types")
        if mega_types and len(mega_types) >= 1:
            mt1_idx = TYPE_TO_IDX.get(str(mega_types[0]).lower(), t1_idx)
            p_vec[MonIdx.MEGA_TYPE1] = float(mt1_idx)
            if len(mega_types) >= 2 and str(mega_types[1]).lower() != str(mega_types[0]).lower():
                mt2_idx = TYPE_TO_IDX.get(str(mega_types[1]).lower(), -1)
                p_vec[MonIdx.MEGA_TYPE2] = float(mt2_idx)
            else:
                p_vec[MonIdx.MEGA_TYPE2] = -1.0
        else:
            p_vec[MonIdx.MEGA_TYPE1] = float(mon_spec.get("mega_type1", -1.0))
            p_vec[MonIdx.MEGA_TYPE2] = float(mon_spec.get("mega_type2", -1.0))

        moves_list = mon_spec.get("moves", [])
        for m_i in range(MOVES_PER_MON):
            if m_i < len(moves_list):
                m_mat[m_i] = self.compile_move_vector(moves_list[m_i])
            else:
                m_mat[m_i] = self.compile_move_vector("Protect")

        return p_vec, m_mat

    def compile_battle_state(
        self,
        roster_specs: List[Dict[str, Any]],
        field_spec: Optional[Dict[str, Any]] = None,
    ) -> CompiledBattleState:
        """Compile a full 8-slot VGC battle state into aligned Field [24], Roster [8, 87],
        and Moves [8, 4, 59] tensors on the active device.
        """
        self._ensure_regulation_synced()
        f_spec = field_spec or {}
        f_np = np.zeros((FIELD_DIM,), dtype=np.float32)

        w_idx = WEATHER_TO_IDX.get(str(f_spec.get("weather", "clear")).lower(), 0)
        f_np[FieldIdx.WEATHER_START + w_idx] = 1.0
        f_np[FieldIdx.WEATHER_TURNS] = float(f_spec.get("weather_turns", 0.0))

        t_idx = TERRAIN_TO_IDX.get(str(f_spec.get("terrain", "none")).lower(), 0)
        f_np[FieldIdx.TERRAIN_START + t_idx] = 1.0
        f_np[FieldIdx.TERRAIN_TURNS] = float(f_spec.get("terrain_turns", 0.0))

        f_np[FieldIdx.TRICK_ROOM_TURNS] = float(f_spec.get("trick_room_turns", 0.0))
        f_np[FieldIdx.GRAVITY_TURNS] = float(f_spec.get("gravity_turns", 0.0))

        f_np[FieldIdx.TRAINER_1_TAILWIND_TURNS] = float(f_spec.get("trainer_1_tailwind_turns", 0.0))
        f_np[FieldIdx.TRAINER_1_REFLECT_TURNS] = float(f_spec.get("trainer_1_reflect_turns", 0.0))
        f_np[FieldIdx.TRAINER_1_LIGHT_SCREEN_TURNS] = float(f_spec.get("trainer_1_light_screen_turns", 0.0))
        f_np[FieldIdx.TRAINER_1_AURORA_VEIL_TURNS] = float(f_spec.get("trainer_1_aurora_veil_turns", 0.0))
        f_np[FieldIdx.TRAINER_1_MEGA_USED] = float(f_spec.get("trainer_1_mega_used", 0.0))

        f_np[FieldIdx.TRAINER_2_TAILWIND_TURNS] = float(f_spec.get("trainer_2_tailwind_turns", 0.0))
        f_np[FieldIdx.TRAINER_2_REFLECT_TURNS] = float(f_spec.get("trainer_2_reflect_turns", 0.0))
        f_np[FieldIdx.TRAINER_2_LIGHT_SCREEN_TURNS] = float(f_spec.get("trainer_2_light_screen_turns", 0.0))
        f_np[FieldIdx.TRAINER_2_AURORA_VEIL_TURNS] = float(f_spec.get("trainer_2_aurora_veil_turns", 0.0))
        f_np[FieldIdx.TRAINER_2_MEGA_USED] = float(f_spec.get("trainer_2_mega_used", 0.0))
        f_np[FieldIdx.TRAINER_1_TOXIC_SPIKES] = float(
            max(0.0, min(2.0, float(f_spec.get("trainer_1_toxic_spikes", 0.0))))
        )
        f_np[FieldIdx.TRAINER_2_TOXIC_SPIKES] = float(
            max(0.0, min(2.0, float(f_spec.get("trainer_2_toxic_spikes", 0.0))))
        )

        p_np = np.zeros((ROSTER_SLOTS, MON_DIM), dtype=np.float32)
        m_np = np.zeros((ROSTER_SLOTS, MOVES_PER_MON, MOVE_DIM), dtype=np.float32)

        species_list = []
        moves_list_all = []
        for s_idx in range(ROSTER_SLOTS):
            spec = roster_specs[s_idx] if s_idx < len(roster_specs) else {}
            p_np[s_idx], m_np[s_idx] = self.compile_pokemon_slot(spec)
            species_list.append(str(spec.get("species", spec.get("name", ""))))
            moves_list_all.append(tuple(str(m) for m in spec.get("moves", [])))

        if self.backend == "torch" and torch is not None:
            return CompiledBattleState(
                field_tensor=torch.from_numpy(f_np).to(self.device),
                roster_tensor=torch.from_numpy(p_np).to(self.device),
                moves_tensor=torch.from_numpy(m_np).to(self.device),
                backend="torch",
                device=self.device,
                slot_species=tuple(species_list),
                slot_move_names=tuple(moves_list_all),
            )

        return CompiledBattleState(
            field_tensor=f_np,
            roster_tensor=p_np,
            moves_tensor=m_np,
            backend="numpy",
            device="cpu",
            slot_species=tuple(species_list),
            slot_move_names=tuple(moves_list_all),
        )

    # =========================================================================
    # 5. VECTORIZED 26x26 MATRIX ACTION PRUNER (`trainer_1` & `trainer_2`)
    # =========================================================================

    def _compute_slot_26_masks_numpy(
        self,
        f_np: np.ndarray,
        p_np: np.ndarray,
        m_np: np.ndarray,
        user_slot: int,
        partner_slot: int,
        opp_a_slot: int,
        opp_b_slot: int,
        bench1_slot: int,
        bench2_slot: int,
        side_mega_used: float,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Compute the 26-element Hard Validity Mask `{0.0, 1.0}` and Soft Tactical Prior Vector."""
        valid_26 = np.zeros((SLOT_CHOICES,), dtype=np.float32)
        prior_26 = np.ones((SLOT_CHOICES,), dtype=np.float32)

        user_vec = p_np[user_slot]
        if user_vec[MonIdx.ALIVE_FLAG] <= 0.0:
            return valid_26, prior_26

        moves_4 = m_np[user_slot]  # Shape [4, 59]
        partner_vec = p_np[partner_slot]
        opp_a_vec = p_np[opp_a_slot]
        opp_b_vec = p_np[opp_b_slot]

        w_onehot = f_np[FieldIdx.WEATHER_START:FieldIdx.WEATHER_END]
        t_onehot = f_np[FieldIdx.TERRAIN_START:FieldIdx.TERRAIN_END]
        is_sun = float(w_onehot[WEATHER_TO_IDX["sun"]])
        is_rain = float(w_onehot[WEATHER_TO_IDX["rain"]])
        is_sand = float(w_onehot[WEATHER_TO_IDX["sand"]])
        is_snow = float(w_onehot[WEATHER_TO_IDX["snow"]])
        is_psychic_terrain = float(t_onehot[TERRAIN_TO_IDX["psychic"]])
        is_grassy_terrain = float(t_onehot[TERRAIN_TO_IDX["grassy"]])
        is_elec_or_misty_terrain = float(
            t_onehot[TERRAIN_TO_IDX["electric"]] + t_onehot[TERRAIN_TO_IDX["misty"]]
        )
        gravity_active = 1.0 if f_np[FieldIdx.GRAVITY_TURNS] > 0.0 else 0.0

        active_turns = user_vec[MonIdx.ACTIVE_TURNS]
        protect_count = user_vec[MonIdx.PROTECT_COUNTER]
        taunt_active = 1.0 if user_vec[MonIdx.TAUNT_TURNS] > 0.0 else 0.0
        encore_active = 1.0 if user_vec[MonIdx.ENCORE_TURNS] > 0.0 else 0.0
        last_move_idx = int(round(user_vec[MonIdx.LAST_MOVE_IDX]))
        choice_lock_idx = int(round(user_vec[MonIdx.CHOICE_LOCKED_MOVE]))
        user_ab = int(round(user_vec[MonIdx.ABILITY_ID]))
        can_mega_gate = (
            1.0
            if (
                user_vec[MonIdx.CAN_MEGA] > 0.0
                and user_vec[MonIdx.IS_MEGA] <= 0.0
                and side_mega_used <= 0.0
            )
            else 0.0
        )

        opp_a_alive = opp_a_vec[MonIdx.ALIVE_FLAG] > 0.0
        opp_b_alive = opp_b_vec[MonIdx.ALIVE_FLAG] > 0.0
        partner_alive = partner_vec[MonIdx.ALIVE_FLAG] > 0.0

        opp_a_ab = int(round(opp_a_vec[MonIdx.ABILITY_ID])) if opp_a_alive else 0
        opp_b_ab = int(round(opp_b_vec[MonIdx.ABILITY_ID])) if opp_b_alive else 0
        opp_blocks_prio = (
            1.0
            if (
                opp_a_ab in (AbilityID.ARMOR_TAIL, AbilityID.QUEENLY_MAJESTY)
                or opp_b_ab in (AbilityID.ARMOR_TAIL, AbilityID.QUEENLY_MAJESTY)
            )
            else 0.0
        )

        target_slots = (opp_a_vec, opp_b_vec, partner_vec)
        m_chart_np = (
            self.tables.m_type_chart.detach().cpu().numpy()
            if self.backend == "torch"
            else self.tables.m_type_chart
        )

        for mega_mode in (0, 1):
            if mega_mode == 1 and can_mega_gate <= 0.0:
                continue
            eff_user_ab = int(round(user_vec[MonIdx.MEGA_ABILITY_ID])) if mega_mode == 1 else user_ab

            # Account for Phase 2 (+5.5) Mega Evolution weather abilities overwriting Turn-0 weather
            # BEFORE Phase 4 attacks execute (e.g., Mega Charizard Y Drought overwriting Pelipper's Rain with Sun!)
            eff_is_sun = is_sun
            eff_is_rain = is_rain
            eff_is_sand = is_sand
            eff_is_snow = is_snow
            if mega_mode == 1 or eff_user_ab == AbilityID.MEGA_SOL:
                if eff_user_ab in (AbilityID.DROUGHT, AbilityID.MEGA_SOL):
                    eff_is_sun, eff_is_rain, eff_is_sand, eff_is_snow = 1.0, 0.0, 0.0, 0.0
                elif eff_user_ab == AbilityID.DRIZZLE:
                    eff_is_sun, eff_is_rain, eff_is_sand, eff_is_snow = 0.0, 1.0, 0.0, 0.0
                elif eff_user_ab == AbilityID.SAND_STREAM:
                    eff_is_sun, eff_is_rain, eff_is_sand, eff_is_snow = 0.0, 0.0, 1.0, 0.0
                elif eff_user_ab == AbilityID.SNOW_WARNING:
                    eff_is_sun, eff_is_rain, eff_is_sand, eff_is_snow = 0.0, 0.0, 0.0, 1.0

            for tgt_bucket, raw_tgt_vec in enumerate(target_slots):
                for m_idx in range(MOVES_PER_MON):
                    choice_idx = (mega_mode * 12) + (tgt_bucket * 4) + m_idx
                    m_vec = moves_4[m_idx]

                    target_type = int(round(m_vec[MoveIdx.TARGET_TYPE]))
                    is_status = m_vec[MoveIdx.CAT_STATUS] > 0.5

                    # 1. Target Bucket Routing & Target Alive Gate
                    if target_type in (
                        TargetType.SELF,
                        TargetType.ALLY_SIDE,
                        TargetType.GLOBAL_FIELD,
                    ):
                        if tgt_bucket != 0:
                            continue
                        tgt_vec = user_vec
                    elif target_type == TargetType.ALL_ADJACENT_FOES:
                        if tgt_bucket != 0 or not (opp_a_alive or opp_b_alive):
                            continue
                        tgt_vec = opp_a_vec if opp_a_alive else opp_b_vec
                    elif target_type == TargetType.ALL_ADJACENT:
                        if tgt_bucket != 0 or not (opp_a_alive or opp_b_alive or partner_alive):
                            continue
                        tgt_vec = (
                            opp_a_vec
                            if opp_a_alive
                            else (opp_b_vec if opp_b_alive else partner_vec)
                        )
                    elif target_type == TargetType.ALLY:
                        if tgt_bucket != 2 or not partner_alive:
                            continue
                        tgt_vec = partner_vec
                    else:
                        if raw_tgt_vec[MonIdx.ALIVE_FLAG] <= 0.0:
                            continue
                        tgt_vec = raw_tgt_vec

                    tgt_ab = int(round(tgt_vec[MonIdx.ABILITY_ID]))
                    tgt_grounded = (
                        1.0 if (gravity_active > 0.0 or tgt_vec[MonIdx.GROUNDED_FLAG] > 0.0) else 0.0
                    )
                    tgt_type1 = tgt_vec[MonIdx.TYPE1_START:MonIdx.TYPE1_END]
                    tgt_type2 = tgt_vec[MonIdx.TYPE2_START:MonIdx.TYPE2_END]
                    tgt_is_dark = float(tgt_type1[TYPE_TO_IDX["dark"]] + tgt_type2[TYPE_TO_IDX["dark"]])

                    # 2. Choice Lock / Encore / Taunt Hard Gates
                    if choice_lock_idx >= 0 and m_idx != choice_lock_idx:
                        continue
                    if encore_active > 0.0 and last_move_idx >= 0 and m_idx != last_move_idx:
                        continue
                    if is_status and taunt_active > 0.0:
                        continue

                    # 3. Turn-1 Gate (Fake Out / First Impression)
                    if m_vec[MoveIdx.FIRST_TURN_ONLY] > 0.5 and active_turns > 0.0:
                        continue

                    # 4. Effective Priority Resolution
                    eff_prio = float(m_vec[MoveIdx.PRIORITY])
                    if eff_user_ab == AbilityID.PRANKSTER and is_status:
                        eff_prio += 1.0
                    elif (
                        eff_user_ab == AbilityID.GALE_WINGS
                        and m_vec[MoveIdx.TYPE_START + TYPE_TO_IDX["flying"]] > 0.5
                        and user_vec[MonIdx.HP_CUR] >= user_vec[MonIdx.HP_MAX]
                    ):
                        eff_prio += 1.0
                    elif (
                        m_vec[MoveIdx.GRASSY_PRIO_BOOST] > 0.5
                        and is_grassy_terrain > 0.5
                        and user_vec[MonIdx.GROUNDED_FLAG] > 0.5
                    ):
                        eff_prio += 1.0

                    # 5. Priority Blocking & Psychic Terrain Invariants on Opposing Targets
                    is_single_targeted_at_foe = target_type == TargetType.SINGLE_FOE and tgt_bucket in (0, 1)
                    if is_single_targeted_at_foe and eff_prio > 0.0:
                        if opp_blocks_prio > 0.5:
                            continue
                        if is_psychic_terrain > 0.5 and tgt_grounded > 0.5:
                            continue

                    # 6. Prankster vs Dark-Type Target Invariant
                    if (
                        is_single_targeted_at_foe
                        and eff_user_ab == AbilityID.PRANKSTER
                        and is_status
                        and tgt_is_dark > 0.5
                    ):
                        continue

                    # 7. Soundproof, Good as Gold, Flash Fire & Terrain Sleep Invariants
                    if is_single_targeted_at_foe or target_type in (
                        TargetType.ALL_ADJACENT_FOES,
                        TargetType.ALL_ADJACENT,
                    ):
                        if (
                            m_vec[MoveIdx.IS_SOUND_MOVE] > 0.5
                            and tgt_ab == AbilityID.SOUNDPROOF
                            and target_type == TargetType.SINGLE_FOE
                        ):
                            continue
                        if (
                            is_status
                            and tgt_ab == AbilityID.GOOD_AS_GOLD
                            and target_type == TargetType.SINGLE_FOE
                        ):
                            continue
                        m_type_onehot = m_vec[MoveIdx.TYPE_START:MoveIdx.TYPE_END]
                        if (
                            m_type_onehot[TYPE_TO_IDX["fire"]] > 0.5
                            and tgt_ab == AbilityID.FLASH_FIRE
                            and target_type == TargetType.SINGLE_FOE
                        ):
                            continue
                        is_sleep_move = (
                            m_vec[MoveIdx.SEC_STATUS_START + STATUS_TO_IDX["sleep"]] > 0.5
                            and m_vec[MoveIdx.SEC_STATUS_CHANCE] >= 1.0
                            and is_status
                        )
                        if is_sleep_move and tgt_grounded > 0.5 and is_elec_or_misty_terrain > 0.5:
                            continue

                    valid_26[choice_idx] = 1.0

                    # --- Soft Tactical Prior Calculation ---
                    prior_scale = 1.0

                    if m_vec[MoveIdx.PROTECT_TYPE] == 1.0 and protect_count >= 1.0:
                        prior_scale = 0.40 if protect_count == 1.0 else 0.10

                    acc_val = float(m_vec[MoveIdx.ACCURACY])
                    w_op_code = float(m_vec[MoveIdx.WEATHER_SURE_HIT])
                    if eff_user_ab == AbilityID.NO_GUARD or tgt_ab == AbilityID.NO_GUARD:
                        acc_val = 1.0
                    elif w_op_code == 2.0:
                        if eff_is_rain > 0.5:
                            acc_val = 1.0
                        elif eff_is_sun > 0.5:
                            acc_val = 0.50
                    elif w_op_code == 4.0 and eff_is_snow > 0.5:
                        acc_val = 1.0
                    acc_val = min(1.0, max(0.0, acc_val))

                    if not is_status:
                        m_type_vec = m_vec[MoveIdx.TYPE_START:MoveIdx.TYPE_END]
                        # Dynamic Weather Ball (w_op_code == 1.0) type adaptation under post-Mega weather
                        wb_active_weather = False
                        if w_op_code == 1.0:
                            if eff_is_sun > 0.5:
                                m_type_vec = np.zeros_like(m_type_vec)
                                m_type_vec[TYPE_TO_IDX["fire"]] = 1.0
                                wb_active_weather = True
                            elif eff_is_rain > 0.5:
                                m_type_vec = np.zeros_like(m_type_vec)
                                m_type_vec[TYPE_TO_IDX["water"]] = 1.0
                                wb_active_weather = True
                            elif eff_is_sand > 0.5:
                                m_type_vec = np.zeros_like(m_type_vec)
                                m_type_vec[TYPE_TO_IDX["rock"]] = 1.0
                                wb_active_weather = True
                            elif eff_is_snow > 0.5:
                                m_type_vec = np.zeros_like(m_type_vec)
                                m_type_vec[TYPE_TO_IDX["ice"]] = 1.0
                                wb_active_weather = True

                        eff1 = float(m_type_vec @ m_chart_np @ tgt_type1)
                        raw_eff2 = float(m_type_vec @ m_chart_np @ tgt_type2)
                        eff2 = raw_eff2 + (1.0 - float(np.sum(tgt_type2)))
                        eff_total = eff1 * eff2

                        if m_type_vec[TYPE_TO_IDX["ground"]] > 0.5 and tgt_grounded <= 0.0:
                            eff_total = 0.0

                        if tgt_bucket == 2:
                            # Partner self-targeting (Beat Up + Justified, Stomping Tantrum fail-double, etc.)
                            prior_scale = 0.20
                        else:
                            if eff_total == 0.0:
                                prior_scale = 0.20 if (m_type_vec[TYPE_TO_IDX["ground"]] > 0.5 and tgt_grounded <= 0.0) else 0.15
                            elif eff_total <= 0.25:
                                prior_scale = 0.50
                            elif eff_total >= 4.0:
                                prior_scale = 1.35 * acc_val
                            elif eff_total >= 2.0:
                                prior_scale = 1.20 * acc_val
                            elif acc_val < 0.85:
                                prior_scale = acc_val

                            # 100 BP Weather Ball in active weather or instant-fire 2-turn weather moves
                            if wb_active_weather and eff_total >= 1.0:
                                prior_scale *= 1.15
                            elif w_op_code == 10.0 and eff_is_sun <= 0.5:
                                prior_scale *= 0.40  # Uncharged 2-turn Solar Beam outside Sun
                            elif w_op_code == 20.0:
                                if eff_is_rain > 0.5:
                                    prior_scale *= 1.20  # Instant 1-turn Electro Shot in Rain
                                elif eff_is_sun > 0.5:
                                    prior_scale *= 0.45  # 2-turn exposed Electro Shot charge in Sun
                    elif acc_val < 0.85:
                        prior_scale *= acc_val

                    if mega_mode == 1:
                        prior_scale *= 1.10

                    prior_26[choice_idx] = round(float(prior_scale), 4)

        opp_has_shadow_tag = (
            opp_a_ab == AbilityID.SHADOW_TAG or opp_b_ab == AbilityID.SHADOW_TAG
        )
        user_is_ghost = (
            user_vec[MonIdx.TYPE1_START + TYPE_TO_IDX["ghost"]] > 0.5
            or user_vec[MonIdx.TYPE2_START + TYPE_TO_IDX["ghost"]] > 0.5
        )
        is_trapped_by_shadow_tag = (
            opp_has_shadow_tag
            and not user_is_ghost
            and user_ab != AbilityID.SHADOW_TAG
        )

        if not is_trapped_by_shadow_tag:
            if p_np[bench1_slot, MonIdx.ALIVE_FLAG] > 0.0:
                valid_26[CHOICE_SWITCH_BENCH1] = 1.0
                prior_26[CHOICE_SWITCH_BENCH1] = 0.65
            if p_np[bench2_slot, MonIdx.ALIVE_FLAG] > 0.0:
                valid_26[CHOICE_SWITCH_BENCH2] = 1.0
                prior_26[CHOICE_SWITCH_BENCH2] = 0.65

        return valid_26, prior_26

    def compute_26x26_side_action_masks(
        self,
        state: CompiledBattleState,
        trainer_id: str = "trainer_1",
        side: Optional[str] = None,
        **kwargs: Any,
    ) -> SideActionMaskResult:
        """Compute the full `26x26` Hard Validity Mask, Tactical Prior Matrix, and `[N_valid, 2]` coordinates.

        Args:
            state: `CompiledBattleState` from `compile_turn_state` or `compile_battle_state`.
            trainer_id: `'trainer_1'` or `'trainer_2'`.
        """
        if side is not None:
            trainer_id = str(side).lower()
        elif "side" in kwargs:
            trainer_id = str(kwargs["side"]).lower()

        if trainer_id not in ("trainer_1", "trainer_2"):
            raise ValueError(
                f"trainer_id must be 'trainer_1' or 'trainer_2', got '{trainer_id}'"
            )

        if state.backend == "torch" and torch is not None:
            f_np = state.field_tensor.detach().cpu().numpy()
            p_np = state.roster_tensor.detach().cpu().numpy()
            m_np = state.moves_tensor.detach().cpu().numpy()
        else:
            f_np = state.field_tensor
            p_np = state.roster_tensor
            m_np = state.moves_tensor

        if trainer_id == "trainer_1":
            slot_a, slot_b = SLOT_TRAINER_1_A, SLOT_TRAINER_1_B
            bench1, bench2 = SLOT_TRAINER_1_BENCH1, SLOT_TRAINER_1_BENCH2
            opp_a, opp_b = SLOT_TRAINER_2_A, SLOT_TRAINER_2_B
            mega_used = float(f_np[FieldIdx.TRAINER_1_MEGA_USED])
        else:
            slot_a, slot_b = SLOT_TRAINER_2_A, SLOT_TRAINER_2_B
            bench1, bench2 = SLOT_TRAINER_2_BENCH1, SLOT_TRAINER_2_BENCH2
            opp_a, opp_b = SLOT_TRAINER_1_A, SLOT_TRAINER_1_B
            mega_used = float(f_np[FieldIdx.TRAINER_2_MEGA_USED])

        valid_a, prior_a = self._compute_slot_26_masks_numpy(
            f_np, p_np, m_np, slot_a, slot_b, opp_a, opp_b, bench1, bench2, mega_used
        )
        valid_b, prior_b = self._compute_slot_26_masks_numpy(
            f_np, p_np, m_np, slot_b, slot_a, opp_a, opp_b, bench1, bench2, mega_used
        )

        # 1. Outer Product Joint Validity Matrix: M_valid = valid_a (26x1) @ valid_b^T (1x26)
        joint_valid = np.outer(valid_a, valid_b).astype(np.float32)

        # 2. Cross-Slot Invariant 1: Simultaneous Double-Mega Lock (12..23 x 12..23 -> 0.0)
        joint_valid[12:24, 12:24] = 0.0

        # 3. Cross-Slot Invariant 2: Simultaneous Switch Crash into Same Bench Pokémon
        joint_valid[CHOICE_SWITCH_BENCH1, CHOICE_SWITCH_BENCH1] = 0.0
        joint_valid[CHOICE_SWITCH_BENCH2, CHOICE_SWITCH_BENCH2] = 0.0

        # 4. Joint Tactical Prior Matrix
        joint_prior = (np.outer(prior_a, prior_b) * joint_valid).astype(np.float32)

        # 5. Extract compressed [N_valid, 2] coordinates of surviving legal joint actions
        coords_np = np.argwhere(joint_valid > 0.5).astype(np.int64)

        if state.backend == "torch" and torch is not None:
            return SideActionMaskResult(
                trainer_id=trainer_id,
                slot_a_valid_mask=torch.from_numpy(valid_a).to(self.device),
                slot_b_valid_mask=torch.from_numpy(valid_b).to(self.device),
                slot_a_prior_vec=torch.from_numpy(prior_a).to(self.device),
                slot_b_prior_vec=torch.from_numpy(prior_b).to(self.device),
                joint_valid_mask=torch.from_numpy(joint_valid).to(self.device),
                joint_prior_mat=torch.from_numpy(joint_prior).to(self.device),
                valid_coords=torch.from_numpy(coords_np).to(self.device),
            )

        return SideActionMaskResult(
            trainer_id=trainer_id,
            slot_a_valid_mask=valid_a,
            slot_b_valid_mask=valid_b,
            slot_a_prior_vec=prior_a,
            slot_b_prior_vec=prior_b,
            joint_valid_mask=joint_valid,
            joint_prior_mat=joint_prior,
            valid_coords=coords_np,
        )
