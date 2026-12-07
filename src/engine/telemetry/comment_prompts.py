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
from typing import Any, Dict, List, Optional, Sequence

from engine.game_rules import normalize_regulation_id

_REPO_ROOT = Path(__file__).resolve().parents[3]
_CONTRACT_CACHE: Dict[str, str] = {}


def load_agentic_coaching_contract(regulation: str = "reg_md", style: str = "vgc") -> str:
    """Return a concise, cached distillation of `.agents/` VGC coaching rules & skill tags."""
    reg_norm = normalize_regulation_id(regulation, default="reg_md")
    is_sci = str(style or "vgc").strip().lower() in ("sci", "scientific", "cientifico", "científico")
    cache_key = f"{reg_norm}:{'sci' if is_sci else 'vgc'}"
    if cache_key in _CONTRACT_CACHE:
        return _CONTRACT_CACHE[cache_key]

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
        "[WEATHER_TERRAIN], [VARIANCE_AUDIT], [NASH_REGRET], [CLOSED_SHEET_BO1]."
    )
    clarity_clause = (
        "CLARITY MANDATE (SCIENTIFIC): Ground every claim strictly in the JSON witness or DuckDB rows; "
        "cite formal Nash equilibrium, QRE, IEDS strict dominance, and CVaR_10 metrics concisely; end with 1 concrete adjustment."
        if is_sci
        else "CLARITY MANDATE (VGC TOURNAMENT): Sound like a sharp VGC Doubles head coach talking to a real player — "
        "focus on Protect, positioning, Speed control, double-up pressure, KO ranges, item/ability triggers, and bad-luck floors. "
        "Avoid dry academic math jargon; always end with 1 concrete, actionable adjustment."
    )
    contract = f"{reg_clause}\n{tags_clause}\n{clarity_clause}"
    if comp_exists and skill_exists:
        contract = f"[GROUNDED: AGENTS.md + champions_mechanics_compendium.md + battle-telemetry-feedback]\n{contract}"
    _CONTRACT_CACHE[cache_key] = contract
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
        dom_raw = actual.get("strict_dominated_by")
        dominated_by = str(dom_raw.get("desc") if isinstance(dom_raw, dict) else (dom_raw or ""))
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
    style: str = "vgc",
) -> List[Dict[str, str]]:
    """Construct ultra-concise 4-mode (`EN/ES × VGC/Scientific`) witness-grounded messages."""
    use_es = str(lang or "en").strip().lower().startswith("es")
    is_sci = str(style or "vgc").strip().lower() in ("sci", "scientific", "cientifico", "científico")
    contract = load_agentic_coaching_contract(regulation, style=style)

    if use_es:
        if is_sci:
            voice_rules = (
                "MODO CIENTÍFICO (ESPAÑOL · ULTRA CONCISO):\n"
                "- Máximo 1 a 2 oraciones (<= 45 palabras en total). Empieza con las etiquetas [TAG] del testigo.\n"
                "- Cita métricas formales exactas del testigo JSON: Equilibrio de Nash, QRE, IEDS (dominancia estricta) y CVaR₁₀.\n"
                "- Cierra con la línea óptima exacta del testigo."
            )
        else:
            voice_rules = (
                "MODO VGC COMPETITIVO (ESPAÑOL · ULTRA CONCISO):\n"
                "- Máximo 1 a 2 oraciones cortas y directas (<= 45 palabras en total). Empieza con las etiquetas [TAG] del testigo.\n"
                "- Habla como coach real de VGC (Protección, cambio, control de velocidad, doble foco, rango de KO, piso de mala suerte).\n"
                "- PROHIBIDO usar jerga matemática cruda (NO escribas IEDS, QRE, CVaR_10 ni Minimax); traduce todo a lectura de mesa y da 1 ajuste concreto."
            )
        sys_msg = (
            f"Eres el Head Coach de Coach Porygon VGC.\n{contract}\n{voice_rules}\n"
            "- REGLA CERO ALUCINACIONES: usa SOLO Pokémon, movimientos, números y eventos presentes en el testigo JSON."
        )
        user_msg = (
            f"Testigo Turno {witness.get('turn', 1)}: {json.dumps(witness, ensure_ascii=False)}\n"
            "Escribe tu nota en máximo 45 palabras (1-2 oraciones): qué ganó o cedió la jugada, riesgo recibido y el mejor ajuste."
        )
    else:
        if is_sci:
            voice_rules = (
                "SCIENTIFIC MODE (ENGLISH · ULTRA-CONCISE):\n"
                "- Strictly 1 to 2 sentences (<= 45 words total). Start with the witness [TAG] markers.\n"
                "- Cite exact formal metrics from the witness JSON: Nash equilibrium, QRE, strict IEDS dominance, and CVaR₁₀.\n"
                "- End with the exact top equilibrium line."
            )
        else:
            voice_rules = (
                "VGC TOURNAMENT MODE (ENGLISH · ULTRA-CONCISE):\n"
                "- Strictly 1 to 2 punchy sentences (<= 45 words total). Start with the witness [TAG] markers.\n"
                "- Speak pure VGC Doubles coach language (Protect, positioning, Speed control, double-up, KO range, worst-luck floor).\n"
                "- NEVER output raw math identifiers (do NOT write IEDS, QRE, CVaR_10, or Minimax); end with 1 concrete adjustment."
            )
        sys_msg = (
            f"You are the Head Coach for Coach Porygon VGC.\n{contract}\n{voice_rules}\n"
            "- STRICT ZERO-HALLUCINATION RULE: use ONLY Pokémon, moves, numbers, and events inside the witness JSON."
        )
        user_msg = (
            f"Turn {witness.get('turn', 1)} Witness: {json.dumps(witness, ensure_ascii=False)}\n"
            "Write your note in at most 45 words (1-2 sentences): why the play held or leaked value, risk exposure, and best adjustment."
        )

    return [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": user_msg},
    ]


