# Coach Porygon VGC — Local Data Storage Contract

## Scope

This repository is a **single-user local application**. The application has two
storage concerns that intentionally remain separate:

1. **Reference data** — mechanics and tournament data loaded into an in-memory
   DuckDB registry. These files are shipped with the application and are not
   treated as user-owned data.
2. **User data** — teams, Bo3 replay sessions, turn analyses, and Lead Lab
   results stored in the persistent local DuckDB database.

Player names and rival nicknames are retained in local replay data. This is
not a claim that public replay availability makes all downstream use lawful;
it means the local app deliberately preserves names rather than anonymizing
people behind Showdown identities. Exports should make clear that replay files
can contain identifying nicknames.

## User-data database

The default persistent database is:

```text
data/replay_coach_ots.duckdb
```

The path must eventually be resolved through an explicit, configurable
application data directory. It must not depend implicitly on the process's
working directory. The database and the files around it are user-owned data
and must never be committed or included in release archives.

The persistent database currently contains:

| Table | Purpose |
|---|---|
| `ots_rosters` | Saved own/rival teams, 66-SP pastes, and roster metadata |
| `lead_lab_runs` | Latest Lead Lab matrix/result for a matchup/configuration identity |
| `lead_lab_deep_audits` | Cached deep Turn-1 audits attached to Lead Lab matchups |
| `dismissed_seed_rosters` | Seed-roster deletion state |

## Bo3 session contract

A Bo3/Bo1 session is one user-created analysis bundle. It is identified by a
stable `bo3_id`. The session includes:

- Both or all participant names exactly as parsed from the replay
- A declared `my_player_name` and resolved POV side
- The ordered list of uploaded games
- Original replay HTML/log text and original filename for every game
- Parsed turn metadata
- Saved team/OTS selections used for the analysis
- The engine/rules version and calculation settings used per turn

The saved turn identity is:

```text
(bo3_id, game_number, turn_number)
```

For exports or APIs, this stable identity is rendered as:

```text
bo3_<bo3-id>:G<game-number>:T<turn-number>
```

Game numbers remain the Showdown wire/game number when it is available. For a
missing or ambiguous Game number, the importer may use the chronological bundle
position as a fallback and must retain that fallback in the parsed record.

The original replay log is source data. An analysis result is derived data.
Reanalyzing the original replay with a newer engine must not overwrite the
original replay or silently replace the saved turn record.

## Lead Lab latest-result contract

There is one latest full result for a stable:

```text
(team 1 paste, team 2 paste, preset/configuration, engine/rules version)
```

identity. A newly completed run for the same identity replaces the previous
matching result transactionally. The replacement does not prove that the engine
produced a better result; it only means the newer completed run is now the latest
for that identity.

A result stores provenance including:

- Team paste signatures
- Team display names
- Preset and full solver configuration
- Engine/rules version
- Monte Carlo sample count where relevant
- Completion timestamp
- Full matrix/payload and elapsed-time metadata

Deep audits are children of a Lead Lab result. Their cache identity must include
at least:

```text
(matchup identity, first-mode key, second-mode key,
 engine/rules version, Monte Carlo sample count)
```

This prevents a cache entry produced with `K=16` from satisfying a `K=128`
request merely because the Pokémon and engine version match.

## Team vault contract

Teams are user-owned records. Saving or deleting a team must not affect replay
or Lead Lab result history unless the user explicitly deletes the dependent
record. Team paste text is canonicalized for identity purposes, but the original
user-entered paste remains available for display/export.

## Telemetry contract

Battle telemetry stays local and remains spreadsheet-friendly.

- **CSV is the primary export format** for one match or a team telemetry folder.
- **JSONL is an optional structured export** for imports, scripts, and tools that
  need nested or typed records.
- CSV/JSONL exports must not replace each other as a second source of truth.
  The persistent database/portable bundle is the canonical storage contract.

## Import/export contract

Portable imports and exports use a versioned bundle, not raw DuckDB internals.
The first bundle format should contain:

```text
manifest.json
teams.jsonl
bo3_sessions.jsonl
bo3/<bo3_id>/<game_number>.<original-extension>
bo3/<bo3_id>/analysis.jsonl
lead_lab.jsonl
deep_audits.jsonl
telemetry/<team>/<team>.csv
```

For an import:

1. Parse and validate the manifest and every referenced file first.
2. Validate the original replay files and every record that refers to them.
3. Detect conflicts by stable record identity.
4. Present the user with **Replace**, **Keep existing**, or **Cancel** per conflict.
5. Apply accepted changes in a database transaction.
6. If validation or a transaction fails, do not partially alter user data.

The bundle format must remain independent of DuckDB table names and column layout.

## Player identity contract

The app must make the user's player name explicit for a Bo3/Bo1 upload. The
front-end should require enough evidence to resolve one side consistently:

- `my_player_name` is declared before launch
- Every uploaded game is checked for an exact or unambiguous match
- Wire side is resolved separately for each game
- Ambiguous or missing nicknames produce structured validation errors
- A failed preview/load must preserve the uploaded replay texts and prior valid
  team selections

The app does not anonymize player names locally. Original replay exports contain
both nicknames. Export UI should state this clearly.

## Migration and backup policy

Before changing the persistent database schema:

1. Characterize current behavior with tests and copied legacy databases.
2. Back up the existing database in the user data directory.
3. Apply only a numbered migration ledger; do not embed one-off schema changes
   in unrelated application methods.
4. If a migration is not safely reversible, require the backup and preserve the
   original database until the migration reports success.
5. Never delete user records merely because a schema gained a new column.

## Deletion contract

Deletion is explicit and scoped:

- Deleting a team removes the team record, subject to UI confirmation.
- Deleting a Bo3 session removes original replay logs and derived turn analyses
  for that session.
- Deleting a Lead Lab result removes its latest matrix and associated deep
  audits; export the result first if the user wants a history copy.
- Deleting user data must update only records owned by that session/result.

## Non-goals for the first milestone

The first milestone does not change runtime schema or HTTP behavior. It does
not add import/export routes or Bo3 persistence. It establishes the expected
contract and characterization tests needed before implementation.

## Repository exclusions

The following remain private/user data and must not be committed or included
automatically in repository release bundles:

- `.duckdb` files
- Replay HTML/log inputs
- Saved team pastes that identify a real player
- Telemetry folders and CSV/JSONL user records
- Export bundles and import staging directories
- Automatic backups outside explicit export directories

Use `.gitignore` for runtime output and test temporary directories, while
keeping representative synthetic fixtures under `tests/fixtures/` when needed.
