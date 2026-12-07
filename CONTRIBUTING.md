# Contributing to Coach Porygon VGC 🦆⚡

Thank you for contributing to **Coach Porygon VGC** — a **100% fan-made, strictly non-commercial** open-source VGC analytics engine and Guided VGC Training Studio (`v0.8.0`).

---

## 1. Local Development Setup

```bash
git clone https://github.com/esquedev/coach-porygon-vgc.git
cd coach-porygon-vgc

python3 -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
pip install -r requirements-dev.txt
```

### Activate Versioned Git Hooks (Required)
Every contributor must enable the repository's versioned Git hooks under `.githooks/`:

```bash
./scripts/install_git_hooks.sh
```

What the hooks enforce automatically:
- **`.githooks/pre-commit`**: Runs CI Flake8 syntax/undefined-name checks (`--select=E9,F63,F7,F82`, when installed) and `python scripts/scan_repo_hallucinations.py` across all **8 codebase integrity gates**:
  1. `banned_species` — Zero ungrounded non-Champions species names in `src/engine/`, `apps/`, `data/teams/`, or `.agents/skills/`.
  2. `banned_moves_and_rules` — Zero illegal SV-only moves, Phase-0 Mega claims, or stale Hail logic.
  3. `p1_p2_identifiers` — AST check guaranteeing `trainer_1` / `trainer_2` everywhere (zero `p1` / `p2` variables or parameters).
  4. `team_pastes_legality` — Zero Terastallization (`Tera Type:`) or illegal SV items in `data/teams/*.txt`.
  5. `domain_isolation` — Zero web framework / HTTP server imports inside `src/engine/`.
  6. `studio_js_syntax` — In-process V8 syntax verification (`py_mini_racer`) of `apps/replay_coach/static/app.js`.
  7. `reg_mc_md_asset_isolation` — Guarantees `assets/sprites/Reg_M-C/` remains frozen to legal DuckDB M-C sprites, `assets/sprites/Reg_M-D/` holds the confirmed M-D differential, rumored preview sprites remain isolated in `assets/sprites/Reg_M-D_rumored/`, and `assets/slug_map.json` has zero broken paths.
  8. `hybrid_superbatch_lock` — Guarantees the GPU+CPU hybrid superbatch scheduler remains wired into `gpu_coach_engine.py` and `lead_matchup_solver.py`.
- **`.githooks/pre-push`**: On pushes targeting `develop` or `main`, runs the full test suite (`pytest tests/ -q`), including **`TestAT-1`..`TestAT-10`** (`tests/test_acceptance_anti_hallucination.py`).

---

## 2. Architecture & Domain Invariants

1. **Domain Core Isolation (`src/engine/`):**
   - Pure tensor mathematics, DuckDB queries, damage calculation bridges, coaching prompt/fallback builders, and game-theoretic solvers (`IEDS`, `HiGHS` Zero-Sum Nash LP, `Logit QRE`, `Selective 2-Ply Lookahead`, `8-Pillar Victory Equity`).
   - Zero web framework or live HTTP dependencies. All HTTP/UI/Ollama client code lives strictly in `apps/replay_coach/`.
   - Sanctioned tournament ingestion lives in `src/engine/munchstats_pipeline/munchstats_crawler.py` (stdlib `urllib` → NDJSON archive under `src/engine/data/munchstats/<regulation>/raw/archive/`).
2. **Pokémon Champions (Regulation M-C & M-D) Invariants:**
   - Level 50 Champions Stat Formulas (`HP = Base + SP + 75`; `Stat = floor((Base + SP + 20) * NatureMult)`), mandatory **31 IVs**, **66 total SP**, **max 32 SP per stat**.
   - Mega Evolution at Priority `+5.5` with instant speed tier recalculation; Terastallization forbidden.
   - All Pokémon/move/item/ability lookups MUST route through in-memory DuckDB (`engine.db_registry.get_registry()` / `use_regulation()`).