def build_deterministic_fallback_comment(
    witness: Dict[str, Any],
    lang: str = "en",
    style: str = "vgc",
) -> str:
    """Render a concise 1–2 sentence (`<= 45 words`) 4-mode witness comment when Ollama is offline."""
    use_es = str(lang or "en").strip().lower().startswith("es")
    is_sci = str(style or "vgc").strip().lower() in ("sci", "scientific", "cientifico", "científico")
    turn_n = int(witness.get("turn") or 1)
    tags_str = " ".join(str(t) for t in (witness.get("tags") or ["[NASH_REGRET]"]))
    nash_v = float(witness.get("nash_value", 0.0) or 0.0)
    qre_v = float(witness.get("qre_value", 0.0) or 0.0)
    regret = float(witness.get("nash_regret", 0.0) or 0.0)
    cvar10 = float(witness.get("cvar10", 0.0) or 0.0)
    act = str(witness.get("actual_action") or "recorded line")
    top_act = str(witness.get("top_nash_action") or act)
    dom = str(witness.get("strict_dominated_by") or "").strip()
    var = str(witness.get("variance") or "None")

    if witness.get("damage_dealt_to_trainer_2_pct") is not None and regret == 0.0 and act == top_act:
        d2 = float(witness.get("damage_dealt_to_trainer_2_pct") or 0.0)
        d1 = float(witness.get("damage_dealt_to_trainer_1_pct") or 0.0)
        if use_es:
            var_txt = f"RNG: {var}." if var and var.lower() != "none" else "Turno limpio de RNG."
            return f"{tags_str} T{turn_n}: ({act}) cambió {d2:.1f}% de daño al rival por {d1:.1f}% recibido. {var_txt}"
        var_txt = f"RNG: {var}." if var and var.lower() != "none" else "Clean RNG turn."
        return f"{tags_str} T{turn_n}: ({act}) traded {d2:.1f}% damage dealt for {d1:.1f}% taken. {var_txt}"

    if is_sci:
        if use_es:
            dom_txt = f" Dominada por IEDS ante ({dom})." if dom else ""
            if regret <= 0.03 and act == top_act:
                return (
                    f"{tags_str} T{turn_n}: ({act}) sostuvo el Equilibrio de Nash ({nash_v:+.2f}, QRE {qre_v:+.2f}, "
                    f"CVaR_10 {cvar10:+.2f}) con regret {regret:.2f}."
                )
            return (
                f"{tags_str} T{turn_n}: ({act}) generó Nash_Utility_Loss {regret:.2f} vs Nash ({nash_v:+.2f}, "
                f"CVaR_10 {cvar10:+.2f}).{dom_txt} Óptimo: ({top_act})."
            )
        dom_txt = f" Strictly dominated under IEDS by ({dom})." if dom else ""
        if regret <= 0.03 and act == top_act:
            return (
                f"{tags_str} T{turn_n}: ({act}) held Nash_Eq_Value ({nash_v:+.2f}, QRE {qre_v:+.2f}, "
                f"CVaR_10 {cvar10:+.2f}) with {regret:.2f} regret."
            )
        return (
            f"{tags_str} T{turn_n}: ({act}) incurred {regret:.2f} Nash_Utility_Loss vs equilibrium ({nash_v:+.2f}, "
            f"CVaR_10 {cvar10:+.2f}).{dom_txt} Optimal: ({top_act})."
        )

    # Pure VGC Mode (concise, zero raw math tokens)
    if use_es:
        if regret <= 0.03 and act == top_act:
            return (
                f"{tags_str} T{turn_n}: Gran turno con ({act}) — aseguraste la línea más sólida ({nash_v:+.2f}) "
                f"cuidando el piso de mala suerte ({cvar10:+.2f})."
            )
        return (
            f"{tags_str} T{turn_n}: ({act}) cedió {regret:.2f} de ventaja en mesa (piso de mala suerte {cvar10:+.2f}). "
            f"Mejor línea: ({top_act}) para cubrir el castigo rival."
        )

    if regret <= 0.03 and act == top_act:
        return (
            f"{tags_str} T{turn_n}: Sharp call clicking ({act}) — you locked the safest board line ({nash_v:+.2f}) "
            f"with a solid bad-luck floor ({cvar10:+.2f})."
        )
    return (
        f"{tags_str} T{turn_n}: ({act}) gave up {regret:.2f} board value (bad-luck floor {cvar10:+.2f}). "
        f"Stronger line: ({top_act}) to cover the rival punish."
    )


