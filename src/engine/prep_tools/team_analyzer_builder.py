# -*- coding: utf-8 -*-
"""Zero-AI Pure-Domain Team Analyzer Payload Builder (Regulation M-C / M-D).

Analyzes any 1-to-6 Pokémon Showdown paste (66-SP or EV-less OTS) using the active
in-memory DuckDB catalog (`engine.db_registry.get_registry()`):
  - Level 50 Champions Stat Matrix (Base & Mega forms, mandatory 31 IVs, 66 SP)
  - Ability-Aware 18-Type Defensive Matrix (weaknesses, resistances, immunities)
  - 18-Type Offensive STAB & Coverage Matrix (Physical / Special split + gaps)
  - Role & Speed-Control Checklist (Fake Out, Tailwind, Trick Room, Weather, Terrain, etc.)
  - Top-N Meta Threat Radar cross-referenced against DuckDB regional usage
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from engine.db_registry import get_active_regulation
from engine.prep_tools.damage_matrix_builder import (
    TYPE_CHART,
    _effective_move_type,
    _query_move_metadata,
)
from engine.prep_tools.meta_snapshot import (
    calc_all_champions_stats,
    calc_champions_stat,
    get_top_n_meta_snapshot,
    load_sprites_dict,
    query_pokedex_entry,
    resolve_mega_form_for_item,
)
from engine.prep_tools.speed_tiers_builder import (
    TEAM_COLOR_PALETTE,
    _extract_unique_team,
    _format_sp_line,
    _short_display_label,
)

ALL_TYPES_18: Tuple[str, ...] = (
    "Normal",
    "Fire",
    "Water",
    "Electric",
    "Grass",
    "Ice",
    "Fighting",
    "Poison",
    "Ground",
    "Flying",
    "Psychic",
    "Bug",
    "Rock",
    "Ghost",
    "Dragon",
    "Dark",
    "Steel",
    "Fairy",
)

# Variable-power moves whose `basePower` is 0 in Showdown JSON but deal real type damage
_VARIABLE_DAMAGE_MOVES: Set[str] = {
    "Low Kick",
    "Grass Knot",
    "Heavy Slam",
    "Heat Crash",
    "Gyro Ball",
    "Electro Ball",
    "Return",
    "Frustration",
    "Seismic Toss",
    "Night Shade",
    "Super Fang",
    "Nature's Madness",
    "Ruination",
    "Counter",
    "Mirror Coat",
    "Comeuppance",
    "Metal Burst",
    "Fling",
    "Natural Gift",
    "Crush Grip",
    "Wring Out",
    "Hard Press",
}

_IMMUNITY_ABILITIES: Dict[str, Set[str]] = {
    "levitate": {"Ground"},
    "eartheater": {"Ground"},
    "flashfire": {"Fire"},
    "wellbakedbody": {"Fire"},
    "waterabsorb": {"Water"},
    "stormdrain": {"Water"},
    "dryskin": {"Water"},
    "voltabsorb": {"Electric"},
    "lightningrod": {"Electric"},
    "motordrive": {"Electric"},
    "sapsipper": {"Grass"},
}

_WEATHER_ABILITIES: Dict[str, str] = {
    "Drought": "Sun",
    "Orichalcum Pulse": "Sun",
    "Drizzle": "Rain",
    "Sand Stream": "Sand",
    "Snow Warning": "Snow",
}

_TERRAIN_ABILITIES: Dict[str, str] = {
    "Electric Surge": "Electric",
    "Hadron Engine": "Electric",
    "Grassy Surge": "Grassy",
    "Psychic Surge": "Psychic",
    "Misty Surge": "Misty",
}


def _norm_key(val: Optional[str]) -> str:
    return "".join(ch for ch in str(val or "").lower() if ch.isalnum())


def compute_defensive_multiplier(
    atk_type: str,
    def_types: Sequence[str],
    ability: Optional[str] = None,
) -> float:
    """Compute exact ability-aware defensive type multiplier for `atk_type` hitting `def_types`."""
    chart_row = TYPE_CHART.get(atk_type, {})
    base_mult = 1.0
    for dt in def_types:
        if dt:
            base_mult *= float(chart_row.get(dt, 1.0))

    ab_norm = _norm_key(ability)
    if atk_type in _IMMUNITY_ABILITIES.get(ab_norm, set()):
        return 0.0
    if ab_norm == "wonderguard" and base_mult <= 1.0:
        return 0.0
    if ab_norm == "thickfat" and atk_type in ("Fire", "Ice"):
        base_mult *= 0.5
    elif ab_norm in ("heatproof", "waterbubble") and atk_type == "Fire":
        base_mult *= 0.5
    elif ab_norm == "purifyingsalt" and atk_type == "Ghost":
        base_mult *= 0.5
    elif ab_norm == "dryskin" and atk_type == "Fire":
        base_mult *= 1.25
    elif ab_norm == "fluffy" and atk_type == "Fire":
        base_mult *= 2.0
    elif ab_norm in ("filter", "solidrock", "prismarmor") and base_mult > 1.0:
        base_mult *= 0.75

    return round(float(base_mult), 3)


@dataclass(frozen=True)
class TeamAnalyzerPayload:
    """Structured pure-domain Team Analyzer payload for live Studio UI & Base64 HTML export."""

    team_name: str
    regulation: str
    total_meta_teams: int
    top_n: int
    pokemon: List[Dict[str, Any]]
    defensive_matrix: List[Dict[str, Any]]
    offensive_matrix: List[Dict[str, Any]]
    role_checklist: Dict[str, Any]
    meta_threats: List[Dict[str, Any]]
    summary: Dict[str, Any]
    sprites: Dict[str, str]

    def to_dict(self) -> Dict[str, Any]:
        """Serialize payload into a JSON-compatible dictionary."""
        return {
            "team_name": self.team_name,
            "regulation": self.regulation,
            "total_meta_teams": int(self.total_meta_teams),
            "top_n": int(self.top_n),
            "pokemon": self.pokemon,
            "defensive_matrix": self.defensive_matrix,
            "offensive_matrix": self.offensive_matrix,
            "role_checklist": self.role_checklist,
            "meta_threats": self.meta_threats,
            "summary": self.summary,
            "sprites": self.sprites,
        }


def _collect_defensive_matrix(
    pokemon_cards: Sequence[Dict[str, Any]],
    use_mega_form: bool = False,
) -> List[Dict[str, Any]]:
    """Aggregate 18-type defensive weakness, resistance & immunity counts across active team forms."""
    rows: List[Dict[str, Any]] = []
    for atk_type in ALL_TYPES_18:
        mults: List[float] = []
        weak_mons: List[str] = []
        resist_mons: List[str] = []
        immune_mons: List[str] = []
        weak_4x = 0
        weak_2x = 0
        resist_cnt = 0
        immune_cnt = 0

        for mon in pokemon_cards:
            form = mon["mega"] if (use_mega_form and mon.get("mega")) else mon["base"]
            m = compute_defensive_multiplier(atk_type, form["types"], form["ability"])
            mults.append(m)
            lbl = mon["short_label"]
            if m == 0.0:
                immune_cnt += 1
                immune_mons.append(lbl)
            elif m > 1.0:
                if m >= 3.9:
                    weak_4x += 1
                else:
                    weak_2x += 1
                weak_mons.append(f"{lbl} ({m:g}×)")
            elif m < 1.0:
                resist_cnt += 1
                resist_mons.append(f"{lbl} ({m:g}×)")

        weak_total = weak_4x + weak_2x
        net_balance = round(resist_cnt + (immune_cnt * 1.5) - weak_total - (weak_4x * 0.5), 1)
        if weak_total >= 3 and (resist_cnt + immune_cnt) == 0:
            severity = "critical"
        elif weak_total >= 3 or (weak_total >= 2 and (resist_cnt + immune_cnt) == 0):
            severity = "warn"
        elif weak_total == 0 and (resist_cnt + immune_cnt) >= 2:
            severity = "strong"
        else:
            severity = "ok"

        rows.append(
            {
                "type": atk_type,
                "multipliers": mults,
                "weak_count": weak_total,
                "weak_4x_count": weak_4x,
                "resist_count": resist_cnt,
                "immune_count": immune_cnt,
                "net_balance": net_balance,
                "severity": severity,
                "weak_mons": weak_mons,
                "resist_mons": resist_mons,
                "immune_mons": immune_mons,
            }
        )
    return rows


def build_team_analyzer_payload(
    paste_text: str,
    team_name: str = "My Team",
    top_n: int = 20,
) -> TeamAnalyzerPayload:
    """Build full Team Analyzer stats, 18-type matrices, role audit & meta threat radar."""
    team_mons = _extract_unique_team(paste_text)
    reg_id = get_active_regulation()
    clamped_top_n = max(10, min(50, int(top_n or 20)))
    snapshot = get_top_n_meta_snapshot(top_n=clamped_top_n)

    all_move_names: List[str] = []
    for mon in team_mons:
        for mv in mon.moves[:4]:
            if mv and mv.strip():
                all_move_names.append(mv.strip())
    move_meta = _query_move_metadata(all_move_names)

    pokemon_cards: List[Dict[str, Any]] = []
    sprite_keys_needed: List[str] = []

    for idx, mon in enumerate(team_mons):
        base_dex = query_pokedex_entry(mon.species)
        if base_dex is None:
            raise ValueError(f"Unknown species in DuckDB pokedex ({reg_id}): '{mon.species}'")
        mega_dex = resolve_mega_form_for_item(base_dex["name"], mon.item)

        nature = (mon.nature or "Serious").replace("Naïve", "Naive").strip()
        sp_map = {
            "hp": max(0, min(32, int(mon.spread.hp))),
            "atk": max(0, min(32, int(mon.spread.atk))),
            "def": max(0, min(32, int(mon.spread.def_))),
            "spa": max(0, min(32, int(mon.spread.spa))),
            "spd": max(0, min(32, int(mon.spread.spd))),
            "spe": max(0, min(32, int(mon.spread.spe))),
        }
        base_ab = mon.ability or (base_dex["abilities"][0] if base_dex["abilities"] else "None")
        base_stats_50 = calc_all_champions_stats(base_dex["baseStats"], sp_map, nature=nature)
        base_bst = sum(int(base_dex["baseStats"][k]) for k in ("hp", "atk", "def", "spa", "spd", "spe"))
        sprite_keys_needed.append(base_dex["name"])

        mega_form: Optional[Dict[str, Any]] = None
        if mega_dex is not None:
            mega_ab = (mega_dex["abilities"][0] if mega_dex["abilities"] else base_ab) or base_ab
            mega_stats_50 = calc_all_champions_stats(mega_dex["baseStats"], sp_map, nature=nature)
            mega_bst = sum(int(mega_dex["baseStats"][k]) for k in ("hp", "atk", "def", "spa", "spd", "spe"))
            mega_form = {
                "species": mega_dex["name"],
                "types": list(mega_dex["types"]),
                "ability": mega_ab,
                "base_stats": dict(mega_dex["baseStats"]),
                "stats_50": mega_stats_50,
                "bst": mega_bst,
                "speed_delta": int(mega_stats_50["spe"] - base_stats_50["spe"]),
                "sprite_key": mega_dex["name"],
            }
            sprite_keys_needed.append(mega_dex["name"])

        active_types = set(base_dex["types"]) | (set(mega_form["types"]) if mega_form else set())
        active_ab_for_type = mega_form["ability"] if mega_form else base_ab

        enriched_moves: List[Dict[str, Any]] = []
        for mv_name in mon.moves[:4]:
            info = move_meta.get(mv_name, {})
            raw_type = str(info.get("type") or "Normal")
            eff_type = _effective_move_type(raw_type, active_ab_for_type)
            cat = str(info.get("category") or "Status")
            bp = int(info.get("bp") or 0)
            is_damaging = cat in ("Physical", "Special") and (bp > 0 or mv_name in _VARIABLE_DAMAGE_MOVES)
            enriched_moves.append(
                {
                    "name": mv_name,
                    "type": eff_type,
                    "category": cat,
                    "bp": bp,
                    "priority": int(info.get("priority") or 0),
                    "is_damaging": is_damaging,
                    "is_stab": bool(is_damaging and eff_type in active_types),
                    "is_spread": bool(info.get("isSpread")),
                }
            )

        short_label = _short_display_label(mon, None)
        pokemon_cards.append(
            {
                "slot": idx + 1,
                "species": base_dex["name"],
                "short_label": short_label,
                "item": mon.item or "None",
                "nature": nature,
                "sp": sp_map,
                "sp_total": sum(sp_map.values()),
                "sp_line": _format_sp_line(mon),
                "color": TEAM_COLOR_PALETTE[idx % len(TEAM_COLOR_PALETTE)],
                "has_mega": mega_form is not None,
                "moves": enriched_moves,
                "base": {
                    "species": base_dex["name"],
                    "types": list(base_dex["types"]),
                    "ability": base_ab,
                    "base_stats": dict(base_dex["baseStats"]),
                    "stats_50": base_stats_50,
                    "bst": base_bst,
                    "sprite_key": base_dex["name"],
                },
                "mega": mega_form,
            }
        )

    def_matrix_base = _collect_defensive_matrix(pokemon_cards, use_mega_form=False)
    def_matrix_mega = _collect_defensive_matrix(pokemon_cards, use_mega_form=True)

    # Offensive coverage matrix across all 18 defending types
    offensive_matrix: List[Dict[str, Any]] = []
    for def_type in ALL_TYPES_18:
        se_mons: List[str] = []
        stab_se_mons: List[str] = []
        phys_se = 0
        spec_se = 0
        best_moves: List[str] = []

        for mon in pokemon_cards:
            mon_hit_se = False
            mon_stab_se = False
            mon_best_mv: Optional[str] = None
            for mv in mon["moves"]:
                if not mv["is_damaging"]:
                    continue
                mult = float(TYPE_CHART.get(mv["type"], {}).get(def_type, 1.0))
                if mult > 1.0:
                    mon_hit_se = True
                    if mv["is_stab"]:
                        mon_stab_se = True
                    if mv["category"] == "Physical":
                        phys_se += 1
                    elif mv["category"] == "Special":
                        spec_se += 1
                    if mon_best_mv is None:
                        mon_best_mv = f"{mon['short_label']} ({mv['name']})"
            if mon_hit_se:
                se_mons.append(mon["short_label"])
                if mon_best_mv:
                    best_moves.append(mon_best_mv)
            if mon_stab_se:
                stab_se_mons.append(mon["short_label"])

        offensive_matrix.append(
            {
                "type": def_type,
                "se_mon_count": len(se_mons),
                "stab_se_count": len(stab_se_mons),
                "physical_se_count": phys_se,
                "special_se_count": spec_se,
                "coverage_gap": len(se_mons) == 0,
                "se_mons": se_mons,
                "stab_se_mons": stab_se_mons,
                "examples": best_moves[:3],
            }
        )

    # Speed, Bulk & Tactical Role Checklist
    speeds_active = [
        (mon["short_label"], int((mon["mega"] or mon["base"])["stats_50"]["spe"]))
        for mon in pokemon_cards
    ]
    fastest_pair = max(speeds_active, key=lambda x: x[1])
    slowest_pair = min(speeds_active, key=lambda x: x[1])

    all_move_set_by_mon: List[Tuple[str, Set[str]]] = [
        (mon["short_label"], {mv["name"] for mv in mon["moves"]}) for mon in pokemon_cards
    ]
    fake_out_users = [lbl for lbl, mvs in all_move_set_by_mon if "Fake Out" in mvs]
    tailwind_users = [lbl for lbl, mvs in all_move_set_by_mon if "Tailwind" in mvs]
    trick_room_users = [lbl for lbl, mvs in all_move_set_by_mon if "Trick Room" in mvs]
    redirect_users = [lbl for lbl, mvs in all_move_set_by_mon if mvs & {"Follow Me", "Rage Powder", "Ally Switch"}]
    wide_guard_users = [lbl for lbl, mvs in all_move_set_by_mon if "Wide Guard" in mvs]
    protect_count = sum(1 for _, mvs in all_move_set_by_mon if mvs & {"Protect", "Detect", "Spiky Shield", "Burning Bulwark", "King's Shield", "Silk Trap"})
    intimidate_or_pivot = [
        mon["short_label"]
        for mon in pokemon_cards
        if (mon["base"]["ability"] == "Intimidate" or (mon["mega"] and mon["mega"]["ability"] == "Intimidate"))
        or any(mv["name"] in {"Parting Shot", "U-turn", "Volt Switch", "Flip Turn", "Snarl", "Icy Wind", "Electroweb"} for mv in mon["moves"])
    ]
    weathers: List[str] = []
    terrains: List[str] = []
    mega_users: List[str] = []
    phys_mons = 0
    spec_mons = 0
    for mon in pokemon_cards:
        abs_here = [mon["base"]["ability"]] + ([mon["mega"]["ability"]] if mon.get("mega") else [])
        mvs_here = {mv["name"] for mv in mon["moves"]}
        for ab in abs_here:
            if ab in _WEATHER_ABILITIES and f"{mon['short_label']} ({_WEATHER_ABILITIES[ab]})" not in weathers:
                weathers.append(f"{mon['short_label']} ({_WEATHER_ABILITIES[ab]})")
            if ab in _TERRAIN_ABILITIES and f"{mon['short_label']} ({_TERRAIN_ABILITIES[ab]})" not in terrains:
                terrains.append(f"{mon['short_label']} ({_TERRAIN_ABILITIES[ab]})")
        if "Sunny Day" in mvs_here:
            weathers.append(f"{mon['short_label']} (Sunny Day)")
        if "Rain Dance" in mvs_here:
            weathers.append(f"{mon['short_label']} (Rain Dance)")
        if mon["has_mega"]:
            mega_users.append(mon["mega"]["species"] if mon["mega"] else mon["short_label"])
        has_p = any(mv["is_damaging"] and mv["category"] == "Physical" for mv in mon["moves"])
        has_s = any(mv["is_damaging"] and mv["category"] == "Special" for mv in mon["moves"])
        if has_p:
            phys_mons += 1
        if has_s:
            spec_mons += 1

    role_checklist: Dict[str, Any] = {
        "fake_out": fake_out_users,
        "tailwind": tailwind_users,
        "trick_room": trick_room_users,
        "redirection": redirect_users,
        "wide_guard": wide_guard_users,
        "intimidate_or_control": intimidate_or_pivot,
        "weather_control": weathers,
        "terrain_control": terrains,
        "mega_evolution": mega_users,
        "protect_count": protect_count,
        "physical_attackers": phys_mons,
        "special_attackers": spec_mons,
        "fastest": {"species": fastest_pair[0], "spe": fastest_pair[1]},
        "slowest": {"species": slowest_pair[0], "spe": slowest_pair[1]},
    }

    # Top-N Meta Threat Radar
    meta_threats: List[Dict[str, Any]] = []
    for entry in snapshot.entries[:clamped_top_n]:
        sprite_keys_needed.append(entry.sprite_key)
        opp_spe_plus32 = calc_champions_stat(int(entry.base_stats["spe"]), 32, 1.1)
        opp_spe_neu32 = calc_champions_stat(int(entry.base_stats["spe"]), 32, 1.0)
        opp_ref_spe = opp_spe_plus32 if entry.has_plus_spe else opp_spe_neu32

        outspeeds: List[str] = []
        threatened: List[str] = []
        counters: List[str] = []

        for mon in pokemon_cards:
            form = mon["mega"] if mon.get("mega") else mon["base"]
            if opp_ref_spe > int(form["stats_50"]["spe"]):
                outspeeds.append(mon["short_label"])
            stab_hit_mult = max(
                (compute_defensive_multiplier(ot, form["types"], form["ability"]) for ot in entry.types),
                default=1.0,
            )
            if stab_hit_mult > 1.0:
                threatened.append(f"{mon['short_label']} ({stab_hit_mult:g}×)")

            best_ret_mult = 1.0
            for mv in mon["moves"]:
                if not mv["is_damaging"]:
                    continue
                rm = compute_defensive_multiplier(mv["type"], entry.types, entry.top_ability)
                if rm > best_ret_mult:
                    best_ret_mult = rm
            if best_ret_mult > 1.0:
                counters.append(f"{mon['short_label']} ({best_ret_mult:g}×)")

        threat_score = round(
            len(threatened) * 2.0 + len(outspeeds) * 0.45 - len(counters) * 0.55 + entry.usage_pct * 0.06,
            2,
        )
        meta_threats.append(
            {
                "rank": int(entry.rank),
                "species": entry.species,
                "sprite_key": entry.sprite_key,
                "types": list(entry.types),
                "top_ability": entry.top_ability,
                "usage_pct": round(float(entry.usage_pct), 1),
                "ref_spe": int(opp_ref_spe),
                "outspeeds_count": len(outspeeds),
                "outspeeds": outspeeds,
                "threatened_count": len(threatened),
                "threatened": threatened,
                "counters_count": len(counters),
                "counters": counters,
                "threat_score": threat_score,
            }
        )

    meta_threats.sort(key=lambda r: (-float(r["threat_score"]), -float(r["usage_pct"]), int(r["rank"])))
    top_threats = meta_threats[:12]

    def_alerts = [
        {"type": r["type"], "weak_count": r["weak_count"], "severity": r["severity"]}
        for r in def_matrix_mega
        if r["severity"] in ("critical", "warn")
    ]
    def_strengths = [
        {"type": r["type"], "resist_count": r["resist_count"], "immune_count": r["immune_count"]}
        for r in def_matrix_mega
        if r["severity"] == "strong"
    ]
    off_gaps = [r["type"] for r in offensive_matrix if r["coverage_gap"]]

    avg_bst = round(
        sum(int((m["mega"] or m["base"])["bst"]) for m in pokemon_cards) / max(1, len(pokemon_cards)),
        0,
    )
    sprites = load_sprites_dict(sprite_keys_needed)

    return TeamAnalyzerPayload(
        team_name=team_name,
        regulation=reg_id,
        total_meta_teams=int(snapshot.total_teams),
        top_n=clamped_top_n,
        pokemon=pokemon_cards,
        defensive_matrix=def_matrix_base,
        offensive_matrix=offensive_matrix,
        role_checklist=role_checklist,
        meta_threats=top_threats,
        summary={
            "pokemon_count": len(pokemon_cards),
            "avg_bst": int(avg_bst),
            "defensive_matrix_mega": def_matrix_mega,
            "defensive_alerts": def_alerts,
            "defensive_strengths": def_strengths,
            "offensive_covered_types": 18 - len(off_gaps),
            "offensive_gaps": off_gaps,
        },
        sprites=sprites,
    )
