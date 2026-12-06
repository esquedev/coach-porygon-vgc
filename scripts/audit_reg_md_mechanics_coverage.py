#!/usr/bin/env python3
"""Audit Regulation M-C vs Regulation M-D readiness & mechanics coverage.

Reports:
1. Showdown JSONL & MunchStats archive status across `reg_mc` and `reg_md`.
2. DuckDB species/moves/items counts per regulation and any deltas.
3. Zero-day M-D species (`Heatran`, `Dondozo`, `Tatsugiri`, `Amoonguss`, `Cresselia`)
   coverage in DuckDB + `@smogon/calc` / Champions Python fallback.
4. Tensor core Reg M-D Commander & Order Up readiness checks.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from engine.damage_calc.bridge import (
    CalcFieldSpec,
    CalcMoveSpec,
    CalcPokemonSpec,
    DamageCalcRequest,
    get_champions_calc,
)
from engine.db_registry import (
    get_registry,
    resolve_munchstats_archive_dir,
    resolve_showdown_dir,
    use_regulation,
)
from engine.vgc_tensor_core.compiler import ABILITY_NAME_TO_ID
from engine.vgc_tensor_core.schema_and_tables import AbilityID, FieldOpID, ItemID, MON_DIM, MonIdx


REG_MD_KEY_SPECIES: List[str] = [
    "Dondozo",
    "Tatsugiri",
    "Tatsugiri-Droopy",
    "Tatsugiri-Stretchy",
    "Tatsugiri-Curly-Mega",
    "Heatran",
    "Heatran-Mega",
    "Latias",
    "Latias-Mega",
    "Latios",
    "Latios-Mega",
    "Regieleki",
    "Regidrago",
    "Flamigo",
    "Porygon-Z",
    "Cobalion",
    "Terrakion",
    "Virizion",
    "Greninja-Bond",
]


def _audit_regulation(reg: str) -> Dict[str, object]:
    reg_inst = get_registry(reg)
    sd_dir = resolve_showdown_dir(reg)
    ms_dir = resolve_munchstats_archive_dir(reg)
    manifest_path = sd_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}

    counts = reg_inst.con.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM pokedex) AS pokedex_count,
            (SELECT COUNT(*) FROM moves) AS moves_count,
            (SELECT COUNT(*) FROM items) AS items_count,
            (SELECT COUNT(*) FROM abilities) AS abilities_count,
            (SELECT COUNT(*) FROM conditions) AS conditions_count,
            (SELECT COUNT(*) FROM tournament_standings) AS standings_count
        """
    ).fetchone()

    has_commanded = reg_inst.con.execute(
        "SELECT COUNT(*) FROM conditions WHERE LOWER(name) = 'commanded'"
    ).fetchone()[0]

    ab_rows = reg_inst.query("SELECT id, name FROM abilities")
    mapped_abilities = [
        str(r.get("name") or r.get("id"))
        for r in ab_rows
        if str(r.get("name") or "").strip().lower() in ABILITY_NAME_TO_ID
        or str(r.get("id") or "").strip().lower() in ABILITY_NAME_TO_ID
    ]

    species_status: Dict[str, Dict[str, object]] = {}
    for sp in REG_MD_KEY_SPECIES:
        row = reg_inst.get_pokemon(sp)
        species_status[sp] = {
            "in_duckdb": row is not None,
            "types": row.get("types") if row else None,
        }

    return {
        "regulation": reg,
        "showdown_dir": str(sd_dir.relative_to(REPO_ROOT)),
        "munchstats_archive_dir": str(ms_dir.relative_to(REPO_ROOT)),
        "archive_tournaments": len([p for p in ms_dir.iterdir() if p.is_dir()]) if ms_dir.exists() else 0,
        "manifest": manifest,
        "duckdb_counts": {
            "pokedex": counts[0],
            "moves": counts[1],
            "items": counts[2],
            "abilities": counts[3],
            "conditions": counts[4],
            "tournament_standings": counts[5],
        },
        "mapped_tensor_abilities": len(mapped_abilities),
        "has_commanded_condition": bool(has_commanded),
        "key_species": species_status,
    }


def _audit_full_reg_md_calc_parity() -> Dict[str, object]:
    """Verify 6-stat & damage calc parity across every playable Regulation M-D Pokédex species."""
    with use_regulation("reg_md") as reg_md:
        calc = get_champions_calc()
        pokedex_rows = reg_md.query("SELECT id, name, baseStats FROM pokedex")
        reqs: List[DamageCalcRequest] = []
        meta: List[tuple[str, Dict[str, int]]] = []
        for row in pokedex_rows:
            sp = str(row["name"])
            if sp.lower() == "floette":
                continue
            raw_bs = row["baseStats"]
            bs = json.loads(raw_bs) if isinstance(raw_bs, str) else dict(raw_bs)
            reqs.append(
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(species=sp, nature="Serious", sp={}),
                    defender=CalcPokemonSpec(species="Incineroar", nature="Serious", sp={}),
                    move=CalcMoveSpec(name="Facade"),
                    field=CalcFieldSpec(game_type="Doubles"),
                )
            )
            meta.append((sp, bs))

        results = calc.calculate_batch(reqs)
        failures: List[tuple[str, str | None]] = []
        stat_diffs: List[tuple[str, str, object, int]] = []
        for (sp, bs), res in zip(meta, results):
            if not res.ok:
                failures.append((sp, res.error))
                continue
            exp_hp = 1 if sp.lower() == "shedinja" else int(bs["hp"]) + 75
            if res.attacker_max_hp != exp_hp:
                stat_diffs.append((sp, "hp", res.attacker_max_hp, exp_hp))
            for st_key in ("atk", "def", "spa", "spd", "spe"):
                exp_v = int(bs[st_key]) + 20
                got_v = res.attacker_stats.get(st_key)
                if got_v != exp_v:
                    stat_diffs.append((sp, st_key, got_v, exp_v))

        return {
            "tested_species": len(reqs),
            "calc_failures_count": len(failures),
            "calc_failures": failures[:10],
            "stat_mismatches_count": len(stat_diffs),
            "stat_mismatches": stat_diffs[:10],
        }


