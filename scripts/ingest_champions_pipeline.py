# -*- coding: utf-8 -*-
"""
Showdown Champions Mod Ingestion, Inheritance, and Pruning Pipeline
File: scripts/ingest_champions_pipeline.py

Fetches canonical base Showdown data + Champions mod overrides, performs
inheritance overlays, filters out illegal/past records, and saves compact
Champions-only JSON snapshots to src/engine/data/showdown/{reg_mc,reg_md}/.
"""

from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import urllib.error
import urllib.request
from typing import Any, Dict, Set

REPO_ROOT = Path(__file__).resolve().parents[1]
SHOWDOWN_ROOT_DIR = REPO_ROOT / "src" / "engine" / "data" / "showdown"

SUPPORTED_REGULATIONS = ("reg_mc", "reg_md")

BANNED_NONSTANDARD = (
    "Past",
    "Future",
    "Unobtainable",
    "Custom",
    "Gmax",
    "Gigantamax",
    "LGPE",
    "CAP",
    "Legends",
)
BANNED_TIERS = ("Illegal", "Unreleased")
BANNED_CONDITIONS = frozenset(
    {
        "dynamax",
        "arceus",
        "silvally",
        "zacian",
        "zamazenta",
        "primordialsea",
        "desolateland",
        "deltastream",
        "hail",
    }
)
LEGACY_MOVE_FIELDS = ("zMove", "maxMove")


# ==============================================================================
# 1. NETWORK & CACHING
# ==============================================================================

