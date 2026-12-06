# -*- coding: utf-8 -*-
"""Zero-Hallucination Witness Payload & Game-Theoretic Prompt Builders.

Pure domain module (`src/engine/telemetry/`): zero HTTP, web framework, or
external LLM SDK dependencies. Extracts strictly grounded numerical facts
from Tensor Core turn audits or CSV telemetry rows and constructs concise
system/user prompts and deterministic fallback game-theory commentary.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

_REPO_ROOT = Path(__file__).resolve().parents[3]
_CONTRACT_CACHE: Dict[str, str] = {}


def load_agentic_coaching_contract(regulation: str = "reg_md") -> str:
    """Return a concise, cached distillation of `.agents/` VGC coaching rules & skill tags."""
    reg_norm = "reg_mc" if str(regulation or "").strip().lower() in ("reg_mc", "reg m-c") else "reg_md"
    if reg_norm in _CONTRACT_CACHE:
        return _CONTRACT_CACHE[reg_norm]

    compendium_path = _REPO_ROOT / ".agents" / "rules" / "champions_mechanics_compendium.md"
    skill_path = _REPO_ROOT / ".agents" / "skills" / "battle-telemetry-feedback" / "SKILL.md"
    comp_exists = compendium_path.is_file()
    skill_exists = skill_path.is_file()

    reg_clause = (
        "REG M-C INVARIANTS: Champions Lv.50, 66 total SP (<=32/stat), mandatory 31 IVs, "
        "Mega Evolution at Priority +5.5 (instant speed recalc), NO Terastallization; no Choice Band/Specs/Assault Vest/Commander."
        if reg_norm == "reg_mc"
        else "REG M-D INVARIANTS: Champions Lv.50, 66 total SP (<=32/stat), mandatory 31 IVs, "
        "Mega Evolution at Priority +5.5 (instant speed recalc), NO Terastallization. "
        "Active Reg M-D tools: Commander (+2 omniboost Dondozo, untargetable Tatsugiri, Order Up boosts), "
        "Special Order (+1 SpA Mega Tatsugiri), Choice Band/Specs, Assault Vest, Weakness Policy, Orbs, Mirror Herb, "
        "Transistor, Dragon's Maw, Costar, Water Compaction, Storm Drain, Download, 2.0x Toxic Boost, Dragon Energy."
    )
    tags_clause = (
        "TAGS: [LEAD_EVAL], [MEGA_DECISION], [SPEED_INITIATIVE], [ITEM_TRIGGER], "
        "[WEATHER_TERRAIN], [VARIANCE_AUDIT], [NASH_REGRET]."
    )
    clarity_clause = (
        "COACHING VOICE & CLARITY MANDATE (VGC + Accessible Game Theory): "
        "Sound like a sharp, approachable VGC Doubles head coach talking to a real player — NEVER dump dry floats. "
        "Blend authentic VGC concepts (Protect, positioning, Speed control, double-up, chip, KO range, item/ability triggers, RNG variance) "
        "with game-theory terms explained in plain language so even a casual player instantly gets it: "
        "explain Nash equilibrium as the safest unexploitable play, Regret as value leaked vs. the best line, "
        "CVaR_0.10 as the worst-10% bad-luck floor (crit/miss/high roll), and strict dominance (IEDS) as a line strictly outclassed "
        "against every rival reply. Always end with 1 concrete, actionable adjustment."
    )
    contract = f"{reg_clause}\n{tags_clause}\n{clarity_clause}"
    if comp_exists and skill_exists:
        contract = f"[GROUNDED: AGENTS.md + champions_mechanics_compendium.md + battle-telemetry-feedback]\n{contract}"
    _CONTRACT_CACHE[reg_norm] = contract
    return contract


def build_turn_witness_payload(turn_row: Dict[str, Any]) -> Dict[str, Any]:
    """Extract a compact, zero-hallucination numerical witness dictionary from a turn audit or CSV row."""
    row = dict(turn_row or {})
    actual = row.get("actual_action") or {}
    top_list = row.get("top_actions") or []
    top0 = top_list[0] if top_list else {}
    opp_top_list = row.get("opp_top_actions") or []
    opp_top0 = opp_top_list[0] if opp_top_list else {}
    events = row.get("events") or {}
    field = row.get("field") or {}
    ls = row.get("luck_vs_skill") or {}

    turn_num = int(row.get("turn") or row.get("turn_number") or 1)
    if "actual_action" in row and isinstance(actual, dict):
        nash_val = float(row.get("nash_value", 0.0) or 0.0)
        qre_val = float(row.get("qre_value", 0.0) or 0.0)
        actual_ev = float(actual.get("risk_ev", 0.0) or 0.0)
        cvar10 = float(actual.get("cvar10", 0.0) or 0.0)
        nash_regret = float(actual.get("nash_regret", 0.0) or 0.0)
        nash_pct = float(actual.get("nash_pct", 0.0) or 0.0)
        ieds_survived = bool(actual.get("survived_strict_ieds", True))
        dominated_by = str((actual.get("strict_dominated_by") or {}).get("desc") or "")
        worst_counter = str(actual.get("worst_counter_desc") or "")
        security_floor = float(actual.get("security_floor", cvar10) or 0.0)
        verdict_key = str(row.get("verdict_key") or "")
        skill_delta = float(ls.get("decision_skill_delta", 0.0) or 0.0)
        luck_delta = float(ls.get("rng_downside_exposure", 0.0) or 0.0)
        actual_desc = str(actual.get("desc") or "").strip()
        opp_desc = str(actual.get("opp_actual_desc") or "").strip()
        top_desc = str(top0.get("desc") or actual_desc).strip()
        opp_top_desc = str(opp_top0.get("desc") or opp_desc).strip()
        raw_tags = row.get("telemetry_tags") or []
        tags = []
        if isinstance(raw_tags, str):
            tags = [tok for tok in raw_tags.split() if tok.startswith("[") and tok.endswith("]")]
        else:
            for t in raw_tags:
                if isinstance(t, dict) and t.get("tag"):
                    tags.append(str(t["tag"]))
                elif isinstance(t, str) and t.strip():
                    tags.append(t.strip())
        dmg_t2 = None
        dmg_t1 = None
        variance_str = ", ".join(
            lbl
            for lbl, cnt in (
                ("crits", len(events.get("crits") or [])),
                ("misses", len(events.get("misses") or [])),
                ("flinches", len(events.get("flinches") or [])),
                ("megas", len(events.get("megas") or [])),
            )
            if cnt > 0
        )
    else:
        # CSV / DuckDB telemetry_turns row fallback
        nash_val = float(row.get("nash_value", 0.0) or 0.0)
        qre_val = float(row.get("qre_value", 0.0) or 0.0)
        actual_ev = float(row.get("actual_ev", 0.0) or 0.0)
        cvar10 = float(row.get("cvar_10", row.get("cvar10", 0.0)) or 0.0)
        nash_regret = float(row.get("nash_regret", 0.0) or 0.0)
        nash_pct = float(row.get("nash_pct", 0.0) or 0.0)
        ieds_survived = bool(row.get("ieds_survived", True))
        dominated_by = str(row.get("strict_dominated_by") or "")
        worst_counter = ""
        security_floor = cvar10
        verdict_key = str(row.get("verdict_key") or "")
        skill_delta = float(row.get("skill_delta", 0.0) or 0.0)
        luck_delta = float(row.get("luck_delta", 0.0) or 0.0)
        t1_act = " / ".join(
            x for x in (str(row.get("trainer_1_active_1") or ""), str(row.get("trainer_1_active_2") or "")) if x and x != "None"
        )
        t2_act = " / ".join(
            x for x in (str(row.get("trainer_2_active_1") or ""), str(row.get("trainer_2_active_2") or "")) if x and x != "None"
        )
        actual_desc = f"{t1_act}: {row.get('trainer_1_moves') or 'Recorded moves'}".strip(": ")
        opp_desc = f"{t2_act}: {row.get('trainer_2_moves') or 'Recorded moves'}".strip(": ")
        top_desc = str(row.get("top_nash_action") or actual_desc).strip()
        opp_top_desc = opp_desc
        dmg_t2 = float(row.get("damage_dealt_to_trainer_2", 0.0) or 0.0)
        dmg_t1 = float(row.get("damage_dealt_to_trainer_1", 0.0) or 0.0)
        variance_str = str(row.get("variance_events") or "").strip()
        raw_tags = str(row.get("telemetry_tags") or "").strip()
        tags = [tok for tok in raw_tags.split() if tok.startswith("[") and tok.endswith("]")]
        if not tags:
            if turn_num == 1:
                tags.append("[LEAD_EVAL]")
            if variance_str and variance_str.lower() not in ("none", ""):
                tags.append("[VARIANCE_AUDIT]")
            if row.get("weather") or row.get("terrain") or row.get("field_conditions"):
                tags.append("[WEATHER_TERRAIN]")
            if not tags:
                tags.append("[NASH_REGRET]")

    return {
        "turn": turn_num,
        "verdict_key": verdict_key,
        "nash_value": round(nash_val, 4),
        "qre_value": round(qre_val, 4),
        "actual_ev": round(actual_ev, 4),
        "cvar10": round(cvar10, 4),
        "nash_regret": round(nash_regret, 4),
        "nash_pct": round(nash_pct, 1),
        "skill_delta": round(skill_delta, 4),
        "luck_delta": round(luck_delta, 4),
        "ieds_survived": bool(ieds_survived),
        "strict_dominated_by": dominated_by,
        "worst_counter": worst_counter,
        "security_floor": round(security_floor, 4),
        "actual_action": actual_desc,
        "opp_actual_action": opp_desc,
        "top_nash_action": top_desc,
        "opp_top_response": opp_top_desc,
        "weather": str(field.get("weather") or row.get("weather") or "None"),
        "terrain": str(field.get("terrain") or row.get("terrain") or "None"),
        "variance": variance_str or "None",
        "damage_dealt_to_trainer_2_pct": dmg_t2,
        "damage_dealt_to_trainer_1_pct": dmg_t1,
        "tags": tags or ["[NASH_REGRET]"],
    }


def build_game_theory_comment_messages(
    witness: Dict[str, Any],
    lang: str = "en",
    regulation: str = "reg_md",
) -> List[Dict[str, str]]:
    """Construct strict skill-grounded chat messages constraining a local LLM to witness facts only."""
    use_es = str(lang or "en").strip().lower().startswith("es")
    contract = load_agentic_coaching_contract(regulation)
    if use_es:
        sys_msg = (
            f"Eres el Head Coach de VGC y teoría de juegos de Coach Porygon VGC.\n{contract}\n"
            "ESTILO EN ESPAÑOL (VGC + Teoría de Juegos clara para cualquier jugador):\n"
            "- Escribe en español natural de VGC (Protección, cambio, control de velocidad, doble foco, desgaste, rango de KO, momentum).\n"
            "- Mezcla conceptos de teoría de juegos (equilibrio de Nash, regret/costo, CVaR₁₀ o piso de mala suerte, jugada dominada) "
            "explicándolos de forma sencilla para que incluso un jugador casual entienda al instante POR QUÉ la jugada funcionó o cedió ventaja.\n"
            "- Formato: empieza con las etiquetas [TAG] del testigo y escribe 2 a 3 oraciones claras y accionables.\n"
            "- REGLA ESTRICTA CERO ALUCINACIONES: usa SOLO Pokémon, movimientos, números y eventos presentes en el testigo JSON. "
            "Nunca inventes movimientos, stats, rolls ni habilidades fuera del testigo."
        )
        user_msg = (
            f"Testigo JSON del Turno {witness.get('turn', 1)}:\n"
            f"{json.dumps(witness, ensure_ascii=False, indent=2)}\n"
            "Redacta un comentario breve de coach VGC (2-3 oraciones) explicando: "
            "(1) por qué la línea elegida ganó o cedió valor (regret) frente al equilibrio de Nash, "
            "(2) qué tan expuesto quedaste al castigo rival o al peor 10% de mala suerte (CVaR₁₀ / RNG), y "
            "(3) 1 ajuste práctico para el próximo turno."
        )
    else:
        sys_msg = (
            f"You are the VGC Doubles & Game-Theory Head Coach for Coach Porygon VGC.\n{contract}\n"
            "ENGLISH VOICE (Natural VGC + Casual-Friendly Game Theory):\n"
            "- Speak like a real VGC coach (Protect, positioning, Speed control, double-up, chip damage, KO ranges, momentum).\n"
            "- Blend game-theory terms (Nash equilibrium, regret, CVaR₁₀ bad-luck floor, strictly dominated play) with plain-English "
            "explanations so even a casual player immediately grasps WHY the play gained or leaked value on the board.\n"
            "- Format: start with the witness [TAG] markers and write 2 to 3 crisp, actionable sentences.\n"
            "- STRICT ZERO-HALLUCINATION RULE: use ONLY Pokémon, moves, numbers, and events inside the witness JSON. "
            "Never invent unrecorded moves, stats, damage rolls, or abilities."
        )
        user_msg = (
            f"Witness JSON for Turn {witness.get('turn', 1)}:\n"
            f"{json.dumps(witness, ensure_ascii=False, indent=2)}\n"
            "Write a clear 2-3 sentence VGC coaching note covering: "
            "(1) why the played line held equilibrium or leaked value (Nash regret) vs the #1 line, "
            "(2) how exposed it was to the rival's worst punish or worst-10% bad-luck floor (CVaR₁₀ / RNG vs skill), and "
            "(3) 1 concrete adjustment for next time."
        )
    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": user_msg},
    ]


def build_deterministic_fallback_comment(
    witness: Dict[str, Any],
    lang: str = "en",
) -> str:
    """Render an accessible VGC + game-theoretic witness comment when the local LLM endpoint is offline."""
    use_es = str(lang or "en").strip().lower().startswith("es")
    turn_n = int(witness.get("turn") or 1)
    tags_str = " ".join(str(t) for t in (witness.get("tags") or ["[NASH_REGRET]"]))
    nash_v = float(witness.get("nash_value", 0.0) or 0.0)
    regret = float(witness.get("nash_regret", 0.0) or 0.0)
    cvar10 = float(witness.get("cvar10", 0.0) or 0.0)
    act = str(witness.get("actual_action") or "recorded line")
    top_act = str(witness.get("top_nash_action") or act)
    dom = str(witness.get("strict_dominated_by") or "").strip()
    worst_c = str(witness.get("worst_counter") or "").strip()
    var = str(witness.get("variance") or "None")

    if witness.get("damage_dealt_to_trainer_2_pct") is not None and regret == 0.0 and act == top_act:
        d2 = float(witness.get("damage_dealt_to_trainer_2_pct") or 0.0)
        d1 = float(witness.get("damage_dealt_to_trainer_1_pct") or 0.0)
        if use_es:
            var_txt = f"Eventos de RNG: {var}." if var and var.lower() != "none" else "Sin eventos extremos de RNG."
            return (
                f"{tags_str} T{turn_n}: Con ({act}) intercambiaste {d2:.1f}% de daño al rival por {d1:.1f}% recibido. "
                f"{var_txt}"
            )
        var_txt = f"RNG events logged: {var}." if var and var.lower() != "none" else "Clean RNG turn with no extreme variance."
        return (
            f"{tags_str} T{turn_n}: Clicking ({act}) traded {d2:.1f}% HP onto the opponent for {d1:.1f}% taken. "
            f"{var_txt}"
        )

    if use_es:
        dom_note = f" Esta línea quedó estrictamente dominada (otra opción cubre mejor toda respuesta rival): ({dom})." if dom else ""
        counter_note = f" El mayor castigo rival aquí era ({worst_c})." if worst_c and worst_c != "N/A" else ""
        cvar_note = f"piso de mala suerte CVaR₁₀ de {cvar10:+.2f}"
        if regret <= 0.03 and act == top_act:
            return (
                f"{tags_str} T{turn_n}: Buena lectura VGC con ({act}) — mantuviste el equilibrio de Nash ({nash_v:+.2f}) "
                f"con un {cvar_note}, sin ceder ventaja gratuita.{counter_note}"
            )
        return (
            f"{tags_str} T{turn_n}: ({act}) cedió {regret:.2f} de ventaja (regret frente al equilibrio de Nash {nash_v:+.2f}) "
            f"con un {cvar_note}.{counter_note}{dom_note} "
            f"Ajuste práctico: priorizar ({top_act}) para proteger tu posicionamiento y recortar el riesgo del turno."
        )

    dom_note = f" This line was strictly dominated (outclassed against every rival reply) by ({dom})." if dom else ""
    counter_note = f" The opponent's sharpest punish was ({worst_c})." if worst_c and worst_c != "N/A" else ""
    cvar_note = f"worst-10% bad-luck floor (CVaR₁₀) of {cvar10:+.2f}"
    if regret <= 0.03 and act == top_act:
        return (
            f"{tags_str} T{turn_n}: Solid VGC click with ({act}) — you stayed right on the Nash equilibrium ({nash_v:+.2f}) "
            f"with a {cvar_note}, leaving zero free value on the table.{counter_note}"
        )
    return (
        f"{tags_str} T{turn_n}: ({act}) leaked {regret:.2f} in Nash regret (equilibrium {nash_v:+.2f}) "
        f"with a {cvar_note}.{counter_note}{dom_note} "
        f"Adjustment: pivot to ({top_act}) to tighten your board positioning and cushion against bad RNG."
    )