def main() -> int:
    mc_audit = _audit_regulation("reg_mc")
    md_audit = _audit_regulation("reg_md")

    mc_reg = get_registry("reg_mc")
    md_reg = get_registry("reg_md")
    mc_sp = {str(r["name"]) for r in mc_reg.query("SELECT name FROM pokedex")}
    md_sp = {str(r["name"]) for r in md_reg.query("SELECT name FROM pokedex")}
    mc_ab = {str(r["name"]) for r in mc_reg.query("SELECT name FROM abilities")}
    md_ab = {str(r["name"]) for r in md_reg.query("SELECT name FROM abilities")}
    mc_mv = {str(r["name"]) for r in mc_reg.query("SELECT name FROM moves")}
    md_mv = {str(r["name"]) for r in md_reg.query("SELECT name FROM moves")}
    mc_it = {str(r["name"]) for r in mc_reg.query("SELECT name FROM items")}
    md_it = {str(r["name"]) for r in md_reg.query("SELECT name FROM items")}

    added_sp = sorted(md_sp - mc_sp)
    added_megas = [s for s in added_sp if "-Mega" in s]
    unmapped_md_abilities = sorted(
        ab for ab in (md_ab - mc_ab) if ab.lower() not in ABILITY_NAME_TO_ID
    )

    with use_regulation("reg_md"):
        calc = get_champions_calc()
        probes = calc.calculate_batch(
            [
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(
                        species="Heatran-Mega",
                        ability="Water Compaction",
                        nature="Modest",
                        sp={"hp": 20, "spa": 32, "spe": 14},
                    ),
                    defender=CalcPokemonSpec(
                        species="Dondozo",
                        ability="Unaware",
                        item="Assault Vest",
                        nature="Careful",
                        sp={"hp": 32, "spd": 20, "def": 14},
                    ),
                    move=CalcMoveSpec(name="Magma Storm"),
                    field=CalcFieldSpec(game_type="Doubles"),
                ),
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(
                        species="Regieleki",
                        ability="Transistor",
                        item="Choice Specs",
                        nature="Timid",
                        sp={"spa": 32, "spe": 32, "hp": 2},
                    ),
                    defender=CalcPokemonSpec(
                        species="Dondozo",
                        nature="Careful",
                        sp={"hp": 32, "spd": 32},
                    ),
                    move=CalcMoveSpec(name="Thunder Cage"),
                    field=CalcFieldSpec(game_type="Doubles"),
                ),
            ]
        )

    parity = _audit_full_reg_md_calc_parity()
    report = {
        "tensor_schema": {
            "MON_DIM": MON_DIM,
            "AbilityID_COUNT": len(AbilityID) - 1,
            "ItemID_COUNT": len(ItemID) - 1,
            "AbilityID.COMMANDER": int(AbilityID.COMMANDER),
            "AbilityID.WATER_COMPACTION": int(AbilityID.WATER_COMPACTION),
            "AbilityID.SPECIAL_ORDER": int(AbilityID.SPECIAL_ORDER),
            "FieldOpID.ORDER_UP": int(FieldOpID.ORDER_UP),
            "FieldOpID.HP_SCALED_POWER": int(FieldOpID.HP_SCALED_POWER),
            "MonIdx.COMMANDING_FLAG": int(MonIdx.COMMANDING_FLAG),
            "MonIdx.COMMANDED_FORM": int(MonIdx.COMMANDED_FORM),
        },
        "delta_reg_mc_to_reg_md": {
            "added_species": added_sp,
            "added_megas": added_megas,
            "added_abilities": sorted(md_ab - mc_ab),
            "unmapped_delta_abilities": unmapped_md_abilities,
            "added_moves": sorted(md_mv - mc_mv),
            "added_items": sorted(md_it - mc_it),
        },
        "regulations": {
            "reg_mc": mc_audit,
            "reg_md": md_audit,
        },
        "reg_md_full_calc_parity": parity,
        "damage_calc_zero_day_probes": [
            {
                "ok": p.ok,
                "error": p.error,
                "rolls_count": len(p.rolls_16),
                "min_damage": p.min_damage,
                "max_damage": p.max_damage,
            }
            for p in probes
        ],
    }
    print(json.dumps(report, indent=2))
    all_ok = (
        all(p.ok and len(p.rolls_16) == 16 and p.max_damage > 0 for p in probes)
        and parity["calc_failures_count"] == 0
        and parity["stat_mismatches_count"] == 0
    )
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