DUCKDB_COACH_SCHEMA_REFERENCE: str = (
    "LIVE DUCKDB TABLES (Read-Only SQL via <duckdb_query>SELECT ...</duckdb_query>, max 25 rows, NO markdown fences):\n"
    "1. Mechanics & Regional Tournament Meta DB:\n"
    "   - pokedex(id, name, types, hp, atk, def, spa, spd, spe, abilities, requiredItem, baseSpecies, forme)\n"
    "   - moves(id, name, type, category, basePower, accuracy, priority, target, pp, secondary, status, weather, terrain, boosts)\n"
    "   - items(id, name, megaStone, itemUser, isBerry, isChoice, isGem, boosts, fling)\n"
    "   - abilities(id, name, rating, flags, suppressWeather)\n"
    "   - tournament_team_slots(tournament_id, player_name, placement, day_reached, weight, species, item, ability, nature, moves)\n"
    "     (For top regional usage, aggregate COUNT(*) or SUM(weight) GROUP BY species on tournament_team_slots!)\n"
    "2. Player Studio & Telemetry DB:\n"
    "   - ots_rosters(roster_id, display_name, trainer_hint, team_scope, regulation, archetype, opponent_elo, paste_text)\n"
    "   - telemetry_turns(team_folder, match_id, turn, regulation, format_name, game_number, trainer_1, trainer_2, "
    "trainer_1_active_1, trainer_1_active_2, trainer_2_active_1, trainer_2_active_2, trainer_1_moves, trainer_2_moves, "
    "winner, nash_value, actual_ev, cvar_10, nash_regret, verdict_key, telemetry_tags, comment)\n"
    "   - lead_lab_runs(run_id, matchup_hash, t1_name, t2_name, preset, global_nash_value, created_at)"
)


