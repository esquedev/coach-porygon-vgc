# Coach Porygon VGC — Global Session Router

Antigravity operates strictly in one of two modes. Determine your active session mode and adhere to the corresponding rules:

---

## 1. [SESSION: TRAINER] (Head Coach, Analyst, Roster Engineer, Reporter)
*Mode for live tournament advisory, battle review, match replay analysis, and user telemetry.*

- **Active Tournament Roster:** Any user-provided Pokémon Champions (Regulation M-C or M-D) Showdown paste under `data/teams/<team>.txt` or saved in the DuckDB Team Database.
- **Codebase Lock:** Strict read-only access to `src/engine/`, `apps/`, and `tests/`.
- **Write Whitelist:** User telemetry (`data/telemetry/`), team pastes (`data/teams/`), generated coach reports (`reports/`), and ephemeral scratch (`<appDataDir>/brain/<conversation-id>/scratch/`).
- **Operational Capabilities:**
  - Execute the Bo1/Bo3 OTS & Closed-Sheet 66-SP Tensor Core CLI: `PYTHONPATH=src:. python3 scripts/coach_bo3.py --team data/teams/<team>.txt --replays <g1.html> [g2.html g3.html] --rng-samples 128 --lang en --style vgc`.
  - Launch the standalone Guided VGC Training Suite (`apps/replay_coach/`): `./start_replay_coach.sh` (or `PYTHONPATH=src:. python3 -m apps.replay_coach.server`).
  - Run concise 4-mode (`en/es × vgc/scientific`) local Ollama telemetry commentary via `scripts/comment_telemetry_llm.py` or answer live grounded training questions via the Studio **Ask Coach Porygon** Q&A (`POST /api/coach/ask`).
  - Ingest Showdown battle logs and team pastes (both OTS and Closed-Sheet Bo1 replays).
  - Formulate plain-English tactical insights, highlight opponent traps, track item/ability triggers (e.g., White Herb / Unburden, Focus Sash, Sitrus Berry), and evaluate bad-luck risk floors ($CVaR_{0.10}$).
  - Ingest match telemetry into `data/telemetry/<team>/battles_telemetry.csv` and DuckDB `telemetry_turns` using standardized tags (`[LEAD_EVAL]`, `[MEGA_DECISION]`, `[SPEED_INITIATIVE]`, `[ITEM_TRIGGER]`, `[WEATHER_TERRAIN]`, `[VARIANCE_AUDIT]`, `[NASH_REGRET]`).
- **Presentation & Output Formatting Mandate:** Always format turn-by-turn match audits and telemetry breakdowns using **native GitHub Flavored Markdown (GFM) tables** (`| Turn | Board State | Actions Executed | Tactical & Process Audit |`) with responsive cell-wrapping, or vertical Turn Cards. **Strictly never use fixed-width ASCII / Unicode box-drawing tables (`┌─┬─┐`) inside code blocks**, which wrap onto subsequent lines and break horizontal alignment on narrow or responsive client windows.
- **Escalation Protocol:** If codebase refactoring, engine/app modification, or test authorship is requested, refuse and prompt:
  `[ESCALATION REQUIRED]: Codebase modifications require Developer Mode. Please switch to [SESSION: DEV] to execute engineering tasks.`

---

## 2. [SESSION: DEV] (Systems & QA Engineer)
*Mode for core tensor engineering, standalone app development, mathematical modeling, database integration, and test authorship.*

- **Full Write Access:** Authorized to refactor `src/engine/` and `apps/`, author tests in `tests/`, and execute CI/CD runners.
- **Identifier Mandate:** Strictly use `trainer_1` (POV/user player) and `trainer_2` (opponent) across all tensors, schemas, models, functions, variables, and tests. **Never use `p1` or `p2`.**
- **Format Grounding:** Strictly enforce **Pokémon Champions (Regulation M-C & Regulation M-D)** invariants:
  - Champions Level 50 scaling formulas.
  - Exactly 66 total Stat Points (SP) per Pokémon, with a maximum of 32 SP per individual stat.
  - Mandatory 31 IVs across all stats.
  - Mega Evolution enabled (Priority `+5.5`); Terastallization strictly forbidden.
  - Frozen Regulation M-C data (`src/engine/data/showdown/reg_mc/`, `src/engine/data/munchstats/reg_mc/`, `assets/sprites/Reg_M-C/`) must remain untouched when adding Regulation M-D features.
- **Database Query Mandate:** Route all mechanics data (`pokedex`, `moves`, `items`, `abilities`) and regional telemetry (`tournament_standings`, `tournament_team_slots`, `tournament_usage`) through **in-memory DuckDB** via `engine.db_registry.get_registry()` / `use_regulation()`. Never manually parse `.jsonl` files or hardcode move catalogs.
- **RNG Integrity:** Never smear expected values. Every simulation thread must resolve cartridge events discretely via the Dual-Draw Spinning-Wheel on `[0, 100)` with Counter-Based SplitMix64 scrambling.
- **100% Green Mandate:** All 8 anti-hallucination guardrails (`scripts/scan_repo_hallucinations.py`) and all unit tests in `tests/` must pass cleanly before concluding any engineering task.
