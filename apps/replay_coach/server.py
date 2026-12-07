# -*- coding: utf-8 -*-
"""Zero-Dependency Local HTTP/SSE Server for the Coach Porygon VGC Replay Coach Studio.

Serves the 3-Step Guided Studio GUI (1. Match Setup -> 2. Live Tensor Core Pipeline Log ->
3. Synchronized Match Review Workspace), embeds the official Pokémon Showdown `replay-embed.js`
battle graphics engine inside a synchronized player frame, serves local Pokémon & item sprites
from `assets/`, manages the persistent DuckDB OTS + 66-SP database, exports team-scoped
telemetry CSVs (`data/telemetry/<team>/battles_telemetry.csv`), and streams real-time per-phase
GPU Tensor Core logs & Nash/IEDS turn audits over Server-Sent Events (SSE).
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime
import hashlib
import html as html_lib
import io
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import socket
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from engine.damage_calc.bridge import get_champions_calc
from engine.db_registry import get_registry, use_regulation
from engine.game_rules import REGULATION_PROFILES, STUDIO_DEFAULT_REGULATION, normalize_regulation_id
from engine.inference.set_inferencer import (
    MissingOTSError,
    OpponentSetInferencer,
    SeriesSPInferenceReport,
)
from engine.parser.models import ParsedPokemon, StatSpread
from engine.prep_tools import (
    build_damage_matrix_html,
    build_speed_tiers_html,
    build_team_analyzer_html,
    build_team_analyzer_payload,
)
from engine.solver.hybrid_scheduler import (
    probe_hardware_resources,
    resolve_worker_topology,
)
from engine.solver.lead_matchup_solver import (
    LeadMatchupConfig,
    LeadMatchupSolver,
)
from engine.telemetry import CANONICAL_TELEMETRY_TAGS, build_turn_witness_payload
from engine.telemetry.extractor import (
    CSV_COLUMNS,
    TurnTelemetryRecord,
    _generate_match_id,
    _normalize_csv_row,
)
from engine.terminology import export_glossary_payload
from engine.vgc_tensor_core.state_machine import AnalysisCancelledError
from engine.vgc_tensor_core.victory_equity import EQUITY_ENGINE_VERSION

from .gpu_coach_engine import GPUReplayCoachEngine, compute_match_summary
from .local_llm_commentator import (
    DEFAULT_LOCAL_LLM_MODEL,
    DEFAULT_LOCAL_LLM_URL,
    ask_coach_with_local_llm,
    comment_turn_with_local_llm,
    probe_local_llm,
    release_gpu_vram_before_llm,
)
from .ots_db import (
    DEFAULT_OPPONENT_PASTE,
    DEFAULT_TRAINER_1_PASTE,
    OTSRosterDatabase,
    canonical_mode_key,
    compute_lead_lab_matchup_hash,
    resolve_sprite_urls,
)
from .protocol_parser import (
    ParsedReplay,
    PovResolutionError,
    assign_bo3_game_numbers,
    format_evless_ots_paste,
    parse_nickname_list,
    parse_showdown_replay,
    sort_replay_entries,
)
from .storage import ReplayCoachStorage

APP_ROOT = Path(__file__).resolve().parent
REPO_ROOT = APP_ROOT.parents[1]
STATIC_DIR = APP_ROOT / "static"
VENDOR_DIR = APP_ROOT / "vendor"
ASSETS_DIR = REPO_ROOT / "assets"


class MissingTrainer1TeamError(ValueError):
    """Raised when launching full analysis on a closed-sheet replay without a `trainer_1` roster."""
TELEMETRY_ROOT = REPO_ROOT / "data" / "telemetry"
BUG_REPORTS_DIR = REPO_ROOT / "reports" / "bug_logs"
BUG_REPORT_EMAIL = "esquedevil94@gmail.com"
SAMPLE_REPLAY_PATH = APP_ROOT / "sample_data" / "matchagotme_g1.html"


class ReplayCoachAppState:
    """Thread-safe container holding the warm Tensor Core engine, DuckDB OTS store, and active replay."""

    def __init__(
        self,
        preload_sample: bool = False,
        db_path: Optional[Path] = None,
        device: Optional[str] = None,
        storage: Optional[ReplayCoachStorage] = None,
    ) -> None:
        self.lock = threading.Lock()
        self._stream_cancel_lock = threading.Lock()
        self._active_cancel_event: Optional[threading.Event] = None
        self._active_stream_coord: Optional[threading.Thread] = None
        self.storage = storage if storage is not None else ReplayCoachStorage(db_path=db_path)
        self.ots_db = OTSRosterDatabase(storage=self.storage)
        prof = self.ots_db.get_user_profile()
        self.active_regulation: str = normalize_regulation_id(prof.get("active_regulation") or STUDIO_DEFAULT_REGULATION)
        self.my_nicknames: List[str] = parse_nickname_list(prof.get("showdown_nicknames") or "")
        self.llm_endpoint: str = str(prof.get("llm_endpoint") or "").strip()
        self.llm_model: str = str(prof.get("llm_model") or "").strip()
        self.llm_auto_comment: bool = bool(True if prof.get("llm_auto_comment") is None else prof.get("llm_auto_comment"))
        self.gpu_engine = GPUReplayCoachEngine(self.ots_db, device=device)
        self.raw_replay_html: str = ""
        self.pov_trainer: str = ""
        self.t1_roster_id: Optional[str] = None
        self.t2_roster_id: Optional[str] = None
        self.t1_paste_text: str = ""
        self.t2_paste_text: str = ""
        self.replay: Optional[ParsedReplay] = None
        # Native Bo1 CTS vs. Bo3 OTS session state
        self.match_mode: str = "bo1_cts"
        self.bo1_raw_input: str = ""
        self.bo1_filename: str = ""
        self.bo3_games: List[Dict[str, Any]] = []
        self.active_game_index: int = 0
        self.ephemeral_t2_inference: Optional[SeriesSPInferenceReport] = None
        self.ephemeral_t2_spreads: Dict[str, Dict[str, int]] = {}
        # Zero-AI Offline Base64 Prep Tools in-memory token cache
        self._prep_cache_lock = threading.Lock()
        self._prep_cache: Dict[str, Dict[str, Any]] = {}
        self._prep_cache_order: List[str] = []
        # Factored 90×90 Turn-1 Lead & Bring Lab state
        self._lead_cancel_lock = threading.Lock()
        self._lead_cancel_event: Optional[threading.Event] = None
        self._lead_jobs_lock = threading.Lock()
        self._lead_jobs: Dict[str, Dict[str, Any]] = {}
        self._lead_jobs_order: List[str] = []
        self.lead_ephemeral_t2_inference: Optional[SeriesSPInferenceReport] = None
        self.lead_ephemeral_t2_spreads: Dict[str, Dict[str, int]] = {}
        self._lead_solver: Optional[LeadMatchupSolver] = None
        self._llm_status_cache: Tuple[float, Dict[str, Any]] = (0.0, {})
        # Warm SmogonChampionsCalc on the main thread so MiniRacer V8 teardown is always thread-safe
        get_champions_calc()

        if preload_sample and SAMPLE_REPLAY_PATH.exists():
            self.load_bo3_bundle(
                replays=[
                    {
                        "filename": SAMPLE_REPLAY_PATH.name,
                        "raw_input": SAMPLE_REPLAY_PATH.read_text(encoding="utf-8"),
                    }
                ],
                pov_trainer="treces_gc",
                t1_roster_id="treces_gc_char_y_v4",
                t2_roster_id="matchagotme_camerupt_tr",
            )

    def close(self) -> None:
        """Cancel active Bo3 & Lead Lab streams and close persistent DuckDB storage idempotently."""
        try:
            self.cancel_active_stream()
        except Exception:
            pass
        try:
            self.cancel_active_lead_stream()
        except Exception:
            pass
        if getattr(self, "ots_db", None) is not None:
            self.ots_db.close()
        if getattr(self, "storage", None) is not None:
            self.storage.close()

    def get_user_profile_payload(self) -> Dict[str, Any]:
        """Return persisted user profile settings and available Regulation M-C/M-D profiles."""
        prof = self.ots_db.get_user_profile()
        self.active_regulation = normalize_regulation_id(prof.get("active_regulation") or STUDIO_DEFAULT_REGULATION)
        self.my_nicknames = parse_nickname_list(prof.get("showdown_nicknames") or "")
        self.llm_endpoint = str(prof.get("llm_endpoint") or "").strip()
        self.llm_model = str(prof.get("llm_model") or "").strip()
        self.llm_auto_comment = bool(True if prof.get("llm_auto_comment") is None else prof.get("llm_auto_comment"))
        self.active_team_roster_id = str(prof.get("active_team_roster_id") or "").strip()
        return {
            "ok": True,
            "showdown_nicknames": prof.get("showdown_nicknames") or "",
            "nicknames": list(self.my_nicknames),
            "active_regulation": self.active_regulation,
            "llm_endpoint": self.llm_endpoint,
            "llm_model": self.llm_model,
            "llm_auto_comment": self.llm_auto_comment,
            "active_team_roster_id": self.active_team_roster_id,
            "training_milestones": dict(prof.get("training_milestones") or {}),
            "available_regulations": [
                {
                    "id": reg_id,
                    "label": REGULATION_PROFILES[reg_id]["label"],
                    "frozen": bool(REGULATION_PROFILES[reg_id].get("frozen", False)),
                }
                for reg_id in ("reg_md", "reg_mc")
                if reg_id in REGULATION_PROFILES
            ],
            "updated_at": prof.get("updated_at") or "",
        }

    def update_user_profile(
        self,
        showdown_nicknames: Optional[str | Sequence[str]] = None,
        active_regulation: Optional[str] = None,
        llm_endpoint: Optional[str] = None,
        llm_model: Optional[str] = None,
        llm_auto_comment: Optional[bool] = None,
        active_team_roster_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Persist user Showdown nicknames, active Regulation, Local LLM settings & Active Team."""
        nick_str: Optional[str] = None
        if showdown_nicknames is not None:
            nicks = parse_nickname_list(showdown_nicknames)
            nick_str = ", ".join(nicks)
            self.my_nicknames = nicks
        reg_val = normalize_regulation_id(active_regulation) if active_regulation is not None else None
        if reg_val is not None:
            self.active_regulation = reg_val
        ep_val: Optional[str] = None
        if llm_endpoint is not None:
            ep_raw = str(llm_endpoint).strip()
            if ep_raw:
                from .local_llm_commentator import resolve_local_llm_endpoint

                ep_val = resolve_local_llm_endpoint(ep_raw)
            else:
                ep_val = ""
            self.llm_endpoint = ep_val
            self._llm_status_cache = (0.0, {})
        mod_val: Optional[str] = None
        if llm_model is not None:
            mod_val = str(llm_model).strip()
            self.llm_model = mod_val
            self._llm_status_cache = (0.0, {})
        if llm_auto_comment is not None:
            self.llm_auto_comment = bool(llm_auto_comment)
        team_val: Optional[str] = None
        if active_team_roster_id is not None:
            team_val = str(active_team_roster_id).strip()
            self.active_team_roster_id = team_val
        self.ots_db.save_user_profile(
            showdown_nicknames=nick_str,
            active_regulation=reg_val,
            llm_endpoint=ep_val,
            llm_model=mod_val,
            llm_auto_comment=llm_auto_comment,
            active_team_roster_id=team_val,
        )
        out = self.get_user_profile_payload()
        out["training_progress"] = self.get_training_progress_payload(self.active_team_roster_id)
        return out

    def get_training_progress_payload(
        self,
        roster_id: Optional[str] = None,
        preloaded_rosters: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Compute live 5-Stage VGC Training Loop progress & recommended next step for the Active Team."""
        rosters = preloaded_rosters if preloaded_rosters is not None else self.ots_db.list_rosters()
        own_rosters = [r for r in rosters if r.get("team_scope") == "own"]
        custom_own_count = sum(
            1 for r in own_rosters if str(r.get("roster_id") or "") != "treces_gc_char_y_v4"
        )
        prof = self.ots_db.get_user_profile()
        has_nicknames = bool(str(prof.get("showdown_nicknames") or "").strip())

        req_id = str(roster_id or prof.get("active_team_roster_id") or "").strip()
        active_roster = next((r for r in rosters if str(r.get("roster_id")) == req_id), None)
        if active_roster is None and own_rosters:
            active_roster = own_rosters[0]
            req_id = str(active_roster.get("roster_id") or "")

        milestones = dict((prof.get("training_milestones") or {}).get(req_id) or {}) if req_id else {}
        analyzer_done = bool(milestones.get("analyzer"))
        speed_done = bool(milestones.get("speed_tiers"))
        damage_done = bool(milestones.get("damage_matrix"))

        vault_count = 0
        vault_preview: List[Dict[str, Any]] = []
        if active_roster is not None:
            try:
                v_res = self.ots_db.search_lead_lab_runs(
                    t1_name=str(active_roster.get("display_name") or ""),
                    limit=20,
                    current_engine_version=EQUITY_ENGINE_VERSION,
                )
                v_items = list(v_res.get("runs") or [])
                if not v_items:
                    t1_sp_set = {str(s).lower() for s in (active_roster.get("species") or [])}
                    v_all = self.ots_db.search_lead_lab_runs(
                        limit=50, current_engine_version=EQUITY_ENGINE_VERSION
                    )
                    for vr in v_all.get("runs") or []:
                        vr_sp = {str(s).lower() for s in (vr.get("t1_species") or [])}
                        if t1_sp_set and len(t1_sp_set & vr_sp) >= 5:
                            v_items.append(vr)
                vault_count = len(v_items)
                for vr in v_items[:5]:
                    top_b = vr.get("top_t1_bring") or {}
                    lead_sp = top_b.get("lead_species") or []
                    vault_preview.append(
                        {
                            "opponent": str(vr.get("t2_name") or "Opponent"),
                            "global_value": round(float(vr.get("global_nash_value") or 0.0), 3),
                            "best_lead": " + ".join(lead_sp) if lead_sp else "N/A",
                        }
                    )
            except Exception:
                pass

        matches_count = 0
        win_rate_pct: Optional[float] = None
        avg_accuracy_pct: Optional[float] = None
        mistakes_by_phase: Dict[str, int] = {"lead": 0, "midgame": 0, "endgame": 0}
        worst_phase = "lead"
        lead_pairs_top: List[Dict[str, Any]] = []

        if req_id:
            tf_slug = self._normalize_team_folder_slug(req_id)
            if tf_slug:
                try:
                    sess = self.get_telemetry_session_summary(team_folder=tf_slug)
                    matches_count = int(sess.get("total_matches") or 0)
                    win_rate_pct = sess.get("win_rate_pct")
                    avg_accuracy_pct = sess.get("avg_accuracy_pct")
                    raw_mp = sess.get("mistakes_by_phase") or {}
                    for pk in ("lead", "midgame", "endgame"):
                        mistakes_by_phase[pk] = int(raw_mp.get(pk) or 0)
                    if any(mistakes_by_phase.values()):
                        worst_phase = max(
                            ("lead", "midgame", "endgame"),
                            key=lambda pk: mistakes_by_phase.get(pk, 0),
                        )
                    lead_pairs_top = list(sess.get("lead_stats") or sess.get("lead_pairs") or [])[:4]
                except Exception:
                    pass

        s1_done = bool(active_roster is not None and analyzer_done)
        s2_done = bool(speed_done and damage_done)
        s3_done = vault_count >= 1
        s4_done = matches_count >= 1
        s5_done = matches_count >= 3

        if active_roster is None:
            next_action = {"stage": 1, "target": "team-db", "key": "import_team"}
        elif not analyzer_done:
            next_action = {"stage": 1, "target": "team-analyzer", "key": "audit_team"}
        elif not speed_done:
            next_action = {"stage": 2, "target": "prep-speed", "key": "prep_speed"}
        elif not damage_done:
            next_action = {"stage": 2, "target": "prep-damage", "key": "prep_damage"}
        elif not s3_done:
            next_action = {"stage": 3, "target": "lead-lab", "key": "drill_leads"}
        elif not s4_done:
            next_action = {"stage": 4, "target": "bo3", "key": "review_replay"}
        elif not s5_done:
            next_action = {"stage": 5, "target": "analytics", "key": "track_session"}
        else:
            next_action = {
                "stage": 3 if worst_phase == "lead" else 5,
                "target": "lead-lab" if worst_phase == "lead" else "analytics",
                "key": "fix_leads" if worst_phase == "lead" else "iterate_analytics",
            }

        return {
            "ok": True,
            "active_team_roster_id": req_id,
            "active_team_name": str(active_roster.get("display_name") or "") if active_roster else "",
            "active_team_species": list(active_roster.get("species") or []) if active_roster else [],
            "active_team_sprites": list(active_roster.get("species_sprites") or []) if active_roster else [],
            "needs_quickstart": bool(not has_nicknames or custom_own_count == 0),
            "has_nicknames": has_nicknames,
            "custom_own_teams_count": custom_own_count,
            "stages": {
                "stage_1": {"done": s1_done, "team_saved": active_roster is not None, "analyzer_done": analyzer_done},
                "stage_2": {"done": s2_done, "speed_done": speed_done, "damage_done": damage_done},
                "stage_3": {"done": s3_done, "vault_count": vault_count},
                "stage_4": {"done": s4_done, "matches_count": matches_count},
                "stage_5": {
                    "done": s5_done,
                    "matches_count": matches_count,
                    "win_rate_pct": win_rate_pct,
                    "avg_accuracy_pct": avg_accuracy_pct,
                    "worst_phase": worst_phase,
                    "mistakes_by_phase": mistakes_by_phase,
                },
            },
            "vault_preview": vault_preview,
            "lead_pairs": lead_pairs_top,
            "recommended_next": next_action,
        }

    _FORBIDDEN_SQL_RE = re.compile(
        r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|COPY|EXPORT|IMPORT|PRAGMA|"
        r"CALL|LOAD|INSTALL|TRUNCATE|MERGE|VACUUM|CHECKPOINT|SET|RESET)\b|"
        r"\b(INSERT\s+OR\s+REPLACE|REPLACE\s+INTO)\b|"
        r"\b(read_[a-z0-9_]+|parquet_[a-z0-9_]+|csv_[a-z0-9_]+|json_[a-z0-9_]+|glob|getenv)\s*\(",
        re.IGNORECASE,
    )
    _STUDIO_DB_TABLES_RE = re.compile(
        r"\b(ots_rosters|telemetry_turns|lead_lab_runs|bo3_turn_analyses)\b",
        re.IGNORECASE,
    )
    _TOURNAMENT_TABLES_RE = re.compile(
        r"\b(tournament_team_slots|tournament_usage|tournament_standings)\b",
        re.IGNORECASE,
    )
    _CATALOG_OPTIONS_CACHE: Dict[str, Dict[str, Any]] = {}

    def execute_readonly_coach_sql(self, sql: str) -> Dict[str, Any]:
        """Execute a strictly read-only `SELECT`/`WITH` query against DuckDB (Mechanics DB or Studio DB)."""
        raw = str(sql or "").strip()
        no_comments = re.sub(r"--[^\n]*", " ", raw)
        no_comments = re.sub(r"/\*.*?\*/", " ", no_comments, flags=re.DOTALL).strip()
        if no_comments.endswith(";"):
            no_comments = no_comments[:-1].strip()
        if not no_comments or ";" in no_comments:
            return {"ok": False, "error": "Only a single read-only SELECT statement is allowed.", "rows": []}
        if not re.match(r"^(SELECT|WITH)\b", no_comments, re.IGNORECASE):
            return {"ok": False, "error": "Query must begin with SELECT or WITH.", "rows": []}
        # Strip single-quoted string literals before checking forbidden SQL keywords (allows LIKE '%set%', etc.)
        sql_without_literals = re.sub(r"'(?:''|[^'])*'", "''", no_comments)
        if self._FORBIDDEN_SQL_RE.search(sql_without_literals):
            return {"ok": False, "error": "Forbidden SQL keyword or file-access function rejected.", "rows": []}

        wrapped_sql = f"SELECT * FROM ({no_comments}) AS _coach_ro LIMIT 25"
        is_studio_target = bool(self._STUDIO_DB_TABLES_RE.search(sql_without_literals))

        def _json_safe(val: Any) -> Any:
            if val is None or isinstance(val, (bool, int, float, str)):
                return val
            if isinstance(val, (list, tuple)):
                return [_json_safe(v) for v in val[:15]]
            if isinstance(val, dict):
                return {str(k): _json_safe(v) for k, v in list(val.items())[:15]}
            return str(val)

        try:
            if is_studio_target:
                with self.ots_db._db_lock:
                    self.storage.connection.execute("BEGIN TRANSACTION READ ONLY;")
                    try:
                        cur = self.storage.connection.execute(wrapped_sql)
                        cols = [str(d[0]) for d in (cur.description or [])]
                        raw_rows = cur.fetchall()
                    finally:
                        try:
                            self.storage.connection.execute("ROLLBACK;")
                        except Exception:
                            pass
                rows_out = [{cols[i]: _json_safe(r[i]) for i in range(len(cols))} for r in raw_rows]
                return {"ok": True, "target": "training_db", "columns": cols, "rows": rows_out}

            reg = get_registry(self.active_regulation)
            target_lbl = f"mechanics_{self.active_regulation}"
            if self._TOURNAMENT_TABLES_RE.search(sql_without_literals):
                try:
                    cnt_r = reg.query("SELECT COUNT(*) AS c FROM tournament_team_slots")
                    if not cnt_r or int(cnt_r[0].get("c") or 0) == 0:
                        reg = get_registry("reg_mc")
                        target_lbl = "mechanics_reg_mc_prior"
                except Exception:
                    pass
            raw_dicts = reg.query(wrapped_sql)
            cols = list(raw_dicts[0].keys()) if raw_dicts else []
            rows_out = [{str(k): _json_safe(v) for k, v in rd.items()} for rd in raw_dicts]
            return {"ok": True, "target": target_lbl, "columns": cols, "rows": rows_out}
        except Exception as exc:
            return {"ok": False, "error": str(exc), "rows": []}

    def get_catalog_options_payload(self) -> Dict[str, Any]:
        """Return active-regulation Champions catalog options (species, items, abilities, moves, learnsets, natures)."""
        reg_id = self.active_regulation
        cached = self._CATALOG_OPTIONS_CACHE.get(reg_id)
        if cached is not None:
            return cached

        reg = get_registry(reg_id)
        sp_rows = reg.query(
            "SELECT id, name, types, hp, atk, def, spa, spd, spe, abilities, requiredItem, forme, baseSpecies "
            "FROM pokedex ORDER BY name ASC"
        )
        species_list: List[Dict[str, Any]] = []
        for r in sp_rows:
            sp_name = str(r.get("name") or "").strip()
            if not sp_name:
                continue
            sp_id = str(r.get("id") or re.sub(r"[^a-z0-9]", "", sp_name.lower())).strip()
            forme_str = str(r.get("forme") or "").strip()
            is_mega_forme = ("mega" in forme_str.lower()) or ("-mega" in sp_name.lower())
            ab_raw = r.get("abilities")
            ab_vals: List[str] = []
            if isinstance(ab_raw, dict):
                ab_vals = [str(v) for v in ab_raw.values() if v]
            elif isinstance(ab_raw, str):
                try:
                    parsed_ab = json.loads(ab_raw)
                    if isinstance(parsed_ab, dict):
                        ab_vals = [str(v) for v in parsed_ab.values() if v]
                except Exception:
                    pass
            sp_urls = resolve_sprite_urls(sp_name, str(r.get("requiredItem") or "") or None)
            species_list.append(
                {
                    "id": sp_id,
                    "name": sp_name,
                    "base_species": str(r.get("baseSpecies") or sp_name),
                    "is_mega_forme": is_mega_forme,
                    "types": list(r.get("types") or []),
                    "abilities": ab_vals,
                    "required_item": str(r.get("requiredItem") or ""),
                    "base_stats": {
                        "hp": int(r.get("hp") or 80),
                        "atk": int(r.get("atk") or 80),
                        "def": int(r.get("def") or 80),
                        "spa": int(r.get("spa") or 80),
                        "spd": int(r.get("spd") or 80),
                        "spe": int(r.get("spe") or 80),
                    },
                    "sprite_url": sp_urls.get("sprite_url"),
                }
            )

        it_rows = reg.query("SELECT name FROM items ORDER BY name ASC")
        items_list = [
            {"name": str(r["name"]), "item_sprite_url": resolve_sprite_urls(None, str(r["name"])).get("item_sprite_url")}
            for r in it_rows
            if r.get("name")
        ]
        ab_rows = reg.query("SELECT name FROM abilities ORDER BY name ASC")
        abilities_list = [str(r["name"]) for r in ab_rows if r.get("name")]
        mv_rows = reg.query("SELECT id, name, type, category FROM moves ORDER BY name ASC")
        mv_id_to_name: Dict[str, str] = {}
        moves_list: List[Dict[str, str]] = []
        for r in mv_rows:
            nm = str(r.get("name") or "").strip()
            if not nm:
                continue
            mid = str(r.get("id") or re.sub(r"[^a-z0-9]", "", nm.lower())).strip()
            mv_id_to_name[mid] = nm
            moves_list.append(
                {
                    "name": nm,
                    "type": str(r.get("type") or "Normal"),
                    "category": str(r.get("category") or "Status"),
                }
            )

        learnsets_map: Dict[str, List[str]] = {}
        try:
            lr_rows = reg.query("SELECT id, learnset FROM learnsets")
            for lr in lr_rows:
                lid = str(lr.get("id") or "").strip().lower()
                lmap = lr.get("learnset")
                if not lid or not isinstance(lmap, dict):
                    continue
                legal_mvs = sorted(
                    {mv_id_to_name[k] for k in lmap.keys() if k in mv_id_to_name}
                )
                if legal_mvs:
                    learnsets_map[lid] = legal_mvs
        except Exception:
            pass

        natures_list = [
            {"name": "Adamant", "label": "Adamant (+Atk -SpA)"},
            {"name": "Jolly", "label": "Jolly (+Spe -SpA)"},
            {"name": "Modest", "label": "Modest (+SpA -Atk)"},
            {"name": "Timid", "label": "Timid (+Spe -Atk)"},
            {"name": "Bold", "label": "Bold (+Def -Atk)"},
            {"name": "Impish", "label": "Impish (+Def -SpA)"},
            {"name": "Calm", "label": "Calm (+SpD -Atk)"},
            {"name": "Careful", "label": "Careful (+SpD -SpA)"},
            {"name": "Brave", "label": "Brave (+Atk -Spe)"},
            {"name": "Quiet", "label": "Quiet (+SpA -Spe)"},
            {"name": "Relaxed", "label": "Relaxed (+Def -Spe)"},
            {"name": "Sassy", "label": "Sassy (+SpD -Spe)"},
            {"name": "Hardy", "label": "Hardy (Neutral)"},
            {"name": "Serious", "label": "Serious (Neutral)"},
            {"name": "Docile", "label": "Docile (Neutral)"},
            {"name": "Bashful", "label": "Bashful (Neutral)"},
            {"name": "Quirky", "label": "Quirky (Neutral)"},
            {"name": "Lonely", "label": "Lonely (+Atk -Def)"},
            {"name": "Naughty", "label": "Naughty (+Atk -SpD)"},
            {"name": "Mild", "label": "Mild (+SpA -Def)"},
            {"name": "Rash", "label": "Rash (+SpA -SpD)"},
            {"name": "Hasty", "label": "Hasty (+Spe -Def)"},
            {"name": "Naive", "label": "Naive (+Spe -SpD)"},
            {"name": "Lax", "label": "Lax (+Def -SpD)"},
            {"name": "Gentle", "label": "Gentle (+SpD -Def)"},
        ]
        out = {
            "ok": True,
            "regulation": reg_id,
            "species": species_list,
            "items": items_list,
            "abilities": abilities_list,
            "moves": moves_list,
            "learnsets": learnsets_map,
            "natures": natures_list,
        }
        self._CATALOG_OPTIONS_CACHE[reg_id] = out
        return out

    def _extract_duckdb_entities_for_chat(self, text: str) -> Dict[str, Any]:
        """Auto-match mentioned Pokémon, moves, items, and abilities against DuckDB with strict word boundaries."""
        q_raw = str(text or "").strip().lower()
        if len(q_raw) < 2:
            return {"pokemon": [], "moves": [], "items": [], "abilities": []}

        def _has_word(haystack: str, needle: str) -> bool:
            if not needle:
                return False
            return bool(re.search(rf"(?<![\w]){re.escape(needle)}(?![\w])", haystack, re.IGNORECASE))

        cat = self.get_catalog_options_payload()
        reg = get_registry(self.active_regulation)
        usage_reg = reg
        mc_fallback = False
        total_tourn_teams = 0
        try:
            cnt_rows = reg.query("SELECT COUNT(*) AS c FROM tournament_team_slots")
            if not cnt_rows or int(cnt_rows[0].get("c") or 0) == 0:
                usage_reg = get_registry("reg_mc")
                mc_fallback = True
            tot_rows = usage_reg.query(
                "SELECT COUNT(DISTINCT tournament_id || ':' || player_name) AS n FROM tournament_team_slots"
            )
            if tot_rows:
                total_tourn_teams = max(1, int(tot_rows[0].get("n") or 1))
        except Exception:
            total_tourn_teams = 0

        matched_mons: List[Dict[str, Any]] = []
        matched_base_keys: set[str] = set()
        for sp in sorted(cat["species"], key=lambda x: len(x["name"]), reverse=True):
            nm = sp["name"]
            nm_low = nm.lower()
            base_k = str(sp.get("base_species") or nm).split("-Mega")[0].lower()
            if len(nm_low) >= 3 and _has_word(q_raw, nm_low):
                # Avoid consuming a second slot with base species after Mega form already matched
                if not sp.get("is_mega_forme") and base_k in matched_base_keys:
                    continue
                matched_base_keys.add(base_k)
                bs = sp["base_stats"]
                min_spe = int(((bs["spe"] + 20) * 0.9) // 1)
                neut_0 = int(bs["spe"] + 20)
                neut_32 = int(bs["spe"] + 32 + 20)
                max_spe = int(((bs["spe"] + 32 + 20) * 1.1) // 1)
                top_items: List[str] = []
                top_moves: List[str] = []
                usage_pct: Optional[float] = None
                try:
                    if total_tourn_teams > 0:
                        u_rows = usage_reg.query(
                            "SELECT COUNT(*) AS cnt FROM tournament_team_slots WHERE LOWER(species) = LOWER(?)",
                            [nm],
                        )
                        if u_rows and int(u_rows[0].get("cnt") or 0) > 0:
                            usage_pct = round(100.0 * float(u_rows[0]["cnt"]) / float(total_tourn_teams), 1)
                except Exception:
                    pass
                try:
                    it_rows = usage_reg.query(
                        "SELECT item, SUM(weight) AS w FROM tournament_team_slots "
                        "WHERE LOWER(species) = LOWER(?) AND item != '' GROUP BY item ORDER BY w DESC LIMIT 4",
                        [nm],
                    )
                    top_items = [str(r["item"]) for r in it_rows if r.get("item")]
                except Exception:
                    pass
                try:
                    mv_rows = usage_reg.query(
                        "SELECT mv, SUM(weight) AS w FROM ("
                        "  SELECT UNNEST(moves) AS mv, weight FROM tournament_team_slots WHERE LOWER(species) = LOWER(?)"
                        ") GROUP BY mv ORDER BY w DESC LIMIT 5",
                        [nm],
                    )
                    top_moves = [str(r["mv"]) for r in mv_rows if r.get("mv")]
                except Exception:
                    pass
                matched_mons.append(
                    {
                        "name": nm,
                        "types": sp["types"],
                        "abilities": sp["abilities"],
                        "base_stats": bs,
                        "lv50_speed_range": f"{min_spe} (0-Spe-) / {neut_0} (0) / {neut_32} (32) / {max_spe} (32+)",
                        "usage_pct": usage_pct,
                        "usage_source": "reg_mc_prior" if mc_fallback else self.active_regulation,
                        "top_items": top_items,
                        "top_moves": top_moves,
                    }
                )
                if len(matched_mons) >= 4:
                    break

        matched_moves: List[Dict[str, Any]] = []
        for mv in sorted(cat["moves"], key=lambda x: len(x["name"]), reverse=True):
            nm_low = mv["name"].lower()
            if len(nm_low) >= 4 and _has_word(q_raw, nm_low):
                try:
                    m_rows = reg.query(
                        "SELECT name, type, category, basePower, accuracy, priority, target, pp, status, weather, terrain "
                        "FROM moves WHERE LOWER(name) = LOWER(?) LIMIT 1",
                        [mv["name"]],
                    )
                    if m_rows:
                        matched_moves.append(dict(m_rows[0]))
                except Exception:
                    pass
                if len(matched_moves) >= 3:
                    break

        matched_items: List[Dict[str, Any]] = []
        for it in sorted(cat["items"], key=lambda x: len(x["name"]), reverse=True):
            nm_low = it["name"].lower()
            if len(nm_low) >= 4 and _has_word(q_raw, nm_low):
                try:
                    i_rows = reg.query(
                        "SELECT name, megaStone, itemUser, isBerry, isChoice, isGem "
                        "FROM items WHERE LOWER(name) = LOWER(?) LIMIT 1",
                        [it["name"]],
                    )
                    if i_rows:
                        matched_items.append(dict(i_rows[0]))
                except Exception:
                    pass
                if len(matched_items) >= 3:
                    break

        matched_abilities: List[Dict[str, Any]] = []
        for ab in sorted(cat["abilities"], key=len, reverse=True):
            ab_low = ab.lower()
            if len(ab_low) >= 5 and _has_word(q_raw, ab_low):
                try:
                    a_rows = reg.query(
                        "SELECT name, rating, suppressWeather FROM abilities WHERE LOWER(name) = LOWER(?) LIMIT 1",
                        [ab],
                    )
                    if a_rows:
                        matched_abilities.append(dict(a_rows[0]))
                except Exception:
                    pass
                if len(matched_abilities) >= 2:
                    break

        return {
            "pokemon": matched_mons,
            "moves": matched_moves,
            "items": matched_items,
            "abilities": matched_abilities,
        }

    def ask_coach_question(
        self,
        question: str,
        roster_id: Optional[str] = None,
        turn_data: Optional[Dict[str, Any]] = None,
        lang: str = "es",
        style: str = "vgc",
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        allow_fallback: bool = True,
        history: Optional[List[Dict[str, str]]] = None,
        scope: str = "all",
    ) -> Dict[str, Any]:
        """Answer any general VGC, DuckDB catalog/meta, multi-team, or active-team question via Ollama + SQL or fallback."""
        prog = self.get_training_progress_payload(roster_id)
        eff_rid = str(prog.get("active_team_roster_id") or "").strip()
        active_roster = self.ots_db.get_roster(eff_rid) if eff_rid else None

        q_low_check = str(question or "").lower()
        need_full_active_team = (
            str(scope or "all") == "active_team"
            or any(tok in q_low_check for tok in ("my team", "mi equipo", "weak", "débil", "debil", "cover", "cobertura", "my lead", "mi lead", "active team", "equipo activo"))
        )
        weak_types: List[str] = []
        missing_roles: List[str] = []
        pokemon_summary: List[Dict[str, Any]] = []
        if need_full_active_team and active_roster and active_roster.get("paste_text"):
            try:
                with use_regulation(self.active_regulation):
                    ta_payload = build_team_analyzer_payload(
                        paste_text=str(active_roster["paste_text"]),
                        team_name=str(active_roster.get("display_name") or "Active Team"),
                        top_n=15,
                    )
                for row in ta_payload.defensive_matrix:
                    if int(row.get("weak_count", 0)) >= 2:
                        weak_types.append(f"{row['type']} ({row['weak_count']} weak)")
                role_items = (
                    ta_payload.role_checklist.values()
                    if isinstance(ta_payload.role_checklist, dict)
                    else ta_payload.role_checklist
                )
                for r_item in role_items:
                    if isinstance(r_item, dict) and not r_item.get("present"):
                        missing_roles.append(str(r_item.get("label_en") or r_item.get("key") or ""))
                for pm in ta_payload.pokemon:
                    pokemon_summary.append(
                        {
                            "species": pm.get("species"),
                            "item": pm.get("item"),
                            "ability": pm.get("ability"),
                            "nature": pm.get("nature"),
                            "moves": pm.get("moves"),
                        }
                    )
            except Exception:
                pass

        all_rosters_compact: List[Dict[str, Any]] = []
        try:
            for rr in self.ots_db.list_rosters()[:20]:
                all_rosters_compact.append(
                    {
                        "roster_id": rr.get("roster_id"),
                        "name": rr.get("display_name"),
                        "scope": rr.get("team_scope", "own"),
                        "regulation": rr.get("regulation", ""),
                        "archetype": rr.get("archetype", ""),
                        "species": list(rr.get("species") or []),
                    }
                )
        except Exception:
            pass

        global_telemetry: Dict[str, Any] = {}
        try:
            g_sum = self.get_telemetry_session_summary(team_folder="all")
            global_telemetry = {
                "total_matches": int(g_sum.get("total_matches") or 0),
                "win_rate_pct": g_sum.get("win_rate_pct"),
                "avg_accuracy_pct": g_sum.get("avg_accuracy_pct"),
                "bo1_cts_matches": int(g_sum.get("bo1_cts_matches") or 0),
                "bo3_ots_matches": int(g_sum.get("bo3_ots_matches") or 0),
                "teams_logged": list(g_sum.get("teams") or []),
            }
        except Exception:
            pass

        recent_history_text = " ".join(
            str(h.get("content") or h.get("text") or "")
            for h in (list(history)[-2:] if history else [])
            if isinstance(h, dict)
        )
        matched_entities = self._extract_duckdb_entities_for_chat(f"{question} {recent_history_text}")

        top_regret_turns: List[Dict[str, Any]] = []
        if eff_rid:
            tf_slug = self._normalize_team_folder_slug(eff_rid)
            if tf_slug:
                try:
                    t_rows = self._collect_merged_telemetry_rows(team_folder=tf_slug)
                    scored = sorted(
                        t_rows,
                        key=lambda r: float(r.get("nash_regret") or 0.0),
                        reverse=True,
                    )
                    for sr in scored[:3]:
                        reg_v = float(sr.get("nash_regret") or 0.0)
                        if reg_v > 0.02:
                            top_regret_turns.append(
                                {
                                    "turn": int(float(sr.get("turn") or 1)),
                                    "opponent": str(sr.get("trainer_2") or ""),
                                    "played": str(sr.get("trainer_1_moves") or ""),
                                    "optimal": str(sr.get("top_nash_action") or ""),
                                    "nash_regret": round(reg_v, 3),
                                }
                            )
                except Exception:
                    pass

        s5 = (prog.get("stages") or {}).get("stage_5") or {}
        dossier: Dict[str, Any] = {
            "regulation": self.active_regulation,
            "chat_scope": str(scope or "all"),
            "matched_duckdb_entities": matched_entities,
            "all_saved_teams": all_rosters_compact if scope != "active_team" else [],
            "global_telemetry": global_telemetry,
            "active_team": {
                "roster_id": eff_rid,
                "name": str(active_roster.get("display_name") or "") if active_roster else "",
                "archetype": str(active_roster.get("archetype") or "") if active_roster else "",
                "species": list(active_roster.get("species") or []) if active_roster else [],
                "pokemon": pokemon_summary,
            },
            "top_defensive_weaknesses": weak_types[:5],
            "missing_tactical_roles": missing_roles[:5],
            "session_kpis": {
                "total_matches": int(s5.get("matches_count") or 0),
                "win_rate_pct": s5.get("win_rate_pct"),
                "avg_accuracy_pct": s5.get("avg_accuracy_pct"),
            },
            "mistakes_by_phase": dict(s5.get("mistakes_by_phase") or {}),
            "lead_pairs": list(prog.get("lead_pairs") or []),
            "vault_matchups": list(prog.get("vault_preview") or []),
            "top_regret_turns": top_regret_turns,
            "current_turn_witness": (
                build_turn_witness_payload(turn_data)
                if isinstance(turn_data, dict) and turn_data
                else None
            ),
        }

        eff_url = (str(base_url).strip() if base_url is not None else self.llm_endpoint) or None
        eff_model = (str(model).strip() if model is not None else self.llm_model) or None
        ans = ask_coach_with_local_llm(
            question=question,
            dossier=dossier,
            base_url=eff_url,
            model=eff_model,
            lang=lang,
            style=style,
            allow_fallback=allow_fallback,
            regulation=self.active_regulation,
            history=history,
            sql_executor=self.execute_readonly_coach_sql,
        )
        ans["dossier_meta"] = {
            "active_team_name": dossier["active_team"]["name"],
            "matches_logged": dossier["session_kpis"]["total_matches"],
            "global_matches_logged": global_telemetry.get("total_matches", 0),
            "saved_teams_count": len(all_rosters_compact),
            "vault_runs": len(dossier["vault_matchups"]),
            "has_turn_context": bool(dossier["current_turn_witness"]),
            "matched_pokemon": [m["name"] for m in matched_entities.get("pokemon", [])],
        }
        return ans

    def _resolve_effective_nicknames(
        self,
        pov_trainer: Optional[str] = None,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> List[str]:
        """Collect explicit user Showdown nicknames for strict fail-closed POV resolution."""
        if my_nicknames is not None:
            nicks = parse_nickname_list(my_nicknames)
            if pov_trainer and str(pov_trainer).strip():
                for x in parse_nickname_list(pov_trainer):
                    if x.lower() not in {n.lower() for n in nicks}:
                        nicks.append(x)
            return nicks
        if pov_trainer is not None and str(pov_trainer).strip():
            return parse_nickname_list(pov_trainer)
        if self.my_nicknames:
            return list(self.my_nicknames)
        return parse_nickname_list(self.pov_trainer)

    def start_new_stream_cancel_event(self) -> threading.Event:
        """Cancel any previously running SSE analysis, wait for it to stop, and register a fresh event."""
        prev_coord: Optional[threading.Thread] = None
        with self._stream_cancel_lock:
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()
            prev_coord = self._active_stream_coord
        if prev_coord is not None and prev_coord.is_alive():
            prev_coord.join(timeout=4.0)
        with self._stream_cancel_lock:
            ev = threading.Event()
            self._active_cancel_event = ev
            return ev

    def register_stream_coordinator(self, coord_thread: threading.Thread) -> None:
        """Track the active SSE coordinator thread so overlapping streams never run simultaneously."""
        with self._stream_cancel_lock:
            self._active_stream_coord = coord_thread

    def cancel_active_stream(self) -> bool:
        """Signal any currently running analysis stream to abort cleanly between tiles/chunks."""
        with self._stream_cancel_lock:
            if self._active_cancel_event is not None:
                self._active_cancel_event.set()
                return True
            return False

    def _get_cached_llm_status(
        self,
        force_refresh: bool = False,
        endpoint_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Return a fast TTL-cached (10s) local LLM endpoint probe for Studio status pills & drawer."""
        eff_url = (str(endpoint_override).strip() if endpoint_override is not None else self.llm_endpoint) or None
        now_m = time.monotonic()
        ts_prev, payload_prev = self._llm_status_cache
        if (
            not force_refresh
            and endpoint_override is None
            and payload_prev
            and (now_m - ts_prev) < 10.0
        ):
            out = dict(payload_prev)
            out["configured_endpoint"] = self.llm_endpoint or out.get("endpoint") or DEFAULT_LOCAL_LLM_URL
            out["configured_model"] = self.llm_model or out.get("default_model") or DEFAULT_LOCAL_LLM_MODEL
            out["auto_comment"] = self.llm_auto_comment
            return out
        st = probe_local_llm(base_url=eff_url, timeout_s=0.6)
        st["configured_endpoint"] = self.llm_endpoint or st.get("endpoint") or DEFAULT_LOCAL_LLM_URL
        st["configured_model"] = self.llm_model or st.get("default_model") or DEFAULT_LOCAL_LLM_MODEL
        st["auto_comment"] = self.llm_auto_comment
        if endpoint_override is None:
            self._llm_status_cache = (now_m, dict(st))
        return st

    def test_local_llm_connection(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        lang: str = "es",
    ) -> Dict[str, Any]:
        """Probe Ollama/OpenAI-compatible endpoint and execute a fast 1-turn live coaching sanity check."""
        eff_url = (str(base_url).strip() if base_url is not None else self.llm_endpoint) or None
        eff_model = (str(model).strip() if model is not None else self.llm_model) or None
        status = probe_local_llm(base_url=eff_url, timeout_s=1.2)
        sample_turn = {
            "turn": 1,
            "verdict_key": "inaccuracy",
            "nash_value": 0.42,
            "qre_value": 0.36,
            "actual_action": {
                "desc": "Protect + Shadow Ball -> slot B",
                "opp_actual_desc": "Fake Out + Flare Blitz -> slot A",
                "risk_ev": 0.24,
                "cvar10": -0.35,
                "nash_regret": 0.18,
                "nash_pct": 14.0,
            },
            "top_actions": [
                {
                    "desc": "Tailwind + Shadow Ball -> slot B",
                    "risk_ev": 0.42,
                    "nash_pct": 68.0,
                }
            ],
            "telemetry_tags": [{"tag": "[LEAD_EVAL]"}, {"tag": "[SPEED_INITIATIVE]"}],
            "luck_vs_skill": {"decision_skill_delta": 0.18, "rng_downside_exposure": 0.11},
        }
        res = comment_turn_with_local_llm(
            sample_turn,
            base_url=eff_url,
            model=eff_model,
            lang=lang,
            timeout_s=15.0,
            allow_fallback=True,
            regulation=self.active_regulation,
        )
        status["configured_endpoint"] = self.llm_endpoint or status.get("endpoint") or DEFAULT_LOCAL_LLM_URL
        status["configured_model"] = self.llm_model or status.get("default_model") or DEFAULT_LOCAL_LLM_MODEL
        status["auto_comment"] = self.llm_auto_comment
        if base_url is None or str(base_url).strip() == self.llm_endpoint:
            self._llm_status_cache = (time.monotonic(), dict(status))
        return {
            "ok": True,
            "available": bool(status.get("available")),
            "backend": str(status.get("backend") or "offline"),
            "endpoint": str(status.get("endpoint") or eff_url or DEFAULT_LOCAL_LLM_URL),
            "models": list(status.get("models") or []),
            "active_model": str(res.get("model") or eff_model or DEFAULT_LOCAL_LLM_MODEL),
            "source": str(res.get("source") or "deterministic_fallback"),
            "latency_ms": float(res.get("latency_ms") or 0.0),
            "sample_comment": str(res.get("comment") or ""),
            "error": str(status.get("error") or ""),
        }

    def comment_match_turns_llm(
        self,
        turns: Any = None,
        lang: str = "en",
        style: str = "vgc",
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        allow_fallback: bool = True,
        session_id: Optional[str] = None,
        game_number: Optional[int] = None,
        team_folder: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Run sequential local LLM (or deterministic fallback) commentary after GPU solving."""
        from engine.telemetry import batch_update_comments

        eff_url = (str(base_url).strip() if base_url is not None else self.llm_endpoint) or None
        eff_model = (str(model).strip() if model is not None else self.llm_model) or None

        release_gpu_vram_before_llm()
        turn_list: List[Dict[str, Any]] = []
        if isinstance(turns, dict):
            for k in sorted(turns.keys(), key=lambda x: int(x) if str(x).isdigit() else 0):
                val = turns[k]
                if isinstance(val, dict):
                    row = dict(val)
                    row.setdefault("turn", int(k) if str(k).isdigit() else 1)
                    turn_list.append(row)
        elif isinstance(turns, (list, tuple)):
            for item in turns:
                if isinstance(item, dict):
                    turn_list.append(dict(item))

        if not turn_list:
            raise ValueError("Provide non-empty audited turn payloads to comment.")

        comments_by_turn: Dict[int, str] = {}
        models_by_turn: Dict[int, str] = {}
        results: List[Dict[str, Any]] = []
        source_counts = {"local_llm": 0, "deterministic_fallback": 0}
        used_model = ""
        active_reg = str(
            (getattr(self.replay, "detected_regulation", None) if self.replay is not None else None)
            or getattr(self, "active_regulation", "reg_md")
            or "reg_md"
        )
        resolved_g_num = int(
            game_number
            or (getattr(self.replay, "wire_game_number", 0) if self.replay is not None else 0)
            or (getattr(self.replay, "game_index", 1) if self.replay is not None else 1)
            or 1
        )
        resolved_sid = str(session_id or "").strip()
        if not resolved_sid and self.replay is not None:
            resolved_sid = _generate_match_id(self.replay.raw_log_text or self.replay.replay_id)

        for t_row in turn_list:
            res = comment_turn_with_local_llm(
                t_row,
                base_url=eff_url,
                model=eff_model,
                lang=lang,
                style=style,
                allow_fallback=allow_fallback,
                regulation=active_reg,
            )
            t_num = int(res["turn"])
            t_mod = str(res.get("model") or "")
            comments_by_turn[t_num] = str(res["comment"])
            models_by_turn[t_num] = t_mod
            src = str(res["source"])
            source_counts[src] = source_counts.get(src, 0) + 1
            if t_mod and t_mod != "witness-fallback":
                used_model = t_mod
            elif not used_model and t_mod:
                used_model = t_mod
            results.append(res)
            if resolved_sid:
                try:
                    self.ots_db.update_bo3_turn_llm_comment(
                        session_id=resolved_sid,
                        game_number=resolved_g_num,
                        turn_number=t_num,
                        comment=str(res["comment"]),
                        model=t_mod,
                    )
                except Exception:
                    pass

        if self.replay is not None and comments_by_turn:
            m_id = _generate_match_id(self.replay.raw_log_text or self.replay.replay_id)
            try:
                self.ots_db.update_telemetry_turn_comments(
                    match_id=m_id,
                    comments_by_turn=comments_by_turn,
                    game_number=resolved_g_num,
                    llm_model=used_model,
                    models_by_turn=models_by_turn,
                )
            except Exception:
                pass
            if team_folder:
                clean_tf = self._normalize_team_folder_slug(team_folder)
                if clean_tf:
                    csv_path = self._get_telemetry_root() / clean_tf / "battles_telemetry.csv"
                    if csv_path.is_file():
                        try:
                            by_mod: Dict[str, Dict[int, str]] = {}
                            for tn, cm in comments_by_turn.items():
                                by_mod.setdefault(models_by_turn.get(tn, used_model), {})[tn] = cm
                            for mod_k, cmap in by_mod.items():
                                batch_update_comments(csv_path, m_id, cmap, llm_model=mod_k)
                        except Exception:
                            pass

        return {
            "ok": True,
            "game_number": resolved_g_num,
            "turns_commented": len(results),
            "model": used_model,
            "source_counts": source_counts,
            "comments_by_turn": {str(k): v for k, v in comments_by_turn.items()},
            "results": results,
        }

    def comment_single_turn_llm(
        self,
        turn_data: Dict[str, Any],
        lang: str = "en",
        style: str = "vgc",
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        allow_fallback: bool = True,
        team_folder: Optional[str] = None,
        session_id: Optional[str] = None,
        game_number: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Regenerate skill-grounded local LLM (or witness fallback) commentary for one turn."""
        if not isinstance(turn_data, dict):
            raise ValueError("Provide a valid analyzed turn dictionary.")
        out = self.comment_match_turns_llm(
            turns=[turn_data],
            lang=lang,
            style=style,
            model=model,
            base_url=base_url,
            allow_fallback=allow_fallback,
            session_id=session_id,
            game_number=game_number,
            team_folder=team_folder,
        )
        res0 = (out.get("results") or [{}])[0]
        return {
            "ok": True,
            "turn": int(res0.get("turn") or turn_data.get("turn") or 1),
            "comment": str(res0.get("comment") or ""),
            "source": str(res0.get("source") or "deterministic_fallback"),
            "model": str(res0.get("model") or out.get("model") or ""),
            "latency_ms": float(res0.get("latency_ms") or 0.0),
        }

    @staticmethod
    def _normalize_team_folder_slug(raw_name: Optional[str]) -> str:
        """Normalize a Team DB roster_id or folder label into a safe lowercase folder slug."""
        cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", str(raw_name or "").strip().lower().replace(" ", "_")).strip("_")
        return cleaned

    def _get_telemetry_root(self) -> Path:
        """Return active telemetry directory (supports test overrides without polluting repo `data/telemetry/`)."""
        return getattr(self, "telemetry_root", TELEMETRY_ROOT)

    def list_telemetry_teams(self) -> List[str]:
        """List existing team folders backed by DuckDB `telemetry_turns` or CSV files."""
        t_root = self._get_telemetry_root()
        teams_set: set[str] = set()
        if t_root.exists():
            for d in sorted(t_root.iterdir()):
                if d.is_dir() and not d.name.startswith(".") and (d / "battles_telemetry.csv").is_file():
                    teams_set.add(d.name)
        try:
            for tf in self.ots_db.list_telemetry_team_folders():
                teams_set.add(tf)
        except Exception:
            pass
        return sorted(teams_set)

    def get_team_db_telemetry_status(self) -> List[Dict[str, Any]]:
        """Verify per-team CSV & DuckDB turn status for every Own Team in Team DB (read-only: creates zero files)."""
        t_root = self._get_telemetry_root()
        entries: List[Dict[str, Any]] = []
        try:
            own_rosters = self.ots_db.list_rosters(team_scope="own")
        except Exception:
            own_rosters = []
        try:
            all_db_rows = self.ots_db.list_telemetry_turn_rows(team_folder="all")
        except Exception:
            all_db_rows = []

        db_turns_by_tf: Dict[str, int] = {}
        db_matches_by_tf: Dict[str, set[str]] = {}
        for r in all_db_rows:
            tf = self._normalize_team_folder_slug(r.get("team_folder"))
            if not tf:
                continue
            db_turns_by_tf[tf] = db_turns_by_tf.get(tf, 0) + 1
            mid = str(r.get("match_id") or "").strip()
            if mid:
                db_matches_by_tf.setdefault(tf, set()).add(mid)

        for roster in own_rosters:
            rid = str(roster.get("roster_id") or "").strip()
            slug = self._normalize_team_folder_slug(rid or roster.get("display_name"))
            if not slug or slug == "all":
                continue
            csv_path = t_root / slug / "battles_telemetry.csv"
            csv_exists = csv_path.is_file()
            csv_rows = 0
            if csv_exists and csv_path.stat().st_size > 0:
                try:
                    with open(csv_path, mode="r", newline="", encoding="utf-8") as f:
                        csv_rows = sum(1 for row in csv.DictReader(f) if str(row.get("match_id") or "").strip())
                except Exception:
                    csv_rows = 0
            rel_csv = (
                csv_path.relative_to(REPO_ROOT).as_posix()
                if csv_path.is_relative_to(REPO_ROOT)
                else csv_path.as_posix()
            )
            entries.append(
                {
                    "roster_id": rid,
                    "display_name": str(roster.get("display_name") or rid),
                    "regulation": str(roster.get("regulation") or "Reg M-D"),
                    "archetype": str(roster.get("archetype") or ""),
                    "team_folder": slug,
                    "csv_exists": csv_exists,
                    "csv_path": rel_csv,
                    "csv_rows": csv_rows,
                    "db_turns": db_turns_by_tf.get(slug, 0),
                    "db_matches": len(db_matches_by_tf.get(slug, set())),
                    "species_sprites": (roster.get("species_sprites") or [])[:6],
                }
            )
        return entries

    def sync_team_csv_from_duckdb(self, team_folder: str) -> Optional[str]:
        """Create or update `data/telemetry/<team>/battles_telemetry.csv` from DuckDB analyzed turns (only when turns exist)."""
        clean_team = self._normalize_team_folder_slug(team_folder)
        if not clean_team or clean_team == "all":
            return None
        db_rows = self.ots_db.list_telemetry_turn_rows(team_folder=clean_team)
        if not db_rows:
            return None

        t_root = self._get_telemetry_root()
        csv_path = t_root / clean_team / "battles_telemetry.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)

        db_keys = {
            (str(r.get("match_id") or "").strip(), int(r.get("game_number") or 1), int(r.get("turn") or 0))
            for r in db_rows
        }
        preserved_csv_rows: List[Dict[str, Any]] = []
        if csv_path.is_file() and csv_path.stat().st_size > 0:
            try:
                with open(csv_path, mode="r", newline="", encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        mid = str(row.get("match_id") or "").strip()
                        if not mid:
                            continue
                        rk = (mid, int(float(row.get("game_number") or 1)), int(float(row.get("turn") or 0)))
                        if rk not in db_keys:
                            preserved_csv_rows.append(_normalize_csv_row(row))
            except Exception:
                preserved_csv_rows = []

        merged = preserved_csv_rows + [_normalize_csv_row(r) for r in db_rows]
        with open(csv_path, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(merged)

        return (
            csv_path.relative_to(REPO_ROOT).as_posix()
            if csv_path.is_relative_to(REPO_ROOT)
            else csv_path.as_posix()
        )

    def create_telemetry_team(self, team_folder: str) -> Dict[str, Any]:
        """Explicitly verify or create a per-team CSV under `data/telemetry/<team>/battles_telemetry.csv`."""
        clean_team = self._normalize_team_folder_slug(team_folder)
        if not clean_team or clean_team == "all":
            raise ValueError("Provide a valid team folder name (letters, numbers, hyphens, or underscores).")

        t_root = self._get_telemetry_root()
        csv_path = t_root / clean_team / "battles_telemetry.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        created = False
        if not csv_path.exists() or csv_path.stat().st_size == 0:
            with open(csv_path, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
                writer.writeheader()
            created = True
            # Hydrate any already-analyzed DuckDB turns for this team into the new CSV
            self.sync_team_csv_from_duckdb(clean_team)

        rel_csv = (
            csv_path.relative_to(REPO_ROOT).as_posix()
            if csv_path.is_relative_to(REPO_ROOT)
            else csv_path.as_posix()
        )
        return {
            "ok": True,
            "team_folder": clean_team,
            "csv_path": rel_csv,
            "created": created,
            "teams": self.list_telemetry_teams(),
            "team_db_entries": self.get_team_db_telemetry_status(),
        }

    def _enrich_inference_payload(
        self,
        report: SeriesSPInferenceReport,
        override_spreads: Optional[Dict[str, Dict[str, int]]] = None,
    ) -> Dict[str, Any]:
        """Serialize a `SeriesSPInferenceReport` with local Pokémon/item sprites and move types."""
        raw = report.to_dict()
        is_closed_sheet = bool(raw.get("closed_sheet_inferred", False))
        reg = get_registry(self.active_regulation)
        enriched_mons: List[Dict[str, Any]] = []
        for m in raw.get("pokemon", []):
            sprites = resolve_sprite_urls(m.get("base_species") or m.get("species"), m.get("item"))
            m_copy = dict(m)
            m_copy["sprite_url"] = sprites["sprite_url"]
            m_copy["item_sprite_url"] = sprites["item_sprite_url"]
            rev_clues = dict(m_copy.get("revealed_clues") or {})
            rev_moves_set = {str(mv).lower() for mv in (rev_clues.get("revealed_moves") or [])}
            user_moves_set = {str(mv).lower() for mv in (rev_clues.get("user_moves") or [])}
            if not is_closed_sheet:
                m_copy["item_source"] = "ots"
                m_copy["ability_source"] = "ots"
            else:
                m_copy["item_source"] = (
                    "obs" if rev_clues.get("item_revealed")
                    else ("user" if rev_clues.get("item_user_edited") else "meta")
                )
                m_copy["ability_source"] = (
                    "obs" if rev_clues.get("ability_revealed")
                    else ("user" if rev_clues.get("ability_user_edited") else "meta")
                )
            move_details: List[Dict[str, Any]] = []
            for mv_name in m_copy.get("moves") or []:
                mv_row = reg.get_move(mv_name) if mv_name else None
                mv_type = str((mv_row or {}).get("type") or "Normal")
                mv_low = str(mv_name).lower()
                if not is_closed_sheet:
                    mv_src = "ots"
                elif mv_low in rev_moves_set:
                    mv_src = "obs"
                elif mv_low in user_moves_set:
                    mv_src = "user"
                else:
                    mv_src = "meta"
                move_details.append(
                    {
                        "name": mv_name,
                        "type": mv_type,
                        "source": mv_src,
                        "revealed": mv_src in ("ots", "obs"),
                    }
                )
            m_copy["move_details"] = move_details
            if override_spreads:
                cand = (
                    override_spreads.get(m_copy["base_species"])
                    or override_spreads.get(m_copy["species"])
                )
                if cand:
                    m_copy["active_spread"] = dict(cand)
            if "active_spread" not in m_copy:
                m_copy["active_spread"] = dict(m_copy["default_spread"])
            enriched_mons.append(m_copy)
        paste_text = report.build_paste(override_spreads=override_spreads)
        raw["pokemon"] = enriched_mons
        raw["paste_text"] = paste_text
        raw["closed_sheet_inferred"] = is_closed_sheet
        raw["validation"] = self.ots_db.validate_paste(paste_text) if paste_text else None
        return raw

    @staticmethod
    def _parse_cts_sheet_entries(
        cts_sheet: Optional[Sequence[Dict[str, Any]]],
    ) -> Tuple[Dict[str, ParsedPokemon], Dict[str, Dict[str, int]], Dict[str, Dict[str, Any]]]:
        """Parse structured Bo1 CTS Opponent Builder entries into `ParsedPokemon`, spreads, and provenance."""
        sets_out: Dict[str, ParsedPokemon] = {}
        spreads_out: Dict[str, Dict[str, int]] = {}
        prov_out: Dict[str, Dict[str, Any]] = {}
        stat_keys = ("hp", "atk", "def", "spa", "spd", "spe")
        for entry in list(cts_sheet or [])[:6]:
            if not isinstance(entry, dict):
                continue
            sp = str(entry.get("base_species") or entry.get("species") or "").strip()
            if not sp:
                continue
            base_sp = sp.split("-Mega")[0].strip()
            nk = re.sub(r"[^a-z0-9]", "", base_sp.lower())
            if not nk:
                continue
            raw_item = str(entry.get("item") or "").strip() or None
            raw_ab = str(entry.get("ability") or "").strip() or None
            raw_nat = str(entry.get("nature") or "").strip() or None
            raw_moves = [str(m).strip() for m in (entry.get("moves") or []) if str(m).strip()][:4]
            raw_sp = entry.get("spread") or entry.get("active_spread") or entry.get("sp") or {}
            sp_vals: Dict[str, int] = {}
            for sk in stat_keys:
                try:
                    sp_vals[sk] = max(0, min(32, int(raw_sp.get(sk, 0) or 0)))
                except (TypeError, ValueError):
                    sp_vals[sk] = 0
            spread_obj = (
                StatSpread(
                    hp=sp_vals["hp"],
                    atk=sp_vals["atk"],
                    def_=sp_vals["def"],
                    spa=sp_vals["spa"],
                    spd=sp_vals["spd"],
                    spe=sp_vals["spe"],
                )
                if sum(sp_vals.values()) == 66
                else StatSpread()
            )
            sets_out[base_sp] = ParsedPokemon(
                species=base_sp,
                base_species=base_sp,
                item=raw_item,
                initial_item=raw_item,
                ability=raw_ab,
                nature=raw_nat,
                moves=raw_moves,
                spread=spread_obj,
            )
            if sum(sp_vals.values()) == 66:
                spreads_out[base_sp] = dict(sp_vals)
            prov_out[nk] = {
                "item_user_edited": bool(entry.get("item_user_edited")),
                "ability_user_edited": bool(entry.get("ability_user_edited")),
                "user_moves": [str(m).strip() for m in (entry.get("user_moves") or []) if str(m).strip()],
            }
        return sets_out, spreads_out, prov_out

    def preview_bo1_cts(
        self,
        raw_input: str = "",
        filename: str = "Bo1 Replay",
        pov_trainer: Optional[str] = None,
        use_sample: bool = False,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Native Bo1 Closed Team Sheet (CTS) 1-game preview with interactive POV selection fallback."""
        if use_sample and SAMPLE_REPLAY_PATH.exists():
            raw_txt = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
            fname = SAMPLE_REPLAY_PATH.name
        else:
            raw_txt = str(raw_input or "").strip()
            fname = str(filename or "Bo1 Replay").strip() or "Bo1 Replay"

        if not raw_txt:
            raise ValueError("Provide a non-empty Showdown Bo1 replay (.html, .log, or .txt).")

        effective_nicks = (
            ["treces_gc"]
            if use_sample and not (my_nicknames or pov_trainer)
            else self._resolve_effective_nicknames(pov_trainer=pov_trainer, my_nicknames=my_nicknames)
        )
        with use_regulation(self.active_regulation):
            try:
                parsed = parse_showdown_replay(
                    raw_txt,
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    game_index=1,
                )
            except PovResolutionError as exc:
                # Native Bo1 UX: return interactive POV selector choices instead of a dead-end error
                return {
                    "ok": True,
                    "match_mode": "bo1_cts",
                    "needs_pov_choice": True,
                    "filename": fname,
                    "detected_players": list(exc.detected_players or []),
                    "provided_nicknames": list(exc.provided_nicknames or []),
                    "message": str(exc),
                }
            obs_clues = OpponentSetInferencer().extract_replay_observed_clues([parsed])

        r1 = self.ots_db.match_best_roster(parsed.trainer_1_name, parsed.trainer_1_preview)
        is_win = bool(parsed.winner and parsed.winner.lower() == parsed.trainer_1_name.lower())
        t1_evless = format_evless_ots_paste(parsed.trainer_1_showteam_ots or {})

        with self.lock:
            self.match_mode = "bo1_cts"
            self.bo1_raw_input = raw_txt
            self.bo1_filename = fname
            self.bo3_games = [
                {
                    "game_index": 1,
                    "wire_game_number": parsed.wire_game_number,
                    "filename": fname,
                    "raw_input": raw_txt,
                    "replay_id": parsed.replay_id,
                    "format_name": parsed.format_name,
                    "winner": parsed.winner,
                    "is_t1_win": is_win,
                    "num_turns": len(parsed.turns),
                    "has_showteam": bool(parsed.trainer_2_showteam_ots),
                    "trainer_1_elo": parsed.trainer_1_elo,
                    "trainer_2_elo": parsed.trainer_2_elo,
                    "parsed": parsed,
                }
            ]
            self.active_game_index = 0
            self.raw_replay_html = raw_txt
            self.pov_trainer = parsed.trainer_1_name
            self.ephemeral_t2_inference = None
            self.ephemeral_t2_spreads = {}

        return {
            "ok": True,
            "match_mode": "bo1_cts",
            "is_bo1_cts": True,
            "is_bo3": False,
            "needs_pov_choice": False,
            "filename": fname,
            "replay_id": parsed.replay_id,
            "format_name": parsed.format_name,
            "detected_regulation": parsed.detected_regulation,
            "active_regulation": self.active_regulation,
            "trainer_1_name": parsed.trainer_1_name,
            "trainer_2_name": parsed.trainer_2_name,
            "trainer_1_elo": parsed.trainer_1_elo,
            "trainer_2_elo": parsed.trainer_2_elo,
            "winner": parsed.winner,
            "is_t1_win": is_win,
            "num_turns": len(parsed.turns),
            "has_showteam_ots": bool(parsed.trainer_2_showteam_ots),
            "trainer_1_preview": [
                {"species": sp, **resolve_sprite_urls(sp)} for sp in parsed.trainer_1_preview
            ],
            "trainer_2_preview": [
                {"species": sp, **resolve_sprite_urls(sp)} for sp in parsed.trainer_2_preview
            ],
            "trainer_2_brought": list(parsed.trainer_2_brought or []),
            "observed_clues": obs_clues,
            "suggested_t1_roster_id": r1["roster_id"] if r1 else None,
            "trainer_1_evless_ots_paste": t1_evless,
        }

    def infer_bo1_opponent_cts(
        self,
        raw_input: Optional[str] = None,
        filename: str = "Bo1 Replay",
        pov_trainer: Optional[str] = None,
        my_nicknames: Optional[str | Sequence[str]] = None,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        cts_sheet: Optional[Sequence[Dict[str, Any]]] = None,
        t2_cts_paste_text: Optional[str] = None,
        use_sample: bool = False,
    ) -> Dict[str, Any]:
        """Native Bo1 CTS opponent sheet synthesizer & re-clamper preserving OBS/USER/META provenance and SP edits."""
        if use_sample and SAMPLE_REPLAY_PATH.exists():
            raw_txt = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
        else:
            raw_txt = str(raw_input or "").strip()
            if not raw_txt:
                with self.lock:
                    raw_txt = self.bo1_raw_input or self.raw_replay_html
        if not raw_txt:
            raise ValueError("Load a Showdown Bo1 replay first before building the Opponent CTS sheet.")

        effective_nicks = (
            ["treces_gc"]
            if use_sample and not (my_nicknames or pov_trainer)
            else self._resolve_effective_nicknames(pov_trainer=pov_trainer, my_nicknames=my_nicknames)
        )
        with use_regulation(self.active_regulation):
            prelim = parse_showdown_replay(
                raw_txt,
                pov_nicknames=effective_nicks,
                strict_pov=True,
                game_index=1,
            )
            paste1 = (t1_paste_text or "").strip()
            if not paste1 and t1_roster_id:
                r1 = self.ots_db.get_roster(t1_roster_id)
                paste1 = r1["paste_text"] if r1 else ""
            if not paste1:
                r1_auto = self.ots_db.match_best_roster(prelim.trainer_1_name, prelim.trainer_1_preview)
                paste1 = r1_auto["paste_text"] if r1_auto else ""
            t1_sets = self.ots_db.get_parsed_sets_by_species(paste1) if paste1 else {}
            if not t1_sets and prelim.trainer_1_showteam_ots:
                t1_sets = dict(prelim.trainer_1_showteam_ots)

            draft_t2_sets: Dict[str, ParsedPokemon] = {}
            user_spreads_hint: Dict[str, Dict[str, int]] = {}
            user_prov: Dict[str, Dict[str, Any]] = {}
            if cts_sheet:
                draft_t2_sets, user_spreads_hint, user_prov = self._parse_cts_sheet_entries(cts_sheet)
            elif t2_cts_paste_text and str(t2_cts_paste_text).strip():
                draft_t2_sets = self.ots_db.get_parsed_sets_by_species(str(t2_cts_paste_text).strip())
                for sp_k, pm in draft_t2_sets.items():
                    base_k = pm.base_species or sp_k.split("-Mega")[0]
                    if pm.spread and pm.spread.total_sp == 66:
                        user_spreads_hint[base_k] = pm.spread.to_dict()

            # Re-parse Bo1 replay WITH trainer_1 sets AND draft trainer_2 sets (for accurate item consumption & clamps)
            parsed = parse_showdown_replay(
                raw_txt,
                pov_nicknames=effective_nicks,
                strict_pov=True,
                trainer_1_ots_sets=t1_sets,
                trainer_2_ots_sets=draft_t2_sets or None,
                game_index=1,
            )

            inferencer = OpponentSetInferencer()
            report = inferencer.infer_series(
                trainer_1_sets=t1_sets,
                trainer_2_ots_sets=draft_t2_sets,
                replays=[parsed],
                trainer_1_name=parsed.trainer_1_name,
                trainer_2_name=parsed.trainer_2_name,
                allow_closed_sheet=True,
                closed_sheet_mode=True,
                user_edited_provenance=user_prov,
            )
            report.closed_sheet_inferred = True

        # Preserve valid user-supplied 66-SP spreads whenever they fit inside the newly clamped bounds
        active_spreads: Dict[str, Dict[str, int]] = {}
        for inf in report.pokemon_inferences.values():
            base_sp = inf.base_species
            hint = user_spreads_hint.get(base_sp) or user_spreads_hint.get(inf.species)
            if hint and sum(int(hint.get(k, 0)) for k in ("hp", "atk", "def", "spa", "spd", "spe")) == 66:
                fits = all(
                    inf.bounds[k].min_sp <= int(hint.get(k, 0)) <= inf.bounds[k].max_sp
                    for k in ("hp", "atk", "def", "spa", "spd", "spe")
                    if k in inf.bounds
                )
                active_spreads[base_sp] = dict(hint) if fits else inf.default_spread.to_dict()
            else:
                active_spreads[base_sp] = inf.default_spread.to_dict()

        with self.lock:
            self.match_mode = "bo1_cts"
            self.bo1_raw_input = raw_txt
            self.bo1_filename = str(filename or self.bo1_filename or "Bo1 Replay").strip()
            self.ephemeral_t2_inference = report
            self.ephemeral_t2_spreads = active_spreads

        payload = self._enrich_inference_payload(report, override_spreads=active_spreads)
        payload["ok"] = True
        payload["match_mode"] = "bo1_cts"
        payload["t1_missing"] = not bool(t1_sets)
        payload["t1_has_66sp"] = bool(t1_sets) and all(m.spread.total_sp == 66 for m in t1_sets.values())
        return payload

    def load_bo1_cts_match(
        self,
        raw_input: Optional[str] = None,
        filename: str = "Bo1 Replay",
        pov_trainer: Optional[str] = None,
        my_nicknames: Optional[str | Sequence[str]] = None,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        cts_sheet: Optional[Sequence[Dict[str, Any]]] = None,
        t2_paste_text: Optional[str] = None,
        t2_user_spreads: Optional[Dict[str, Dict[str, int]]] = None,
        t1_save_meta: Optional[Dict[str, Any]] = None,
        t2_save_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Native Bo1 Closed Team Sheet (CTS) 1-game loader preserving all CTS item/ability/move/SP edits."""
        with self.lock:
            raw_txt = str(raw_input or self.bo1_raw_input or self.raw_replay_html or "").strip()
            fname = str(filename or self.bo1_filename or "Bo1 Replay").strip() or "Bo1 Replay"
        if not raw_txt:
            raise ValueError("Load a Showdown Bo1 replay before starting the match audit.")

        # If structured cts_sheet was provided, refresh inference/clamps first so final sets reflect every edit!
        if cts_sheet:
            self.infer_bo1_opponent_cts(
                raw_input=raw_txt,
                filename=fname,
                pov_trainer=pov_trainer,
                my_nicknames=my_nicknames,
                t1_roster_id=t1_roster_id,
                t1_paste_text=t1_paste_text,
                cts_sheet=cts_sheet,
            )

        with self.lock:
            effective_nicks = self._resolve_effective_nicknames(
                pov_trainer=pov_trainer,
                my_nicknames=my_nicknames,
            )
            with use_regulation(self.active_regulation):
                prelim = parse_showdown_replay(
                    raw_txt,
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    game_index=1,
                )
                resolved_pov = prelim.trainer_1_name

                # Resolve trainer_1 exact 66-SP sets
                if t1_paste_text and t1_paste_text.strip() and t1_save_meta and t1_save_meta.get("save_to_db"):
                    rid1 = re.sub(
                        r"[^a-zA-Z0-9_-]",
                        "_",
                        str(t1_save_meta.get("roster_id") or f"{resolved_pov.lower()}_ots").strip(),
                    )
                    dname1 = str(t1_save_meta.get("display_name") or f"{resolved_pov} — Full 66-SP").strip()
                    self.ots_db.save_roster(
                        rid1,
                        dname1,
                        resolved_pov,
                        t1_paste_text,
                        team_scope="own",
                        archetype=str(t1_save_meta.get("archetype") or ""),
                        regulation=str(
                            t1_save_meta.get("regulation")
                            or ("Reg M-D" if self.active_regulation == "reg_md" else "Reg M-C")
                        ),
                        source_type="personal",
                    )
                    t1_roster_id = rid1

                paste1 = ""
                if t1_paste_text and t1_paste_text.strip() and not t1_roster_id:
                    paste1 = t1_paste_text.strip()
                    self.t1_roster_id = "inline_ots"
                else:
                    r1 = (
                        self.ots_db.get_roster(t1_roster_id)
                        if t1_roster_id
                        else self.ots_db.match_best_roster(resolved_pov, prelim.trainer_1_preview)
                    )
                    paste1 = r1["paste_text"] if r1 else ""
                    self.t1_roster_id = r1["roster_id"] if r1 else None

                t1_sets = self.ots_db.get_parsed_sets_by_species(paste1) if paste1 else {}
                if not t1_sets and prelim.trainer_1_showteam_ots:
                    t1_sets = dict(prelim.trainer_1_showteam_ots)
                    if not paste1:
                        paste1 = format_evless_ots_paste(list(prelim.trainer_1_showteam_ots.values()))
                if not t1_sets:
                    raise MissingTrainer1TeamError(
                        "Your team (trainer_1) is required for Bo1 Closed-Sheet analysis. "
                        "Select a saved Team DB roster or paste your exact 66-SP Showdown team."
                    )

                # Resolve finalized trainer_2 CTS paste (strictly honoring cts_sheet / paste / spreads)
                finalized_t2_paste = (t2_paste_text or "").strip()
                if not finalized_t2_paste and self.ephemeral_t2_inference is not None:
                    use_spreads = t2_user_spreads if t2_user_spreads is not None else (self.ephemeral_t2_spreads or None)
                    if use_spreads is not None:
                        ok_sp, errs_sp = self.ephemeral_t2_inference.validate_user_spreads(use_spreads)
                        if not ok_sp:
                            raise ValueError(
                                "Invalid opponent 66-SP allocation (deterministic bounds cannot be overridden): "
                                + " | ".join(errs_sp)
                            )
                        self.ephemeral_t2_spreads = {k: dict(v) for k, v in use_spreads.items()}
                    finalized_t2_paste = self.ephemeral_t2_inference.build_paste(override_spreads=use_spreads)

                t2_sets = self.ots_db.get_parsed_sets_by_species(finalized_t2_paste) if finalized_t2_paste else {}
                if not t2_sets:
                    # Fallback auto-synthesis if caller hit /api/bo1/load directly without calling /api/bo1/cts-infer
                    pre_rep = parse_showdown_replay(
                        raw_txt,
                        pov_nicknames=effective_nicks,
                        strict_pov=True,
                        trainer_1_ots_sets=t1_sets,
                        game_index=1,
                    )
                    auto_report = OpponentSetInferencer().infer_series(
                        trainer_1_sets=t1_sets,
                        trainer_2_ots_sets={},
                        replays=[pre_rep],
                        trainer_1_name=resolved_pov,
                        trainer_2_name=prelim.trainer_2_name,
                        allow_closed_sheet=True,
                        closed_sheet_mode=True,
                    )
                    auto_report.closed_sheet_inferred = True
                    auto_spreads = {
                        inf.base_species: inf.default_spread.to_dict()
                        for inf in auto_report.pokemon_inferences.values()
                    }
                    self.ephemeral_t2_inference = auto_report
                    self.ephemeral_t2_spreads = auto_spreads
                    finalized_t2_paste = auto_report.build_paste(override_spreads=auto_spreads)
                    t2_sets = dict(auto_report.primary_sets)

                t2_rid: Optional[str] = "inferred_closed_sheet"
                if finalized_t2_paste and t2_save_meta and t2_save_meta.get("save_to_db"):
                    opp_name = str(prelim.trainer_2_name or "opponent").strip() or "opponent"
                    slug_hash = hashlib.sha1(finalized_t2_paste.encode("utf-8")).hexdigest()[:8]
                    elo_tag = f"elo{prelim.trainer_2_elo}" if prelim.trainer_2_elo else "unrated"
                    rid2 = re.sub(
                        r"[^a-zA-Z0-9_-]",
                        "_",
                        str(t2_save_meta.get("roster_id") or f"bo1_cts_{elo_tag}_{slug_hash}").strip(),
                    )
                    dname2 = str(t2_save_meta.get("display_name") or f"{opp_name} — Bo1 CTS").strip()
                    self.ots_db.save_roster(
                        rid2,
                        dname2,
                        opp_name,
                        finalized_t2_paste,
                        team_scope="rival",
                        archetype=str(t2_save_meta.get("archetype") or ""),
                        regulation=str(
                            t2_save_meta.get("regulation")
                            or ("Reg M-D" if self.active_regulation == "reg_md" else "Reg M-C")
                        ),
                        source_type="showdown_ladder",
                        opponent_elo=prelim.trainer_2_elo,
                    )
                    t2_rid = rid2

                parsed_final = parse_showdown_replay(
                    raw_txt,
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    trainer_1_ots_sets=t1_sets,
                    trainer_2_ots_sets=t2_sets,
                    game_index=1,
                )
                is_win = bool(parsed_final.winner and parsed_final.winner.lower() == parsed_final.trainer_1_name.lower())
                self.match_mode = "bo1_cts"
                self.bo1_raw_input = raw_txt
                self.bo1_filename = fname
                self.bo3_games = [
                    {
                        "game_index": 1,
                        "wire_game_number": parsed_final.wire_game_number,
                        "filename": fname,
                        "raw_input": raw_txt,
                        "replay_id": parsed_final.replay_id,
                        "format_name": parsed_final.format_name,
                        "winner": parsed_final.winner,
                        "is_t1_win": is_win,
                        "num_turns": len(parsed_final.turns),
                        "has_showteam": False,
                        "trainer_1_elo": parsed_final.trainer_1_elo,
                        "trainer_2_elo": parsed_final.trainer_2_elo,
                        "parsed": parsed_final,
                    }
                ]
                self.active_game_index = 0
                self.raw_replay_html = raw_txt
                self.pov_trainer = resolved_pov
                self.t1_paste_text = paste1
                self.t2_paste_text = finalized_t2_paste
                self.t2_roster_id = t2_rid
                self.replay = parsed_final
                return self.get_state_summary_unlocked()

    def preview_bo3_bundle(
        self,
        replays: Sequence[Dict[str, Any]],
        pov_trainer: Optional[str] = None,
        use_sample: bool = False,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Preview 1..3 Showdown replays as a unified Bo1/Bo3 bundle with strict per-game POV."""
        items: List[Dict[str, str]] = []
        if use_sample and SAMPLE_REPLAY_PATH.exists():
            items.append(
                {
                    "filename": SAMPLE_REPLAY_PATH.name,
                    "raw_input": SAMPLE_REPLAY_PATH.read_text(encoding="utf-8"),
                }
            )
        else:
            for idx, entry in enumerate(list(replays or [])[:3], 1):
                raw_txt = str(entry.get("raw_input") or "").strip()
                if not raw_txt:
                    continue
                fname = str(entry.get("filename") or f"Game {idx}").strip()
                items.append({"filename": fname, "raw_input": raw_txt})

        if not items:
            raise ValueError("Provide 1 to 3 non-empty Showdown replay files.")

        items, orig_order = sort_replay_entries(items)
        game_nums = assign_bo3_game_numbers(items)

        effective_nicks = ["treces_gc"] if use_sample and not (my_nicknames or pov_trainer) else self._resolve_effective_nicknames(pov_trainer=pov_trainer, my_nicknames=my_nicknames)
        parsed_list: List[ParsedReplay] = []
        with use_regulation(self.active_regulation):
            for it, g_num in zip(items, game_nums):
                p = parse_showdown_replay(
                    it["raw_input"],
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    game_index=g_num,
                )
                parsed_list.append(p)

        first = parsed_list[0]
        # Pool |showteam| EV-less OTS across all games
        t2_showteam: Dict[str, Any] = {}
        t1_showteam: Dict[str, Any] = {}
        for p in parsed_list:
            for k, v in (p.trainer_2_showteam_ots or {}).items():
                if k not in t2_showteam:
                    t2_showteam[k] = v
            for k, v in (p.trainer_1_showteam_ots or {}).items():
                if k not in t1_showteam:
                    t1_showteam[k] = v

        t2_evless_paste = format_evless_ots_paste(t2_showteam)
        t1_evless_paste = format_evless_ots_paste(t1_showteam)
        r1 = self.ots_db.match_best_roster(first.trainer_1_name, first.trainer_1_preview)
        r2 = self.ots_db.match_best_roster(first.trainer_2_name, first.trainer_2_preview)

        games_meta: List[Dict[str, Any]] = []
        with self.lock:
            self.bo3_games = []
            for it, p, g_num in zip(items, parsed_list, game_nums):
                is_win = bool(p.winner and p.winner.lower() == p.trainer_1_name.lower())
                g_rec = {
                    "game_index": g_num,
                    "wire_game_number": p.wire_game_number,
                    "filename": it["filename"],
                    "raw_input": it["raw_input"],
                    "replay_id": p.replay_id,
                    "format_name": p.format_name,
                    "winner": p.winner,
                    "is_t1_win": is_win,
                    "num_turns": len(p.turns),
                    "has_showteam": bool(p.trainer_2_showteam_ots),
                    "trainer_1_elo": p.trainer_1_elo,
                    "trainer_2_elo": p.trainer_2_elo,
                    "parsed": p,
                }
                self.bo3_games.append(g_rec)
                games_meta.append(
                    {
                        "game_index": g_num,
                        "wire_game_number": p.wire_game_number,
                        "filename": it["filename"],
                        "replay_id": p.replay_id,
                        "format_name": p.format_name,
                        "winner": p.winner,
                        "is_t1_win": is_win,
                        "num_turns": len(p.turns),
                        "has_showteam": bool(p.trainer_2_showteam_ots),
                        "trainer_1_elo": p.trainer_1_elo,
                        "trainer_2_elo": p.trainer_2_elo,
                    }
                )
            self.match_mode = "bo3_ots" if (len(games_meta) > 1 or bool(t2_showteam)) else "bo1_cts"
            self.active_game_index = 0
            self.raw_replay_html = items[0]["raw_input"]
            self.pov_trainer = first.trainer_1_name
            self.ephemeral_t2_inference = None
            self.ephemeral_t2_spreads = {}

        return {
            "ok": True,
            "is_bo3": len(games_meta) > 1,
            "games_count": len(games_meta),
            "active_game_index": 0,
            "sorted_order": orig_order,
            "games": games_meta,
            "replay_id": first.replay_id,
            "format_name": first.format_name,
            "detected_regulation": first.detected_regulation,
            "active_regulation": self.active_regulation,
            "trainer_1_name": first.trainer_1_name,
            "trainer_2_name": first.trainer_2_name,
            "trainer_1_elo": first.trainer_1_elo,
            "trainer_2_elo": first.trainer_2_elo,
            "winner": first.winner,
            "num_turns": len(first.turns),
            "trainer_1_preview": [
                {"species": sp, **resolve_sprite_urls(sp)} for sp in first.trainer_1_preview
            ],
            "trainer_2_preview": [
                {"species": sp, **resolve_sprite_urls(sp)} for sp in first.trainer_2_preview
            ],
            "suggested_t1_roster_id": r1["roster_id"] if r1 else None,
            "suggested_t2_roster_id": r2["roster_id"] if r2 else None,
            "has_showteam_ots": bool(t2_showteam),
            "trainer_2_evless_ots_paste": t2_evless_paste,
            "trainer_1_evless_ots_paste": t1_evless_paste,
        }

    def infer_bo3_opponent_sp(
        self,
        replays: Optional[Sequence[Dict[str, Any]]] = None,
        pov_trainer: Optional[str] = None,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        t2_ots_paste_text: Optional[str] = None,
        use_sample: bool = False,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Pool 1..3 replays + `trainer_1` 66-SP + `trainer_2` OTS to solve exact clamped SP bounds."""
        raw_items: List[str] = []
        if replays:
            sortable = [
                {
                    "filename": str(entry.get("filename") or f"Game {i}").strip() if isinstance(entry, dict) else f"Game {i}",
                    "raw_input": str(entry.get("raw_input") or "").strip() if isinstance(entry, dict) else str(entry or "").strip(),
                }
                for i, entry in enumerate(list(replays)[:3], 1)
            ]
            sortable = [x for x in sortable if x["raw_input"]]
            sortable, _ = sort_replay_entries(sortable)
            raw_items = [x["raw_input"] for x in sortable]
        elif use_sample and SAMPLE_REPLAY_PATH.exists():
            raw_items.append(SAMPLE_REPLAY_PATH.read_text(encoding="utf-8"))
        else:
            with self.lock:
                if self.bo3_games:
                    raw_items = [g["raw_input"] for g in self.bo3_games if g.get("raw_input")]
                elif self.raw_replay_html:
                    raw_items = [self.raw_replay_html]

        if not raw_items:
            raise ValueError("Load 1 to 3 Showdown replays first before running 66-SP inference.")

        # Resolve POV trainer & true wire Game #s strictly per game
        raw_dicts = [{"filename": f"Game {i}", "raw_input": r} for i, r in enumerate(raw_items, 1)]
        g_nums_inf = assign_bo3_game_numbers(raw_dicts)
        effective_nicks = ["treces_gc"] if use_sample and not (my_nicknames or pov_trainer) else self._resolve_effective_nicknames(pov_trainer=pov_trainer, my_nicknames=my_nicknames)
        with use_regulation(self.active_regulation):
            prelim0 = parse_showdown_replay(
                raw_items[0],
                pov_nicknames=effective_nicks,
                strict_pov=True,
                game_index=g_nums_inf[0],
            )
            # Resolve trainer_1 exact 66-SP sets
            paste1 = (t1_paste_text or "").strip()
            if not paste1 and t1_roster_id:
                r1 = self.ots_db.get_roster(t1_roster_id)
                paste1 = r1["paste_text"] if r1 else ""
            if not paste1:
                r1_auto = self.ots_db.match_best_roster(prelim0.trainer_1_name, prelim0.trainer_1_preview)
                paste1 = r1_auto["paste_text"] if r1_auto else ""
            t1_sets = self.ots_db.get_parsed_sets_by_species(paste1) if paste1 else {}
            if not t1_sets and prelim0.trainer_1_showteam_ots:
                t1_sets = dict(prelim0.trainer_1_showteam_ots)

            # Parse all 1..N replays with trainer_1 exact sets for lossless damage/speed extraction
            parsed_replays: List[ParsedReplay] = []
            t2_showteam_pooled: Dict[str, Any] = {}
            for raw_txt, g_num in zip(raw_items, g_nums_inf):
                pr = parse_showdown_replay(
                    raw_txt,
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    trainer_1_ots_sets=t1_sets,
                    game_index=g_num,
                )
                parsed_replays.append(pr)
                for k, v in (pr.trainer_2_showteam_ots or {}).items():
                    if k not in t2_showteam_pooled:
                        t2_showteam_pooled[k] = v

            # Resolve trainer_2 EV-less OTS (explicit paste overrides |showteam| if provided)
            t2_ots_paste = (t2_ots_paste_text or "").strip()
            if t2_ots_paste:
                t2_ots_sets = self.ots_db.get_parsed_sets_by_species(t2_ots_paste)
            else:
                t2_ots_sets = t2_showteam_pooled

            inferencer = OpponentSetInferencer()
            report = inferencer.infer_series(
                trainer_1_sets=t1_sets,
                trainer_2_ots_sets=t2_ots_sets,
                replays=parsed_replays,
                trainer_1_name=prelim0.trainer_1_name,
                trainer_2_name=prelim0.trainer_2_name,
                allow_closed_sheet=True,
            )
            if not t2_showteam_pooled and len(parsed_replays) == 1:
                report.closed_sheet_inferred = True

        default_spreads = {
            inf.base_species: inf.default_spread.to_dict()
            for inf in report.pokemon_inferences.values()
        }
        with self.lock:
            self.ephemeral_t2_inference = report
            self.ephemeral_t2_spreads = default_spreads

        payload = self._enrich_inference_payload(report, override_spreads=default_spreads)
        payload["ok"] = True
        payload["t1_missing"] = not bool(t1_sets)
        payload["t1_has_66sp"] = bool(t1_sets) and all(
            m.spread.total_sp == 66 for m in t1_sets.values()
        )
        return payload

    def load_bo3_bundle(
        self,
        replays: Optional[Sequence[Dict[str, Any]]] = None,
        pov_trainer: Optional[str] = None,
        t1_roster_id: Optional[str] = None,
        t2_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        t2_paste_text: Optional[str] = None,
        t2_user_spreads: Optional[Dict[str, Dict[str, int]]] = None,
        active_game_index: int = 0,
        t1_save_meta: Optional[Dict[str, Any]] = None,
        t2_save_meta: Optional[Dict[str, Any]] = None,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Finalize 1..3 Bo3 replays with validated clamped 66-SP opponent spreads & load active game."""
        with self.lock:
            raw_items: List[Dict[str, str]] = []
            if replays:
                for idx, entry in enumerate(list(replays)[:3], 1):
                    rt = str(entry.get("raw_input") or "").strip() if isinstance(entry, dict) else str(entry or "").strip()
                    if rt:
                        fn = str(entry.get("filename") or f"Game {idx}").strip() if isinstance(entry, dict) else f"Game {idx}"
                        raw_items.append({"filename": fn, "raw_input": rt})
            elif self.bo3_games:
                raw_items = [
                    {"filename": g["filename"], "raw_input": g["raw_input"]}
                    for g in self.bo3_games
                    if g.get("raw_input")
                ]
            elif self.raw_replay_html:
                raw_items = [{"filename": "Game 1", "raw_input": self.raw_replay_html}]
            elif SAMPLE_REPLAY_PATH.exists():
                raw_items = [
                    {
                        "filename": SAMPLE_REPLAY_PATH.name,
                        "raw_input": SAMPLE_REPLAY_PATH.read_text(encoding="utf-8"),
                    }
                ]

            if not raw_items:
                raise ValueError("No replay files available to load.")

            raw_items, _ = sort_replay_entries(raw_items)
            game_nums = assign_bo3_game_numbers(raw_items)
            effective_nicks = self._resolve_effective_nicknames(
                pov_trainer=pov_trainer,
                my_nicknames=my_nicknames,
            )

            with use_regulation(self.active_regulation):
                prelim0 = parse_showdown_replay(
                    raw_items[0]["raw_input"],
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    game_index=game_nums[0],
                )
                resolved_pov = prelim0.trainer_1_name

                # Strict backend clamp validation when user submits slider spreads for ephemeral inference!
                finalized_t2_paste = (t2_paste_text or "").strip()
                if not finalized_t2_paste and t2_user_spreads is not None and self.ephemeral_t2_inference is not None:
                    ok_sp, errs_sp = self.ephemeral_t2_inference.validate_user_spreads(t2_user_spreads)
                    if not ok_sp:
                        raise ValueError(
                            "Invalid opponent 66-SP allocation (deterministic bounds cannot be overridden): "
                            + " | ".join(errs_sp)
                        )
                    finalized_t2_paste = self.ephemeral_t2_inference.build_paste(
                        override_spreads=t2_user_spreads
                    )
                    self.ephemeral_t2_spreads = {
                        k: dict(v) for k, v in t2_user_spreads.items()
                    }
                    t2_roster_id = None
                elif not finalized_t2_paste and not t2_roster_id and self.ephemeral_t2_inference is not None:
                    finalized_t2_paste = self.ephemeral_t2_inference.build_paste(
                        override_spreads=self.ephemeral_t2_spreads or None
                    )

                # Optional explicit save to DuckDB (never auto-saved!)
                if t1_paste_text and t1_paste_text.strip() and t1_save_meta and t1_save_meta.get("save_to_db"):
                    rid1 = str(t1_save_meta.get("roster_id") or f"{prelim0.trainer_1_name.lower()}_ots").strip()
                    rid1 = re.sub(r"[^a-zA-Z0-9_-]", "_", rid1)
                    dname1 = str(t1_save_meta.get("display_name") or f"{prelim0.trainer_1_name} — Full OTS").strip()
                    self.ots_db.save_roster(
                        rid1,
                        dname1,
                        prelim0.trainer_1_name,
                        t1_paste_text,
                        team_scope="own",
                        archetype=str(t1_save_meta.get("archetype") or ""),
                        regulation=str(
                            t1_save_meta.get("regulation")
                            or ("Reg M-D" if self.active_regulation == "reg_md" else "Reg M-C")
                        ),
                        source_type="personal",
                    )
                    t1_roster_id = rid1

                if finalized_t2_paste and t2_save_meta and t2_save_meta.get("save_to_db"):
                    opp_name = str(prelim0.trainer_2_name or "opponent").strip() or "opponent"
                    slug_hash = hashlib.sha1(finalized_t2_paste.encode("utf-8")).hexdigest()[:8]
                    elo_tag = f"elo{prelim0.trainer_2_elo}" if prelim0.trainer_2_elo else "unrated"
                    rid2 = str(t2_save_meta.get("roster_id") or f"showdown_{elo_tag}_{slug_hash}").strip()
                    rid2 = re.sub(r"[^a-zA-Z0-9_-]", "_", rid2)
                    dname2 = str(t2_save_meta.get("display_name") or f"{opp_name} — Solved 66-SP").strip()
                    self.ots_db.save_roster(
                        rid2,
                        dname2,
                        opp_name,
                        finalized_t2_paste,
                        team_scope="rival",
                        archetype=str(t2_save_meta.get("archetype") or ""),
                        regulation=str(
                            t2_save_meta.get("regulation")
                            or ("Reg M-D" if self.active_regulation == "reg_md" else "Reg M-C")
                        ),
                        source_type="showdown_ladder",
                        opponent_elo=prelim0.trainer_2_elo,
                    )
                    t2_roster_id = rid2

                # Resolve Trainer 1 paste
                paste1 = ""
                if t1_paste_text and t1_paste_text.strip() and not t1_roster_id:
                    paste1 = t1_paste_text.strip()
                    self.t1_roster_id = "inline_ots"
                else:
                    r1 = (
                        self.ots_db.get_roster(t1_roster_id)
                        if t1_roster_id
                        else self.ots_db.match_best_roster(prelim0.trainer_1_name, prelim0.trainer_1_preview)
                    )
                    paste1 = r1["paste_text"] if r1 else ""
                    self.t1_roster_id = r1["roster_id"] if r1 else None
                    if not paste1 and prelim0.trainer_1_name.lower() == "treces_gc" and DEFAULT_TRAINER_1_PASTE.exists():
                        paste1 = DEFAULT_TRAINER_1_PASTE.read_text(encoding="utf-8")

                # Resolve Trainer 2 paste
                paste2 = ""
                if finalized_t2_paste and not t2_roster_id:
                    paste2 = finalized_t2_paste
                    self.t2_roster_id = "inferred_ephemeral" if self.ephemeral_t2_inference is not None else "inline_ots"
                else:
                    r2 = (
                        self.ots_db.get_roster(t2_roster_id)
                        if t2_roster_id
                        else self.ots_db.match_best_roster(prelim0.trainer_2_name, prelim0.trainer_2_preview)
                    )
                    paste2 = r2["paste_text"] if r2 else ""
                    self.t2_roster_id = r2["roster_id"] if r2 else None
                    if (
                        not paste2
                        and (prelim0.raw_trainer_2_name.lower() == "matchagotme" or prelim0.trainer_2_name.lower() == "matchagotme")
                        and DEFAULT_OPPONENT_PASTE.exists()
                    ):
                        paste2 = DEFAULT_OPPONENT_PASTE.read_text(encoding="utf-8")

                t1_sets = self.ots_db.get_parsed_sets_by_species(paste1) if paste1 else {}
                if not t1_sets and prelim0.trainer_1_showteam_ots:
                    t1_sets = dict(prelim0.trainer_1_showteam_ots)
                    if not paste1:
                        paste1 = format_evless_ots_paste(list(prelim0.trainer_1_showteam_ots.values()))
                if not t1_sets:
                    raise MissingTrainer1TeamError(
                        "Your team (trainer_1) is required for Closed-Sheet analysis. "
                        "Select a saved Team DB roster or paste your exact 66-SP Showdown team."
                    )

                t2_sets = self.ots_db.get_parsed_sets_by_species(paste2) if paste2 else {}
                if not t2_sets:
                    # Auto-synthesize legal closed-sheet (or |showteam|) opponent sets + 66-SP defaults
                    prelim_replays_t2: List[ParsedReplay] = []
                    t2_showteam_pooled: Dict[str, Any] = {}
                    for it, g_num in zip(raw_items, game_nums):
                        pr_pre = parse_showdown_replay(
                            it["raw_input"],
                            pov_nicknames=effective_nicks,
                            strict_pov=True,
                            trainer_1_ots_sets=t1_sets,
                            game_index=g_num,
                        )
                        prelim_replays_t2.append(pr_pre)
                        for k, v in (pr_pre.trainer_2_showteam_ots or {}).items():
                            if k not in t2_showteam_pooled:
                                t2_showteam_pooled[k] = v
                    auto_report = OpponentSetInferencer().infer_series(
                        trainer_1_sets=t1_sets,
                        trainer_2_ots_sets=t2_showteam_pooled,
                        replays=prelim_replays_t2,
                        trainer_1_name=prelim0.trainer_1_name,
                        trainer_2_name=prelim0.trainer_2_name,
                        allow_closed_sheet=True,
                    )
                    auto_spreads = {
                        inf.base_species: inf.default_spread.to_dict()
                        for inf in auto_report.pokemon_inferences.values()
                    }
                    self.ephemeral_t2_inference = auto_report
                    self.ephemeral_t2_spreads = auto_spreads
                    paste2 = auto_report.build_paste(override_spreads=auto_spreads)
                    t2_sets = dict(auto_report.primary_sets)
                    self.t2_roster_id = (
                        "inferred_closed_sheet"
                        if auto_report.closed_sheet_inferred
                        else "inferred_ephemeral"
                    )

                # Parse every game independently with strict fail-closed POV & exact finalized sets
                new_bo3: List[Dict[str, Any]] = []
                for it, g_num in zip(raw_items, game_nums):
                    pr = parse_showdown_replay(
                        it["raw_input"],
                        pov_nicknames=effective_nicks,
                        strict_pov=True,
                        trainer_1_ots_sets=t1_sets,
                        trainer_2_ots_sets=t2_sets,
                        game_index=g_num,
                    )
                    is_win = bool(pr.winner and pr.winner.lower() == pr.trainer_1_name.lower())
                    new_bo3.append(
                        {
                            "game_index": g_num,
                            "wire_game_number": pr.wire_game_number,
                            "filename": it["filename"],
                            "raw_input": it["raw_input"],
                            "replay_id": pr.replay_id,
                            "format_name": pr.format_name,
                            "winner": pr.winner,
                            "is_t1_win": is_win,
                            "num_turns": len(pr.turns),
                            "has_showteam": bool(pr.trainer_2_showteam_ots),
                            "trainer_1_elo": pr.trainer_1_elo,
                            "trainer_2_elo": pr.trainer_2_elo,
                            "parsed": pr,
                        }
                    )

                self.match_mode = "bo3_ots" if (len(new_bo3) > 1 or any(g["has_showteam"] for g in new_bo3)) else "bo1_cts"
                self.bo3_games = new_bo3
                sel_idx = max(0, min(len(new_bo3) - 1, int(active_game_index)))
                self.active_game_index = sel_idx
                self.raw_replay_html = new_bo3[sel_idx]["raw_input"]
                self.pov_trainer = resolved_pov
                self.t1_paste_text = paste1
                self.t2_paste_text = paste2
                self.replay = new_bo3[sel_idx]["parsed"]
                return self.get_state_summary_unlocked()

    def select_bo3_game(self, game_index: int) -> Dict[str, Any]:
        """Switch active game tab (`0..N-1`) inside the currently loaded Bo3 bundle."""
        self.cancel_active_stream()
        with self.lock:
            if not self.bo3_games:
                raise ValueError("No Bo3 bundle is currently loaded.")
            idx = int(game_index)
            if idx < 0 or idx >= len(self.bo3_games):
                raise ValueError(f"Game index {idx} out of range (loaded {len(self.bo3_games)} games).")
            self.active_game_index = idx
            g = self.bo3_games[idx]
            self.raw_replay_html = g["raw_input"]
            self.replay = g["parsed"]
            return self.get_state_summary_unlocked()

    def infer_ots_from_replay(
        self,
        raw_input: str,
        side: str = "t2",
        pov_trainer: Optional[str] = None,
        use_sample: bool = False,
        t1_paste_text: Optional[str] = None,
        t2_ots_paste_text: Optional[str] = None,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Solve exact Champions 66-SP bounds from replay telemetry + OTS/CTS."""
        raw_text = (raw_input or "").strip()
        if (use_sample or not raw_text) and SAMPLE_REPLAY_PATH.exists():
            if use_sample or not self.raw_replay_html:
                raw_text = SAMPLE_REPLAY_PATH.read_text(encoding="utf-8")
            else:
                raw_text = self.raw_replay_html
        if not raw_text:
            raise ValueError("Load or paste a replay first before running 66-SP Solver.")

        effective_nicks = self._resolve_effective_nicknames(pov_trainer=pov_trainer, my_nicknames=my_nicknames)
        prelim = parse_showdown_replay(
            raw_text,
            pov_nicknames=effective_nicks,
            strict_pov=bool(effective_nicks),
            game_index=1,
        )
        target_side = "t1" if str(side).lower() in ("t1", "trainer_1") else "t2"
        infer_pov = prelim.trainer_2_name if target_side == "t1" else prelim.trainer_1_name
        target_trainer = prelim.trainer_1_name if target_side == "t1" else prelim.trainer_2_name

        # Build the exact reference sets for the opposite side + OTS/CTS for target side
        if target_side == "t2":
            res = self.infer_bo3_opponent_sp(
                replays=[{"filename": "Game 1", "raw_input": raw_text}],
                pov_trainer=infer_pov,
                t1_paste_text=t1_paste_text or self.t1_paste_text or None,
                t2_ots_paste_text=t2_ots_paste_text,
                my_nicknames=my_nicknames,
            )
            paste_text = res["paste_text"]
            validation = res["validation"]
            inferred_count = len(res.get("pokemon") or [])
            speed_bounds_out = {
                m["base_species"]: [m["bounds"]["spe"]["min_sp"], m["bounds"]["spe"]["max_sp"]]
                for m in (res.get("pokemon") or [])
                if m.get("bounds", {}).get("spe")
            }
            return {
                "ok": True,
                "side": target_side,
                "trainer_name": target_trainer,
                "inferred_count": inferred_count,
                "paste_text": paste_text,
                "validation": validation,
                "speed_bounds": speed_bounds_out,
                "inference": res,
            }

        # target_side == "t1": orient POV to trainer_2 so trainer_1 is solved symmetrically
        ref_paste = self.t2_paste_text or ""
        if not ref_paste:
            r_ref = self.ots_db.match_best_roster(prelim.trainer_2_name, prelim.trainer_2_preview)
            ref_paste = r_ref["paste_text"] if r_ref else ""
        ref_sets = self.ots_db.get_parsed_sets_by_species(ref_paste) if ref_paste else {}
        oriented = parse_showdown_replay(raw_text, pov_trainer=infer_pov, trainer_1_ots_sets=ref_sets, game_index=1)
        if not ref_sets and oriented.trainer_1_showteam_ots:
            ref_sets = dict(oriented.trainer_1_showteam_ots)
        target_ots = (
            self.ots_db.get_parsed_sets_by_species(t2_ots_paste_text)
            if t2_ots_paste_text and t2_ots_paste_text.strip()
            else oriented.trainer_2_showteam_ots
        )
        inferencer = OpponentSetInferencer()
        report = inferencer.infer_series(
            trainer_1_sets=ref_sets,
            trainer_2_ots_sets=target_ots,
            replays=[oriented],
            trainer_1_name=oriented.trainer_1_name,
            trainer_2_name=target_trainer,
            allow_closed_sheet=True,
            closed_sheet_mode=not bool(target_ots),
        )
        enriched = self._enrich_inference_payload(report)
        return {
            "ok": True,
            "side": target_side,
            "trainer_name": target_trainer,
            "inferred_count": len(enriched["pokemon"]),
            "paste_text": enriched["paste_text"],
            "validation": enriched["validation"],
            "speed_bounds": {
                m["base_species"]: [m["bounds"]["spe"]["min_sp"], m["bounds"]["spe"]["max_sp"]]
                for m in enriched["pokemon"]
            },
            "inference": enriched,
        }

    def get_telemetry_session_summary(
        self,
        team_folder: Optional[str] = None,
        match_mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Aggregate turn-by-turn Bo1 CTS & Bo3 OTS session analytics from DuckDB `telemetry_turns` & CSVs."""
        teams = self.list_telemetry_teams()
        req_team = (team_folder or "").strip() or "all"

        t_root = self._get_telemetry_root()
        csv_paths: List[Tuple[str, Path]] = []
        if req_team.lower() == "all":
            for tf in teams:
                p = t_root / tf / "battles_telemetry.csv"
                if p.exists() and p.stat().st_size > 0:
                    csv_paths.append((tf, p))
        else:
            clean_tf = self._normalize_team_folder_slug(req_team)
            p = t_root / clean_tf / "battles_telemetry.csv"
            if p.exists() and p.stat().st_size > 0:
                csv_paths.append((clean_tf, p))

        matches_by_id: Dict[str, Dict[str, Any]] = {}
        badge_totals = {"optimal": 0, "good": 0, "inaccuracy": 0, "weak_dominated": 0, "strict_dominated": 0}
        mistakes_by_phase = {"lead": 0, "midgame": 0, "endgame": 0}
        lead_stats_map: Dict[str, Dict[str, int]] = {}
        total_turns = 0
        total_variance_events = 0

        def _detect_badge(comment_str: str, verdict_key: str = "") -> Optional[str]:
            vk = (verdict_key or "").strip().lower()
            if vk in badge_totals:
                return vk
            c = comment_str or ""
            if "[?? " in c or "[??]" in c or "blunder" in vk or "domina" in c.lower():
                if "[?? " in c or "[??]" in c:
                    return "strict_dominated"
            if "[?! " in c or "[?!]" in c:
                return "inaccuracy"
            if "[? " in c or "[?]" in c:
                return "weak_dominated"
            if "[!! " in c or "[!!]" in c:
                return "optimal"
            if "[! " in c or "[!]" in c:
                return "good"
            return None

        badge_acc_weights = {
            "optimal": 100.0,
            "good": 90.0,
            "inaccuracy": 72.0,
            "weak_dominated": 50.0,
            "strict_dominated": 20.0,
        }

        merged_rows: List[Tuple[str, Dict[str, Any]]] = []
        seen_turn_keys: set[Tuple[str, str, int, int]] = set()
        try:
            db_rows = self.ots_db.list_telemetry_turn_rows(team_folder=req_team)
        except Exception:
            db_rows = []
        for row in db_rows:
            tf_name = str(row.get("team_folder") or "default")
            mid = str(row.get("match_id") or "").strip()
            if not mid:
                continue
            g_num = int(row.get("game_number") or 1)
            t_num = int(row.get("turn") or 0)
            tk = (tf_name, mid, g_num, t_num)
            if tk not in seen_turn_keys:
                seen_turn_keys.add(tk)
                merged_rows.append((tf_name, row))

        for tf_name, cpath in csv_paths:
            with open(cpath, mode="r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    mid = (row.get("match_id") or "").strip()
                    if not mid:
                        continue
                    g_num = int(float(row.get("game_number") or 1))
                    t_num = int(float(row.get("turn") or 0))
                    tk = (tf_name, mid, g_num, t_num)
                    if tk in seen_turn_keys:
                        continue
                    seen_turn_keys.add(tk)
                    merged_rows.append((tf_name, row))

        for tf_name, row in merged_rows:
            mid = str(row.get("match_id") or "").strip()
            g_num = int(float(row.get("game_number") or 1))
            key = f"{tf_name}:{mid}:G{g_num}"
            if key not in matches_by_id:
                t1_name = str(row.get("trainer_1") or "trainer_1").strip()
                t2_name = str(row.get("trainer_2") or "trainer_2").strip()
                winner = str(row.get("winner") or "Unknown").strip()
                is_win = bool(winner and winner.lower() == t1_name.lower())
                matches_by_id[key] = {
                    "match_id": mid,
                    "game_number": g_num,
                    "regulation": str(row.get("regulation") or "reg_md"),
                    "team_folder": tf_name,
                    "timestamp": str(row.get("timestamp") or "").strip(),
                    "trainer_1": t1_name,
                    "trainer_2": t2_name,
                    "trainer_1_elo": str(row.get("trainer_1_elo") or ""),
                    "trainer_2_elo": str(row.get("trainer_2_elo") or ""),
                    "winner": winner,
                    "is_win": is_win,
                    "match_mode": "bo3_ots",
                    "turns": 0,
                    "ai_commented_turns": 0,
                    "lead_pair": "",
                    "variance_events": 0,
                    "badge_counts": {k: 0 for k in badge_totals},
                    "_mistakes_by_phase": {"lead": 0, "midgame": 0, "endgame": 0},
                    "_regrets": [],
                    "_acc_scores": [],
                }
            m = matches_by_id[key]
            tags_and_comment = f"{row.get('telemetry_tags') or ''} {row.get('comment') or ''}".upper()
            if "[CLOSED_SHEET_BO1]" in tags_and_comment or "[BO1_CTS]" in tags_and_comment:
                m["match_mode"] = "bo1_cts"
            m["turns"] += 1
            if str(row.get("llm_model") or "").strip():
                m["ai_commented_turns"] += 1
            reg_val: Optional[float] = None
            try:
                if row.get("nash_regret") not in (None, ""):
                    reg_val = max(0.0, float(row.get("nash_regret") or 0.0))
                    m["_regrets"].append(reg_val)
            except (TypeError, ValueError):
                reg_val = None

            try:
                turn_num = int(float(row.get("turn") or 0))
            except ValueError:
                turn_num = 0

            if turn_num == 1 and not m["lead_pair"]:
                a1 = str(row.get("trainer_1_active_1") or "").strip()
                a2 = str(row.get("trainer_1_active_2") or "").strip()
                pair_mons = sorted([x for x in (a1, a2) if x and x != "None"])
                if pair_mons:
                    m["lead_pair"] = " + ".join(pair_mons)

            ve = str(row.get("variance_events") or "").strip()
            if ve and ve.lower() != "none":
                v_cnt = len([x for x in ve.split(";") if x.strip()])
                m["variance_events"] += v_cnt

            b_key = _detect_badge(str(row.get("comment") or ""), str(row.get("verdict_key") or ""))
            if b_key:
                m["badge_counts"][b_key] += 1
                # Canonical accuracy formula matching gpu_coach_engine.compute_match_summary
                if reg_val is not None:
                    t_acc = 100.0 * math.exp(-1.85 * reg_val)
                    if b_key == "strict_dominated":
                        t_acc *= 0.55
                    elif b_key == "weak_dominated":
                        t_acc *= 0.78
                    m["_acc_scores"].append(max(0.0, min(100.0, t_acc)))
                else:
                    m["_acc_scores"].append(badge_acc_weights[b_key])
                if b_key in ("inaccuracy", "weak_dominated", "strict_dominated"):
                    if turn_num <= 1:
                        m["_mistakes_by_phase"]["lead"] += 1
                    elif turn_num <= 4:
                        m["_mistakes_by_phase"]["midgame"] += 1
                    else:
                        m["_mistakes_by_phase"]["endgame"] += 1

        matches_list: List[Dict[str, Any]] = []
        wins = 0
        losses = 0
        all_match_accs: List[float] = []
        bo1_cts_count = 0
        bo3_ots_count = 0
        mode_filter = str(match_mode or "").strip().lower()
        if mode_filter not in ("bo1_cts", "bo3_ots"):
            mode_filter = ""

        for m in sorted(matches_by_id.values(), key=lambda x: (x["timestamp"], x["match_id"])):
            if m.get("match_mode") == "bo1_cts":
                bo1_cts_count += 1
            else:
                bo3_ots_count += 1
            if mode_filter and m.get("match_mode") != mode_filter:
                continue
            scores = m.pop("_acc_scores")
            regrets = m.pop("_regrets", [])
            m_phases = m.pop("_mistakes_by_phase", {})
            total_turns += int(m["turns"])
            total_variance_events += int(m["variance_events"])
            for bk_k, bk_v in (m.get("badge_counts") or {}).items():
                if bk_k in badge_totals:
                    badge_totals[bk_k] += int(bk_v or 0)
            for ph_k in ("lead", "midgame", "endgame"):
                mistakes_by_phase[ph_k] += int(m_phases.get(ph_k, 0) or 0)
            m["avg_regret"] = round(sum(regrets) / len(regrets), 3) if regrets else 0.0
            acc = round(sum(scores) / len(scores), 1) if scores else None
            m["accuracy_pct"] = acc
            if acc is not None:
                all_match_accs.append(acc)
            if m["is_win"]:
                wins += 1
            elif m["winner"] and m["winner"].lower() != "unknown":
                losses += 1
            if m["lead_pair"]:
                ls = lead_stats_map.setdefault(m["lead_pair"], {"games": 0, "wins": 0})
                ls["games"] += 1
                if m["is_win"]:
                    ls["wins"] += 1
            matches_list.append(m)

        total_matches = len(matches_list)
        decided = wins + losses
        win_rate_pct = round(100.0 * wins / decided, 1) if decided > 0 else 0.0
        avg_acc_pct = round(sum(all_match_accs) / len(all_match_accs), 1) if all_match_accs else None

        lead_stats = [
            {
                "lead": lead_name,
                "games": d["games"],
                "wins": d["wins"],
                "win_rate_pct": round(100.0 * d["wins"] / max(1, d["games"]), 1),
            }
            for lead_name, d in sorted(
                lead_stats_map.items(),
                key=lambda kv: (-kv[1]["games"], -kv[1]["wins"], kv[0]),
            )[:8]
        ]

        return {
            "ok": True,
            "team_folder": req_team,
            "match_mode_filter": mode_filter or "all",
            "bo1_cts_matches": bo1_cts_count,
            "bo3_ots_matches": bo3_ots_count,
            "teams": teams,
            "team_db_entries": self.get_team_db_telemetry_status(),
            "total_matches": total_matches,
            "wins": wins,
            "losses": losses,
            "win_rate_pct": win_rate_pct,
            "avg_accuracy_pct": avg_acc_pct,
            "total_turns": total_turns,
            "total_variance_events": total_variance_events,
            "badge_totals": badge_totals,
            "mistakes_by_phase": mistakes_by_phase,
            "lead_stats": lead_stats,
            "matches": list(reversed(matches_list)),
        }

    def _collect_merged_telemetry_rows(
        self,
        team_folder: Optional[str] = None,
        match_id: Optional[str] = None,
        game_number: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Return deduplicated turn-by-turn telemetry rows merged across DuckDB and CSVs."""
        req_team = (team_folder or "").strip() or "all"
        target_mid = str(match_id or "").strip()
        target_g = int(game_number) if game_number is not None and int(game_number) > 0 else None

        rows_out: List[Dict[str, Any]] = []
        seen: set[Tuple[str, str, int, int]] = set()
        try:
            db_rows = self.ots_db.list_telemetry_turn_rows(team_folder=req_team)
        except Exception:
            db_rows = []
        for row in db_rows:
            mid = str(row.get("match_id") or "").strip()
            if not mid or (target_mid and mid != target_mid):
                continue
            g_num = int(row.get("game_number") or 1)
            if target_g is not None and g_num != target_g:
                continue
            t_num = int(row.get("turn") or 0)
            tf_name = str(row.get("team_folder") or "default")
            tk = (tf_name, mid, g_num, t_num)
            if tk not in seen:
                seen.add(tk)
                rows_out.append(dict(row))

        teams = self.list_telemetry_teams()
        t_root = self._get_telemetry_root()
        csv_targets: List[Tuple[str, Path]] = []
        if req_team.lower() == "all":
            for tf in teams:
                p = t_root / tf / "battles_telemetry.csv"
                if p.is_file() and p.stat().st_size > 0:
                    csv_targets.append((tf, p))
        else:
            clean_tf = self._normalize_team_folder_slug(req_team)
            p = t_root / clean_tf / "battles_telemetry.csv"
            if p.is_file() and p.stat().st_size > 0:
                csv_targets.append((clean_tf, p))

        for tf_name, cpath in csv_targets:
            with open(cpath, mode="r", newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    mid = str(row.get("match_id") or "").strip()
                    if not mid or (target_mid and mid != target_mid):
                        continue
                    g_num = int(float(row.get("game_number") or 1))
                    if target_g is not None and g_num != target_g:
                        continue
                    t_num = int(float(row.get("turn") or 0))
                    tk = (tf_name, mid, g_num, t_num)
                    if tk in seen:
                        continue
                    seen.add(tk)
                    normed = _normalize_csv_row(row)
                    normed["team_folder"] = tf_name
                    rows_out.append(normed)

        rows_out.sort(key=lambda r: (str(r.get("timestamp") or ""), int(float(r.get("game_number") or 1)), int(float(r.get("turn") or 0))))
        return rows_out

    def get_match_telemetry_turns(
        self,
        match_id: str,
        team_folder: Optional[str] = None,
        game_number: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Return ordered `1 row = 1 turn` telemetry records + AI commentary for a saved match."""
        mid = str(match_id or "").strip()
        if not mid:
            raise ValueError("Provide a valid `match_id`.")
        rows = self._collect_merged_telemetry_rows(
            team_folder=team_folder,
            match_id=mid,
            game_number=game_number,
        )
        head = rows[0] if rows else {}
        ai_cnt = sum(1 for r in rows if str(r.get("llm_model") or "").strip())
        return {
            "ok": True,
            "match_id": mid,
            "team_folder": str(head.get("team_folder") or team_folder or "all"),
            "game_number": int(float(head.get("game_number") or game_number or 1)) if rows else int(game_number or 1),
            "regulation": str(head.get("regulation") or "reg_md"),
            "trainer_1": str(head.get("trainer_1") or "trainer_1"),
            "trainer_2": str(head.get("trainer_2") or "trainer_2"),
            "trainer_1_elo": str(head.get("trainer_1_elo") or ""),
            "trainer_2_elo": str(head.get("trainer_2_elo") or ""),
            "winner": str(head.get("winner") or "Unknown"),
            "total_turns": len(rows),
            "ai_commented_count": ai_cnt,
            "turns": rows,
        }

    def comment_saved_telemetry_match_llm(
        self,
        match_id: str,
        team_folder: Optional[str] = None,
        game_number: int = 1,
        turn_number: Optional[int] = None,
        lang: str = "es",
        style: str = "vgc",
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        allow_fallback: bool = True,
    ) -> Dict[str, Any]:
        """Generate or regenerate skill-grounded AI insights for any saved match in DuckDB telemetry."""
        from engine.telemetry import batch_update_comments

        mid = str(match_id or "").strip()
        if not mid:
            raise ValueError("Provide a valid `match_id`.")
        g_num = int(game_number or 1)
        rows = self._collect_merged_telemetry_rows(
            team_folder=team_folder,
            match_id=mid,
            game_number=g_num,
        )
        if not rows:
            raise ValueError(f"No telemetry turns found for match '{mid}' (Game {g_num}).")
        if turn_number is not None and int(turn_number) > 0:
            rows = [r for r in rows if int(float(r.get("turn") or 0)) == int(turn_number)]
            if not rows:
                raise ValueError(f"Turn {turn_number} not found in match '{mid}'.")

        saved_analyses = self.ots_db.get_bo3_turn_analyses_map(mid, game_number=g_num)
        eff_url = (str(base_url).strip() if base_url is not None else self.llm_endpoint) or None
        eff_model = (str(model).strip() if model is not None else self.llm_model) or None
        release_gpu_vram_before_llm()

        comments_by_turn: Dict[int, str] = {}
        models_by_turn: Dict[int, str] = {}
        results: List[Dict[str, Any]] = []
        source_counts = {"local_llm": 0, "deterministic_fallback": 0}
        used_model = ""
        reg_val = str(rows[0].get("regulation") or self.active_regulation or "reg_md")

        for r in rows:
            t_num = int(float(r.get("turn") or 1))
            base_payload = saved_analyses.get((g_num, t_num))
            if not base_payload:
                top_desc = str(r.get("top_nash_action") or r.get("trainer_1_moves") or "Optimal line")
                base_payload = {
                    "turn": t_num,
                    "verdict_key": str(r.get("verdict_key") or "good"),
                    "nash_value": float(r.get("nash_value") or 0.0),
                    "qre_value": float(r.get("qre_value") or 0.0),
                    "field": {
                        "weather": None if str(r.get("weather") or "Clear") == "Clear" else r.get("weather"),
                        "terrain": None if str(r.get("terrain") or "None") == "None" else r.get("terrain"),
                    },
                    "actual_action": {
                        "desc": str(r.get("trainer_1_moves") or ""),
                        "opp_actual_desc": str(r.get("trainer_2_moves") or ""),
                        "risk_ev": float(r.get("actual_ev") or 0.0),
                        "cvar10": float(r.get("cvar_10") or 0.0),
                        "nash_regret": float(r.get("nash_regret") or 0.0),
                        "nash_pct": float(r.get("nash_pct") or 0.0),
                        "strict_dominated_by": str(r.get("strict_dominated_by") or "") or None,
                    },
                    "top_actions": [
                        {
                            "desc": top_desc,
                            "risk_ev": float(r.get("nash_value") or 0.0),
                            "nash_pct": float(r.get("nash_pct") or 0.0),
                        }
                    ],
                    "telemetry_tags": [{"tag": tok} for tok in str(r.get("telemetry_tags") or "").split() if tok],
                    "luck_vs_skill": {
                        "decision_skill_delta": float(r.get("skill_delta") or 0.0),
                        "rng_downside_exposure": float(r.get("luck_delta") or 0.0),
                    },
                }

            res = comment_turn_with_local_llm(
                base_payload,
                base_url=eff_url,
                model=eff_model,
                lang=lang,
                style=style,
                allow_fallback=allow_fallback,
                regulation=reg_val,
            )
            t_mod = str(res.get("model") or "")
            comments_by_turn[t_num] = str(res["comment"])
            models_by_turn[t_num] = t_mod
            src = str(res["source"])
            source_counts[src] = source_counts.get(src, 0) + 1
            if t_mod and t_mod != "witness-fallback":
                used_model = t_mod
            elif not used_model and t_mod:
                used_model = t_mod
            results.append(res)
            try:
                self.ots_db.update_bo3_turn_llm_comment(
                    session_id=mid,
                    game_number=g_num,
                    turn_number=t_num,
                    comment=str(res["comment"]),
                    model=t_mod,
                )
            except Exception:
                pass

        if comments_by_turn:
            self.ots_db.update_telemetry_turn_comments(
                match_id=mid,
                comments_by_turn=comments_by_turn,
                game_number=g_num,
                llm_model=used_model,
                models_by_turn=models_by_turn,
            )
            tf_name = str(rows[0].get("team_folder") or team_folder or "").strip()
            clean_tf = self._normalize_team_folder_slug(tf_name)
            if clean_tf and clean_tf != "all":
                csv_path = self._get_telemetry_root() / clean_tf / "battles_telemetry.csv"
                if csv_path.is_file():
                    try:
                        by_mod_saved: Dict[str, Dict[int, str]] = {}
                        for tn, cm in comments_by_turn.items():
                            by_mod_saved.setdefault(models_by_turn.get(tn, used_model), {})[tn] = cm
                        for mod_k, cmap in by_mod_saved.items():
                            batch_update_comments(csv_path, mid, cmap, llm_model=mod_k)
                    except Exception:
                        pass

        return {
            "ok": True,
            "match_id": mid,
            "game_number": g_num,
            "turns_commented": len(results),
            "model": used_model,
            "source_counts": source_counts,
            "comments_by_turn": {str(k): v for k, v in comments_by_turn.items()},
            "results": results,
        }

    def export_telemetry_csv_bytes(
        self,
        team_folder: Optional[str] = None,
        match_id: Optional[str] = None,
    ) -> Tuple[bytes, str]:
        """Export 40-column 1-row-per-turn UTF-8 CSV directly from DuckDB `telemetry_turns`."""
        rows = self._collect_merged_telemetry_rows(team_folder=team_folder, match_id=match_id)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(_normalize_csv_row(r))
        slug_parts = [p for p in (team_folder or "all", match_id or "") if p and str(p).strip()]
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", "_".join(slug_parts)).strip("_") or "all"
        return buf.getvalue().encode("utf-8-sig"), f"CoachPorygon_Telemetry_{slug}.csv"

    def _build_turn_telemetry_records(
        self,
        rep: ParsedReplay,
        turn_results: Mapping[Any, Dict[str, Any]],
        lang: str = "es",
        style: str = "vgc",
        only_analyzed: bool = False,
    ) -> List[TurnTelemetryRecord]:
        """Construct rich `TurnTelemetryRecord` entries (strictly 1 record = 1 battle turn)."""
        match_id = _generate_match_id(rep.raw_log_text or rep.replay_id)
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        profile_key = (
            f"{'en' if str(lang).lower().startswith('en') else 'es'}_"
            f"{'scientific' if str(style).lower() == 'scientific' else 'vgc'}"
        )
        g_num = int(getattr(rep, "wire_game_number", 0) or getattr(rep, "game_index", 1) or 1)
        reg_id = normalize_regulation_id(
            str(getattr(rep, "detected_regulation", None) or getattr(self, "active_regulation", "reg_md") or "reg_md"),
            default="reg_md",
        )
        t1_elo = str(getattr(rep, "trainer_1_elo", None) or "")
        t2_elo = str(getattr(rep, "trainer_2_elo", None) or "")

        records: List[TurnTelemetryRecord] = []
        for idx, snap in enumerate(rep.turns):
            t_num = snap.turn_number
            tr = turn_results.get(t_num) or turn_results.get(str(t_num)) or {}
            if only_analyzed and not tr:
                continue
            act = tr.get("actual_action") or {}
            com_vars = tr.get("commentary_variants") or {}
            com = com_vars.get(profile_key) or tr.get("commentary") or {}
            ls = tr.get("luck_vs_skill") or {}

            b_t1 = snap.battle_state.trainer_1.active_slots
            b_t2 = snap.battle_state.trainer_2.active_slots
            t1_a1 = b_t1[0] if len(b_t1) > 0 and b_t1[0] else "None"
            t1_a2 = b_t1[1] if len(b_t1) > 1 and b_t1[1] else "None"
            t2_a1 = b_t2[0] if len(b_t2) > 0 and b_t2[0] else "None"
            t2_a2 = b_t2[1] if len(b_t2) > 1 and b_t2[1] else "None"

            t1_moves_str = act.get("desc") or " | ".join(
                x.move_name or x.switch_to_species or x.kind
                for x in (snap.trainer_1_slot_a_action, snap.trainer_1_slot_b_action)
                if x is not None
            )
            t2_moves_str = act.get("opp_actual_desc") or " | ".join(
                x.move_name or x.switch_to_species or x.kind
                for x in (snap.trainer_2_slot_a_action, snap.trainer_2_slot_b_action)
                if x is not None
            )

            next_snap = rep.turns[idx + 1] if idx + 1 < len(rep.turns) else None
            dmg_to_t2 = 0.0
            dmg_to_t1 = 0.0
            if next_snap is not None:
                for sp, m_before in snap.battle_state.trainer_2.pokemon_sets.items():
                    m_after = next_snap.battle_state.trainer_2.get_pokemon(sp)
                    if m_after is not None and m_before.current_hp_pct > m_after.current_hp_pct:
                        dmg_to_t2 += round(m_before.current_hp_pct - m_after.current_hp_pct, 1)
                for sp, m_before in snap.battle_state.trainer_1.pokemon_sets.items():
                    m_after = next_snap.battle_state.trainer_1.get_pokemon(sp)
                    if m_after is not None and m_before.current_hp_pct > m_after.current_hp_pct:
                        dmg_to_t1 += round(m_before.current_hp_pct - m_after.current_hp_pct, 1)

            faints_list = [f"{f.get('trainer')}:{f.get('species')}" for f in (snap.events.faints or [])]
            var_items: List[str] = []
            for c in snap.events.crits or []:
                var_items.append(f"Crit on {c.get('target_species')}")
            for fl in snap.events.flinches or []:
                var_items.append(f"Flinch on {fl.get('species')}")
            for ms in snap.events.misses or []:
                var_items.append(f"Miss {ms.get('move')}")

            fc_items: List[str] = []
            if snap.trick_room_turns > 0:
                fc_items.append(f"Trick Room ({snap.trick_room_turns}t)")
            if snap.trainer_1_tailwind_turns > 0:
                fc_items.append(f"T1 Tailwind ({snap.trainer_1_tailwind_turns}t)")
            if snap.trainer_2_tailwind_turns > 0:
                fc_items.append(f"T2 Tailwind ({snap.trainer_2_tailwind_turns}t)")

            tags: List[str] = []
            if t_num == 1:
                tags.append("[LEAD_EVAL]")
            if snap.events.megas:
                tags.append("[MEGA_DECISION]")
            if var_items:
                tags.append("[VARIANCE_AUDIT]")
            for tt in tr.get("telemetry_tags") or []:
                t_val = str(tt.get("tag") or "") if isinstance(tt, dict) else str(tt or "")
                if (t_val in CANONICAL_TELEMETRY_TAGS or t_val in ("[CLOSED_SHEET_BO1]", "[BO1_CTS]", "[BO3_OTS]")) and t_val not in tags:
                    tags.append(t_val)
            if "[NASH_REGRET]" not in tags:
                tags.append("[NASH_REGRET]")

            sym = com.get("symbol", "")
            bdg = com.get("badge", "")
            hdl = com.get("headline", "")
            top_list = tr.get("top_actions") or []
            best_line = str(top_list[0].get("desc", "") if top_list else "")
            is_closed_sheet_bo1 = (
                self.match_mode == "bo1_cts"
                or (not bool(getattr(rep, "trainer_2_showteam_ots", None)) and len(self.bo3_games) <= 1)
                or "[CLOSED_SHEET_BO1]" in tags
                or "[BO1_CTS]" in tags
            )
            if is_closed_sheet_bo1 and "[CLOSED_SHEET_BO1]" not in tags:
                tags.append("[CLOSED_SHEET_BO1]")
            comment_str = " ".join(tags)
            if bdg or hdl:
                comment_str += f" [{sym} {bdg}] {hdl}"
            if best_line and float(act.get("nash_regret", 0.0) or 0.0) > 0.03:
                comment_str += f" | Optimal: {best_line}"

            dom_raw = act.get("strict_dominated_by")
            dom_by = str(dom_raw.get("desc") if isinstance(dom_raw, dict) else (dom_raw or ""))
            records.append(
                TurnTelemetryRecord(
                    match_id=match_id,
                    timestamp=now_str,
                    turn=int(t_num),
                    trainer_1=rep.trainer_1_name,
                    trainer_2=rep.trainer_2_name,
                    trainer_1_active_1=t1_a1,
                    trainer_1_active_2=t1_a2,
                    trainer_2_active_1=t2_a1,
                    trainer_2_active_2=t2_a2,
                    trainer_1_moves=t1_moves_str,
                    trainer_2_moves=t2_moves_str,
                    damage_dealt_to_trainer_2=round(dmg_to_t2, 1),
                    damage_dealt_to_trainer_1=round(dmg_to_t1, 1),
                    faints_this_turn="; ".join(faints_list) if faints_list else "None",
                    variance_events="; ".join(var_items) if var_items else "None",
                    weather=snap.weather or "Clear",
                    terrain=snap.terrain or "None",
                    field_conditions="; ".join(fc_items) if fc_items else "None",
                    winner=rep.winner or "Unknown",
                    comment=comment_str.strip(),
                    regulation=reg_id,
                    format_name=str(getattr(rep, "format_name", "") or ""),
                    game_number=g_num,
                    replay_id=str(getattr(rep, "replay_id", "") or ""),
                    trainer_1_elo=t1_elo,
                    trainer_2_elo=t2_elo,
                    nash_value=round(float(tr.get("nash_value") or 0.0), 4),
                    qre_value=round(float(tr.get("qre_value") or 0.0), 4),
                    actual_ev=round(float(act.get("risk_ev") or 0.0), 4),
                    cvar_10=round(float(act.get("cvar10") or 0.0), 4),
                    nash_regret=round(float(act.get("nash_regret") or 0.0), 4),
                    nash_pct=round(float(act.get("nash_pct") or 0.0), 2),
                    ieds_survived=bool(act.get("survived_strict_ieds", True)),
                    strict_dominated_by=dom_by,
                    top_nash_action=best_line,
                    verdict_key=str(tr.get("verdict_key") or ""),
                    skill_delta=round(float(ls.get("decision_skill_delta") or 0.0), 4),
                    luck_delta=round(float(ls.get("rng_downside_exposure") or 0.0), 4),
                    telemetry_tags=" ".join(tags),
                    llm_model="",
                )
            )
        return records

    def persist_analyzed_turns_to_duckdb(
        self,
        rep: ParsedReplay,
        turn_results: Mapping[Any, Dict[str, Any]],
        team_folder: Optional[str] = None,
        sync_csv: bool = False,
    ) -> int:
        """Auto-persist every analyzed turn into DuckDB `telemetry_turns` & `bo3_turn_analyses` (and optionally sync per-team CSV)."""
        if not turn_results:
            return 0
        tf = self._normalize_team_folder_slug(team_folder or self.t1_roster_id or "default") or "default"
        records = self._build_turn_telemetry_records(
            rep,
            turn_results,
            only_analyzed=True,
        )
        written = self.ots_db.upsert_telemetry_turns(records, team_folder=tf, preserve_existing_llm=True)
        match_id = _generate_match_id(rep.raw_log_text or rep.replay_id)
        g_num = int(getattr(rep, "wire_game_number", 0) or getattr(rep, "game_index", 1) or 1)
        for tr in turn_results.values():
            if isinstance(tr, dict) and tr.get("turn"):
                try:
                    self.ots_db.save_bo3_turn_analysis(
                        session_id=match_id,
                        game_number=g_num,
                        turn_number=int(tr["turn"]),
                        analysis=tr,
                        engine_version=EQUITY_ENGINE_VERSION,
                        rng_samples=int(tr.get("num_mc") or 128),
                    )
                except Exception:
                    pass
        if sync_csv and written > 0:
            try:
                self.sync_team_csv_from_duckdb(tf)
            except Exception:
                pass
        return written

    def export_match_telemetry_csv(
        self,
        team_folder: str,
        turn_results: Dict[int, Dict[str, Any]],
        lang: str = "es",
        style: str = "vgc",
    ) -> Dict[str, Any]:
        """Export 1-row-per-turn telemetry into DuckDB `telemetry_turns` and `data/telemetry/<team>/battles_telemetry.csv`."""
        with self.lock:
            rep = self.replay
            if rep is None:
                raise ValueError("No active replay loaded to export.")

            clean_team = self._normalize_team_folder_slug(team_folder or self.t1_roster_id or "my_team") or "my_team"
            csv_path = self._get_telemetry_root() / clean_team / "battles_telemetry.csv"
            csv_path.parent.mkdir(parents=True, exist_ok=True)

            match_id = _generate_match_id(rep.raw_log_text or rep.replay_id)
            new_records = self._build_turn_telemetry_records(
                rep,
                turn_results,
                lang=lang,
                style=style,
                only_analyzed=False,
            )
            self.ots_db.upsert_telemetry_turns(new_records, team_folder=clean_team, preserve_existing_llm=True)

            # Pull any persisted LLM comments so CSV stays 100% synced with DuckDB telemetry_turns
            db_by_turn: Dict[int, Dict[str, Any]] = {}
            try:
                for db_r in self.ots_db.list_telemetry_turn_rows(team_folder=clean_team):
                    if db_r.get("match_id") == match_id:
                        db_by_turn[int(db_r.get("turn") or 0)] = db_r
            except Exception:
                pass
            for rec in new_records:
                prev_db = db_by_turn.get(int(rec.turn))
                if prev_db and str(prev_db.get("llm_model") or "").strip():
                    rec.comment = str(prev_db.get("comment") or rec.comment)
                    rec.llm_model = str(prev_db.get("llm_model") or "")

            # Deduplicate by match_id: replace existing rows for this match_id or append at end
            existing_rows: List[Dict[str, Any]] = []
            replaced = False
            if csv_path.exists() and csv_path.stat().st_size > 0:
                with open(csv_path, mode="r", newline="", encoding="utf-8") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        if row.get("match_id") == match_id:
                            replaced = True
                            continue
                        existing_rows.append(_normalize_csv_row(row))

            all_rows = existing_rows + [_normalize_csv_row(r.to_dict()) for r in new_records]
            with open(csv_path, mode="w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(all_rows)

            rel_csv = (
                csv_path.relative_to(REPO_ROOT).as_posix()
                if csv_path.is_relative_to(REPO_ROOT)
                else csv_path.as_posix()
            )
            return {
                "ok": True,
                "match_id": match_id,
                "team_folder": clean_team,
                "csv_path": rel_csv,
                "turns_written": len(new_records),
                "updated_existing": replaced,
                "teams": self.list_telemetry_teams(),
            }

    def create_bug_report(
        self,
        user_message: str,
        client_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Generate and persist a structured Markdown bug log under `reports/bug_logs/` with a pre-filled `mailto:` link."""
        ctx = client_context or {}
        now = datetime.now()
        stamp = now.strftime("%Y%m%d_%H%M%S")
        iso_ts = now.strftime("%Y-%m-%d %H:%M:%S")

        BUG_REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        filename = f"bug_{stamp}.md"
        file_path = BUG_REPORTS_DIR / filename

        with self.lock:
            rep = self.replay
            rep_meta = {
                "replay_id": rep.replay_id if rep else None,
                "format": rep.format_name if rep else None,
                "trainer_1": rep.trainer_1_name if rep else None,
                "trainer_2": rep.trainer_2_name if rep else None,
                "num_turns": len(rep.turns) if rep else 0,
                "t1_roster_id": self.t1_roster_id,
                "t2_roster_id": self.t2_roster_id,
            }
            dev_name = self.gpu_engine.device_name
            dev_type = self.gpu_engine.device_type

        msg_clean = (user_message or "").strip() or "(No message provided)"
        cur_turn = ctx.get("current_turn")
        lang = ctx.get("lang", "es")
        style = ctx.get("style", "vgc")
        num_mc = ctx.get("num_mc")
        active_step = ctx.get("active_step", "setup")
        turn_snapshot = ctx.get("current_turn_summary") or {}
        recent_logs = ctx.get("recent_pipeline_logs") or []
        js_errors = ctx.get("js_errors") or []
        user_agent = ctx.get("user_agent") or "Unknown"

        lines: List[str] = [
            f"# Coach Porygon VGC — Bug Report ({iso_ts})",
            "",
            "## User Description",
            msg_clean,
            "",
            "## Environment & Session",
            f"- **Timestamp:** {iso_ts}",
            f"- **Compute Backend:** `{dev_type.upper()}` — `{dev_name}`",
            f"- **Active Step / Profile:** `{active_step}` · `{lang}_{style}` · `K={num_mc}`",
            f"- **Browser:** `{user_agent}`",
            "",
            "## Match & OTS Context",
            f"- **Replay ID:** `{rep_meta['replay_id']}` ({rep_meta['format']})",
            f"- **Matchup:** `{rep_meta['trainer_1']}` (trainer_1) vs. `{rep_meta['trainer_2']}` (trainer_2) · `{rep_meta['num_turns']}` turns",
            f"- **Selected Rosters:** `trainer_1={rep_meta['t1_roster_id']}` | `trainer_2={rep_meta['t2_roster_id']}`",
            f"- **Current Turn:** `{cur_turn}`",
        ]

        if turn_snapshot:
            lines.extend(
                [
                    "",
                    "## Active Turn Evaluation Snapshot",
                    f"- **Verdict:** `{turn_snapshot.get('symbol', '')} {turn_snapshot.get('badge', '')}`",
                    f"- **Field:** `{json.dumps(turn_snapshot.get('field', {}), ensure_ascii=False)}`",
                    f"- **Played (trainer_1):** `{turn_snapshot.get('played', '')}`",
                    f"- **Opponent (trainer_2):** `{turn_snapshot.get('opp_played', '')}`",
                    f"- **Recommended #1:** `{turn_snapshot.get('recommended', '')}`",
                    f"- **Matrix / Timelines:** `{turn_snapshot.get('matrix_shape')}` · `{turn_snapshot.get('total_timelines')}` sims",
                ]
            )

        if js_errors:
            lines.extend(["", "## Browser JS Errors"])
            for err in js_errors[-10:]:
                lines.append(f"- `{err}`")

        if recent_logs:
            lines.extend(["", "## Recent Tensor Core Pipeline Logs", "```text"])
            for lg_line in recent_logs[-25:]:
                lines.append(str(lg_line))
            lines.append("```")

        report_text = "\n".join(lines) + "\n"
        file_path.write_text(report_text, encoding="utf-8")

        rel_path = (
            file_path.relative_to(REPO_ROOT).as_posix()
            if file_path.is_relative_to(REPO_ROOT)
            else file_path.as_posix()
        )

        # Build RFC-safe mailto: URL addressed directly to esquedevil94@gmail.com
        subj_suffix = f"Turn {cur_turn}" if cur_turn else active_step
        subject = f"[Coach Porygon VGC Bug] {subj_suffix} ({stamp})"
        mail_body = report_text if len(report_text) <= 1600 else (
            report_text[:1520] + f"\n\n[Truncated for email URL — attach local file: {rel_path}]"
        )
        mailto_url = (
            f"mailto:{BUG_REPORT_EMAIL}"
            f"?subject={urllib.parse.quote(subject)}"
            f"&body={urllib.parse.quote(mail_body)}"
        )

        return {
            "ok": True,
            "filename": filename,
            "file_path": rel_path,
            "recipient": BUG_REPORT_EMAIL,
            "report_text": report_text,
            "mailto_url": mailto_url,
        }

    def get_state_summary_unlocked(self) -> Dict[str, Any]:
        """Serialize current replay metadata, matched rosters, and compute hardware info."""
        import torch

        rep = self.replay
        has_cuda = self.gpu_engine.device_type == "cuda"
        hw_probe = probe_hardware_resources()
        topo_bo3 = resolve_worker_topology(mode="auto", has_cuda=has_cuda, total_turns=10)
        topo_lead = resolve_worker_topology(mode="auto", has_cuda=has_cuda, total_turns=225)
        topo_cpu_bo3 = resolve_worker_topology(mode="cpu_parallel", has_cuda=has_cuda, total_turns=10)
        topo_cpu_lead = resolve_worker_topology(mode="cpu_parallel", has_cuda=has_cuda, total_turns=225)
        with use_regulation(self.active_regulation):
            t1_val = self.ots_db.validate_paste(self.t1_paste_text) if self.t1_paste_text else None
            t2_val = self.ots_db.validate_paste(self.t2_paste_text) if self.t2_paste_text else None
            all_rosters = self.ots_db.list_rosters()
        prof = self.ots_db.get_user_profile()
        active_team_id = str(prof.get("active_team_roster_id") or "").strip()
        if not active_team_id:
            own_list = [r for r in all_rosters if r.get("team_scope") == "own"]
            if own_list:
                active_team_id = str(own_list[0]["roster_id"])
        self.active_team_roster_id = active_team_id
        training_progress = self.get_training_progress_payload(active_team_id, preloaded_rosters=all_rosters)
        return {
            "device": self.gpu_engine.device_name,
            "device_type": self.gpu_engine.device_type,
            "recommended_k": 128 if has_cuda else 64,
            "hardware_topology": {
                "cpu_model": str(hw_probe.get("cpu_model") or "Multi-Core CPU"),
                "logical_threads": int(hw_probe["logical_threads"]),
                "physical_cores": int(hw_probe["physical_cores"]),
                "total_ram_mb": int(hw_probe["total_ram_mb"]),
                "available_ram_mb": int(hw_probe["available_ram_mb"]),
                "ram_safe_max_workers": int(hw_probe["ram_safe_max_workers"]),
                "cuda_available": bool(has_cuda),
                "torch_cuda_version": getattr(torch.version, "cuda", None),
                "gpu_name": str(hw_probe.get("gpu_name") or (self.gpu_engine.device_name if has_cuda else "")),
                "gpu_vram_mb": int(hw_probe.get("gpu_vram_mb") or 0),
                "gpu_sm_count": int(hw_probe.get("gpu_sm_count") or 0),
                "gpu_compute_capability": str(hw_probe.get("gpu_compute_capability") or ""),
                "recommended_mode": str(topo_lead.get("recommended_mode") or ("auto" if has_cuda else "cpu_parallel")),
                "hardware_tier": str(topo_lead.get("hardware_tier") or ""),
                "gpu_streams": int(topo_lead.get("gpu_workers", 0)),
                "bo3_hybrid_cpu_workers": int(topo_bo3["cpu_workers"]),
                "lead_hybrid_cpu_workers": int(topo_lead["cpu_workers"]),
                "bo3_cpu_parallel_workers": int(topo_cpu_bo3["cpu_workers"]),
                "lead_cpu_parallel_workers": int(topo_cpu_lead["cpu_workers"]),
                "superbatch_max_cells": 9,
                "superbatch_cpu_lp_workers": min(6, max(1, int(os.cpu_count() or 6))),
            },
            "llm_status": self._get_cached_llm_status(),
            "llm_endpoint": self.llm_endpoint,
            "llm_model": self.llm_model,
            "llm_auto_comment": self.llm_auto_comment,
            "has_vendor_showdown": (VENDOR_DIR / "replay-embed.js").exists(),
            "rosters": all_rosters,
            "active_team_roster_id": active_team_id,
            "training_progress": training_progress,
            "active_t1_roster_id": self.t1_roster_id,
            "active_t2_roster_id": self.t2_roster_id,
            "match_mode": self.match_mode,
            "closed_sheet_inferred": bool(
                self.match_mode == "bo1_cts"
                or (
                    self.ephemeral_t2_inference is not None
                    and getattr(self.ephemeral_t2_inference, "closed_sheet_inferred", False)
                )
            ),
            "t1_validation": t1_val,
            "t2_validation": t2_val,
            "active_regulation": self.active_regulation,
            "showdown_nicknames": ", ".join(self.my_nicknames),
            "available_regulations": [
                {"id": rid, "label": REGULATION_PROFILES[rid]["label"]}
                for rid in ("reg_md", "reg_mc")
                if rid in REGULATION_PROFILES
            ],
            "telemetry_teams": self.list_telemetry_teams(),
            "terminology": export_glossary_payload(),
            "active_game_index": self.active_game_index,
            "bo3_games": [
                {
                    "game_index": g["game_index"],
                    "filename": g["filename"],
                    "replay_id": g["replay_id"],
                    "format_name": g["format_name"],
                    "winner": g["winner"],
                    "is_t1_win": g["is_t1_win"],
                    "num_turns": g["num_turns"],
                    "has_showteam": g["has_showteam"],
                }
                for g in self.bo3_games
            ],
            "ephemeral_t2_inference": (
                self._enrich_inference_payload(
                    self.ephemeral_t2_inference,
                    override_spreads=self.ephemeral_t2_spreads or None,
                )
                if self.ephemeral_t2_inference is not None
                else None
            ),
            "replay": None
            if rep is None
            else {
                "replay_id": rep.replay_id,
                "format_name": rep.format_name,
                "trainer_1_name": rep.trainer_1_name,
                "trainer_2_name": rep.trainer_2_name,
                "trainer_1_elo": rep.trainer_1_elo,
                "trainer_2_elo": rep.trainer_2_elo,
                "wire_game_number": rep.wire_game_number,
                "game_index": rep.game_index,
                "detected_regulation": rep.detected_regulation,
                "pov_is_right_side": rep.pov_is_right_side,
                "winner": rep.winner,
                "num_turns": len(rep.turns),
                "trainer_1_preview": [
                    {"species": sp, **resolve_sprite_urls(sp)} for sp in rep.trainer_1_preview
                ],
                "trainer_2_preview": [
                    {"species": sp, **resolve_sprite_urls(sp)} for sp in rep.trainer_2_preview
                ],
                "trainer_1_brought": rep.trainer_1_brought,
                "trainer_2_brought": rep.trainer_2_brought,
                "turn_numbers": [t.turn_number for t in rep.turns],
            },
        }

    def render_official_showdown_player_html(self) -> str:
        """Render the embedded official Pokémon Showdown replay player with postMessage turn sync."""
        rep = self.replay
        if rep is None:
            return "<!doctype html><html><body style='background:#0f172a;color:#94a3b8;font-family:sans-serif;padding:24px'>No replay loaded yet. Complete Step 1 (Match Setup) to start.</body></html>"

        embed_log = rep.raw_log_text
        escaped_log = re.sub(r"</script", r"<\/script", embed_log, flags=re.IGNORECASE)
        escaped_log = escaped_log.replace("<!--", r"<\!--")
        # Load local patched /vendor/replay-embed.js as primary so battle-animations.js (BattleScene)
        # and battle-animations-moves.js (BattleMoveAnims) are ALWAYS loaded in strict async=false order.
        primary_embed_src = (
            "/vendor/replay-embed.js"
            if (VENDOR_DIR / "replay-embed.js").exists()
            else "https://play.pokemonshowdown.com/js/replay-embed.js"
        )
        fallback_embed_src = "https://play.pokemonshowdown.com/js/replay-embed.js"
        flip_js = "true" if rep.pov_is_right_side else "false"
        title_str = html_lib.escape(f"{rep.trainer_1_name} vs. {rep.trainer_2_name}")

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{title_str} — Official Showdown Player</title>
<style>
  html, body {{
    margin: 0;
    padding: 0;
    background: #0b101b;
    color: #e2e8f0;
    font-family: Verdana, sans-serif;
    overflow-x: hidden;
  }}
  .wrapper.replay-wrapper {{
    position: relative !important;
    max-width: 100% !important;
    min-height: 376px !important;
    overflow: visible !important;
    margin: 0 auto !important;
    padding: 4px 6px 6px 6px !important;
  }}
  .battle-log {{
    height: 360px !important;
    max-height: 360px !important;
    border-radius: 6px;
  }}
  /* Hide Showdown's duplicate native controls — Coach Porygon provides unified controls & turn scrubber */
  .replay-controls, .replay-controls-2 {{
    display: none !important;
  }}
</style>
</head>
<body class="dark">
<div class="wrapper replay-wrapper">
  <input type="hidden" name="replayid" value="{html_lib.escape(rep.replay_id)}" />
  <div class="battle"></div>
  <div class="battle-log"></div>
  <div class="replay-controls"></div>
  <div class="replay-controls-2"></div>
  <script type="text/plain" class="battle-log-data">{escaped_log}</script>
</div>
<script src="{primary_embed_src}" onerror="(function(){{var fb='{fallback_embed_src}';if(!fb)return;var s=document.createElement('script');s.async=false;s.src=fb;document.head.appendChild(s);}})();"></script>
<script>
(function() {{
  const SHOULD_FLIP = {flip_js};
  let flippedOnce = false;
  let lastTurnPosted = -1;
  let lastPausedPosted = null;
  let singleTurnTarget = null;
  let suppressTurnNotify = false;
  const pendingMessages = [];

  function postPlayerState() {{
    if (!window.Replays || !window.Replays.battle) return;
    const isPaused = !!window.Replays.battle.paused;
    if (isPaused !== lastPausedPosted) {{
      lastPausedPosted = isPaused;
      window.parent.postMessage({{ type: 'PLAYER_STATE', paused: isPaused }}, '*');
    }}
  }}

  function postIframeHeight() {{
    const wrap = document.querySelector('.wrapper.replay-wrapper');
    const battleEl = document.querySelector('.battle');
    const logEl = document.querySelector('.battle-log');
    const hWrap = wrap ? wrap.getBoundingClientRect().bottom : 0;
    const hBattle = battleEl ? battleEl.getBoundingClientRect().bottom : 0;
    const hLog = logEl ? logEl.getBoundingClientRect().bottom : 0;
    const h = Math.ceil(Math.max(376, hWrap, hBattle, hLog) + 8);
    window.parent.postMessage({{ type: 'IFRAME_HEIGHT', height: h }}, '*');
  }}

  function notifyParentTurn(turnVal) {{
    postPlayerState();
    if (suppressTurnNotify) return;
    if (typeof turnVal === 'number' && turnVal !== lastTurnPosted) {{
      lastTurnPosted = turnVal;
      window.parent.postMessage({{ type: 'TURN_CHANGED', turn: turnVal, paused: !!(window.Replays && window.Replays.battle && window.Replays.battle.paused) }}, '*');
    }}
  }}

  function handleParentCommand(msg) {{
    if (!msg || !msg.type) return;
    if (!window.Replays || !window.Replays.battle) {{
      pendingMessages.push(msg);
      return;
    }}
    const battle = window.Replays.battle;
    if (msg.type === 'SEEK_TURN' && typeof msg.turn === 'number') {{
      try {{
        suppressTurnNotify = true;
        battle.pause();
        battle.seekTurn(msg.turn);
        lastTurnPosted = msg.turn;
        suppressTurnNotify = false;
        if (msg.animate !== false) {{
          singleTurnTarget = msg.turn;
          if (battle.paused) battle.play();
        }} else {{
          singleTurnTarget = null;
        }}
        postPlayerState();
      }} catch (e) {{
        suppressTurnNotify = false;
      }}
    }} else if (msg.type === 'STEP_TURN' && typeof msg.delta === 'number') {{
      try {{
        singleTurnTarget = null;
        battle.pause();
        battle.seekBy(msg.delta);
        notifyParentTurn(battle.turn);
      }} catch (e) {{}}
    }} else if (msg.type === 'SWITCH_VIEWPOINT') {{
      try {{ battle.switchViewpoint(); }} catch (e) {{}}
    }} else if (msg.type === 'SET_SPEED' && typeof msg.speed === 'string') {{
      try {{ window.Replays.changeSetting('speed', msg.speed); }} catch (e) {{}}
    }} else if (msg.type === 'TOGGLE_PLAY') {{
      try {{
        singleTurnTarget = null;
        if (battle.paused) battle.play();
        else battle.pause();
        postPlayerState();
      }} catch (e) {{}}
    }} else if (msg.type === 'PLAY') {{
      try {{
        singleTurnTarget = null;
        if (typeof msg.turn === 'number') {{
          suppressTurnNotify = true;
          battle.seekTurn(msg.turn);
          lastTurnPosted = msg.turn;
          suppressTurnNotify = false;
        }}
        if (battle.paused) battle.play();
        postPlayerState();
      }} catch (e) {{
        suppressTurnNotify = false;
      }}
    }} else if (msg.type === 'PAUSE') {{
      try {{
        singleTurnTarget = null;
        if (!battle.paused) battle.pause();
        postPlayerState();
      }} catch (e) {{}}
    }}
  }}

  function wireShowdownBridge() {{
    if (!window.Replays || !window.Replays.battle) {{
      setTimeout(wireShowdownBridge, 120);
      return;
    }}
    const battle = window.Replays.battle;
    try {{ window.Replays.changeSetting('color', 'dark'); }} catch (e) {{}}
    try {{ window.Replays.changeSetting('sound', 'off'); }} catch (e) {{}}
    if (SHOULD_FLIP && !flippedOnce) {{
      flippedOnce = true;
      try {{ battle.switchViewpoint(); }} catch (e) {{}}
    }}
    battle.subscribe(function() {{
      if (singleTurnTarget !== null && (battle.turn > singleTurnTarget || battle.ended)) {{
        const completedTurn = singleTurnTarget;
        singleTurnTarget = null;
        try {{ if (!battle.paused) battle.pause(); }} catch (e) {{}}
        lastTurnPosted = completedTurn;
        postPlayerState();
        return;
      }}
      notifyParentTurn(battle.turn);
    }});
    try {{
      battle.seekTurn(1);
      notifyParentTurn(battle.turn);
    }} catch (e) {{}}
    postIframeHeight();
    if (typeof ResizeObserver !== 'undefined') {{
      const wrap = document.querySelector('.wrapper.replay-wrapper');
      if (wrap) new ResizeObserver(postIframeHeight).observe(wrap);
    }}
    window.parent.postMessage({{ type: 'PLAYER_READY', turn: battle.turn, paused: !!battle.paused }}, '*');
    while (pendingMessages.length > 0) {{
      handleParentCommand(pendingMessages.shift());
    }}
  }}

  window.addEventListener('message', function(ev) {{
    handleParentCommand(ev.data || {{}});
  }});

  window.addEventListener('load', function() {{
    setTimeout(wireShowdownBridge, 180);
  }});
}})();
</script>
</body>
</html>
"""


    def generate_prep_tool(
        self,
        kind: str = "speed_tiers",
        roster_id: Optional[str] = None,
        paste_text: Optional[str] = None,
        team_name: Optional[str] = None,
        top_n: int = 50,
        lang: str = "es",
    ) -> Dict[str, Any]:
        """Generate and cache a zero-AI standalone Base64 HTML Prep Tool report."""
        norm_kind = (kind or "speed_tiers").strip().lower()
        if norm_kind not in ("speed_tiers", "damage_matrix", "team_analyzer"):
            raise ValueError(f"Unsupported prep tool kind: '{norm_kind}'")
        norm_top_n = int(top_n) if int(top_n) in (20, 35, 50) else (20 if norm_kind == "team_analyzer" else 50)
        norm_lang = "es" if (lang or "es").lower().startswith("es") else "en"

        resolved_paste = (paste_text or "").strip()
        resolved_name = (team_name or "").strip()
        if not resolved_paste and roster_id:
            roster = self.ots_db.get_roster(str(roster_id).strip())
            if roster is None:
                raise ValueError(f"Saved DuckDB roster not found: '{roster_id}'")
            resolved_paste = str(roster.get("paste_text") or "").strip()
            if not resolved_name:
                resolved_name = str(roster.get("display_name") or roster.get("roster_id") or "My Team")

        if not resolved_paste:
            raise ValueError("Provide a saved DuckDB roster_id or a Champions 66-SP Showdown paste.")
        if not resolved_name:
            resolved_name = "My Reg M-D Team" if self.active_regulation == "reg_md" else "My Reg M-C Team"

        if roster_id and norm_kind in ("speed_tiers", "damage_matrix", "team_analyzer"):
            try:
                self.ots_db.mark_team_training_milestone(
                    str(roster_id).strip(),
                    "analyzer" if norm_kind == "team_analyzer" else norm_kind,
                )
            except Exception:
                pass

        cache_seed = (
            f"{self.active_regulation}|{norm_kind}|{norm_top_n}|{norm_lang}|"
            f"{resolved_name}|{resolved_paste}"
        )
        token = hashlib.sha256(cache_seed.encode("utf-8")).hexdigest()[:24]

        with self._prep_cache_lock:
            existing = self._prep_cache.get(token)
            if existing is not None:
                return {
                    "ok": True,
                    "token": token,
                    "kind": existing["kind"],
                    "filename": existing["filename"],
                    "team_name": existing["team_name"],
                    "top_n": existing["top_n"],
                    "lang": existing["lang"],
                    "meta_count": existing["meta_count"],
                    "calc_count": existing["calc_count"],
                    "size_kb": existing["size_kb"],
                    "elapsed_ms": 0.0,
                    "cached": True,
                    "preview_url": f"/api/prep-tools/preview?token={token}",
                    "download_url": f"/api/prep-tools/download?token={token}",
                }

        t0 = time.perf_counter()
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", resolved_name).strip("_").lower() or "team"
        with use_regulation(self.active_regulation):
            if norm_kind == "speed_tiers":
                html_doc, payload = build_speed_tiers_html(
                    paste_text=resolved_paste,
                    team_name=resolved_name,
                    top_n=norm_top_n,
                    lang=norm_lang,
                )
                filename = f"speed_tiers_{slug}_top{norm_top_n}_mobile.html"
                calc_count = 0
                meta_count = payload.total_teams
            elif norm_kind == "team_analyzer":
                html_doc, payload = build_team_analyzer_html(
                    paste_text=resolved_paste,
                    team_name=resolved_name,
                    top_n=norm_top_n,
                    lang=norm_lang,
                )
                filename = f"team_analyzer_{slug}_top{norm_top_n}_mobile.html"
                calc_count = len(payload.pokemon) * 18
                meta_count = payload.total_meta_teams
            else:
                html_doc, payload = build_damage_matrix_html(
                    paste_text=resolved_paste,
                    team_name=resolved_name,
                    top_n=norm_top_n,
                    lang=norm_lang,
                )
                filename = f"damage_calcs_{slug}_top{norm_top_n}_mobile.html"
                calc_count = payload.calc_count
                meta_count = payload.total_teams

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        html_bytes = html_doc.encode("utf-8")
        size_kb = round(len(html_bytes) / 1024.0, 1)

        entry = {
            "token": token,
            "kind": norm_kind,
            "filename": filename,
            "team_name": resolved_name,
            "top_n": norm_top_n,
            "lang": norm_lang,
            "meta_count": meta_count,
            "calc_count": calc_count,
            "size_kb": size_kb,
            "html_bytes": html_bytes,
        }
        with self._prep_cache_lock:
            self._prep_cache[token] = entry
            if token not in self._prep_cache_order:
                self._prep_cache_order.append(token)
            while len(self._prep_cache_order) > 24:
                evict = self._prep_cache_order.pop(0)
                self._prep_cache.pop(evict, None)

        return {
            "ok": True,
            "token": token,
            "kind": norm_kind,
            "filename": filename,
            "team_name": resolved_name,
            "top_n": norm_top_n,
            "lang": norm_lang,
            "meta_count": meta_count,
            "calc_count": calc_count,
            "size_kb": size_kb,
            "elapsed_ms": elapsed_ms,
            "cached": False,
            "preview_url": f"/api/prep-tools/preview?token={token}",
            "download_url": f"/api/prep-tools/download?token={token}",
        }

    def get_prep_tool_cached(self, token: str) -> Optional[Dict[str, Any]]:
        """Retrieve a previously generated offline Base64 HTML report by cache token."""
        if not token:
            return None
        with self._prep_cache_lock:
            return self._prep_cache.get(token)

    def analyze_team_profile(
        self,
        roster_id: Optional[str] = None,
        paste_text: Optional[str] = None,
        team_name: Optional[str] = None,
        top_n: int = 20,
    ) -> Dict[str, Any]:
        """Analyze any 6-Pokémon roster or paste for live Studio Team Analyzer UI rendering."""
        resolved_paste = (paste_text or "").strip()
        resolved_name = (team_name or "").strip()
        if not resolved_paste and roster_id:
            roster = self.ots_db.get_roster(str(roster_id).strip())
            if roster is None:
                raise ValueError(f"Saved DuckDB roster not found: '{roster_id}'")
            resolved_paste = str(roster.get("paste_text") or "").strip()
            if not resolved_name:
                resolved_name = str(roster.get("display_name") or roster.get("roster_id") or "My Team")
        if not resolved_paste:
            resolved_paste = (self.t1_paste_text or "").strip()
            if resolved_paste and not resolved_name:
                resolved_name = "Active Trainer 1 Team"
        if not resolved_paste:
            rosters = self.ots_db.list_rosters(team_scope="own") or self.ots_db.list_rosters()
            if rosters:
                first = rosters[0]
                resolved_paste = str(first.get("paste_text") or "").strip()
                if not resolved_name:
                    resolved_name = str(first.get("display_name") or first.get("roster_id") or "My Team")
        if not resolved_paste:
            raise ValueError("Provide a saved DuckDB roster_id or a Showdown team paste.")
        if not resolved_name:
            resolved_name = "My Team"

        with use_regulation(self.active_regulation):
            payload = build_team_analyzer_payload(
                paste_text=resolved_paste,
                team_name=resolved_name,
                top_n=max(10, min(50, int(top_n or 20))),
            )
            data = payload.to_dict()
            sprite_urls: Dict[str, Any] = {}
            for sp_k in list(data.get("sprites", {}).keys()):
                sprite_urls[sp_k] = resolve_sprite_urls(sp_k)
            data["sprite_urls"] = sprite_urls
        if roster_id:
            try:
                self.ots_db.mark_team_training_milestone(str(roster_id).strip(), "analyzer")
            except Exception:
                pass
        data["ok"] = True
        return data

    # ------------------------------------------------------------------
    # Factored 90×90 Turn-1 Lead & Bring Lab (Team-Preview Nash)
    # ------------------------------------------------------------------

    def _get_lead_solver(self) -> LeadMatchupSolver:
        """Lazily initialize the shared `LeadMatchupSolver` bound to the active compute backend."""
        with self.lock:
            if self._lead_solver is None:
                self._lead_solver = LeadMatchupSolver(
                    repo=None,
                    device=self.gpu_engine.device_type,
                )
            return self._lead_solver

    def start_new_lead_cancel_event(self) -> threading.Event:
        """Cancel any previously running Lead Lab sweep and register a fresh cancel event."""
        with self._lead_cancel_lock:
            if self._lead_cancel_event is not None:
                self._lead_cancel_event.set()
            ev = threading.Event()
            self._lead_cancel_event = ev
            return ev

    def cancel_active_lead_stream(self) -> bool:
        """Abort any active `90 × 90` Lead Lab sweep cleanly between lead pairs/tiles."""
        with self._lead_cancel_lock:
            if self._lead_cancel_event is not None:
                self._lead_cancel_event.set()
                return True
            return False

    def infer_lead_lab_opponent(
        self,
        replays: Optional[Sequence[Dict[str, Any]]] = None,
        pov_trainer: Optional[str] = None,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        t2_ots_paste_text: Optional[str] = None,
        my_nicknames: Optional[str | Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Solve exact clamped 66-SP bounds for Lead Lab Team 2 from 1–3 Bo3 scouting logs + OTS."""
        sortable_lead: List[Dict[str, str]] = []
        for idx_l, entry in enumerate(list(replays or [])[:3], 1):
            raw_txt = (
                str(entry.get("raw_input") or "").strip()
                if isinstance(entry, dict)
                else str(entry or "").strip()
            )
            fname_l = (
                str(entry.get("filename") or f"Game {idx_l}").strip()
                if isinstance(entry, dict)
                else f"Game {idx_l}"
            )
            if raw_txt:
                sortable_lead.append({"filename": fname_l, "raw_input": raw_txt})
        sortable_lead, _ = sort_replay_entries(sortable_lead)
        lead_game_nums = assign_bo3_game_numbers(sortable_lead)
        raw_items: List[str] = [x["raw_input"] for x in sortable_lead]
        if not raw_items:
            raise ValueError(
                "Upload 1 to 3 Bo3 scouting Showdown replay logs to infer clamped 66-SP bounds for an EV-less opponent OTS."
            )

        effective_nicks = self._resolve_effective_nicknames(
            pov_trainer=pov_trainer,
            my_nicknames=my_nicknames,
        )
        paste1 = (t1_paste_text or "").strip()
        if not paste1 and t1_roster_id:
            r1 = self.ots_db.get_roster(str(t1_roster_id).strip())
            if r1:
                paste1 = str(r1.get("paste_text") or "").strip()
                if not effective_nicks and my_nicknames is None and r1.get("trainer_hint"):
                    effective_nicks = parse_nickname_list(str(r1.get("trainer_hint")))

        with use_regulation(self.active_regulation):
            prelim0 = parse_showdown_replay(
                raw_items[0],
                pov_nicknames=effective_nicks,
                strict_pov=True,
                game_index=lead_game_nums[0],
            )
            if not paste1:
                r1_auto = self.ots_db.match_best_roster(prelim0.trainer_1_name, prelim0.trainer_1_preview)
                paste1 = str(r1_auto.get("paste_text") or "").strip() if r1_auto else ""
            t1_sets = self.ots_db.get_parsed_sets_by_species(paste1) if paste1 else {}
            if not t1_sets and prelim0.trainer_1_showteam_ots:
                t1_sets = dict(prelim0.trainer_1_showteam_ots)

            parsed_replays: List[ParsedReplay] = []
            t2_showteam_pooled: Dict[str, Any] = {}
            for raw_txt, g_num in zip(raw_items, lead_game_nums):
                pr = parse_showdown_replay(
                    raw_txt,
                    pov_nicknames=effective_nicks,
                    strict_pov=True,
                    trainer_1_ots_sets=t1_sets,
                    game_index=g_num,
                )
                parsed_replays.append(pr)
            for k, v in (pr.trainer_2_showteam_ots or {}).items():
                if k not in t2_showteam_pooled:
                    t2_showteam_pooled[k] = v

        t2_ots_paste = (t2_ots_paste_text or "").strip()
        if t2_ots_paste:
            t2_ots_sets = self.ots_db.get_parsed_sets_by_species(t2_ots_paste)
        else:
            t2_ots_sets = t2_showteam_pooled

        inferencer = OpponentSetInferencer()
        report = inferencer.infer_series(
            trainer_1_sets=t1_sets,
            trainer_2_ots_sets=t2_ots_sets,
            replays=parsed_replays,
            trainer_1_name=prelim0.trainer_1_name,
            trainer_2_name=prelim0.trainer_2_name,
            allow_closed_sheet=True,
        )
        default_spreads = {
            inf.base_species: inf.default_spread.to_dict()
            for inf in report.pokemon_inferences.values()
        }
        with self.lock:
            self.lead_ephemeral_t2_inference = report
            self.lead_ephemeral_t2_spreads = default_spreads

        payload = self._enrich_inference_payload(report, override_spreads=default_spreads)
        payload["ok"] = True
        payload["games_pooled"] = len(parsed_replays)
        payload["trainer_1_name"] = prelim0.trainer_1_name
        payload["trainer_2_name"] = prelim0.trainer_2_name
        return payload

    def _resolve_lead_lab_inputs(
        self,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        t2_roster_id: Optional[str] = None,
        t2_paste_text: Optional[str] = None,
        t2_user_spreads: Optional[Dict[str, Dict[str, int]]] = None,
    ) -> Tuple[str, str, str, str]:
        """Resolve `(paste1, t1_label, paste2, t2_label)` from saved rosters, raw pastes, or Bo3 inference."""
        paste1 = (t1_paste_text or "").strip()
        t1_label = "Team 1 (trainer_1)"
        if not paste1 and t1_roster_id:
            r1 = self.ots_db.get_roster(str(t1_roster_id).strip())
            if r1 is None:
                raise ValueError(f"Saved DuckDB roster not found for trainer_1: '{t1_roster_id}'")
            paste1 = str(r1.get("paste_text") or "").strip()
            t1_label = str(r1.get("display_name") or r1.get("roster_id") or t1_label)
        if not paste1:
            raise ValueError("Select a saved DuckDB 66-SP team or paste a Full 66-SP team for trainer_1.")

        paste2 = (t2_paste_text or "").strip()
        t2_label = "Team 2 (trainer_2)"
        with self.lock:
            lead_inf = self.lead_ephemeral_t2_inference

        if t2_user_spreads is not None and lead_inf is not None:
            ok_sp, errs_sp = lead_inf.validate_user_spreads(t2_user_spreads)
            if not ok_sp:
                raise ValueError(
                    "Invalid Team 2 66-SP allocation (scouting bounds cannot be overridden): "
                    + " | ".join(errs_sp)
                )
            paste2 = lead_inf.build_paste(override_spreads=t2_user_spreads)
            t2_label = f"{lead_inf.trainer_2_name} (Inferred 66-SP)"
            with self.lock:
                self.lead_ephemeral_t2_spreads = {k: dict(v) for k, v in t2_user_spreads.items()}
        elif not paste2 and t2_roster_id:
            r2 = self.ots_db.get_roster(str(t2_roster_id).strip())
            if r2 is None:
                raise ValueError(f"Saved DuckDB roster not found for trainer_2: '{t2_roster_id}'")
            paste2 = str(r2.get("paste_text") or "").strip()
            t2_label = str(r2.get("display_name") or r2.get("roster_id") or t2_label)
        elif not paste2 and lead_inf is not None:
            with self.lock:
                sp_ov = self.lead_ephemeral_t2_spreads or None
            paste2 = lead_inf.build_paste(override_spreads=sp_ov)
            t2_label = f"{lead_inf.trainer_2_name} (Inferred 66-SP)"

        if not paste2:
            raise ValueError(
                "Select a saved 66-SP team, paste a Full 66-SP team, or solve Team 2 66-SP from 1–3 Bo3 scouting logs."
            )
        return paste1, t1_label, paste2, t2_label

    def lookup_lead_lab_vault(
        self,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        t2_roster_id: Optional[str] = None,
        t2_paste_text: Optional[str] = None,
        t2_user_spreads: Optional[Dict[str, Dict[str, int]]] = None,
        preset: str = "balanced",
    ) -> Dict[str, Any]:
        """Instant DuckDB Matchup Vault cache-hit lookup for the selected T1 + T2 + preset."""
        try:
            paste1, _l1, paste2, _l2 = self._resolve_lead_lab_inputs(
                t1_roster_id=t1_roster_id,
                t1_paste_text=t1_paste_text,
                t2_roster_id=t2_roster_id,
                t2_paste_text=t2_paste_text,
                t2_user_spreads=t2_user_spreads,
            )
        except Exception:
            return {"ok": True, "found": False, "current_engine_version": EQUITY_ENGINE_VERSION}

        hit = self.ots_db.lookup_lead_lab_run(
            t1_paste=paste1,
            t2_paste=paste2,
            preset=str(preset or "balanced"),
            engine_version=EQUITY_ENGINE_VERSION,
            regulation=self.active_regulation,
        )
        if not hit:
            return {"ok": True, "found": False, "current_engine_version": EQUITY_ENGINE_VERSION}
        return {"ok": True, "current_engine_version": EQUITY_ENGINE_VERSION, **hit}

    def load_lead_lab_vault_run(self, run_id: str) -> Dict[str, Any]:
        """Load a saved DuckDB Lead Lab matchup run and register a live `job_id` for deep Turn-1 audits."""
        saved = self.ots_db.load_lead_lab_run(run_id, current_engine_version=EQUITY_ENGINE_VERSION)
        if saved is None:
            raise ValueError(f"Saved Lead Lab Vault run not found: '{run_id}'")

        payload = dict(saved["payload"])
        # Normalize canonical + alias keys so legacy and new Vault entries restore full 15×15 × 6×6 matrices
        t1_leads = payload.get("t1_leads") or payload.get("trainer_1_leads") or []
        t2_leads = payload.get("t2_leads") or payload.get("trainer_2_leads") or []
        if not t1_leads and payload.get("heatmap_cells"):
            t1_leads = [row[0].get("lead_1", []) for row in payload["heatmap_cells"] if row and row[0]]
        if not t2_leads and payload.get("heatmap_cells") and payload["heatmap_cells"][0]:
            t2_leads = [cell.get("lead_2", []) for cell in payload["heatmap_cells"][0] if cell]
        payload["t1_leads"] = t1_leads
        payload["t2_leads"] = t2_leads
        payload["trainer_1_leads"] = t1_leads
        payload["trainer_2_leads"] = t2_leads
        payload["num_t1_modes"] = int(payload.get("num_t1_modes") or len(payload.get("modes_t1") or []) or 90)
        payload["num_t2_modes"] = int(payload.get("num_t2_modes") or len(payload.get("modes_t2") or []) or 90)
        # Reconstruct 90×90 payoff_matrix from heatmap_cells sub-matrices if absent in pre-v0.2.0 Vault rows
        if not payload.get("payoff_matrix") and payload.get("heatmap_cells"):
            hm = payload["heatmap_cells"]
            n_l1 = len(hm)
            n_l2 = len(hm[0]) if n_l1 else 0
            if n_l1 > 0 and n_l2 > 0 and hm[0][0].get("sub_matrix_6x6"):
                nb1 = len(hm[0][0]["sub_matrix_6x6"])
                nb2 = len(hm[0][0]["sub_matrix_6x6"][0]) if nb1 else 0
                mat = [[0.0] * (n_l2 * nb2) for _ in range(n_l1 * nb1)]
                for li in range(n_l1):
                    for lj in range(n_l2):
                        sub = (hm[li][lj] or {}).get("sub_matrix_6x6") or []
                        for bi in range(min(nb1, len(sub))):
                            for bj in range(min(nb2, len(sub[bi]))):
                                mat[li * nb1 + bi][lj * nb2 + bj] = round(float(sub[bi][bj]), 3)
                payload["payoff_matrix"] = mat

        sprites_map = dict(payload.get("sprites") or {})
        if not sprites_map:
            for sp in list(saved["t1_species"]) + list(saved["t2_species"]):
                sprites_map[sp] = resolve_sprite_urls(sp)

        saved_reg = normalize_regulation_id(
            str(payload.get("regulation") or self.active_regulation),
            default=self.active_regulation,
        )
        job_id = f"vault_{saved['run_id'][:14]}"
        job_rec = {
            "job_id": job_id,
            "regulation": saved_reg,
            "matchup_hash": saved["matchup_hash"],
            "t1_label": saved["t1_name"],
            "t2_label": saved["t2_name"],
            "t1_paste": saved["t1_paste"],
            "t2_paste": saved["t2_paste"],
            "config": LeadMatchupConfig.from_preset(preset=saved["preset"], device=self._get_lead_solver().device_str),
            "t1_species": saved["t1_species"],
            "t2_species": saved["t2_species"],
            "sprites": sprites_map,
            "result": payload,
        }
        with self._lead_jobs_lock:
            self._lead_jobs[job_id] = job_rec
            if job_id not in self._lead_jobs_order:
                self._lead_jobs_order.append(job_id)
                while len(self._lead_jobs_order) > 16:
                    evict = self._lead_jobs_order.pop(0)
                    self._lead_jobs.pop(evict, None)

        payload["job_id"] = job_id
        payload["sprites"] = sprites_map
        payload["t1_label"] = saved["t1_name"]
        payload["t2_label"] = saved["t2_name"]
        payload["t1_paste"] = saved["t1_paste"]
        payload["t2_paste"] = saved["t2_paste"]
        payload["vault_run_id"] = saved["run_id"]
        payload["matchup_hash"] = saved["matchup_hash"]
        payload["engine_version"] = saved["engine_version"]
        payload["is_outdated"] = saved["is_outdated"]
        payload["tags"] = saved["tags"]
        payload["created_at"] = saved["created_at"]
        payload["cached_deep_audit_keys"] = saved["cached_deep_audit_keys"]
        payload["from_vault"] = True

        return {
            "ok": True,
            "job_id": job_id,
            "run_id": saved["run_id"],
            "matchup_hash": saved["matchup_hash"],
            "preset": saved["preset"],
            "t1_name": saved["t1_name"],
            "t2_name": saved["t2_name"],
            "t1_paste": saved["t1_paste"],
            "t2_paste": saved["t2_paste"],
            "t1_species": saved["t1_species"],
            "t2_species": saved["t2_species"],
            "engine_version": saved["engine_version"],
            "is_outdated": saved["is_outdated"],
            "tags": saved["tags"],
            "created_at": saved["created_at"],
            "cached_deep_audit_keys": saved["cached_deep_audit_keys"],
            "result": payload,
        }

    def export_lead_lab_vault_run(self, run_id: str, fmt: str = "json") -> Tuple[bytes, str, str]:
        """Export the full persisted 90×90 matrix + best Turn-1 plays from DuckDB Vault as CSV or JSON."""
        loaded = self.load_lead_lab_vault_run(run_id)
        payload = loaded["result"]
        safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", f"{loaded['t1_name']}_vs_{loaded['t2_name']}").strip("_")[:60]
        norm_fmt = str(fmt or "json").strip().lower()

        if norm_fmt == "csv":
            def _csv_safe(val: Any) -> str:
                s = str(val if val is not None else "")
                if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
                    return "'" + s
                return s

            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(
                [
                    "lead_1",
                    "bench_1",
                    "lead_2",
                    "bench_2",
                    "score",
                    "cvar_10",
                    "t1_best_play",
                    "t2_best_counter",
                    "t1_top3_plays",
                    "t2_top3_counters",
                ]
            )
            for row_cells in payload.get("heatmap_cells") or []:
                for cell in row_cells or []:
                    l1_str = " + ".join(cell.get("lead_1") or [])
                    l2_str = " + ".join(cell.get("lead_2") or [])
                    b1_lbls = cell.get("t1_bench_labels") or []
                    b2_lbls = cell.get("t2_bench_labels") or []
                    sub_m = cell.get("sub_matrix_6x6") or []
                    sub_cv = cell.get("sub_cvar_6x6") or []
                    sub_t1 = cell.get("sub_t1_openings") or []
                    sub_t2 = cell.get("sub_t2_openings") or []
                    sub_t1_top = cell.get("sub_t1_top_plays") or []
                    sub_t2_top = cell.get("sub_t2_top_plays") or []
                    for bi, b1_pair in enumerate(b1_lbls):
                        for bj, b2_pair in enumerate(b2_lbls):
                            sc = sub_m[bi][bj] if bi < len(sub_m) and bj < len(sub_m[bi]) else 0.0
                            cv = sub_cv[bi][bj] if bi < len(sub_cv) and bj < len(sub_cv[bi]) else 0.0
                            p1_op = sub_t1[bi][bj] if bi < len(sub_t1) and bj < len(sub_t1[bi]) else ""
                            p2_op = sub_t2[bi][bj] if bi < len(sub_t2) and bj < len(sub_t2[bi]) else ""
                            top1_list = sub_t1_top[bi][bj] if bi < len(sub_t1_top) and bj < len(sub_t1_top[bi]) else []
                            top2_list = sub_t2_top[bi][bj] if bi < len(sub_t2_top) and bj < len(sub_t2_top[bi]) else []
                            top1_fmt = " | ".join(f"{x[0]} ({x[1]}%, {x[2]:+.2f})" for x in top1_list)
                            top2_fmt = " | ".join(f"{x[0]} ({x[1]}%, {x[2]:+.2f})" for x in top2_list)
                            writer.writerow(
                                [
                                    _csv_safe(l1_str),
                                    _csv_safe(" + ".join(b1_pair)),
                                    _csv_safe(l2_str),
                                    _csv_safe(" + ".join(b2_pair)),
                                    f"{float(sc):.4f}",
                                    f"{float(cv):.4f}",
                                    _csv_safe(p1_op),
                                    _csv_safe(p2_op),
                                    _csv_safe(top1_fmt),
                                    _csv_safe(top2_fmt),
                                ]
                            )
            return (
                buf.getvalue().encode("utf-8-sig"),
                "text/csv; charset=utf-8",
                f"LeadLab_90x90_{safe_slug or 'matchup'}.csv",
            )

        export_obj = {
            "run_id": loaded["run_id"],
            "matchup_hash": loaded["matchup_hash"],
            "preset": loaded["preset"],
            "engine_version": loaded["engine_version"],
            "created_at": loaded["created_at"],
            "t1_name": loaded["t1_name"],
            "t2_name": loaded["t2_name"],
            "t1_paste": loaded["t1_paste"],
            "t2_paste": loaded["t2_paste"],
            "result": payload,
        }
        return (
            json.dumps(export_obj, indent=2, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            f"LeadLab_90x90_{safe_slug or 'matchup'}.json",
        )

    def create_lead_lab_job(
        self,
        t1_roster_id: Optional[str] = None,
        t1_paste_text: Optional[str] = None,
        t2_roster_id: Optional[str] = None,
        t2_paste_text: Optional[str] = None,
        t2_user_spreads: Optional[Dict[str, Dict[str, int]]] = None,
        preset: str = "balanced",
        compute_mode: str = "auto",
        require_explicit_spreads: bool = True,
    ) -> Dict[str, Any]:
        """Validate both 66-SP teams and register a streamable Factored `90 × 90` Lead Lab job."""
        reg_id = str(getattr(self, "active_regulation", "reg_md") or "reg_md")
        with use_regulation(reg_id):
            paste1, t1_label, paste2, t2_label = self._resolve_lead_lab_inputs(
                t1_roster_id=t1_roster_id,
                t1_paste_text=t1_paste_text,
                t2_roster_id=t2_roster_id,
                t2_paste_text=t2_paste_text,
                t2_user_spreads=t2_user_spreads,
            )

            solver = self._get_lead_solver()
            cfg = LeadMatchupConfig.from_preset(
                preset=preset,
                device=solver.device_str,
                require_explicit_spreads=require_explicit_spreads,
                compute_mode=compute_mode,
            )
            # Validate spreads & precompile pools upfront so bare EV-less OTS fails immediately with HTTP 400
            pool_t1 = solver._precompile_team_pool(
                paste1, trainer_id="trainer_1", require_explicit_spreads=cfg.require_explicit_spreads
            )
            pool_t2 = solver._precompile_team_pool(
                paste2, trainer_id="trainer_2", require_explicit_spreads=cfg.require_explicit_spreads
            )

            sprites_map: Dict[str, Dict[str, Any]] = {}
            for mon, disp in zip(pool_t1.mons, pool_t1.display_species):
                sprites_map[disp] = resolve_sprite_urls(disp, mon.item)
            for mon, disp in zip(pool_t2.mons, pool_t2.display_species):
                sprites_map[disp] = resolve_sprite_urls(disp, mon.item)

        t1_leads = [[pool_t1.display_species[a], pool_t1.display_species[b]] for (a, b) in pool_t1.leads]
        t2_leads = [[pool_t2.display_species[a], pool_t2.display_species[b]] for (a, b) in pool_t2.leads]

        matchup_hash = compute_lead_lab_matchup_hash(
            paste1, paste2, cfg.preset, engine_version=EQUITY_ENGINE_VERSION, regulation=reg_id
        )
        seed_key = f"{time.time_ns()}|{cfg.preset}|{paste1[:64]}|{paste2[:64]}"
        job_id = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()[:20]

        job_rec = {
            "job_id": job_id,
            "regulation": reg_id,
            "matchup_hash": matchup_hash,
            "t1_label": t1_label,
            "t2_label": t2_label,
            "t1_paste": paste1,
            "t2_paste": paste2,
            "config": cfg,
            "t1_species": list(pool_t1.display_species),
            "t2_species": list(pool_t2.display_species),
            "t1_leads": t1_leads,
            "t2_leads": t2_leads,
            "num_t1_modes": len(pool_t1.modes),
            "num_t2_modes": len(pool_t2.modes),
            "total_lead_pairs": len(t1_leads) * len(t2_leads),
            "sprites": sprites_map,
            "result": None,
        }
        with self._lead_jobs_lock:
            self._lead_jobs[job_id] = job_rec
            self._lead_jobs_order.append(job_id)
            max_cached_jobs = 16
            while len(self._lead_jobs_order) > max_cached_jobs:
                evict = self._lead_jobs_order.pop(0)
                self._lead_jobs.pop(evict, None)

        return {
            "ok": True,
            "job_id": job_id,
            "matchup_hash": matchup_hash,
            "preset": cfg.preset,
            "compute_mode": cfg.compute_mode,
            "device": self.gpu_engine.device_name,
            "device_type": self.gpu_engine.device_type,
            "t1_label": t1_label,
            "t2_label": t2_label,
            "t1_species": job_rec["t1_species"],
            "t2_species": job_rec["t2_species"],
            "t1_leads": t1_leads,
            "t2_leads": t2_leads,
            "num_t1_modes": job_rec["num_t1_modes"],
            "num_t2_modes": job_rec["num_t2_modes"],
            "total_lead_pairs": job_rec["total_lead_pairs"],
            "sprites": sprites_map,
        }

    def get_lead_lab_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a registered Lead Lab job by `job_id`."""
        if not job_id:
            return None
        with self._lead_jobs_lock:
            return self._lead_jobs.get(job_id)

    def run_lead_lab_deep_turn1(
        self,
        job_id: str,
        mode_1_idx: int,
        mode_2_idx: int,
        num_mc: int = 128,
        force_recompute: bool = False,
        lead_1: Optional[Sequence[str]] = None,
        bench_1: Optional[Sequence[str]] = None,
        lead_2: Optional[Sequence[str]] = None,
        bench_2: Optional[Sequence[str]] = None,
    ) -> Dict[str, Any]:
        """Run (or serve cached) full unpruned Turn-1 GPU audit (`K=128`) on one exact 4v4 matchup."""
        job = self.get_lead_lab_job(job_id)
        if job is None:
            raise ValueError(f"Lead Lab session expired or not found: '{job_id}'")

        job_reg = str(job.get("regulation") or self.active_regulation)
        with use_regulation(job_reg):
            solver = self._get_lead_solver()
            # Resolve exact mode indices by species identity whenever explicit lead/bench species are supplied,
            # eliminating positional drift across Vault reloads or reordered pastes.
            resolved_m1 = int(mode_1_idx)
            resolved_m2 = int(mode_2_idx)
            pool_t1 = solver._precompile_team_pool(
                job["t1_paste"], trainer_id="trainer_1", require_explicit_spreads=False
            )
            pool_t2 = solver._precompile_team_pool(
                job["t2_paste"], trainer_id="trainer_2", require_explicit_spreads=False
            )
            if lead_1 and bench_1:
                want_k1 = canonical_mode_key(lead_1, bench_1)
                for cand in pool_t1.modes:
                    if canonical_mode_key(cand.lead_species, cand.bench_species) == want_k1:
                        resolved_m1 = int(cand.mode_idx)
                        break
            if lead_2 and bench_2:
                want_k2 = canonical_mode_key(lead_2, bench_2)
                for cand in pool_t2.modes:
                    if canonical_mode_key(cand.lead_species, cand.bench_species) == want_k2:
                        resolved_m2 = int(cand.mode_idx)
                        break

            m1_spec = pool_t1.modes[max(0, min(len(pool_t1.modes) - 1, resolved_m1))]
            m2_spec = pool_t2.modes[max(0, min(len(pool_t2.modes) - 1, resolved_m2))]

            m_hash = str(job.get("matchup_hash") or "")
            t1_mk = canonical_mode_key(m1_spec.lead_species, m1_spec.bench_species)
            t2_mk = canonical_mode_key(m2_spec.lead_species, m2_spec.bench_species)

            k_deep = max(8, min(256, int(num_mc or 128)))
            if m_hash and not force_recompute:
                cached = self.ots_db.get_cached_deep_audit(
                    matchup_hash=m_hash,
                    t1_mode_key=t1_mk,
                    t2_mode_key=t2_mk,
                    engine_version=EQUITY_ENGINE_VERSION,
                    expected_lead_1=m1_spec.lead_species,
                    expected_bench_1=m1_spec.bench_species,
                    expected_lead_2=m2_spec.lead_species,
                    expected_bench_2=m2_spec.bench_species,
                    num_mc=k_deep,
                    regulation=job_reg,
                )
                if cached is not None:
                    return cached

            board, m1, m2, events = solver.build_turn1_battle_state(
                trainer_1_paste=job["t1_paste"],
                trainer_2_paste=job["t2_paste"],
                mode_1_idx=resolved_m1,
                mode_2_idx=resolved_m2,
            )
            audit = self.gpu_engine.analyze_compiled_turn1(
                comp=board,
                turn0_events=events,
                num_mc=k_deep,
            )
            audit["mode_1"] = m1.to_dict()
            audit["mode_2"] = m2.to_dict()
            audit["sprites"] = job["sprites"]
            audit["from_vault_cache"] = False
            audit["audit_cell_key"] = f"{t1_mk}__{t2_mk}"
            if m_hash:
                try:
                    self.ots_db.save_cached_deep_audit(
                        matchup_hash=m_hash,
                        t1_mode_key=t1_mk,
                        t2_mode_key=t2_mk,
                        payload=audit,
                        engine_version=EQUITY_ENGINE_VERSION,
                        num_mc=k_deep,
                        regulation=job_reg,
                    )
                except Exception:
                    pass
            return audit

    def run_lead_lab_deep_turn1_batch(
        self,
        job_id: str,
        pairs: Sequence[Dict[str, Any]],
        num_mc: int = 128,
        force_recompute: bool = False,
    ) -> Dict[str, Any]:
        """Run (or serve cached) deep unpruned Turn-1 audits for up to 8 `(own_lead, opp_lead)` pairs."""
        clean_pairs = list(pairs or [])[:8]
        if not clean_pairs:
            raise ValueError("Provide at least one `(lead_1, bench_1, lead_2, bench_2)` pair to audit.")
        audits: List[Dict[str, Any]] = []
        cached_count = 0
        computed_count = 0
        for p in clean_pairs:
            audit = self.run_lead_lab_deep_turn1(
                job_id=job_id,
                mode_1_idx=int(p.get("mode_1_idx", 0)),
                mode_2_idx=int(p.get("mode_2_idx", 0)),
                num_mc=num_mc,
                force_recompute=force_recompute,
                lead_1=p.get("lead_1"),
                bench_1=p.get("bench_1"),
                lead_2=p.get("lead_2"),
                bench_2=p.get("bench_2"),
            )
            if audit.get("from_vault_cache"):
                cached_count += 1
            else:
                computed_count += 1
            audits.append(audit)
        return {
            "ok": True,
            "count": len(audits),
            "cached_count": cached_count,
            "computed_count": computed_count,
            "audits": audits,
        }


MAX_JSON_BODY_BYTES = 10 * 1024 * 1024  # 10 MiB hard cap against local memory DoS
_ALLOWED_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


class _PayloadTooLargeError(ValueError):
    """Raised when an HTTP request body exceeds `MAX_JSON_BODY_BYTES`."""


def _extract_hostname(host_or_origin: str) -> str:
    """Extract normalized lowercase hostname from a `Host`, `Origin`, or `Referer` header."""
    raw = str(host_or_origin or "").strip()
    if not raw:
        return ""
    if "://" in raw:
        parsed = urllib.parse.urlparse(raw)
        return (parsed.hostname or "").lower()
    # Bare Host header (`127.0.0.1:8765`, `localhost:8765`, `[::1]:8765`)
    parsed = urllib.parse.urlparse(f"http://{raw}")
    return (parsed.hostname or "").lower()


def make_handler(app_state: ReplayCoachAppState):
    """Create a request handler class bound to the shared `ReplayCoachAppState`."""

    class CoachHTTPHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_security_headers(self, referrer_policy: str = "no-referrer") -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Referrer-Policy", referrer_policy)
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

        def _is_trusted_host(self) -> bool:
            """Defend against DNS rebinding by enforcing a strict loopback Host allowlist."""
            host_hdr = self.headers.get("Host", "")
            if not host_hdr:
                return True
            return _extract_hostname(host_hdr) in _ALLOWED_LOOPBACK_HOSTS

        def _is_trusted_origin(self) -> bool:
            """Defend against cross-site localhost CSRF on state-changing POST requests."""
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if fetch_site == "cross-site":
                return False
            origin_hdr = self.headers.get("Origin", "")
            if origin_hdr:
                return _extract_hostname(origin_hdr) in _ALLOWED_LOOPBACK_HOSTS
            referer_hdr = self.headers.get("Referer", "")
            if referer_hdr:
                return _extract_hostname(referer_hdr) in _ALLOWED_LOOPBACK_HOSTS
            return True

        def _send_bytes(
            self,
            data: bytes,
            content_type: str,
            status: int = HTTPStatus.OK,
            referrer_policy: str = "no-referrer",
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self._send_security_headers(referrer_policy=referrer_policy)
            self.end_headers()
            self.wfile.write(data)

        def _send_json(self, obj: Any, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(raw, "application/json; charset=utf-8", status=status)

        def _read_json_body(self) -> Dict[str, Any]:
            raw_len = (self.headers.get("Content-Length") or "0").strip()
            length = int(raw_len)
            if length < 0:
                raise ValueError("Negative Content-Length")
            if length > MAX_JSON_BODY_BYTES:
                raise _PayloadTooLargeError(f"Request body exceeds {MAX_JSON_BODY_BYTES} bytes")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

        def _serve_file(self, base_dir: Path, rel_path: str) -> None:
            unquoted = urllib.parse.unquote(rel_path)
            if "\x00" in unquoted or "\\" in unquoted:
                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                return
            safe_rel = unquoted.lstrip("/")
            base_resolved = base_dir.resolve()
            full = (base_resolved / safe_rel).resolve()
            if not full.is_relative_to(base_resolved) or not full.is_file():
                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                return
            ctype, _ = mimetypes.guess_type(str(full))
            self._send_bytes(full.read_bytes(), ctype or "application/octet-stream")

        def do_GET(self) -> None:
            if not self._is_trusted_host():
                self._send_json({"error": "Forbidden host"}, status=HTTPStatus.FORBIDDEN)
                return
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/" or path == "/index.html":
                self._serve_file(STATIC_DIR, "index.html")
                return
            if path.startswith("/static/"):
                self._serve_file(STATIC_DIR, path[len("/static/"):])
                return
            if path.startswith("/vendor/"):
                self._serve_file(VENDOR_DIR, path[len("/vendor/"):])
                return
            if path.startswith("/assets/"):
                self._serve_file(ASSETS_DIR, path[len("/assets/"):])
                return
            if path == "/api/state":
                with app_state.lock:
                    summary = app_state.get_state_summary_unlocked()
                self._send_json(summary)
                return
            if path == "/api/profile":
                with app_state.lock:
                    prof_payload = app_state.get_user_profile_payload()
                self._send_json(prof_payload)
                return
            if path == "/api/training/progress":
                rid_q = str(qs.get("roster_id", [""])[0] or "").strip() or None
                with app_state.lock:
                    prog_payload = app_state.get_training_progress_payload(rid_q)
                self._send_json(prog_payload)
                return
            if path == "/api/catalog/options":
                try:
                    self._send_json(app_state.get_catalog_options_payload())
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if path == "/api/rosters":
                scope_q = qs.get("scope", [""])[0]
                self._send_json({"rosters": app_state.ots_db.list_rosters(team_scope=scope_q or None)})
                return
            if path == "/api/rosters/search":
                try:
                    min_elo_raw = qs.get("min_elo", [""])[0].strip()
                    max_elo_raw = qs.get("max_elo", [""])[0].strip()
                    res = app_state.ots_db.search_rosters(
                        scope=qs.get("scope", [""])[0],
                        archetype=qs.get("archetype", [""])[0],
                        regulation=qs.get("regulation", [""])[0],
                        source_type=qs.get("source_type", [""])[0],
                        q=qs.get("q", [""])[0],
                        min_elo=int(min_elo_raw) if min_elo_raw.isdigit() else None,
                        max_elo=int(max_elo_raw) if max_elo_raw.isdigit() else None,
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            if path == "/api/telemetry/summary":
                try:
                    team_q = qs.get("team", [None])[0] or qs.get("team_folder", [None])[0]
                    mode_q = qs.get("mode", [None])[0] or qs.get("match_mode", [None])[0]
                    self._send_json(app_state.get_telemetry_session_summary(team_folder=team_q, match_mode=mode_q))
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if path == "/api/telemetry/turns":
                try:
                    mid = str(qs.get("match_id", [""])[0]).strip()
                    team_q = qs.get("team", [None])[0]
                    g_raw = str(qs.get("game_number", [""])[0]).strip()
                    g_num = int(g_raw) if g_raw.isdigit() else None
                    self._send_json(app_state.get_match_telemetry_turns(match_id=mid, team_folder=team_q, game_number=g_num))
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            if path == "/api/telemetry/export-csv":
                try:
                    team_q = qs.get("team", [None])[0]
                    mid_q = qs.get("match_id", [None])[0]
                    data, fname = app_state.export_telemetry_csv_bytes(team_folder=team_q, match_id=mid_q)
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self._send_security_headers()
                    self.end_headers()
                    self.wfile.write(data)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return
            if path == "/api/telemetry/llm-status":
                try:
                    ep = qs.get("endpoint", [None])[0]
                    force_q = qs.get("force", ["0"])[0] in ("1", "true", "yes")
                    st_payload = app_state._get_cached_llm_status(force_refresh=force_q or ep is not None, endpoint_override=ep)
                    self._send_json({"ok": True, **st_payload})
                except Exception as exc:
                    self._send_json({"ok": False, "available": False, "error": str(exc)})
                return
            if path == "/api/replay-player":
                with app_state.lock:
                    html_doc = app_state.render_official_showdown_player_html()
                self._send_bytes(
                    html_doc.encode("utf-8"),
                    "text/html; charset=utf-8",
                    referrer_policy="strict-origin-when-cross-origin",
                )
                return
            if path == "/api/prep-tools/preview":
                token = str(qs.get("token", [""])[0]).strip()
                cached = app_state.get_prep_tool_cached(token)
                if cached is None:
                    self._send_json({"error": "Prep report expired or not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_bytes(cached["html_bytes"], "text/html; charset=utf-8")
                return
            if path == "/api/prep-tools/download":
                token = str(qs.get("token", [""])[0]).strip()
                cached = app_state.get_prep_tool_cached(token)
                if cached is None:
                    self._send_json({"error": "Prep report expired or not found"}, status=HTTPStatus.NOT_FOUND)
                    return
                data = cached["html_bytes"]
                fname = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(cached["filename"]))
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self._send_security_headers()
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/analyze/turn":
                try:
                    turn_num = max(1, int(qs.get("turn", ["1"])[0]))
                    num_mc = max(8, min(1024, int(qs.get("num_mc", ["128"])[0])))
                    force = qs.get("force", ["0"])[0] in ("1", "true", "yes")
                    two_ply = qs.get("two_ply", ["0"])[0] in ("1", "true", "yes")
                    with app_state.lock:
                        rep = app_state.replay
                    if rep is None:
                        self._send_json({"error": "No replay loaded"}, status=HTTPStatus.BAD_REQUEST)
                        return
                    with use_regulation(app_state.active_regulation):
                        result = app_state.gpu_engine.analyze_turn(
                            rep,
                            turn_number=turn_num,
                            min_prior=0.0,
                            num_mc=num_mc,
                            force_recompute=force,
                            enable_two_ply=two_ply,
                        )
                        try:
                            app_state.persist_analyzed_turns_to_duckdb(rep, {turn_num: result})
                        except Exception:
                            pass
                    self._send_json(result)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            if path == "/api/analyze/stream":
                import queue as _queue

                try:
                    num_mc = max(8, min(1024, int(qs.get("num_mc", ["128"])[0])))
                    start_turn = max(1, int(qs.get("start_turn", ["1"])[0]))
                except ValueError as exc:
                    self._send_json({"error": f"Invalid query parameter: {exc}"}, status=HTTPStatus.BAD_REQUEST)
                    return
                two_ply = qs.get("two_ply", ["0"])[0] in ("1", "true", "yes")
                compute_mode = str(qs.get("compute_mode", ["auto"])[0] or "auto").strip().lower()
                raw_skip = str(qs.get("skip_turns", [""])[0] or "").strip()
                skip_turns_list: List[int] = []
                if raw_skip:
                    for tok in raw_skip.split(","):
                        tok = tok.strip()
                        if tok.isdigit():
                            skip_turns_list.append(int(tok))

                with app_state.lock:
                    rep = app_state.replay
                if rep is None:
                    self._send_json({"error": "No replay loaded"}, status=HTTPStatus.BAD_REQUEST)
                    return

                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self._send_security_headers()
                self.end_headers()

                def _write_sse(event_name: str, payload_obj: Any) -> bool:
                    try:
                        msg = f"event: {event_name}\ndata: {json.dumps(payload_obj, ensure_ascii=False)}\n\n"
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                        return True
                    except (BrokenPipeError, ConnectionResetError):
                        return False

                total_turns = len(rep.turns)
                cancel_event = app_state.start_new_stream_cancel_event()
                sse_q: "_queue.Queue[Optional[Tuple[str, Any]]]" = _queue.Queue()
                status_lock = threading.Lock()
                active_workers: Dict[str, Dict[str, Any]] = {}
                completed_by_turn: Dict[int, Dict[str, Any]] = {}

                def _emit_worker_snapshot(extra: Optional[Dict[str, Any]] = None) -> None:
                    with status_lock:
                        snap_workers = [
                            dict(active_workers[k])
                            for k in sorted(active_workers.keys(), key=lambda x: (0 if x.startswith("GPU") else 1, x))
                        ]
                        done_turns_sorted = sorted(completed_by_turn.keys())
                        payload: Dict[str, Any] = {
                            "active_workers": snap_workers,
                            "completed_count": len(done_turns_sorted),
                            "completed_turns": done_turns_sorted,
                            "total_turns": total_turns,
                        }
                        if extra:
                            payload.update(extra)
                    sse_q.put(("worker_progress", payload))

                def _on_plan(plan: Dict[str, Any]) -> None:
                    sse_q.put(("scheduler", plan))

                def _on_worker_start(t_num: int, w_lbl: str, hw_name: str) -> None:
                    with status_lock:
                        active_workers[w_lbl] = {
                            "worker": w_lbl,
                            "hardware_device": hw_name,
                            "turn": int(t_num),
                            "pct": 0,
                            "phase": "COMPILE" if w_lbl.startswith("GPU") else "IEDS/LP",
                            "state": "running",
                        }
                    _emit_worker_snapshot({"event_kind": "start", "turn": int(t_num), "worker": w_lbl, "hardware_device": hw_name})

                def _on_log(log_entry: Dict[str, Any]) -> None:
                    # Buffer full per-turn logs inside each worker's result; stream ONLY compact
                    # non-interleaved hardware status updates while parallel workers run.
                    fallback_w = "GPU" if app_state.gpu_engine.device_type == "cuda" else "CPU"
                    w_lbl = str(log_entry.get("compute_worker") or fallback_w)
                    hw_dev = str(log_entry.get("hardware_device") or app_state.gpu_engine.device_name)
                    t_num = int(log_entry.get("turn") or 0)
                    ph = str(log_entry.get("phase") or "")
                    if log_entry.get("in_place") or ph in ("COMPILE", "PRUNE", "STAGE1_DONE", "IEDS", "PLY_2", "NASH_QRE", "VERDICT"):
                        with status_lock:
                            cur = active_workers.get(w_lbl, {})
                            pct_val = int(log_entry.get("pct")) if "pct" in log_entry else int(cur.get("pct") or 0)
                            if ph in ("VERDICT", "STAGE1_DONE"):
                                pct_val = 100
                            active_workers[w_lbl] = {
                                "worker": w_lbl,
                                "hardware_device": hw_dev,
                                "turn": t_num,
                                "pct": pct_val,
                                "phase": "→CPU-LP" if ph == "STAGE1_DONE" else ph,
                                "state": "done_turn" if ph in ("VERDICT", "STAGE1_DONE") else "running",
                            }
                        _emit_worker_snapshot({"event_kind": "progress", "turn": t_num, "worker": w_lbl, "hardware_device": hw_dev})

                def _on_turn(res: Dict[str, Any]) -> None:
                    t_num = int(res.get("turn") or 0)
                    fallback_w = "GPU" if app_state.gpu_engine.device_type == "cuda" else "CPU"
                    w_lbl = str(res.get("stage2_worker") or res.get("compute_worker") or fallback_w)
                    hw_dev = str(res.get("hardware_device") or res.get("device") or w_lbl)
                    with status_lock:
                        completed_by_turn[t_num] = res
                        active_workers[w_lbl] = {
                            "worker": w_lbl,
                            "hardware_device": "CPU HiGHS/LQRE" if w_lbl.startswith("CPU-LP") else hw_dev,
                            "turn": t_num,
                            "pct": 100,
                            "phase": "DONE",
                            "state": "idle",
                        }
                        if len(completed_by_turn) >= total_turns and "GPU-SB" in active_workers:
                            active_workers["GPU-SB"]["state"] = "idle"
                            active_workers["GPU-SB"]["phase"] = "DONE"
                    _emit_worker_snapshot(
                        {
                            "event_kind": "turn_done",
                            "turn": t_num,
                            "worker": w_lbl,
                            "hardware_device": hw_dev,
                            "verdict_key": res.get("verdict_key"),
                            "elapsed_s": res.get("elapsed_s"),
                        }
                    )

                def _on_err(t_num: int, w_lbl: str, exc: Exception) -> None:
                    if isinstance(exc, AnalysisCancelledError):
                        return
                    sse_q.put(("error", {"turn": t_num, "compute_worker": w_lbl, "error": str(exc)}))

                stream_reg = app_state.active_regulation

                def _coordinator() -> None:
                    try:
                        with use_regulation(stream_reg):
                            # Wait until ALL parallel workers finish and join cleanly before reconstructing
                            # the strictly ordered (Turn 1 -> Turn N) hardware-tagged log & turn payloads!
                            ordered_res, sched_stats = app_state.gpu_engine.analyze_match_parallel(
                                rep,
                                start_turn=start_turn,
                                num_mc=num_mc,
                                enable_two_ply=two_ply,
                                compute_mode=compute_mode,
                                skip_turns=skip_turns_list,
                                on_scheduler_plan=_on_plan,
                                on_worker_start=_on_worker_start,
                                on_log=_on_log,
                                on_turn=_on_turn,
                                on_error=_on_err,
                                cancel_event=cancel_event,
                            )
                            reconstructed_logs = app_state.gpu_engine.reconstruct_ordered_match_logs(
                                ordered_res,
                                sched_stats=sched_stats,
                                gpu_device_name=app_state.gpu_engine.device_name,
                            )
                            if cancel_event.is_set():
                                sse_q.put(
                                    (
                                        "cancelled",
                                        {
                                            "turn": start_turn,
                                            "ordered_turns": ordered_res,
                                            "reconstructed_logs": reconstructed_logs,
                                            "scheduler_stats": sched_stats.to_dict(),
                                        },
                                    )
                                )
                            else:
                                try:
                                    app_state.persist_analyzed_turns_to_duckdb(
                                        rep,
                                        {int(t["turn"]): t for t in ordered_res if isinstance(t, dict) and t.get("turn")},
                                        sync_csv=True,
                                    )
                                except Exception:
                                    pass
                                sse_q.put(
                                    (
                                        "done",
                                        {
                                            "ordered_turns": ordered_res,
                                            "reconstructed_logs": reconstructed_logs,
                                            "match_summary": compute_match_summary(ordered_res),
                                            "scheduler_stats": sched_stats.to_dict(),
                                        },
                                    )
                                )
                    except AnalysisCancelledError:
                        with status_lock:
                            partial_ordered = [completed_by_turn[t] for t in sorted(completed_by_turn.keys())]
                        partial_logs = app_state.gpu_engine.reconstruct_ordered_match_logs(
                            partial_ordered,
                            sched_stats=None,
                            gpu_device_name=app_state.gpu_engine.device_name,
                        )
                        sse_q.put(
                            (
                                "cancelled",
                                {
                                    "turn": start_turn,
                                    "ordered_turns": partial_ordered,
                                    "reconstructed_logs": partial_logs,
                                },
                            )
                        )
                    except Exception as exc:
                        sse_q.put(("error", {"turn": 0, "error": str(exc)}))
                    finally:
                        sse_q.put(None)

                coord_thread = threading.Thread(target=_coordinator, name="porygon-sse-coordinator", daemon=True)
                app_state.register_stream_coordinator(coord_thread)
                coord_thread.start()

                while True:
                    item = sse_q.get()
                    if item is None:
                        break
                    ev_name, ev_payload = item
                    if not _write_sse(ev_name, ev_payload):
                        cancel_event.set()
                        break
                coord_thread.join(timeout=4.0)
                return

            if path == "/api/lead-lab/stream":
                job_id = str(qs.get("job_id", [""])[0]).strip()
                job = app_state.get_lead_lab_job(job_id)
                if job is None:
                    self._send_json({"error": "Lead Lab job not found or expired"}, status=HTTPStatus.NOT_FOUND)
                    return

                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "close")
                self._send_security_headers()
                self.end_headers()

                def _write_lead_sse(event_name: str, payload_obj: Any) -> bool:
                    try:
                        msg = f"event: {event_name}\ndata: {json.dumps(payload_obj, ensure_ascii=False)}\n\n"
                        self.wfile.write(msg.encode("utf-8"))
                        self.wfile.flush()
                        return True
                    except (BrokenPipeError, ConnectionResetError):
                        return False

                cancel_event = app_state.start_new_lead_cancel_event()
                solver = app_state._get_lead_solver()
                job_reg = str(job.get("regulation") or app_state.active_regulation)
                import queue as _queue

                sse_q: "_queue.Queue[Optional[Tuple[str, Any]]]" = _queue.Queue()

                def _on_cell(cell_payload: Dict[str, Any]) -> None:
                    if not cancel_event.is_set():
                        sse_q.put(("cell", cell_payload))

                def _run_lead_job() -> None:
                    try:
                        with use_regulation(job_reg):
                            sse_q.put(("phase", {"job_id": job_id, "phase": "solving"}))
                            result = solver.solve_90x90_matchup(
                                trainer_1_paste=job["t1_paste"],
                                trainer_2_paste=job["t2_paste"],
                                config=job["config"],
                                progress_cb=_on_cell,
                                cancel_event=cancel_event,
                            )
                            sse_q.put(("phase", {"job_id": job_id, "phase": "saving"}))
                            res_dict = result.to_dict()
                            res_dict["job_id"] = job_id
                            res_dict["sprites"] = job["sprites"]
                            res_dict["t1_label"] = job["t1_label"]
                            res_dict["t2_label"] = job["t2_label"]
                            res_dict["t1_species"] = job["t1_species"]
                            res_dict["t2_species"] = job["t2_species"]
                            res_dict["engine_version"] = EQUITY_ENGINE_VERSION
                            res_dict["from_vault"] = False
                            try:
                                saved_meta = app_state.ots_db.save_lead_lab_run(
                                    t1_name=job["t1_label"],
                                    t2_name=job["t2_label"],
                                    t1_paste=job["t1_paste"],
                                    t2_paste=job["t2_paste"],
                                    preset=job["config"].preset,
                                    result_payload=res_dict,
                                    engine_version=EQUITY_ENGINE_VERSION,
                                    regulation=str(job.get("regulation") or app_state.active_regulation),
                                )
                                res_dict["vault_run_id"] = saved_meta["run_id"]
                                res_dict["matchup_hash"] = saved_meta["matchup_hash"]
                                res_dict["cached_deep_audit_keys"] = saved_meta["cached_deep_audit_keys"]
                            except Exception:
                                res_dict["matchup_hash"] = job.get("matchup_hash", "")
                                res_dict["cached_deep_audit_keys"] = []
                            job["result"] = res_dict
                            sse_q.put(("done", res_dict))
                    except AnalysisCancelledError:
                        sse_q.put(("cancelled", {"job_id": job_id}))
                    except Exception as exc:
                        sse_q.put(("error", {"job_id": job_id, "error": str(exc)}))
                    finally:
                        sse_q.put(None)

                producer_th = threading.Thread(
                    target=_run_lead_job,
                    name=f"porygon-lead-sse-{job_id[:8]}",
                    daemon=True,
                )
                producer_th.start()

                try:
                    while True:
                        try:
                            item = sse_q.get(timeout=0.5)
                        except _queue.Empty:
                            if not producer_th.is_alive() and sse_q.empty():
                                break
                            continue
                        if item is None:
                            break
                        ev_name, ev_payload = item
                        if not _write_lead_sse(ev_name, ev_payload):
                            cancel_event.set()
                            break
                except (BrokenPipeError, ConnectionResetError):
                    cancel_event.set()
                finally:
                    producer_th.join(timeout=2.0)
                return

            if path == "/api/lead-lab/vault":
                try:
                    q_s = str(qs.get("q", [""])[0])
                    t1_s = str(qs.get("t1_name", [""])[0])
                    adv_s = str(qs.get("advantage", [""])[0])
                    lim_i = int(qs.get("limit", ["60"])[0] or 60)
                    res = app_state.ots_db.search_lead_lab_runs(
                        q=q_s,
                        t1_name=t1_s,
                        advantage=adv_s,
                        limit=lim_i,
                        current_engine_version=EQUITY_ENGINE_VERSION,
                    )
                    self._send_json({"ok": True, **res})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            if path == "/api/lead-lab/vault/load":
                try:
                    run_id = str(qs.get("run_id", [""])[0]).strip()
                    res = app_state.load_lead_lab_vault_run(run_id)
                    self._send_json(res)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.NOT_FOUND)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            if path == "/api/lead-lab/vault/export":
                try:
                    run_id = str(qs.get("run_id", [""])[0]).strip()
                    fmt = str(qs.get("format", ["csv"])[0]).strip().lower()
                    data, ctype, fname = app_state.export_lead_lab_vault_run(run_id, fmt=fmt)
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self._send_security_headers()
                    self.end_headers()
                    self.wfile.write(data)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.NOT_FOUND)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:
            if not self._is_trusted_host() or not self._is_trusted_origin():
                self._send_json({"error": "Forbidden cross-origin or untrusted host request"}, status=HTTPStatus.FORBIDDEN)
                return
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json_body()
            except _PayloadTooLargeError as exc:
                self._send_json({"error": str(exc)}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                return
            except Exception as exc:
                self._send_json({"error": f"Invalid JSON: {exc}"}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/profile":
                try:
                    with app_state.lock:
                        prof_payload = app_state.update_user_profile(
                            showdown_nicknames=body.get("showdown_nicknames"),
                            active_regulation=body.get("active_regulation"),
                            llm_endpoint=body.get("llm_endpoint"),
                            llm_model=body.get("llm_model"),
                            llm_auto_comment=body.get("llm_auto_comment"),
                            active_team_roster_id=body.get("active_team_roster_id"),
                        )
                    self._send_json(prof_payload)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/coach/ask":
                try:
                    raw_hist = body.get("history")
                    hist_list = raw_hist if isinstance(raw_hist, list) else None
                    res = app_state.ask_coach_question(
                        question=str(body.get("question") or ""),
                        roster_id=body.get("roster_id"),
                        turn_data=body.get("turn_data"),
                        lang=str(body.get("lang") or "es"),
                        style=str(body.get("style") or "vgc"),
                        model=body.get("model"),
                        base_url=body.get("endpoint"),
                        allow_fallback=bool(body.get("allow_fallback", True)),
                        history=hist_list,
                        scope=str(body.get("scope") or "all"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/team-analyzer/analyze":
                try:
                    res = app_state.analyze_team_profile(
                        roster_id=body.get("roster_id"),
                        paste_text=body.get("paste_text"),
                        team_name=body.get("team_name"),
                        top_n=int(body.get("top_n") or 20),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo1/preview":
                try:
                    use_smp = bool(body.get("use_sample"))
                    raw_nicks = body.get("my_nicknames")
                    if raw_nicks is None and not use_smp and body.get("pov_trainer") is None:
                        raw_nicks = ", ".join(app_state.my_nicknames)
                    preview = app_state.preview_bo1_cts(
                        raw_input=str(body.get("raw_input") or ""),
                        filename=str(body.get("filename") or "Bo1 Replay"),
                        pov_trainer=body.get("pov_trainer"),
                        use_sample=use_smp,
                        my_nicknames=raw_nicks,
                    )
                    self._send_json(preview)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo1/cts-infer":
                try:
                    res = app_state.infer_bo1_opponent_cts(
                        raw_input=body.get("raw_input"),
                        filename=str(body.get("filename") or "Bo1 Replay"),
                        pov_trainer=body.get("pov_trainer"),
                        my_nicknames=body.get("my_nicknames"),
                        t1_roster_id=body.get("t1_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        cts_sheet=body.get("cts_sheet"),
                        t2_cts_paste_text=body.get("t2_cts_paste_text"),
                        use_sample=bool(body.get("use_sample")),
                    )
                    self._send_json(res)
                except PovResolutionError as exc:
                    self._send_json(
                        {
                            "ok": False,
                            "error_code": "POV_NICKNAME_MISMATCH",
                            "error": str(exc),
                            "detected_players": exc.detected_players,
                            "provided_nicknames": exc.provided_nicknames,
                            "game_index": 1,
                        },
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo1/load":
                try:
                    summary = app_state.load_bo1_cts_match(
                        raw_input=body.get("raw_input"),
                        filename=str(body.get("filename") or "Bo1 Replay"),
                        pov_trainer=body.get("pov_trainer"),
                        my_nicknames=body.get("my_nicknames"),
                        t1_roster_id=body.get("t1_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        cts_sheet=body.get("cts_sheet"),
                        t2_paste_text=body.get("t2_paste_text"),
                        t2_user_spreads=body.get("t2_user_spreads"),
                        t1_save_meta=body.get("t1_save_meta"),
                        t2_save_meta=body.get("t2_save_meta"),
                    )
                    self._send_json(summary)
                except PovResolutionError as exc:
                    self._send_json(
                        {
                            "ok": False,
                            "error_code": "POV_NICKNAME_MISMATCH",
                            "error": str(exc),
                            "detected_players": exc.detected_players,
                            "provided_nicknames": exc.provided_nicknames,
                            "game_index": 1,
                        },
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except MissingTrainer1TeamError as exc:
                    self._send_json(
                        {"ok": False, "missing_t1_team": True, "error": str(exc)},
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo3/preview":
                try:
                    use_smp = bool(body.get("use_sample"))
                    raw_nicks = body.get("my_nicknames")
                    if raw_nicks is None and not use_smp and body.get("pov_trainer") is None:
                        raw_nicks = ", ".join(app_state.my_nicknames)
                    preview = app_state.preview_bo3_bundle(
                        replays=body.get("replays") or [],
                        pov_trainer=body.get("pov_trainer"),
                        use_sample=use_smp,
                        my_nicknames=raw_nicks,
                    )
                    self._send_json(preview)
                except PovResolutionError as exc:
                    self._send_json(
                        {
                            "ok": False,
                            "error_code": "POV_NICKNAME_MISMATCH",
                            "error": str(exc),
                            "detected_players": exc.detected_players,
                            "provided_nicknames": exc.provided_nicknames,
                            "game_index": exc.game_index,
                        },
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo3/infer-sp":
                try:
                    res = app_state.infer_bo3_opponent_sp(
                        replays=body.get("replays"),
                        pov_trainer=body.get("pov_trainer"),
                        t1_roster_id=body.get("t1_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        t2_ots_paste_text=body.get("t2_ots_paste_text"),
                        use_sample=bool(body.get("use_sample")),
                        my_nicknames=body.get("my_nicknames"),
                    )
                    self._send_json(res)
                except PovResolutionError as exc:
                    self._send_json(
                        {
                            "ok": False,
                            "error_code": "POV_NICKNAME_MISMATCH",
                            "error": str(exc),
                            "detected_players": exc.detected_players,
                            "provided_nicknames": exc.provided_nicknames,
                            "game_index": exc.game_index,
                        },
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except MissingOTSError as exc:
                    self._send_json(
                        {"ok": False, "missing_ots": True, "error": str(exc)},
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo3/load":
                try:
                    summary = app_state.load_bo3_bundle(
                        replays=body.get("replays"),
                        pov_trainer=body.get("pov_trainer"),
                        t1_roster_id=body.get("t1_roster_id"),
                        t2_roster_id=body.get("t2_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        t2_paste_text=body.get("t2_paste_text"),
                        t2_user_spreads=body.get("t2_user_spreads"),
                        active_game_index=int(body.get("active_game_index", 0) or 0),
                        t1_save_meta=body.get("t1_save_meta"),
                        t2_save_meta=body.get("t2_save_meta"),
                        my_nicknames=body.get("my_nicknames"),
                    )
                    self._send_json(summary)
                except PovResolutionError as exc:
                    self._send_json(
                        {
                            "ok": False,
                            "error_code": "POV_NICKNAME_MISMATCH",
                            "error": str(exc),
                            "detected_players": exc.detected_players,
                            "provided_nicknames": exc.provided_nicknames,
                            "game_index": exc.game_index,
                        },
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except MissingTrainer1TeamError as exc:
                    self._send_json(
                        {"ok": False, "missing_t1_team": True, "error": str(exc)},
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/bo3/select-game":
                try:
                    summary = app_state.select_bo3_game(int(body.get("game_index", 0)))
                    self._send_json(summary)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/rosters/validate":
                paste_text = str(body.get("paste_text") or "")
                try:
                    with use_regulation(app_state.active_regulation):
                        self._send_json(app_state.ots_db.validate_paste(paste_text))
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/rosters/infer-from-replay":
                try:
                    with use_regulation(app_state.active_regulation):
                        res = app_state.infer_ots_from_replay(
                            raw_input=str(body.get("raw_input") or ""),
                            side=str(body.get("side") or "t2"),
                            pov_trainer=body.get("pov_trainer"),
                            use_sample=bool(body.get("use_sample")),
                            t1_paste_text=body.get("t1_paste_text"),
                            t2_ots_paste_text=body.get("t2_ots_paste_text"),
                            my_nicknames=body.get("my_nicknames"),
                        )
                    self._send_json(res)
                except MissingOTSError as exc:
                    self._send_json(
                        {"ok": False, "missing_ots": True, "error": str(exc)},
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/rosters":
                try:
                    default_reg_label = (
                        "Reg M-D" if app_state.active_regulation == "reg_md" else "Reg M-C"
                    )
                    with use_regulation(app_state.active_regulation):
                        saved = app_state.ots_db.save_roster(
                            roster_id=str(body.get("roster_id") or "").strip(),
                            display_name=str(body.get("display_name") or "").strip(),
                            trainer_hint=str(body.get("trainer_hint") or "").strip(),
                            paste_text=str(body.get("paste_text") or ""),
                            team_scope=str(body.get("team_scope") or "own"),
                            archetype=str(body.get("archetype") or ""),
                            regulation=str(body.get("regulation") or default_reg_label),
                            source_type=str(body.get("source_type") or ""),
                            opponent_elo=body.get("opponent_elo"),
                            notes=str(body.get("notes") or ""),
                        )
                    self._send_json({"ok": True, "saved": saved, "rosters": app_state.ots_db.list_rosters()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/rosters/update-meta":
                try:
                    rid = str(body.get("roster_id") or "").strip()
                    updated = app_state.ots_db.update_roster_meta(
                        roster_id=rid,
                        display_name=body.get("display_name"),
                        team_scope=body.get("team_scope"),
                        archetype=body.get("archetype"),
                        regulation=body.get("regulation"),
                        opponent_elo=body.get("opponent_elo"),
                        notes=body.get("notes"),
                    )
                    if updated is None:
                        self._send_json({"ok": False, "error": f"Roster not found: {rid}"}, status=HTTPStatus.NOT_FOUND)
                        return
                    self._send_json({"ok": True, "updated": updated, "rosters": app_state.ots_db.list_rosters()})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/rosters/delete":
                roster_id = str(body.get("roster_id") or "").strip()
                try:
                    deleted = app_state.ots_db.delete_roster(roster_id)
                    self._send_json({"deleted": deleted, "rosters": app_state.ots_db.list_rosters()})
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/analyze/cancel":
                cancelled = app_state.cancel_active_stream()
                self._send_json({"ok": True, "cancelled": cancelled})
                return

            if path == "/api/bug-report":
                try:
                    res = app_state.create_bug_report(
                        user_message=str(body.get("message") or ""),
                        client_context=body.get("context") or {},
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/prep-tools/generate":
                try:
                    res = app_state.generate_prep_tool(
                        kind=str(body.get("kind") or "speed_tiers"),
                        roster_id=body.get("roster_id"),
                        paste_text=body.get("paste_text"),
                        team_name=body.get("team_name"),
                        top_n=int(body.get("top_n") or 50),
                        lang=str(body.get("lang") or "es"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/infer-opponent":
                try:
                    req_nicks = body.get("my_nicknames")
                    if req_nicks is None:
                        req_nicks = ", ".join(app_state.my_nicknames)
                    res = app_state.infer_lead_lab_opponent(
                        replays=body.get("replays") or [],
                        pov_trainer=body.get("pov_trainer"),
                        t1_roster_id=body.get("t1_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        t2_ots_paste_text=body.get("t2_ots_paste_text"),
                        my_nicknames=req_nicks,
                    )
                    self._send_json(res)
                except PovResolutionError as exc:
                    self._send_json(
                        {
                            "ok": False,
                            "error_code": "POV_NICKNAME_MISMATCH",
                            "error": str(exc),
                            "detected_players": exc.detected_players,
                            "provided_nicknames": exc.provided_nicknames,
                            "game_index": exc.game_index,
                        },
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except MissingOTSError as exc:
                    self._send_json(
                        {"ok": False, "missing_ots": True, "error": str(exc)},
                        status=HTTPStatus.UNPROCESSABLE_ENTITY,
                    )
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/start":
                try:
                    res = app_state.create_lead_lab_job(
                        t1_roster_id=body.get("t1_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        t2_roster_id=body.get("t2_roster_id"),
                        t2_paste_text=body.get("t2_paste_text"),
                        t2_user_spreads=body.get("t2_user_spreads"),
                        preset=str(body.get("preset") or "balanced"),
                        compute_mode=str(body.get("compute_mode") or "auto"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/cancel":
                cancelled = app_state.cancel_active_lead_stream()
                self._send_json({"ok": True, "cancelled": cancelled})
                return

            if path == "/api/lead-lab/lookup":
                try:
                    res = app_state.lookup_lead_lab_vault(
                        t1_roster_id=body.get("t1_roster_id"),
                        t1_paste_text=body.get("t1_paste_text"),
                        t2_roster_id=body.get("t2_roster_id"),
                        t2_paste_text=body.get("t2_paste_text"),
                        t2_user_spreads=body.get("t2_user_spreads"),
                        preset=str(body.get("preset") or "balanced"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/vault/tag":
                try:
                    run_id = str(body.get("run_id") or "").strip()
                    tags = str(body.get("tags") or "")
                    updated = app_state.ots_db.update_lead_lab_tags(run_id, tags)
                    self._send_json({"ok": updated, "run_id": run_id, "tags": tags.strip()[:240]})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/vault/delete":
                try:
                    run_id = str(body.get("run_id") or "").strip()
                    deleted = app_state.ots_db.delete_lead_lab_run(run_id)
                    self._send_json({"ok": deleted, "deleted": deleted, "run_id": run_id})
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/deep-turn1":
                try:
                    res = app_state.run_lead_lab_deep_turn1(
                        job_id=str(body.get("job_id") or "").strip(),
                        mode_1_idx=int(body.get("mode_1_idx", 0)),
                        mode_2_idx=int(body.get("mode_2_idx", 0)),
                        num_mc=int(body.get("num_mc") or 128),
                        force_recompute=bool(body.get("force_recompute", False)),
                        lead_1=body.get("lead_1"),
                        bench_1=body.get("bench_1"),
                        lead_2=body.get("lead_2"),
                        bench_2=body.get("bench_2"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/lead-lab/deep-turn1-batch":
                try:
                    res = app_state.run_lead_lab_deep_turn1_batch(
                        job_id=str(body.get("job_id") or "").strip(),
                        pairs=body.get("pairs") or [],
                        num_mc=int(body.get("num_mc") or 128),
                        force_recompute=bool(body.get("force_recompute", False)),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/telemetry/create-team":
                try:
                    res = app_state.create_telemetry_team(
                        team_folder=str(body.get("team_folder") or ""),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/telemetry/export":
                try:
                    res = app_state.export_match_telemetry_csv(
                        team_folder=str(body.get("team_folder") or "my_team"),
                        turn_results=body.get("turn_results") or {},
                        lang=str(body.get("lang") or "es"),
                        style=str(body.get("style") or "vgc"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/telemetry/comment-match":
                try:
                    raw_g = body.get("game_number")
                    res = app_state.comment_match_turns_llm(
                        turns=body.get("turns") or body.get("turn_results"),
                        lang=str(body.get("lang") or "en"),
                        style=str(body.get("style") or "vgc"),
                        model=body.get("model"),
                        base_url=body.get("endpoint"),
                        allow_fallback=bool(body.get("allow_fallback", True)),
                        session_id=body.get("session_id"),
                        game_number=int(raw_g) if raw_g is not None and int(raw_g) > 0 else None,
                        team_folder=body.get("team_folder"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/telemetry/comment-turn":
                try:
                    raw_g = body.get("game_number")
                    res = app_state.comment_single_turn_llm(
                        turn_data=body.get("turn_data") or {},
                        lang=str(body.get("lang") or "en"),
                        style=str(body.get("style") or "vgc"),
                        model=body.get("model"),
                        base_url=body.get("endpoint"),
                        allow_fallback=bool(body.get("allow_fallback", True)),
                        team_folder=body.get("team_folder"),
                        session_id=body.get("session_id"),
                        game_number=int(raw_g) if raw_g is not None and int(raw_g) > 0 else None,
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/telemetry/comment-saved-match":
                try:
                    res = app_state.comment_saved_telemetry_match_llm(
                        match_id=str(body.get("match_id") or "").strip(),
                        team_folder=body.get("team_folder"),
                        game_number=int(body.get("game_number") or 1),
                        turn_number=int(body["turn_number"]) if body.get("turn_number") is not None else None,
                        lang=str(body.get("lang") or "es"),
                        style=str(body.get("style") or "vgc"),
                        model=body.get("model"),
                        base_url=body.get("endpoint"),
                        allow_fallback=bool(body.get("allow_fallback", True)),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            if path == "/api/telemetry/llm-test":
                try:
                    res = app_state.test_local_llm_connection(
                        base_url=body.get("endpoint"),
                        model=body.get("model"),
                        lang=str(body.get("lang") or "es"),
                    )
                    self._send_json(res)
                except Exception as exc:
                    self._send_json({"ok": False, "available": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
                return

            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    return CoachHTTPHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="Coach Porygon VGC — Standalone Replay Coach Studio")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument(
        "--device",
        default="auto",
        choices=["auto", "cuda", "cpu"],
        help="Compute backend: auto (CUDA if available, else CPU), cuda, or cpu",
    )
    args = parser.parse_args()

    print("[Coach Porygon VGC] Initializing Tensor Core v2 & DuckDB OTS Registry...", flush=True)
    app_state = ReplayCoachAppState(preload_sample=False, device=args.device)
    bind_host = str(args.host or "127.0.0.1").strip().strip("[]")
    url_host = f"[{bind_host}]" if ":" in bind_host else bind_host
    print(
        f"[Coach Porygon VGC] Studio Ready on {app_state.gpu_engine.device_name} ({app_state.gpu_engine.device_type.upper()}) -> "
        f"http://{url_host}:{args.port}/",
        flush=True,
    )
    if ":" in bind_host:
        class _ThreadingHTTPServerV6(ThreadingHTTPServer):
            address_family = socket.AF_INET6

        server: ThreadingHTTPServer = _ThreadingHTTPServerV6((bind_host, args.port), make_handler(app_state))
    else:
        server = ThreadingHTTPServer((bind_host, args.port), make_handler(app_state))
    server.daemon_threads = True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[Coach Porygon VGC] Shutting down server.", flush=True)
    finally:
        server.server_close()
        app_state.close()


if __name__ == "__main__":
    main()