def _resolve_upstream_commit(
    source_ref: str,
    existing_manifest: Dict[str, Any] | None = None,
    refresh: bool = False,
) -> str:
    """Resolve `source_ref` to an immutable upstream commit SHA when network is available."""
    ref = str(source_ref or "master").strip()
    if re.fullmatch(r"[0-9a-fA-F]{40}", ref):
        return ref.lower()
    if not refresh and existing_manifest:
        prev_sha = str(existing_manifest.get("resolved_commit") or "").strip()
        if prev_sha and str(existing_manifest.get("source_ref") or "") == ref:
            return prev_sha

    api_url = f"https://api.github.com/repos/smogon/pokemon-showdown/commits/{ref}"
    req = urllib.request.Request(
        api_url,
        headers={
            "User-Agent": "Coach-Porygon-VGC/2.0",
            "Accept": "application/vnd.github.sha",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            sha = resp.read().decode("utf-8").strip()
            if re.fullmatch(r"[0-9a-fA-F]{40}", sha):
                return sha.lower()
    except Exception:
        pass
    return ref


def fetch_ts(url: str, cache_file: Path, refresh: bool = False) -> str:
    """Download a .ts file or read from local cache unless `refresh=True`."""
    if not refresh and cache_file.exists():
        return cache_file.read_text(encoding="utf-8")

    req = urllib.request.Request(url, headers={"User-Agent": "Coach-Porygon-VGC/2.0"})
    try:
        with urllib.request.urlopen(req) as resp:
            content = resp.read().decode("utf-8")
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(content, encoding="utf-8")
            return content
    except urllib.error.HTTPError as e:
        if e.code == 404:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text("", encoding="utf-8")
            return ""
        raise


# ==============================================================================
# 2. INDENTATION-AWARE DATA EXTRACTOR
# ==============================================================================

def parse_showdown_table(raw_text: str) -> Dict[str, Any]:
    """
    Parses Showdown tables (moves, abilities, items, conditions, pokedex) by
    extracting 1-tab entry blocks and evaluating static 2-tab properties.
    Completely avoids parsing JS callbacks, regexes, and template literals.
    """
    if not raw_text.strip():
        return {}

    lines = raw_text.splitlines()
    entries: Dict[str, Any] = {}
    current_id: str | None = None
    current_prop_lines: list[str] = []
    in_skipped_block = False
    skip_indent = 0

    entry_start_pattern = re.compile(r"^\t([a-zA-Z0-9_$]+):\s*\{")
    entry_end_pattern = re.compile(r"^\t\},?")
    method_pattern = re.compile(r"^(\t{2,})(?:(?:async|get|set)\s+)?([a-zA-Z0-9_$]+)\s*\(")
    prop_func_pattern = re.compile(
        r"^(\t{2,})[a-zA-Z0-9_$]+\s*:\s*(?:async\s*)?(?:function\b|\(?[a-zA-Z0-9_$,\s]*\)?\s*=>)"
    )
    complex_block_pattern = re.compile(r"^(\t{2,})(?:condition|eventMethods)\s*:\s*\{")

    def parse_entry_block(raw_id: str, prop_lines: list[str]) -> None:
        if not prop_lines:
            entries[raw_id] = {}
            return

        block_text = "{\n" + "\n".join(prop_lines) + "\n}"
        block_text = re.sub(r"/\*[\s\S]*?\*/", "", block_text)
        block_text = re.sub(r"//.*", "", block_text)
        block_text = re.sub(r"\btrue\b", "True", block_text)
        block_text = re.sub(r"\bfalse\b", "False", block_text)
        block_text = re.sub(r"\bnull\b", "None", block_text)
        block_text = re.sub(r"\bundefined\b", "None", block_text)
        block_text = re.sub(r'([{,\n\r]\s*)([a-zA-Z0-9_$]+)\s*:', r'\1"\2":', block_text)

        try:
            parsed = ast.literal_eval(block_text)
            entries[raw_id] = parsed
        except Exception:
            # Fallback: line-by-line scalar extraction if a nested block has syntax quirks
            scalar_dict: Dict[str, Any] = {}
            for line in prop_lines:
                m_scalar = re.match(r'^\t\t([a-zA-Z0-9_$]+)\s*:\s*([^,]+),?', line)
                if m_scalar:
                    k, v = m_scalar.group(1), m_scalar.group(2).strip().strip('"').strip("'")
                    if v == "true":
                        scalar_dict[k] = True
                    elif v == "false":
                        scalar_dict[k] = False
                    elif v in ("null", "undefined"):
                        scalar_dict[k] = None
                    else:
                        try:
                            scalar_dict[k] = int(v) if v.lstrip("-").isdigit() else float(v)
                        except ValueError:
                            scalar_dict[k] = v
            entries[raw_id] = scalar_dict

    for line in lines:
        # Check for start of an entry at \tlevel (1 tab)
        m_start = entry_start_pattern.match(line)
        if m_start:
            if current_id is not None:
                parse_entry_block(current_id, current_prop_lines)
            current_id = m_start.group(1)
            current_prop_lines = []
            in_skipped_block = False
            continue

        # Check for end of an entry at \tlevel (1 tab)
        if entry_end_pattern.match(line):
            if current_id is not None:
                parse_entry_block(current_id, current_prop_lines)
                current_id = None
                current_prop_lines = []
            in_skipped_block = False
            continue

        if current_id is None:
            continue

        # If currently skipping a nested multi-line callback/condition block
        if in_skipped_block:
            # Check if this line closes the skipped block at the recorded indent
            if line.startswith("\t" * skip_indent + "}") or line.startswith("\t" * skip_indent + "},"):
                in_skipped_block = False
            continue

        # Detect callbacks, functions, or complex condition blocks at ANY indent depth >= 2 tabs
        stripped_no_comment = re.sub(r"//.*$", "", line).rstrip()
        m_method = method_pattern.match(line) or prop_func_pattern.match(line)
        if m_method:
            if stripped_no_comment.endswith("{"):
                in_skipped_block = True
                skip_indent = len(m_method.group(1))
            continue

        # Skip complex multi-line condition/event dictionaries at any indent depth >= 2 tabs
        m_complex = complex_block_pattern.match(line)
        if m_complex:
            if stripped_no_comment.endswith("{"):
                in_skipped_block = True
                skip_indent = len(m_complex.group(1))
            continue

        # Keep valid 2-tab data lines
        if line.startswith("\t\t") and not in_skipped_block:
            current_prop_lines.append(line)

    if current_id is not None:
        parse_entry_block(current_id, current_prop_lines)

    return entries


# ==============================================================================
# 3. FAST STATIC PARSER (For Pokedex, Learnsets, Formats-Data)
# ==============================================================================

def fast_parse_static_ts(raw_text: str) -> Dict[str, Any]:
    """Single-pass regex parser for purely static dictionaries."""
    if not raw_text.strip():
        return {}

    text = re.sub(r"/\*[\s\S]*?\*/", "", raw_text)
    text = re.sub(r"//.*", "", text)

    m_root = re.search(r"export\s+const\s+\w+[^=]*=\s*\{", text)
    start_idx = m_root.end() - 1 if m_root else text.find("{")
    if start_idx == -1:
        return {}

    text = text[start_idx:].strip().rstrip(";")
    text = re.sub(r"\btrue\b", "True", text)
    text = re.sub(r"\bfalse\b", "False", text)
    text = re.sub(r"\bnull\b", "None", text)
    text = re.sub(r"\bundefined\b", "None", text)
    text = re.sub(r'([{,\n\r]\s*)([a-zA-Z0-9_$]+)\s*:', r'\1"\2":', text)

    return ast.literal_eval(text)


# ==============================================================================
# 4. MOD INHERITANCE OVERLAY
# ==============================================================================

def apply_mod_overlay(base_dict: Dict[str, Any], mod_dict: Dict[str, Any]) -> Dict[str, Any]:
    """Overlay mod changes onto base definitions using Showdown's inherit semantics."""
    merged: Dict[str, Any] = {}

    for key, base_val in base_dict.items():
        if key in mod_dict:
            mod_val = mod_dict[key]
            if isinstance(mod_val, dict) and mod_val.get("inherit") is True:
                entry = dict(base_val)
                entry.update({k: v for k, v in mod_val.items() if k != "inherit"})
                merged[key] = entry
            else:
                merged[key] = mod_val
        else:
            merged[key] = base_val

    for key, mod_val in mod_dict.items():
        if key not in merged:
            merged[key] = (
                {k: v for k, v in mod_val.items() if k != "inherit"}
                if isinstance(mod_val, dict)
                else mod_val
            )

    return merged


# ==============================================================================
# 5. PIPELINE ORCHESTRATION
# ==============================================================================

def _write_jsonl(data: Dict[str, Any], target_path: Path, key_field: str = "id") -> int:
    """Serialize a keyed Showdown dictionary directly into UTF-8 NDJSON (`.jsonl`)."""
    count = 0
    with open(target_path, "w", encoding="utf-8") as out:
        for key, val in data.items():
            if isinstance(val, dict):
                row = dict(val)
                if key_field not in row:
                    row[key_field] = key
            else:
                row = {key_field: key, "value": val}
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            count += 1
    return count


def run_pipeline(
    refresh: bool = False,
    regulation: str = "reg_md",
    source_ref: str = "master",
    allow_overwrite_frozen: bool = False,
) -> None:
    clean_reg = str(regulation or "reg_md").strip().lower()
    if clean_reg not in SUPPORTED_REGULATIONS:
        raise ValueError(f"Unsupported regulation '{regulation}'. Expected one of {SUPPORTED_REGULATIONS}.")

    output_dir = SHOWDOWN_ROOT_DIR / clean_reg
    raw_cache_dir = output_dir / "raw_ts"
    manifest_path = output_dir / "manifest.json"
    existing_manifest: Dict[str, Any] = {}
    if manifest_path.is_file():
        try:
            existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            existing_manifest = {}
    if existing_manifest.get("frozen") is True and not allow_overwrite_frozen:
        raise RuntimeError(
            f"Regulation '{clean_reg}' is frozen in {manifest_path}. "
            "Pass --allow-overwrite-frozen to overwrite a frozen regulation snapshot."
        )

    resolved_commit = _resolve_upstream_commit(
        source_ref=source_ref,
        existing_manifest=existing_manifest,
        refresh=refresh,
    )
    fetch_ref = resolved_commit if resolved_commit and resolved_commit != "unknown" else source_ref
    mod_url_base = f"https://raw.githubusercontent.com/smogon/pokemon-showdown/{fetch_ref}/data/mods/champions"
    base_url_base = f"https://raw.githubusercontent.com/smogon/pokemon-showdown/{fetch_ref}/data"

    print("======================================================================")
    print(f"=== Coach Porygon: Ingesting & Pruning Champions Dataset ({clean_reg}) ===")
    print(f"=== Source Ref: {source_ref} ({resolved_commit[:12]}) | Cache Mode: {'REFRESH (download fresh .ts)' if refresh else 'LOCAL CACHE (pass --refresh to re-download)'} ===")
    print("======================================================================")
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_cache_dir.mkdir(parents=True, exist_ok=True)

    # 1. Pokedex (Static, Base + optional 404-safe Champions mod overlay)
    print("[*] Loading pokedex...")
    base_pokedex_raw = fetch_ts(f"{base_url_base}/pokedex.ts", raw_cache_dir / "base_pokedex.ts", refresh=refresh)
    base_pokedex = fast_parse_static_ts(base_pokedex_raw)
    mod_pokedex_raw = fetch_ts(f"{mod_url_base}/pokedex.ts", raw_cache_dir / "champ_pokedex.ts", refresh=refresh)
    if mod_pokedex_raw.strip():
        try:
            mod_pokedex = fast_parse_static_ts(mod_pokedex_raw)
        except Exception:
            mod_pokedex = parse_showdown_table(mod_pokedex_raw)
        base_pokedex = apply_mod_overlay(base_pokedex, mod_pokedex)
        print(f"    Base + Mod overlay: {len(base_pokedex)} entries (Mod: {len(mod_pokedex)})")
    else:
        print(f"    Base: {len(base_pokedex)} entries")

    # 2. Moves (Base + Champions mod overlay via indentation parser)
    print("[*] Loading moves...")
    base_moves_raw = fetch_ts(f"{base_url_base}/moves.ts", raw_cache_dir / "base_moves.ts", refresh=refresh)
    mod_moves_raw = fetch_ts(f"{mod_url_base}/moves.ts", raw_cache_dir / "champ_moves.ts", refresh=refresh)
    base_moves = parse_showdown_table(base_moves_raw)
    mod_moves = parse_showdown_table(mod_moves_raw)
    moves = apply_mod_overlay(base_moves, mod_moves)
    print(f"    Base: {len(base_moves)} | Mod: {len(mod_moves)} -> Merged: {len(moves)}")

    # 3. Abilities (Base + Champions mod overlay)
    print("[*] Loading abilities...")
    base_ab_raw = fetch_ts(f"{base_url_base}/abilities.ts", raw_cache_dir / "base_abilities.ts", refresh=refresh)
    mod_ab_raw = fetch_ts(f"{mod_url_base}/abilities.ts", raw_cache_dir / "champ_abilities.ts", refresh=refresh)
    base_abilities = parse_showdown_table(base_ab_raw)
    mod_abilities = parse_showdown_table(mod_ab_raw)
    abilities = apply_mod_overlay(base_abilities, mod_abilities)
    print(f"    Base: {len(base_abilities)} | Mod: {len(mod_abilities)} -> Merged: {len(abilities)}")

    # 4. Items (Base + Champions mod overlay)
    print("[*] Loading items...")
    base_items_raw = fetch_ts(f"{base_url_base}/items.ts", raw_cache_dir / "base_items.ts", refresh=refresh)
    mod_items_raw = fetch_ts(f"{mod_url_base}/items.ts", raw_cache_dir / "champ_items.ts", refresh=refresh)
    base_items = parse_showdown_table(base_items_raw)
    mod_items = parse_showdown_table(mod_items_raw)
    items = apply_mod_overlay(base_items, mod_items)
    print(f"    Base: {len(base_items)} | Mod: {len(mod_items)} -> Merged: {len(items)}")

    # 5. Conditions (Base + Champions mod overlay)
    print("[*] Loading conditions...")
    base_cond_raw = fetch_ts(f"{base_url_base}/conditions.ts", raw_cache_dir / "base_conditions.ts", refresh=refresh)
    mod_cond_raw = fetch_ts(f"{mod_url_base}/conditions.ts", raw_cache_dir / "champ_conditions.ts", refresh=refresh)
    base_conditions = parse_showdown_table(base_cond_raw)
    mod_conditions = parse_showdown_table(mod_cond_raw)
    conditions = apply_mod_overlay(base_conditions, mod_conditions)
    print(f"    Base: {len(base_conditions)} | Mod: {len(mod_conditions)} -> Merged: {len(conditions)}")

    # 6. Formats Data (Static: Champions Mod)
    print("[*] Loading formats-data...")
    mod_formats_raw = fetch_ts(f"{mod_url_base}/formats-data.ts", raw_cache_dir / "champ_formats-data.ts", refresh=refresh)
    formats_data = fast_parse_static_ts(mod_formats_raw)
    print(f"    Mod: {len(formats_data)} entries")

    # 7. Learnsets (Static: Champions Mod)
    print("[*] Loading Champions learnsets...")
    mod_learnsets_raw = fetch_ts(f"{mod_url_base}/learnsets.ts", raw_cache_dir / "champ_learnsets.ts", refresh=refresh)
    learnsets = fast_parse_static_ts(mod_learnsets_raw)
    print(f"    Champions Learnsets: {len(learnsets)} legal species movepools loaded.")

    # 8. Legality Pruning
    print("\n[*] Pruning non-legal species, past moves, and items...")

    # 8a. Build legal roster from formats-data and pokedex
    legal_species_ids: Set[str] = set()

    for s_id, f_data in formats_data.items():
        is_nonstandard = f_data.get("isNonstandard")
        tier = f_data.get("tier", "")
        doubles_tier = f_data.get("doublesTier", "")

        # Exclude nonstandard, cut, and banned entries
        if is_nonstandard in BANNED_NONSTANDARD:
            continue
        if tier in BANNED_TIERS or doubles_tier in BANNED_TIERS:
            continue

        legal_species_ids.add(s_id)

    # 8b. Add base species for any legal Megas/Forms (so they have learnsets)
    for s_id in list(legal_species_ids):
        if s_id in base_pokedex:
            base_spec = base_pokedex[s_id].get("baseSpecies")
            if base_spec:
                base_id = re.sub(r"[^a-z0-9]", "", str(base_spec).lower())
                legal_species_ids.add(base_id)

    # 8b2. Include legal sister/battle forms (e.g., Palafin-Hero, Meowstic-F, Maushold-Four,
    # Mimikyu-Busted, Sinistcha-Masterpiece) that inherit legality from their base species
    # and are not explicitly banned in formats-data.ts.
    for s_id in list(legal_species_ids):
        entry = base_pokedex.get(s_id, {})
        for other_forme in entry.get("otherFormes") or []:
            of_id = re.sub(r"[^a-z0-9]", "", str(other_forme).lower())
            if of_id in legal_species_ids or of_id not in base_pokedex:
                continue
            fd = formats_data.get(of_id, {})
            if fd.get("isNonstandard") in BANNED_NONSTANDARD:
                continue
            if fd.get("tier", "") in BANNED_TIERS or fd.get("doublesTier", "") in BANNED_TIERS:
                continue
            legal_species_ids.add(of_id)

    # 8c. Prune Pokédex
    pruned_pokedex: Dict[str, Any] = {}
    for s_id in sorted(legal_species_ids):
        if s_id in base_pokedex:
            pruned_pokedex[s_id] = base_pokedex[s_id]
        else:
            norm_id = re.sub(r"[^a-z0-9]", "", s_id.lower())
            if norm_id in base_pokedex:
                pruned_pokedex[s_id] = base_pokedex[norm_id]

    print(f"    [+] Pokédex: Pruned {len(base_pokedex)} -> {len(pruned_pokedex)} legal Champions species (including Megas & legal forms).")

    # 8d. Prune Moves (strip nonstandard Gmax/LGPE/CAP/Past & legacy zMove/maxMove fields)
    pruned_moves: Dict[str, Any] = {}
    for m_id, m_data in moves.items():
        if not isinstance(m_data, dict):
            continue
        if m_data.get("isNonstandard") in BANNED_NONSTANDARD:
            continue
        cleaned_move = {k: v for k, v in m_data.items() if k not in LEGACY_MOVE_FIELDS}
        pruned_moves[m_id] = cleaned_move
    print(f"    [+] Moves: Pruned {len(moves)} -> {len(pruned_moves)} legal Champions moves.")

    # 8e. Prune Items
    pruned_items = {
        i_id: i_data
        for i_id, i_data in items.items()
        if isinstance(i_data, dict) and i_data.get("isNonstandard") not in BANNED_NONSTANDARD
    }
    print(f"    [+] Items: Pruned {len(items)} -> {len(pruned_items)} legal Champions items.")

    # 8f. Prune Abilities strictly to legal Champions Pokédex abilities.
    # Allow dex-referenced abilities left marked `isNonstandard: "Future"` upstream (e.g., Special Order).
    hard_banned_ability_tags = frozenset(BANNED_NONSTANDARD) - {"Future"}
    legal_ability_names: Set[str] = set()
    for p_data in pruned_pokedex.values():
        ab_map = p_data.get("abilities")
        if isinstance(ab_map, dict):
            for ab_name in ab_map.values():
                if ab_name:
                    legal_ability_names.add(str(ab_name).strip().lower())
    pruned_abilities = {
        a_id: a_data
        for a_id, a_data in abilities.items()
        if isinstance(a_data, dict)
        and a_data.get("isNonstandard") not in hard_banned_ability_tags
        and str(a_data.get("name") or "").strip().lower() in legal_ability_names
    }
    print(f"    [+] Abilities: Pruned {len(abilities)} -> {len(pruned_abilities)} legal Champions dex abilities.")

    # 8g. Prune Conditions (remove Dynamax, Arceus/Zacian/Zamazenta, Primal Weathers, Hail)
    pruned_conditions = {
        c_id: c_data
        for c_id, c_data in conditions.items()
        if str(c_id).lower() not in BANNED_CONDITIONS
    }
    if clean_reg == "reg_md":
        for cond_id, cond_name in (("commanded", "Commanded"), ("commanding", "Commanding")):
            if cond_id not in pruned_conditions:
                pruned_conditions[cond_id] = {"id": cond_id, "name": cond_name, "effectType": "Condition"}
    print(f"    [+] Conditions: Pruned {len(conditions)} -> {len(pruned_conditions)} legal Champions conditions.")

    # 8h. Prune Learnsets to legal Pokédex species + baseSpecies IDs
    legal_learnset_ids: Set[str] = set(pruned_pokedex.keys())
    for p_data in pruned_pokedex.values():
        if isinstance(p_data, dict) and p_data.get("baseSpecies"):
            legal_learnset_ids.add(re.sub(r"[^a-z0-9]", "", str(p_data["baseSpecies"]).lower()))
    pruned_learnsets = {
        l_id: l_data
        for l_id, l_data in learnsets.items()
        if re.sub(r"[^a-z0-9]", "", str(l_id).lower()) in legal_learnset_ids
    }
    print(f"    [+] Learnsets: Pruned {len(learnsets)} -> {len(pruned_learnsets)} legal Champions movepools.")

    # 9. Output Curated NDJSON Snapshots directly for DuckDB VGCDataRegistry
    print(f"\n[*] Writing curated Champions NDJSON (.jsonl) files to {output_dir}...")
    file_map = {
        "pokedex.jsonl": pruned_pokedex,
        "moves.jsonl": pruned_moves,
        "abilities.jsonl": pruned_abilities,
        "items.jsonl": pruned_items,
        "conditions.jsonl": pruned_conditions,
        "learnsets.jsonl": pruned_learnsets,
    }

    counts_meta: Dict[str, int] = {}
    for filename, data in file_map.items():
        target_path = output_dir / filename
        count = _write_jsonl(data, target_path, key_field="id")
        counts_meta[filename.replace(".jsonl", "")] = count
        print(f"    [✓] Saved {filename} ({count} rows)")

    delta_vs_mc: Dict[str, Any] = {}
    mc_dir = SHOWDOWN_ROOT_DIR / "reg_mc"
    if clean_reg != "reg_mc" and mc_dir.is_dir():
        def _load_ids(path: Path) -> Dict[str, str]:
            out_ids: Dict[str, str] = {}
            if path.is_file():
                for line in path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        obj = json.loads(line)
                        out_ids[str(obj.get("id") or "")] = str(obj.get("name") or obj.get("id") or "")
            return out_ids

        mc_dex = _load_ids(mc_dir / "pokedex.jsonl")
        mc_ab = _load_ids(mc_dir / "abilities.jsonl")
        mc_mv = _load_ids(mc_dir / "moves.jsonl")
        mc_it = _load_ids(mc_dir / "items.jsonl")
        delta_vs_mc = {
            "added_species": sorted(str(v.get("name") or k) for k, v in pruned_pokedex.items() if k not in mc_dex),
            "removed_species": sorted(mc_dex[k] for k in mc_dex if k not in pruned_pokedex),
            "added_abilities": sorted(str(v.get("name") or k) for k, v in pruned_abilities.items() if k not in mc_ab),
            "added_moves": sorted(str(v.get("name") or k) for k, v in pruned_moves.items() if k not in mc_mv),
            "added_items": sorted(str(v.get("name") or k) for k, v in pruned_items.items() if k not in mc_it),
        }
        print(
            f"    [i] Delta vs reg_mc: +{len(delta_vs_mc['added_species'])} species, "
            f"+{len(delta_vs_mc['added_abilities'])} abilities, "
            f"+{len(delta_vs_mc['added_moves'])} moves, "
            f"+{len(delta_vs_mc['added_items'])} items"
        )

    manifest_payload: Dict[str, Any] = {
        "regulation": clean_reg,
        "label": "Regulation M-D" if clean_reg == "reg_md" else "Regulation M-C",
        "frozen": clean_reg == "reg_mc",
        "source_ref": source_ref,
        "resolved_commit": resolved_commit,
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": counts_meta,
    }
    if delta_vs_mc:
        manifest_payload["delta_vs_reg_mc"] = delta_vs_mc
    manifest_path.write_text(json.dumps(manifest_payload, indent=2) + "\n", encoding="utf-8")
    print(f"    [✓] Saved manifest.json ({clean_reg})")
    print("\n[✓] Pipeline execution finished. Lightweight Champions NDJSON dataset ready.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Ingest and prune Pokémon Showdown Champions Mod data directly to versioned DuckDB NDJSON (.jsonl)."
    )
    parser.add_argument(
        "--regulation",
        choices=SUPPORTED_REGULATIONS,
        default="reg_md",
        help="Target regulation snapshot folder under src/engine/data/showdown/ (default: reg_md).",
    )
    parser.add_argument(
        "--source-ref",
        default="master",
        help="Git branch/tag/SHA on smogon/pokemon-showdown to fetch from (default: master).",
    )
    parser.add_argument(
        "--allow-overwrite-frozen",
        action="store_true",
        help="Required to overwrite a frozen regulation snapshot such as reg_mc.",
    )
    parser.add_argument(
        "--refresh",
        "-r",
        action="store_true",
        help="Re-download fresh .ts source files from smogon/pokemon-showdown instead of using local raw_ts/ cache.",
    )
    args = parser.parse_args()
    run_pipeline(
        refresh=args.refresh,
        regulation=args.regulation,
        source_ref=args.source_ref,
        allow_overwrite_frozen=args.allow_overwrite_frozen,
    )


if __name__ == "__main__":
    main()