3. **Discrete RNG Integrity:**
   - Never smear expected values. Use the Dual-Draw Spinning-Wheel on `[0, 100)` with SplitMix64 scrambling for accuracy, crits, multi-hits, secondary effects, speed ties, and 16 discrete damage rolls (`{85..100}/100`).
4. **Strict 4-Mode Localization & Register Separation (`EN/ES × VGC/Scientific`):**
   - In `vgc` mode (`es_vgc`, `en_vgc`), keep copy and LLM prompts 100% competitive trainer language — never leak raw academic notation (`IEDS`, `Nash`, `QRE`, `LQRE`, `CVaR`, `Minimax`, `U_risk`).
   - Reserve formal game-theoretic notation strictly for `scientific` mode (`es_scientific`, `en_scientific`).
5. **Identifiers & Typing:**
   - Always use `trainer_1` and `trainer_2` (never `p1` or `p2`).
   - Include PEP 484 type annotations and PEP 257 docstrings on public classes/functions.

---

## 3. Running Tests & Updating Assets

```bash
# CI Flake8 syntax & undefined-name gate + 8-gate anti-hallucination & JS syntax check
.venv/bin/python -m flake8 src/ apps/ scripts/ tests/ --count --select=E9,F63,F7,F82 --show-source --statistics
PYTHONPATH=src:. .venv/bin/python scripts/scan_repo_hallucinations.py

# Launcher preflight & Regulation M-D mechanics coverage audit
./start_replay_coach.sh --check --no-llm
PYTHONPATH=src:. .venv/bin/python scripts/audit_reg_md_mechanics_coverage.py

# Full unit, integration, Lead Lab, Prep Tools & TestAT-1..10 acceptance suite
PYTHONPATH=src:. .venv/bin/pytest tests/ -v

# Rebuild deterministic sprite/item slug map (Reg_M-C + confirmed Reg_M-D only)
PYTHONPATH=src:. .venv/bin/python scripts/build_sprite_slug_map.py

# Ingest a new MunchStats tournament into DuckDB archive
PYTHONPATH=src:. .venv/bin/python -m engine.munchstats_pipeline.munchstats_crawler \
  --regulation reg_md \
  --tournament-id "https://www.munchstats.com/tournaments/<TOKEN>/all/"
```

---

## 4. Releasing (Source Bundles + `.bat` / `.sh` Launchers — No `.exe`)

We ship **no compiled binaries**. Releases are `git archive` bundles of the repo; users run `start_replay_coach.bat` (Windows) or `start_replay_coach.sh` (Linux/macOS), which auto-create an isolated `.venv` and install the exact GPU/CPU PyTorch wheel.

- **Line endings are pinned by `.gitattributes`** (`*.bat` → CRLF, `*.sh` → LF). Never override them; the release workflow fails if the `.bat` loses CRLF or the `.sh` loses its executable bit.
- **Local launcher checks:**
  ```bash
  bash -n start_replay_coach.sh && ./start_replay_coach.sh --help && ./start_replay_coach.sh --check --no-llm
  PYTHONPATH=src:. .venv/bin/pytest tests/test_prep_tools.py tests/test_security_hardening.py -q
  ```
- **Automated pipeline:**
  1. Every push/PR to `develop` or `main` runs **`.github/workflows/ci.yml`** (Flake8, 8-gate anti-hallucination scanner, Python `3.11`/`3.12` unit suite, `TestAT-1`..`TestAT-10` acceptance fuzzer, `twine check`, launcher lint).
  2. Pushing a **`v*` tag** runs **`.github/workflows/release.yml`**: it enforces that the tagged commit is an ancestor of `origin/main`, re-runs the full suite, builds `CoachPorygonVGC-windows.zip` + `CoachPorygonVGC-linux-macos.tar.gz` + `SHA256SUMS.txt` with SLSA provenance, and publishes the public GitHub Release.

---

## 5. Non-Commercial Fan Policy & Licensing

Original source code contributions are licensed under **GNU AGPLv3** ([`LICENSE`](LICENSE)). Please review [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) before adding any third-party library or asset.
