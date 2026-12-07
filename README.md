# Coach Porygon VGC 🦆⚡

[![Version: v0.8.0](https://img.shields.io/badge/Version-v0.8.0-0ea5e9.svg)](pyproject.toml)
[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![PyTorch CUDA & CPU](https://img.shields.io/badge/PyTorch-CUDA_%7C_CPU-ee4c2c.svg)](https://pytorch.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-38k_Slots_(9_Events)-FFF000.svg)](https://duckdb.org/)
[![Format: Reg M-C & M-D](https://img.shields.io/badge/Format-Champions_Reg_M--C_%26_M--D-7c3aed.svg)](https://www.pokemon.com/)
[![Tests](https://img.shields.io/badge/Pytest-100%25_Passing-brightgreen.svg)](tests/)

**An open-source GPU/CPU Tensor State Machine, Guided 5-Stage VGC Training Suite, 90×90 Team-Preview Lead Lab & Game-Theoretic Replay Coach for Competitive Pokémon VGC 4v4 Doubles (Pokémon Champions — Regulation M-C & Regulation M-D).**

Coach Porygon VGC v0.8.0 boots into a **Guided 5-Stage VGC Training Hub** anchored by a persistent **Global Active Team** switcher and **4-Mode Localization (`EN/ES × VGC/Scientific`)**:
1. **Stage 1 — 🗄️ Build & Audit (`Team Database` + `🧩 Team Analyzer`)** — Store **🏠 Own Teams** and **🛡 Rival Teams** in DuckDB (`Reg M-C` / `Reg M-D`), then audit any 6-Pokémon 66-SP team across 18-type defensive coverage, speed brackets, role checklist (`Fake Out`, `Tailwind`, `Trick Room`, `Redirection`, `Priority`, `Spread`), and Top-30 DuckDB meta threats.
2. **Stage 2 — ⚡ Dynamic Speed Tiers & 💥 Damage / KO Matrix (Offline Base64 HTML)** — Lv.50 31-IV speed tables against Top 50 DuckDB usage and exact 16-roll `SmogonChampionsCalc` OHKO/2HKO matrices across 5 Weathers × 5 Terrains & Screens — downloadable as single-file mobile HTMLs.
3. **Stage 3 — 🎯 Factored 90×90 Turn-1 Lead & Bring Lab (+ DuckDB Matchup Vault)** — Pit any two 6-Pokémon teams (Full 66-SP or EV-less OTS + scouting logs) across all `15×15` leads × `6×6` benches (`8,100` modes) via **Dual-End Hybrid GPU + Multi-Core CPU Work-Stealing**, regulation-isolated DuckDB Matchup Vault caching, interactive **Own-Lead × Opp-Lead Playbook Matrix**, and live adjustable Logit QRE $\beta$.
4. **Stage 4 — 🧠 Bo1 / Bo3 Replay Coach (OTS & Closed-Sheet Ladder + Tactical HUD)** — Synchronized Showdown player + zero-scroll Tactical HUD (sprite-visualized *Played vs. #1* cards, 8-Pillar equity bars, live LQRE $\beta \in [0.5, 20.0]$ slider, strict VGC vs. Scientific register separation), supporting both **Open Team Sheet (OTS) Bo3** and **Closed-Sheet Bo1** replays (`SmogonChampionsCalc` + DuckDB meta set inference) over a **Zero-GIL Hybrid GPU + CPU Turn Scheduler**.
5. **Stage 5 — 📊 Session & Tournament Analytics + 💬 Ask Coach Porygon (Live RAG Q&A)** — Per-team DuckDB + CSV telemetry (`data/telemetry/<team>/`) tracking Win Rate, accuracy curve, phase leaks, and lead effectiveness, paired with **ultra-concise 1–2 sentence (`<= 45 words`) local Ollama turn notes** and an interactive **💬 Ask Coach Porygon Q&A Drawer** grounded in your live DuckDB **Training Dossier** (with offline deterministic witness fallback when Ollama isn't running).

> **🇪🇸 Resumen Rápido (Español):** Coach Porygon VGC v0.8.0 es una suite guiada de entrenamiento en 5 etapas y motor matemático en GPU/CPU para **Pokémon Champions VGC Dobles (Regulation M-C y M-D)**. Selecciona tu **Equipo Activo** global, audita debilidades y tablas offline Base64 (Velocidades y Daño), entrena leads `90×90` en Lead Lab, revisa replays **Bo1 (sin OTS) y Bo3 (con OTS)**, y haz preguntas directas a tus datos con **💬 Preguntar a Coach Porygon** (RAG local con Ollama o modo determinista offline) — **100% bilingüe (`ES`/`EN`) y con selector `VGC` vs. `Científico`**. En Windows haz doble clic en **`start_replay_coach.bat`**; en Linux/macOS ejecuta **`./start_replay_coach.sh`**.

---

## 1. Install & Run the Replay Coach Web Server (Windows, Linux & macOS)

### Option A — 1-Click Isolated `.venv` Launchers (Recommended)
1. Install **[Python 3.10+](https://www.python.org/downloads/)** (on Windows, check **"Add python.exe to PATH"**).
2. Clone or download this repository:
   ```bash
   git clone https://github.com/esquedev/coach-porygon-vgc.git
   cd coach-porygon-vgc
   ```
3. Launch with **automatic isolated `.venv` creation & activation** (never touches system Python packages):
   - **Windows (Batch):** Double-click **[`start_replay_coach.bat`](start_replay_coach.bat)** (or run `.\start_replay_coach.bat`).
   - **Linux / macOS (Bash):** Run **`./start_replay_coach.sh`** (or `bash start_replay_coach.sh` if the executable bit was lost).

What both v0.8.0 launchers do automatically:
- Find a **64-bit Python 3.10+** (prefers 3.12 / 3.11) and create — or transparently recreate if broken — an isolated project **`.venv`**.
- Verify a SHA-256 stamp of `requirements.txt` (`.venv/.requirements.sha256`) plus core imports (`torch`, `numpy`, `scipy`, `duckdb`, `py_mini_racer`) so subsequent launches boot in ~2s.
- Auto-detect a **working** NVIDIA driver (`nvidia-smi -L`, incl. WSL2) and install the first matching **CUDA PyTorch** wheel (`cu128` → `cu126` → `cu124` → `cu121`), falling back to CPU PyTorch (`.venv/.cuda_attempt` prevents redundant retries).
- **Smart Port Detection & Preflight Banner:** If Coach Porygon Studio is already running on `127.0.0.1:8765`, re-opens the browser to the live session and exits `0`; if `8765` is occupied by another app, auto-hops to the first free port in `8766..8775`. Prints a hardware/VRAM/Ollama preflight banner before launch.

*(Useful launcher flags on both `.sh` and `.bat`: `--check` for full hardware/VRAM/Ollama diagnostics, `--help`, `--model qwen2.5:7b`, `--no-llm`, `--no-browser`, `--device {auto,cuda,cpu}`, `--port 9000`.)*

### Option B — No-Git Release Bundles (no `.exe`, just the launchers)
Download from the **[GitHub Releases](https://github.com/esquedev/coach-porygon-vgc/releases/latest)** page, extract the **full** archive, and run the launcher:
- **Windows:** `CoachPorygonVGC-windows.zip` → double-click `start_replay_coach.bat` *(tip: right-click the zip → Properties → **Unblock** before extracting to avoid the SmartScreen prompt)*.
- **Linux / macOS:** `CoachPorygonVGC-linux-macos.tar.gz` → `tar xzf … && cd CoachPorygonVGC && ./start_replay_coach.sh`.

Bundles are built by [`.github/workflows/release.yml`](.github/workflows/release.yml) **only for `v*` tags that are ancestors of `origin/main` and pass the full test + 8-gate anti-hallucination suite**, and ship with `SHA256SUMS.txt` + SLSA provenance (see [`SECURITY.md`](SECURITY.md)).

### Option C — Manual Setup (PowerShell / Bash)
```powershell
git clone https://github.com/esquedev/coach-porygon-vgc.git
cd coach-porygon-vgc

py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1

# With NVIDIA GPU (CUDA 12.4):
pip install torch --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements.txt

# Or CPU-only:
# pip install -r requirements.txt

$env:PYTHONPATH = "src;."
python -m apps.replay_coach.server
# Open http://127.0.0.1:8765/ in your browser
```

<details>
<summary><strong>Linux / macOS Installation & Server Flags</strong></summary>

```bash
git clone https://github.com/esquedev/coach-porygon-vgc.git
cd coach-porygon-vgc
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

PYTHONPATH=src:. python3 -m apps.replay_coach.server --device auto --port 8765
```
CLI flags for `apps.replay_coach.server`: `--host` (default `127.0.0.1`), `--port` (default `8765`), `--device {auto,cuda,cpu}`.

</details>

---

## 2. How the Linear Algebra Tensor Core Works

Traditional Pokémon simulators use slow Python object trees and nested `if/else` loops — impossible to evaluate across hundreds of simultaneous VGC action pairs (`26 × 26 = 676` joint lines per trainer) and hundreds of discrete RNG rolls per cell.

**Coach Porygon VGC** compiles the entire 4v4 Doubles board into **3 flat `float32` tensors** so every rule runs simultaneously across `[Strats_1 × Strats_2 × K]` parallel worlds:

![3-Tensor VGC Board State Representation v2.1](docs/images/tensor_anatomy.svg)

| Tensor | Shape | What It Stores |
| :--- | :--- | :--- |
| **`F` (Field)** | `[Strats_1, Strats_2, K, 26]` | Weather & Terrain one-hots/timers, Trick Room, Gravity, Tailwind, Reflect/Light Screen/Aurora Veil, Mega flags, Toxic Spikes. |
| **`P` (Roster)** | `[Strats_1, Strats_2, K, 8, 98]` | 8 fixed slots (`0–3` `trainer_1`, `4–7` `trainer_2`) × HP, L50 stats, boosts (`-6..+6`), status/Disguise, dual-types, items, abilities, Mega payload, and **2-Turn Persistent & Protection State (`88..97`)** (`STOMPING_PRIMED`, `LAST_MOVE_FAILED`, `CONSEC_USE`, `RECHARGE`, `CHARGING`, `ENCORE`, `PROTECT_STREAK`, `SUB_HP`). |
| **`M` (Moves)** | `[Strats_1, Strats_2, K, 8, 4, 60]` | 4 DuckDB-compiled move vectors per slot (BP, accuracy, priority, 18-type one-hot, multi-hit, recharge/contact/slicing/punch/pulse/bite/bullet flags). |

### Worked Example: One Branchless Operation (`Switch-In + Intimidate`)

Instead of branching with `if mon.switched:`, every game mechanic is a **matrix multiplication or binary gate `g ∈ {0, 1}` operating across rows simultaneously**. Below is how **Phase 1 (Switch-In + Intimidate + Defiant + White Herb / Unburden)** resolves in one GPU pass:

![Step-by-Step Branchless Switch-In plus Intimidate Operation](docs/images/switch_intimidate_op.svg)

### End-to-End Architecture Pipeline

![Coach Porygon VGC Deterministic Pipeline & Guided Training Architecture](docs/images/architecture_pipeline.svg)

1. **Permutation Matrix Multiply (`Π · P_before = P_after`):** Selecting *Switch Slot A → Bench 1* swaps Row `0` (`Charizard`) and Row `2` (`Incineroar`) via permutation matrix `Π`, while the persistence mask `m` zeroes temporary stat boosts (`SpA +2 → 0`) on the outgoing Pokémon in the exact same multiply.
2. **Masked Vector Addition (`Intimidate + Defiant + White Herb`):** Opposing Active Rows `r4` (`Kingambit`) and `r5` (`Sneasler`) receive `-1 Atk` from `Incineroar`, then branchless counter-gates add `+2 Atk` for `Defiant` and restore `< 0 → 0` + `Unburden (2× Speed)` for `White Herb` — letting the GPU automatically spot and penalize bad Intimidate traps in Nash/IEDS!

**Why this extrapolates cleanly to the whole engine:**
- **Mega Evolution (Phase 2, Priority `+5.5`):** Exact same blend formula (`Stats' = (1 - m)·Stats + m·MegaStats`) with instantaneous Champions speed recalculation.
- **Type Effectiveness (Phase 4):** Bilinear matrix contraction across the `18 × 18` type chart (`m_typeᵀ · T · t_1 × m_typeᵀ · T · t_2`), plus exact weather stat buffs (Rock `1.5× SpD` in Sand, Ice `1.5× Def` in Snow).
- **Discrete RNG & Downside Risk (`CVaR_10`):** Zero expected-value smearing — every thread `k` spins a SplitMix64 Dual-Draw wheel for accuracy, crits, and the 16 cartridge damage rolls (`{85..100}/100`), then ranks plays by $U_{\text{risk}} = 0.75\,\mathbb{E}[U] + 0.25\,CVaR_{0.10}[U]$ through **IEDS → Zero-Sum Nash LP → Logit QRE** (plus optional **Selective 2-Ply Lookahead** on the Strict-IEDS core).

---

## 3. Capabilities & Visual Showcase

### A. Guided VGC Training Studio (`apps/replay_coach/`)
A 5-stage guided local training web app featuring:
- **Global Active Team & 5-Stage Roadmap:** Pick your Active Team once in the topbar to pre-load it across Team Analyzer, Speed Tiers, Damage Matrix, Lead Lab, Replay Coach, Analytics, and **Ask Coach Porygon Q&A**, with live stage completion badges and cross-tool handoff buttons (*Review → Drill Rival in Lead Lab*, *Team Analyzer → Speed/Damage*, *Analytics → Fix Weakest Phase*).
- **Bo1 / Bo3 Bundle & Clamped 66-SP Workbench:** Drag-and-drop **1 to 3 Showdown replays (`G1`/`G2`/`G3`)** (with OTS `|showteam|` or Closed-Sheet Bo1 ladder inference) to solve exact clamped 66-SP bounds (`[min_sp, max_sp]`) via the vendored offline **`smogon/damage-calc` Champions** engine (`mini-racer` V8, zero Node.js required).
- **Synchronized Showdown Review, Concise Ollama & Live Coach Q&A:** Official Showdown battle playback synced to turn verdicts (`!!`, `!`, `?!`, `?`, `??`), **4-mode switcher (`ES`/`EN` × `VGC`/`Scientific`)**, **1–2 sentence (`<= 45 words`) local Ollama turn notes**, and the **💬 Ask Coach Porygon** Q&A drawer grounded in your live DuckDB Training Dossier.
- **Offline Base64 Mobile Prep Tools (`Speed Tiers` & `Damage Matrix`):** Pick any saved DuckDB roster (`Reg M-C` or `Reg M-D`), interactively inspect exact 31-IV Lv. 50 speeds and 16-roll damage across all **5 Weathers × 5 Terrains**, and 1-click download a single-file `.html` for your phone — **zero AI subscription required!**

| Step 1 — Match & Full OTS Setup | Step 3 — Synchronized Replay & Coach Advice |
| :---: | :---: |
| ![Replay Coach Studio Setup](docs/images/studio_setup.png) | ![Replay Coach Studio Review](docs/images/studio_review.png) |

---

### B. Zero-AI Automated Offline Mobile-Portable Prep Tools (Base64 HTMLs)
Generate zero-dependency, single-file Base64 HTML reports for **any** 6-Pokémon Champions (`reg_mc` or `reg_md`) team directly from the Studio **`Prep Tools`** view or via the headless CLI (`scripts/generate_prep_tools.py`):

```bash
PYTHONPATH=src:. .venv/bin/python scripts/generate_prep_tools.py \
  --team data/teams/char_y_v4.txt \
  --regulation reg_md \
  --top-n 50 \
  --out-dir reports/prep_tools \
  --lang en
```

| Interactive Speed Tiers (Mobile Base64) | Interactive Damage & KO Matrix (5 Weathers × 5 Terrains) |
| :---: | :---: |
| ![Speed Tiers Mobile Preview](docs/images/speed_tiers_preview.png) | ![Damage Calcs Mobile Preview](docs/images/damage_calcs_preview.png) |

---

### C. Antigravity IDE Agentic Coaching Workflows
Built-in workspace rules ([`AGENTS.md`](AGENTS.md)) and skills turn Antigravity IDE into a Champions Head Coach (`[SESSION: TRAINER]`) grounded strictly in in-memory DuckDB (`pokedex`, `moves`, `items`, `abilities`, `tournament_team_slots`):
- **`team-modes-and-preview-playbook`:** Computes all 15 4-mon modes and 15 lead pairs for any 66-SP roster into a 90-second Team Preview Decision-Tree Playbook.
- **`battle-telemetry-feedback`:** Audits Showdown replays into `data/telemetry/<team>/battles_telemetry.csv` with standardized coaching tags (`[LEAD_EVAL]`, `[MEGA_DECISION]`, `[VARIANCE_AUDIT]`, `[NASH_REGRET]`).

![Antigravity IDE Agentic Coaching Workflow](docs/images/antigravity_ide.png)

---

## 4. Headless Bo1/Bo3 CLI & Test Suite

### Headless Bo1/Bo3 OTS & Closed-Sheet Tensor Core CLI (`scripts/coach_bo3.py`)
```bash
PYTHONPATH=src:. python3 scripts/coach_bo3.py \
  --team data/teams/char_y_v4.txt \
  --replays g1.html g2.html g3.html \
  --rng-samples 128 \
  --lang en \
  --style vgc \
  --export-csv char_y_v4
```
*(Supports Closed-Sheet Bo1 replays automatically via DuckDB + `SmogonChampionsCalc` set inference, optional `--opp-ots <file>`, `--two-ply` for Selective 2-Ply Lookahead, `--no-sim` for instant 66-SP solving only, `--device {auto,cuda,cpu}`, `--lang {es,en}`, and `--style {vgc,scientific}`.)*

### Verification, Git Pre-Hooks & Contributing (`develop` & `main`)
See **[`CONTRIBUTING.md`](CONTRIBUTING.md)** for full developer guidelines, 8-gate anti-hallucination checks, and release rules.
```powershell
# Windows (PowerShell)
$env:PYTHONPATH = "src;."
.\.venv\Scripts\pytest.exe tests/ -q

# Linux / macOS — Full suite + TestAT-1..10 Acceptance & Anti-Hallucination Model Fuzzer
PYTHONPATH=src:. .venv/bin/pytest tests/ -q

# Activate local versioned Git pre-commit (Flake8 + 8 gates + V8 JS check) & pre-push hooks
./scripts/install_git_hooks.sh
```
GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) automatically runs **Flake8 & 8-Gate Anti-Hallucination Scanner**, **Unit/Integration Tests (`3.11`/`3.12`)**, **Acceptance Test & Anti-Hallucination Model Fuzzer**, and **Package + Launcher Check** on every push and PR targeting `develop` or `main`. Tagged releases (`v*` on `main`) publish verified `CoachPorygonVGC-windows.zip` and `CoachPorygonVGC-linux-macos.tar.gz` bundles via [`.github/workflows/release.yml`](.github/workflows/release.yml).

---

## 5. Community Special Thanks, License & Third-Party Credits

### Special Thanks to the Community 💚
Special thanks to the **Pokémmunity MÉXICO** and **PokéMex** group chats for their constant support, real-match testing, and feedback that shaped Coach Porygon VGC's features and UX.

### Fan-Made Non-Commercial Project & Intellectual Property Disclaimer
**Coach Porygon VGC** is a **100% fan-made, strictly non-commercial** project created by fans for fans and **will never be monetized** (no ads, no paywalls, no subscriptions, no sponsorships).

> **Trademark & Copyright Notice:** Pokémon, Pokémon Champions, and all Pokémon names, forms, moves, abilities, items, and sprites are trademarks and copyrights of **© Nintendo, Creatures Inc., GAME FREAK inc., and The Pokémon Company**. This project is **not affiliated with, endorsed by, or sponsored by** Nintendo, Creatures Inc., GAME FREAK inc., or The Pokémon Company.

### Source Code License
Original Coach Porygon VGC source code is licensed under the **GNU Affero General Public License v3.0 (AGPLv3)** — see [`LICENSE`](LICENSE). Third-party software, community datasets, and official Pokémon trademarks/sprites are explicitly excluded from the AGPLv3 grant and remain the property of their respective owners.

### Third-Party Vendor, Asset & Data Credits
Full license texts and attributions live in **[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)**:

| Component | Credit / Source | License |
| :--- | :--- | :--- |
| **Pokémon Sprites, Items, Mega Stones & Reg M-C / M-D Catalogs** | **[Pokéos](https://www.pokeos.com/)** | Official Pokémon assets © Nintendo / Creatures Inc. / GAME FREAK inc. / The Pokémon Company |
| **Champions Damage Calculator (`@smogon/calc` v0.12.0)** | **[Smogon `damage-calc`](https://github.com/smogon/damage-calc)** (Honko & contributors) | MIT |
| **Replay Player (`replay-embed.js`) & Champions Mod Data** | **[Pokémon Showdown](https://github.com/smogon/pokemon-showdown)** (Guangcong Luo / Zarel & contributors) | MIT |
| **Regional Tournament Standings & Meta Usage** | **[MunchStats](https://www.munchstats.com/)** | Community tournament dataset |
| **Core Compute & Storage Stack** | **PyTorch** (BSD-3), **NumPy** (BSD-3), **SciPy / HiGHS** (BSD-3 / MIT), **DuckDB** (MIT), **MiniRacer / V8** (ISC / BSD-3) | Respective OSI licenses |

*Rights-holder removal requests: contact `esquedevil94@gmail.com`.*