def build_training_qa_messages(
    question: str,
    dossier: Dict[str, Any],
    lang: str = "en",
    style: str = "vgc",
    regulation: str = "reg_md",
    history: Optional[Sequence[Dict[str, str]]] = None,
    enable_sql_tool: bool = False,
) -> List[Dict[str, str]]:
    """Construct general-purpose VGC + Live DuckDB chat messages with optional read-only SQL tool-calling."""
    use_es = str(lang or "en").strip().lower().startswith("es")
    is_sci = str(style or "vgc").strip().lower() in ("sci", "scientific", "cientifico", "científico")
    contract = load_agentic_coaching_contract(regulation, style=style)
    clean_q = str(question or "").strip()

    sql_rule_es = (
        f"\n- CONEXIÓN SQL DUCKDB EN VIVO: si necesitas consultar stats, movimientos, uso de torneos, otros equipos guardados o telemetría que NO aparezcan ya en el JSON de contexto, responde ÚNICAMENTE con una consulta SQL de solo lectura envuelta así: <duckdb_query>SELECT ...</duckdb_query> (sin texto extra; no mezcles tablas de Mechanics DB y Studio DB en la misma consulta).\n{DUCKDB_COACH_SCHEMA_REFERENCE}"
        if enable_sql_tool
        else ""
    )
    sql_rule_en = (
        f"\n- LIVE DUCKDB SQL TOOL: if you need Pokédex stats, moves, tournament usage, other saved teams, or cross-team telemetry NOT already in the attached Context JSON, output ONLY a single read-only SQL query wrapped in <duckdb_query>SELECT ...</duckdb_query> (no extra text; query either Mechanics DB tables or Studio DB tables in a single query).\n{DUCKDB_COACH_SCHEMA_REFERENCE}"
        if enable_sql_tool
        else ""
    )

    if use_es:
        reg_mode = (
            "Usa terminología científica precisa (Equilibrio de Nash, QRE, IEDS, CVaR₁₀) cuando cites métricas de partidas o simulaciones."
            if is_sci
            else "Usa lenguaje claro y directo de coach competitivo VGC (leads, posicionamiento, Protección, control de velocidad, coberturas, spreads 66-SP) sin jerga matemática cruda."
        )
        sys_msg = (
            f"Eres Coach Porygon, analista y estratega general de VGC (Pokémon Champions) conectado en vivo a DuckDB.\n{contract}\n"
            f"- {reg_mode}\n"
            "- Puedes hablar de CUALQUIER Pokémon, movimiento, objeto, habilidad, tendencia del meta, comparación entre todos los equipos guardados del jugador, telemetría global (Bo1 CTS y Bo3 OTS) o teoría general de teambuilding y spreads (Nivel 50, 31 IVs, 66 SP máx, 32 SP por stat, sin Teracristalización).\n"
            "- Usa el Contexto DuckDB JSON (y <duckdb_query> cuando haga falta) como fuente de verdad para números, sets y estadísticas registradas; nunca inventes cifras ni especies ilegales.\n"
            "- Formato limpio y legible: máximo 140 palabras, párrafos breves o viñetas cortas con **negritas** en datos clave, cero emojis decorativos."
            f"{sql_rule_es}"
        )
        user_msg = (
            f"Contexto DuckDB en Vivo (JSON):\n{json.dumps(dossier, ensure_ascii=False)}\n\n"
            f"Mensaje del jugador: {clean_q}"
        )
    else:
        reg_mode = (
            "Use formal game-theoretic terminology (Nash equilibrium, QRE, strict IEDS, CVaR₁₀) when citing simulation or telemetry metrics."
            if is_sci
            else "Use crisp tournament VGC coaching language (leads, positioning, Protect, speed control, coverage, 66-SP spreads) with zero raw math jargon."
        )
        sys_msg = (
            f"You are Coach Porygon, a general-purpose competitive VGC & Pokémon Champions strategist connected live to DuckDB.\n{contract}\n"
            f"- {reg_mode}\n"
            "- You are NOT limited to a single team: you can discuss ANY Champions Pokémon, move, item, ability, tournament meta trend, compare all saved teams in Team DB, audit cross-team Bo1 CTS & Bo3 OTS telemetry, or advise on general VGC teambuilding and 66-SP spread math (Lv.50, 31 IVs, 66 total SP, max 32 SP/stat, zero Terastallization).\n"
            "- Ground all factual stats, sets, and logged win rates in the Live DuckDB Context JSON (or fetch exact rows via <duckdb_query>); never invent numbers or illegal species.\n"
            "- Format cleanly: at most 140 words, concise paragraphs or short bullet points with **bold** key values, zero decorative emojis."
            f"{sql_rule_en}"
        )
        user_msg = (
            f"Live DuckDB Context (JSON):\n{json.dumps(dossier, ensure_ascii=False)}\n\n"
            f"Player Message: {clean_q}"
        )

    out_msgs: List[Dict[str, str]] = [{"role": "system", "content": sys_msg}]
    if history:
        for h in list(history)[-8:]:
            if not isinstance(h, dict):
                continue
            r_raw = str(h.get("role") or "").strip().lower()
            c_raw = str(h.get("content") or h.get("text") or "").strip()
            if not c_raw:
                continue
            role_norm = "assistant" if r_raw in ("assistant", "coach") else "user"
            out_msgs.append({"role": role_norm, "content": c_raw[:1200]})
    out_msgs.append({"role": "user", "content": user_msg})
    return out_msgs


