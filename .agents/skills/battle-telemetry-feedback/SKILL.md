---
name: battle-telemetry-feedback
description: >-
  Use this skill when the user provides a Pokémon Showdown battle log or replay from practice or tournament play.
  Executes turn-by-turn telemetry extraction to CSV and DuckDB, runs game-theoretic turn post-mortems, and populates
  concise tactical comments into the telemetry suite to track player improvement.
---

# Battle Telemetry & Tactical Feedback Runbook

This skill automates the full post-match coaching pipeline for Pokémon Champions (Regulation M-C & M-D):
1. Running the Bo1/Bo3 OTS & Closed-Sheet 66-SP Tensor Core CLI (`scripts/coach_bo3.py`) or Replay Coach Studio (`apps/replay_coach/`) to extract turn-by-turn telemetry into `data/telemetry/<team>/battles_telemetry.csv`, solve exact opponent 66-SP bounds, and evaluate Nash equilibrium lines, regret, and downside risk ($CVaR_{0.10}$).
2. Injecting concise 1–2 sentence coaching comments (`<= 45 words`) with standardized tags into the CSV's `comment` column (and DuckDB `telemetry_turns`):
   - `[LEAD_EVAL]`: Turn 1 bring assessment against opponent's preview.
   - `[MEGA_DECISION]`: Timing and species selection for Mega Evolution (Priority +5.5).
   - `[SPEED_INITIATIVE]`: Weather speed doubling, Tailwind, Unburden, or Trick Room control.
   - `[ITEM_TRIGGER]`: White Herb, Focus Sash, Sitrus Berry, or Leftovers activation.
   - `[WEATHER_TERRAIN]`: Sun vs. Rain control, Electric/Psychic/Grassy/Misty Terrain deployment.
   - `[VARIANCE_AUDIT]`: Distinguishing cartridge RNG (crits, flinches, low damage rolls) from misplays.
   - `[NASH_REGRET]`: Regret calculation on lines deviating from the risk-resilient Nash equilibrium.
3. Delivering an executive post-mortem to the player with concrete tournament takeaways.

---

## Step-by-Step Execution Workflow

### Step 1: Run Bo1/Bo3 66-SP & Tensor Core Audit + Telemetry CSV Export
Run the headless coaching CLI against 1 to 3 Showdown replays (supports both OTS replays with `|showteam|` and Closed-Sheet Bo1 ladder replays without `|showteam|`, or pass `--opp-ots <file>` when scouting sheets are external):

```bash
PYTHONPATH=src:. python3 scripts/coach_bo3.py \
    --team data/teams/<team>.txt \
    --replays path/to/g1.html [path/to/g2.html path/to/g3.html] \
    --rng-samples 128 \
    --lang en \
    --style vgc \
    --export-csv <team>
```

*(Pass `--two-ply` to enable Selective 2-Ply Lookahead on the Strict-IEDS core, or `--no-sim` to only solve and print the opponent's clamped 66-SP bounds.)*

---

### Step 2: Populate Concise Tactical Comments into Telemetry CSV
Either run the local Ollama / witness-fallback commentator across `data/telemetry/<team>/battles_telemetry.csv`:

```bash
PYTHONPATH=src:. python3 scripts/comment_telemetry_llm.py \
    --csv data/telemetry/<team>/battles_telemetry.csv \
    --lang en \
    --style vgc \
    --regulation reg_md
```

Or populate curated comments programmatically via `engine.telemetry.batch_update_comments`:

```python
from engine.telemetry import batch_update_comments

comments = {
    1: "[LEAD_EVAL] Fake Out stopped Tailwind setup; clean tempo lead vs Whimsicott + Charizard-Mega-Y.",
    2: "[VARIANCE_AUDIT] Opponent landed a 4.17% crit through Light Screen — sound line, pure variance.",
    3: "[MEGA_DECISION] Mega Charizard Y flipped Rain to Sun and locked the Weather Ball KO.",
    4: "[ITEM_TRIGGER] White Herb cleared Intimidate and activated Sneasler's Unburden immediately.",
}

batch_update_comments(
    csv_path="data/telemetry/<team>/battles_telemetry.csv",
    match_id="<match_id>",
    comments_by_turn=comments,
)
```

---

### Step 3: Deliver the Coach Post-Mortem in Chat
Present a clean, high-impact summary to the user:
1. **Match Result & Key Turning Point:** The single turn where game equity was won or lost.
2. **Variance vs. Decision Audit:** Did the game come down to bad luck or a tactical leak?
3. **Turn-by-Turn Formatting Mandate:** Always format turn-by-turn match audits and telemetry breakdowns using **native GitHub Flavored Markdown (GFM) tables** (`| Turn | Board State | Actions Executed | Tactical & Process Audit |`) with responsive cell-wrapping, or vertical Turn Cards. **Strictly never use fixed-width ASCII / Unicode box-drawing tables (`┌─┬─┐`) inside code blocks**, which wrap onto subsequent lines and break horizontal alignment on narrow or responsive client windows.
4. **Actionable Next Training Step:** Point the player to drill the rival core in **Lead Lab (`90×90`)** or review recurring phase leaks in **Session Analytics**.
