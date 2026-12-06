# -*- coding: utf-8 -*-
"""In-Memory DuckDB Reference Registry with Versioned Regulation Sources of Truth (`reg_mc` / `reg_md`).

Loads Showdown mechanics (`pokedex`, `moves`, `items`, `abilities`, `learnsets`, `conditions`)
and MunchStats tournament archives (`tournament_standings`, `tournament_usage`, `tournament_overview`,
`tournament_team_slots`) for a specific Regulation ID (`'reg_mc'`, `'reg_md'`, etc.).
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import copy
import json
from pathlib import Path
import threading
from typing import Any, Iterator, Optional

import duckdb

from engine.game_rules import DEFAULT_REGULATION, normalize_regulation_id

# Resolve directories relative to this file
ENGINE_DIR = Path(__file__).resolve().parent
DATA_DIR = ENGINE_DIR / "data"
SHOWDOWN_ROOT_DIR = DATA_DIR / "showdown"
MUNCHSTATS_ROOT_DIR = DATA_DIR / "munchstats"

# Backwards-compatible defaults pointing at Regulation M-C snapshot
SHOWDOWN_DIR = SHOWDOWN_ROOT_DIR / DEFAULT_REGULATION
MUNCHSTATS_ARCHIVE_DIR = MUNCHSTATS_ROOT_DIR / DEFAULT_REGULATION / "raw" / "archive"

_ACTIVE_REGULATION: ContextVar[str] = ContextVar(
    "_ACTIVE_REGULATION", default=DEFAULT_REGULATION
)


def resolve_showdown_dir(regulation: str = DEFAULT_REGULATION) -> Path:
    """Resolve Showdown JSONL directory for `regulation`, falling back to flat dir if needed."""
    reg_id = normalize_regulation_id(regulation)
    ver_dir = SHOWDOWN_ROOT_DIR / reg_id
    if ver_dir.exists():
        return ver_dir
    if (SHOWDOWN_ROOT_DIR / "pokedex.jsonl").exists():
        return SHOWDOWN_ROOT_DIR
    return ver_dir


def resolve_munchstats_archive_dir(regulation: str = DEFAULT_REGULATION) -> Path:
    """Resolve MunchStats raw archive directory for `regulation`."""
    reg_id = normalize_regulation_id(regulation)
    ver_dir = MUNCHSTATS_ROOT_DIR / reg_id / "raw" / "archive"
    if ver_dir.exists():
        return ver_dir
    legacy_dir = MUNCHSTATS_ROOT_DIR / "raw" / "archive"
    if reg_id == DEFAULT_REGULATION and legacy_dir.exists():
        return legacy_dir
    return ver_dir


class VGCDataRegistry:
    """Thread-safe in-memory DuckDB mechanics & tournament archive registry for one regulation."""

    def __init__(self, regulation: str = DEFAULT_REGULATION) -> None:
        self.regulation: str = normalize_regulation_id(regulation)
        self.showdown_dir: Path = resolve_showdown_dir(self.regulation)
        self.munchstats_archive_dir: Path = resolve_munchstats_archive_dir(self.regulation)
        # In-memory DuckDB session with thread-local cursors for safe multi-threaded execution
        self.con = duckdb.connect(database=":memory:")
        self._cursor_lock = threading.Lock()
        self._thread_local = threading.local()
        self._cache_lock = threading.Lock()
        self._pokemon_cache: dict[str, Any] = {}
        self._move_cache: dict[str, Any] = {}
        self._condition_cache: dict[str, Any] = {}
        self._manifest: dict[str, Any] = {}
        self._init_views()

    def _get_cursor(self) -> duckdb.DuckDBPyConnection:
        """Return a thread-local DuckDB cursor so concurrent CPU/GPU workers never collide."""
        cur = getattr(self._thread_local, "cursor", None)
        if cur is None:
            with self._cursor_lock:
                cur = self.con.cursor()
            self._thread_local.cursor = cur
        return cur

    def get_manifest(self) -> dict[str, Any]:
        """Return parsed `manifest.json` metadata for this regulation snapshot."""
        return copy.deepcopy(self._manifest)

    def _init_views(self) -> None:
        """Create unified SQL views across Showdown and MunchStats tournament archives."""
        manifest_path = self.showdown_dir / "manifest.json"
        if manifest_path.is_file():
            try:
                self._manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except Exception:
                self._manifest = {"regulation": self.regulation}
        else:
            self._manifest = {"regulation": self.regulation}

        # 1. Showdown Mechanics Views
        pokedex_path = (self.showdown_dir / "pokedex.jsonl").as_posix()
        moves_path = (self.showdown_dir / "moves.jsonl").as_posix()
        items_path = (self.showdown_dir / "items.jsonl").as_posix()
        abilities_path = (self.showdown_dir / "abilities.jsonl").as_posix()
        learnsets_path = (self.showdown_dir / "learnsets.jsonl").as_posix()
        conditions_path = (self.showdown_dir / "conditions.jsonl").as_posix()

        if Path(pokedex_path).exists():
            self.con.execute(f"""
                CREATE OR REPLACE VIEW pokedex AS
                SELECT
                    id,
                    REPLACE(REPLACE(name, '’', ''''), '‘', '''') AS name,
                    num,
                    types,
                    baseSpecies,
                    baseForme,
                    forme,
                    requiredItem,
                    otherFormes,
                    baseStats,
                    baseStats.hp AS hp,
                    baseStats.atk AS atk,
                    baseStats.def AS def,
                    baseStats.spa AS spa,
                    baseStats.spd AS spd,
                    baseStats.spe AS spe,
                    abilities
                FROM read_ndjson('{pokedex_path}', union_by_name=True);
            """)

        if Path(moves_path).exists():
            self.con.execute(f"""
                CREATE OR REPLACE VIEW moves AS
                SELECT *
                FROM read_ndjson('{moves_path}', union_by_name=True);
            """)

        if Path(items_path).exists():
            self.con.execute(f"""
                CREATE OR REPLACE VIEW items AS
                SELECT *
                FROM read_ndjson('{items_path}', union_by_name=True);
            """)

        if Path(abilities_path).exists():
            self.con.execute(f"""
                CREATE OR REPLACE VIEW abilities AS
                SELECT *
                FROM read_ndjson('{abilities_path}', union_by_name=True);
            """)

        if Path(learnsets_path).exists():
            self.con.execute(f"""
                CREATE OR REPLACE VIEW learnsets AS
                SELECT id, learnset
                FROM read_ndjson('{learnsets_path}', union_by_name=True);
            """)

        if Path(conditions_path).exists():
            self.con.execute(f"""
                CREATE OR REPLACE VIEW conditions AS
                SELECT * FROM read_ndjson('{conditions_path}', union_by_name=True);
            """)

        # 2. MunchStats Tournament Archives (guarded against empty Day-1 regulation directories)
        has_standings = self.munchstats_archive_dir.exists() and any(
            self.munchstats_archive_dir.glob("*/standings.jsonl")
        )
        has_usage = self.munchstats_archive_dir.exists() and any(
            self.munchstats_archive_dir.glob("*/usage.jsonl")
        )
        has_overview = self.munchstats_archive_dir.exists() and any(
            self.munchstats_archive_dir.glob("*/overview.jsonl")
        )

        if has_standings:
            standings_glob = (self.munchstats_archive_dir / "*" / "standings.jsonl").as_posix()
            self.con.execute(f"""
                CREATE OR REPLACE VIEW tournament_standings AS
                SELECT * FROM read_ndjson('{standings_glob}', union_by_name=True);
            """)
        else:
            self.con.execute("""
                CREATE OR REPLACE TABLE tournament_standings (
                    tournament_id VARCHAR,
                    name VARCHAR,
                    placement INTEGER,
                    day_reached VARCHAR,
                    team JSON
                );
            """)

        if has_usage:
            usage_glob = (self.munchstats_archive_dir / "*" / "usage.jsonl").as_posix()
            self.con.execute(f"""
                CREATE OR REPLACE VIEW tournament_usage AS
                SELECT * FROM read_ndjson('{usage_glob}', union_by_name=True);
            """)
        else:
            self.con.execute("""
                CREATE OR REPLACE TABLE tournament_usage (
                    tournament_id VARCHAR,
                    pokemon VARCHAR,
                    usage_pct DOUBLE,
                    raw_count INTEGER
                );
            """)

        if has_overview:
            overview_glob = (self.munchstats_archive_dir / "*" / "overview.jsonl").as_posix()
            self.con.execute(f"""
                CREATE OR REPLACE VIEW tournament_overview AS
                SELECT * FROM read_ndjson('{overview_glob}', union_by_name=True);
            """)
        else:
            self.con.execute("""
                CREATE OR REPLACE TABLE tournament_overview (
                    tournament_id VARCHAR,
                    tournament_name VARCHAR,
                    total_players INTEGER
                );
            """)

        if has_standings:
            self.con.execute("""
                CREATE OR REPLACE TABLE tournament_team_slots AS
                SELECT
                    t.tournament_id,
                    REPLACE(REPLACE(TRIM(CAST(t.name AS VARCHAR)), '’', ''''), '‘', '''') AS player_name,
                    COALESCE(TRY_CAST(t.placement AS INTEGER), 999) AS placement,
                    COALESCE(CAST(t.day_reached AS VARCHAR), 'all') AS day_reached,
                    CASE
                        WHEN COALESCE(TRY_CAST(t.placement AS INTEGER), 999) <= 8 OR t.day_reached = 'top8' THEN 3.0
                        WHEN COALESCE(TRY_CAST(t.placement AS INTEGER), 999) <= 16 OR t.day_reached = 'top16' THEN 2.25
                        WHEN COALESCE(TRY_CAST(t.placement AS INTEGER), 999) <= 64 OR t.day_reached = 'day2' THEN 1.5
                        ELSE 1.0
                    END AS weight,
                    CASE
                        WHEN REPLACE(REPLACE(TRIM(CAST(u.slot.pokemon AS VARCHAR)), '’', ''''), '‘', '''') = 'Maushold-Three' THEN 'Maushold'
                        ELSE REPLACE(REPLACE(TRIM(CAST(u.slot.pokemon AS VARCHAR)), '’', ''''), '‘', '''')
                    END AS species,
                    CASE
                        WHEN LOWER(REPLACE(REPLACE(TRIM(COALESCE(CAST(u.slot.item AS VARCHAR), '')), '’', ''''), '‘', '''')) = 'choice band'
                             AND LOWER(TRIM(CAST(u.slot.pokemon AS VARCHAR))) LIKE 'indeedee%' THEN 'Choice Scarf'
                        WHEN LOWER(REPLACE(REPLACE(TRIM(COALESCE(CAST(u.slot.item AS VARCHAR), '')), '’', ''''), '‘', '''')) IN (
                            SELECT LOWER(name) FROM items
                        ) THEN REPLACE(REPLACE(TRIM(COALESCE(CAST(u.slot.item AS VARCHAR), '')), '’', ''''), '‘', '''')
                        ELSE ''
                    END AS item,
                    REPLACE(REPLACE(TRIM(COALESCE(CAST(u.slot.ability AS VARCHAR), '')), '’', ''''), '‘', '''') AS ability,
                    COALESCE(NULLIF(TRIM(CAST(u.slot.nature AS VARCHAR)), ''), 'Hardy') AS nature,
                    list_transform(
                        u.slot.moves,
                        lambda m: REPLACE(REPLACE(TRIM(CAST(m AS VARCHAR)), '’', ''''), '‘', '''')
                    ) AS moves
                FROM tournament_standings t,
                UNNEST(t.team) AS u(slot)
                WHERE u.slot.pokemon IS NOT NULL AND TRIM(CAST(u.slot.pokemon AS VARCHAR)) != '';
            """)
        else:
            self.con.execute("""
                CREATE OR REPLACE TABLE tournament_team_slots (
                    tournament_id VARCHAR,
                    player_name VARCHAR,
                    placement INTEGER,
                    day_reached VARCHAR,
                    weight DOUBLE,
                    species VARCHAR,
                    item VARCHAR,
                    ability VARCHAR,
                    nature VARCHAR,
                    moves VARCHAR[]
                );
            """)

    def query(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        """Run arbitrary SQL thread-safely via a per-thread DuckDB cursor and return dicts."""
        cur = self._get_cursor()
        rel = cur.execute(sql, params)
        cols = [desc[0] for desc in rel.description] if rel.description else []
        return [dict(zip(cols, row)) for row in rel.fetchall()]

    # --- High-Frequency Lookup Helpers (thread-safe read-only caches) ---

    def get_pokemon(self, name_or_id: str) -> dict[str, Any] | None:
        """Fetch a Pokédex entry by canonical ID, display name, or `<name>-<baseForme>` alias."""
        raw_lower = name_or_id.strip().lower()
        clean = "".join(ch for ch in raw_lower if ch.isalnum())
        cache_key = f"{clean}|{raw_lower}"
        with self._cache_lock:
            if cache_key in self._pokemon_cache:
                cached = self._pokemon_cache[cache_key]
                return copy.deepcopy(cached) if cached is not None else None
        res = self.query(
            "SELECT * FROM pokedex WHERE LOWER(id) = ? OR LOWER(name) = ? LIMIT 1;",
            (clean, raw_lower),
        )
        found = res[0] if res else None
        if found is None:
            res = self.query(
                """
                SELECT * FROM pokedex
                WHERE baseForme IS NOT NULL
                  AND LOWER(id) || LOWER(REGEXP_REPLACE(baseForme, '[^a-zA-Z0-9]', '', 'g')) = ?
                LIMIT 1;
                """,
                (clean,),
            )
            found = res[0] if res else None
        with self._cache_lock:
            self._pokemon_cache[cache_key] = copy.deepcopy(found) if found is not None else None
        return found

    def get_move(self, name_or_id: str) -> dict[str, Any] | None:
        """Fetch a move entry by canonical ID or display name."""
        raw_lower = name_or_id.strip().lower()
        clean = raw_lower.replace(" ", "").replace("-", "")
        cache_key = f"{clean}|{raw_lower}"
        with self._cache_lock:
            if cache_key in self._move_cache:
                cached = self._move_cache[cache_key]
                return copy.deepcopy(cached) if cached is not None else None
        res = self.query(
            "SELECT * FROM moves WHERE LOWER(id) = ? OR LOWER(name) = ? LIMIT 1;",
            (clean, raw_lower),
        )
        found = res[0] if res else None
        with self._cache_lock:
            self._move_cache[cache_key] = copy.deepcopy(found) if found is not None else None
        return found

    def get_condition(self, name_or_id: str) -> dict[str, Any] | None:
        """Fetch status/weather/terrain/mechanic condition details."""
        raw_lower = name_or_id.strip().lower()
        clean = raw_lower.replace(" ", "").replace("-", "")
        cache_key = f"{clean}|{raw_lower}"
        with self._cache_lock:
            if cache_key in self._condition_cache:
                cached = self._condition_cache[cache_key]
                return copy.deepcopy(cached) if cached is not None else None
        res = self.query(
            "SELECT * FROM conditions WHERE LOWER(id) = ? OR LOWER(name) = ? LIMIT 1;",
            (clean, raw_lower),
        )
        found = res[0] if res else None
        with self._cache_lock:
            self._condition_cache[cache_key] = copy.deepcopy(found) if found is not None else None
        return found

    def get_tournament_top_cut(
        self, tournament_id: str | None = None, top_rank: int = 8
    ) -> list[dict[str, Any]]:
        """Query top-cut tournament rosters for this regulation."""
        if tournament_id:
            sql = """
                SELECT * FROM tournament_standings
                WHERE tournament_id = ? AND placement <= ?
                ORDER BY placement ASC;
            """
            return self.query(sql, (tournament_id, top_rank))
        sql = """
            SELECT * FROM tournament_standings
            WHERE placement <= ?
            ORDER BY tournament_id, placement ASC;
        """
        return self.query(sql, (top_rank,))


_registry_instances: dict[str, VGCDataRegistry] = {}
_registry_init_lock = threading.Lock()


def get_active_regulation() -> str:
    """Return the active context regulation ID (`'reg_mc'` or `'reg_md'`)."""
    return _ACTIVE_REGULATION.get()


@contextmanager
def use_regulation(regulation: str) -> Iterator[VGCDataRegistry]:
    """Temporarily bind `get_registry()` to `regulation` for the current execution context."""
    reg_id = normalize_regulation_id(regulation)
    token = _ACTIVE_REGULATION.set(reg_id)
    try:
        yield get_registry(reg_id)
    finally:
        _ACTIVE_REGULATION.reset(token)


def reset_registry_cache(regulation: Optional[str] = None) -> None:
    """Clear cached `VGCDataRegistry` instances (used after ingestion refresh or in tests)."""
    with _registry_init_lock:
        if regulation is None:
            _registry_instances.clear()
        else:
            _registry_instances.pop(normalize_regulation_id(regulation), None)
    try:
        from engine.inference.tournament_db import reset_tournament_repository_cache

        reset_tournament_repository_cache(regulation=regulation)
    except ImportError:
        pass


def get_registry(regulation: Optional[str] = None) -> VGCDataRegistry:
    """Return a shared, thread-safe in-memory DuckDB instance for `regulation`."""
    reg_id = normalize_regulation_id(regulation or _ACTIVE_REGULATION.get())
    inst = _registry_instances.get(reg_id)
    if inst is None:
        with _registry_init_lock:
            inst = _registry_instances.get(reg_id)
            if inst is None:
                inst = VGCDataRegistry(regulation=reg_id)
                _registry_instances[reg_id] = inst
    return inst