def build_deterministic_qa_fallback(
    question: str,
    dossier: Dict[str, Any],
    lang: str = "en",
    style: str = "vgc",
) -> str:
    """Synthesize a concise, factual coaching answer directly from Live DuckDB Context when Ollama is offline."""
    use_es = str(lang or "en").strip().lower().startswith("es")
    is_sci = str(style or "vgc").strip().lower() in ("sci", "scientific", "cientifico", "científico")
    q_low = str(question or "").lower()

    matched_entities = dossier.get("matched_duckdb_entities") or {}
    matched_mons = matched_entities.get("pokemon") or []
    matched_moves = matched_entities.get("moves") or []
    matched_items = matched_entities.get("items") or []
    all_teams = dossier.get("all_saved_teams") or []
    global_tel = dossier.get("global_telemetry") or {}

    team_info = dossier.get("active_team") or {}
    team_name = str(team_info.get("name") or ("Tu equipo" if use_es else "Your active team"))
    species = ", ".join(team_info.get("species") or [])
    weak_types = ", ".join(
        (
            f"{w.get('type')} ({w.get('weak_count')})" if isinstance(w, dict) else str(w)
            for w in (dossier.get("top_defensive_weaknesses") or dossier.get("team_weaknesses") or [])
        )
    )
    kpis = dossier.get("session_kpis") or {}
    matches_n = int(kpis.get("total_matches") or 0)
    win_rate = kpis.get("win_rate_pct")
    acc_pct = kpis.get("avg_accuracy_pct")
    phases = dossier.get("mistakes_by_phase") or {}
    worst_phase = max(phases.items(), key=lambda kv: int(kv[1] or 0))[0] if phases else "lead"
    lead_pairs = dossier.get("lead_pairs") or []
    vault_runs = dossier.get("vault_matchups") or []
    cur_turn = dossier.get("current_turn_witness") or {}

    # 1. Specific Pokédex / Moves / Items / Abilities lookup from DuckDB
    matched_abilities = matched_entities.get("abilities") or []
    entity_lines: List[str] = []
    if matched_mons and not any(tok in q_low for tok in ("my best lead", "mi mejor lead", "worst phase", "peor fase")):
        m0 = matched_mons[0]
        bs = m0.get("base_stats") or {}
        sp_range = m0.get("lv50_speed_range") or ""
        top_it = ", ".join(m0.get("top_items") or []) or ("sin datos de torneo aún" if use_es else "no tournament usage logged yet")
        top_mv = ", ".join(m0.get("top_moves") or []) or "—"
        u_pct = m0.get("usage_pct")
        u_txt = f" ({u_pct}% usage)" if u_pct is not None else ""
        if use_es:
            entity_lines.append(
                f"**{m0.get('name')}** ({'/'.join(m0.get('types') or [])}){u_txt} — Base: "
                f"HP {bs.get('hp')}/{bs.get('atk')}/{bs.get('def')}/{bs.get('spa')}/{bs.get('spd')}/Spe {bs.get('spe')} "
                f"(Vel. Lv.50: {sp_range}). Objetos meta en DuckDB: {top_it}. Movimientos frecuentes: {top_mv}."
            )
        else:
            entity_lines.append(
                f"**{m0.get('name')}** ({'/'.join(m0.get('types') or [])}){u_txt} — Base stats: "
                f"HP {bs.get('hp')}/{bs.get('atk')}/{bs.get('def')}/{bs.get('spa')}/{bs.get('spd')}/Spe {bs.get('spe')} "
                f"(Lv.50 Spe: {sp_range}). Top DuckDB items: {top_it}. Common moves: {top_mv}."
            )

    if matched_moves:
        mv0 = matched_moves[0]
        acc_val = mv0.get("accuracy")
        acc_lbl = "Never misses" if str(acc_val).lower() == "true" else str(acc_val)
        extra_bits = []
        if mv0.get("status"):
            extra_bits.append(f"status={mv0['status']}")
        if mv0.get("weather"):
            extra_bits.append(f"weather={mv0['weather']}")
        if mv0.get("terrain"):
            extra_bits.append(f"terrain={mv0['terrain']}")
        if mv0.get("target"):
            extra_bits.append(f"target={mv0['target']}")
        extra_str = f" ({', '.join(extra_bits)})" if extra_bits else ""
        if use_es:
            acc_lbl_es = "Nunca falla" if str(acc_val).lower() == "true" else str(acc_val)
            entity_lines.append(
                f"**{mv0.get('name')}** ({mv0.get('type')} · {mv0.get('category')}) — "
                f"Potencia {mv0.get('basePower')}, Precisión {acc_lbl_es}, Prioridad {mv0.get('priority', 0)}{extra_str}."
            )
        else:
            entity_lines.append(
                f"**{mv0.get('name')}** ({mv0.get('type')} · {mv0.get('category')}) — "
                f"BP {mv0.get('basePower')}, Acc {acc_lbl}, Priority {mv0.get('priority', 0)}{extra_str}."
            )

    if matched_items:
        it0 = matched_items[0]
        tags_it = []
        if it0.get("megaStone"):
            tags_it.append(f"Mega Stone -> {it0['megaStone']}")
        if it0.get("isChoice"):
            tags_it.append("Choice item")
        if it0.get("isBerry"):
            tags_it.append("Berry")
        if it0.get("itemUser"):
            tags_it.append(f"User: {it0['itemUser']}")
        tag_str = ", ".join(tags_it) or ("Champions legal item" if not use_es else "Objeto legal en Champions")
        entity_lines.append(f"**{it0.get('name')}** ({tag_str}).")

    if matched_abilities:
        ab0 = matched_abilities[0]
        entity_lines.append(f"**{ab0.get('name')}** (Champions ability · rating {ab0.get('rating', '—')}).")

    if entity_lines:
        return "\n".join(entity_lines)

    # 2. Cross-team / Team DB overview question
    if all_teams and any(tok in q_low for tok in ("teams", "equipos", "rosters", "all my", "todos mis", "database", "db")):
        own_list = [f"**{t.get('name')}** ({t.get('regulation')} · {', '.join((t.get('species') or [])[:3])})" for t in all_teams if t.get("scope") == "own"]
        riv_count = sum(1 for t in all_teams if t.get("scope") == "rival")
        g_matches = int(global_tel.get("total_matches") or matches_n)
        if use_es:
            return (
                f"DuckDB registra {len(own_list)} equipo(s) propio(s) ({'; '.join(own_list[:4]) or 'ninguno'}) "
                f"y {riv_count} rival(es), con {g_matches} partida(s) totales en telemetría."
            )
        return (
            f"DuckDB holds {len(own_list)} own team(s) ({'; '.join(own_list[:4]) or 'none'}) "
            f"and {riv_count} rival sheet(s), with {g_matches} total audited match(es) across telemetry."
        )

    # 3. Current Turn Witness question (when asked from Match Review)
    if cur_turn and any(tok in q_low for tok in ("turn", "turno", "play", "jugada", "why", "por qué", "porque", "protect")):
        return build_deterministic_fallback_comment(cur_turn, lang=lang, style=style)

    # 4. Lead / Team Preview question
    if any(tok in q_low for tok in ("lead", "apertura", "preview", "vault", "bring")):
        if lead_pairs:
            best_lp = lead_pairs[0]
            worst_lp = lead_pairs[-1]
            lp_games = best_lp.get("matches", best_lp.get("uses", best_lp.get("games", 0)))
            if use_es:
                return (
                    f"Con **{team_name}**, tu mejor apertura registrada es **{best_lp.get('pair') or best_lp.get('lead')}** "
                    f"({best_lp.get('win_rate_pct', 0)}% WR en {lp_games} partidas), "
                    f"mientras que **{worst_lp.get('pair') or worst_lp.get('lead')}** cede más ({worst_lp.get('win_rate_pct', 0)}% WR). "
                    f"Tienes {len(vault_runs)} simulaciones en Matchup Vault para ajustar leads en Lead Lab 90×90."
                )
            return (
                f"For **{team_name}**, your strongest logged lead is **{best_lp.get('pair') or best_lp.get('lead')}** "
                f"({best_lp.get('win_rate_pct', 0)}% WR across {lp_games} games), "
                f"while **{worst_lp.get('pair') or worst_lp.get('lead')}** trails ({worst_lp.get('win_rate_pct', 0)}% WR). "
                f"You have {len(vault_runs)} Matchup Vault runs saved — drill weak pairings in Lead Lab 90×90."
            )
        if vault_runs:
            v0 = vault_runs[0]
            if use_es:
                return (
                    f"En Matchup Vault para **{team_name}**, vs {v0.get('opponent')} el valor global es {v0.get('global_value'):+.2f} "
                    f"con apertura sugerida **{v0.get('best_lead')}**. Audita replays en Replay Coach para comparar leads reales."
                )
            return (
                f"In Matchup Vault for **{team_name}**, vs {v0.get('opponent')} game value is {v0.get('global_value'):+.2f} "
                f"led by **{v0.get('best_lead')}**. Audit replays in Replay Coach to compare live lead win rates."
            )

    # 5. Weaknesses / Coverage / Roster question
    if any(tok in q_low for tok in ("weak", "debil", "débil", "threat", "amenaza", "cover", "tipo", "type")):
        if use_es:
            w_str = weak_types or "sin debilidades acumuladas críticas"
            return (
                f"**{team_name}** ({species or 'sin Pokémon'}) concentra mayor presión defensiva ante: **{w_str}**. "
                f"Abre Analizador de Equipo y Matriz de Daño para verificar rangos exactos a Nivel 50."
            )
        w_str = weak_types or "no stacked critical weaknesses"
        return (
            f"**{team_name}** ({species or 'no roster loaded'}) faces its sharpest type pressure from: **{w_str}**. "
            f"Open Team Analyzer and Damage Matrix to verify exact Lv.50 survival benchmarks."
        )

    # 6. General training summary / mistakes breakdown
    if matches_n == 0:
        g_matches = int(global_tel.get("total_matches") or 0)
        if use_es:
            return (
                f"Equipo activo: **{team_name}** ({species or 'selecciona uno arriba'}). "
                f"Partidas auditadas en este equipo: 0 (global en DuckDB: {g_matches}; {len(vault_runs)} en Lead Lab Vault). "
                f"También puedes preguntarme por cualquier Pokémon, movimiento o tendencia de DuckDB."
            )
        return (
            f"Active team: **{team_name}** ({species or 'pick a team above'}). "
            f"Audited matches on this team: 0 (total across DuckDB: {g_matches}; {len(vault_runs)} Vault runs). "
            f"You can also ask about any Champions Pokémon, move, item, or saved team in DuckDB."
        )

    phase_lbl_es = {"lead": "Apertura (T1-2)", "midgame": "Medio Juego (T3-4)", "endgame": "Cierre (T5+)"}.get(worst_phase, worst_phase)
    phase_lbl_en = {"lead": "Lead (T1-2)", "midgame": "Midgame (T3-4)", "endgame": "Endgame (T5+)"}.get(worst_phase, worst_phase)
    if use_es:
        metric_lbl = f"precisión Nash {acc_pct}%" if is_sci else f"precisión de juego {acc_pct}%"
        return (
            f"En {matches_n} partida(s) con **{team_name}**, registras **{win_rate}% WR** y {metric_lbl}. "
            f"Mayor margen de mejora en **{phase_lbl_es}** ({phases.get(worst_phase, 0)} turnos marcados): "
            f"{'entrena aperturas en Lead Lab 90×90' if worst_phase == 'lead' else 'revisa esos turnos en Analítica'}."
        )
    metric_lbl = f"Nash accuracy {acc_pct}%" if is_sci else f"decision accuracy {acc_pct}%"
    return (
        f"Across {matches_n} logged game(s) with **{team_name}**, you hold **{win_rate}% WR** and {metric_lbl}. "
        f"Most leaks occur in **{phase_lbl_en}** ({phases.get(worst_phase, 0)} flagged turns) — "
        f"{'drill openings in Lead Lab 90×90' if worst_phase == 'lead' else 'inspect high-cost turns in Analytics'}."
    )
