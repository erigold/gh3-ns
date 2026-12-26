# GH3-NS — Phase 7: Standalone Achievements Metadata Integration (`names.toml`)

## 1. Summary & Reproducible Build

- **Repository / Worktree**: `gh3-ns-p7-achievements` (isolated worktree; dirty main checkout preserved untouched)
- **Branch**: `feature/achievements-integration`
- **Base Commit**: `30fb6b21f8616deb915cf423dd9017845bb0b417` (Candidate A+B: Save Language Compatibility + Independent Motion Controls; Motion Strumming excluded)
- **Reproducible Switch NRO**: `out/builds/run1/p7-achievements/gh3-p7-achievements.nro`
- **Size**: `65,816,630` bytes
- **SHA-256**: `47e6093d28967d78a88d12fc556ab1b6030db69a65afc0b03e17b1f596e40aff`
- **Determinism**: Double-build comparison `run1 == run2` bit-for-bit identical (`CONFIRMADO`).
- **SDK / Installer Impact**: Zero changes to `rexglue` SDK beyond Candidate A+B's 3 patches; zero changes to `gh3-ns-installer`; zero proprietary assets redistributed.

## 2. Architecture & Data Contract (`CONFIRMADO`)

### Design Choice: Local Runtime Export vs. Installer-Time Generation
Extracting metadata directly inside GH3-NS during `Gh3App::OnPostSetup()` (immediately after `LoadXexImage`, before the gameplay loop) is strictly simpler and cleaner than modifying `gh3-ns-installer`:
- Uses the user's own `default.xex` already mapped in memory by `runtime()->kernel_state()->title_xdbf()` (`rex::kernel::util::XdbfGameDataWrapper`).
- Requires **no** changes to `gh3-ns-installer` and **no** dependency on `gh3-ns-launcher` or `PortZone`.
- Automatically updates/repairs missing or corrupted `names.toml` on boot and skips writing (`written=false, unchanged=true`) when the on-disk file is already identical.
- Adds **zero** I/O during gameplay.

### Files Added / Modified
- `src/achievements_names.h`, `src/achievements_names.cpp`: XDBF reader & idempotent TOML writer (`gh3::achievements_names::SyncNames`).
- `src/gh3_app.h`: Single non-fatal call to `gh3::achievements_names::SyncNames(runtime())` in `OnPostSetup()`.
- `CMakeLists.txt`, `cmake/switch.cmake`: Build integration.
- `tests/test_achievements_names.cpp`: Host ASan+UBSan unit tests (escaping, CRLF trimming, idempotency, corrupt recovery, empty/invalid fallback).

### Output Contract (`<user_data_root>/achievements/names.toml`)
Compatible with [`guillermedev75/gh3-nx#1`](https://github.com/guillermedev75/gh3-nx/issues/1), `recomp-nx/fnxf_xiii` (`WriteNamesLocked`), and `JohnUzoka/portzone-nx` `v0.2.0` (`src/achievements.cpp`):

- **Location**: `<user_data_root>/achievements/names.toml` (beside rexglue's unlock progress file `<user_data_root>/achievements/415607F7.toml`).
- **Unlock Source of Truth**: ReXGlue's `415607F7.toml` remains the sole authority for unlock state and Windows `FILETIME` timestamps. `names.toml` stores static achievement metadata only.
- **Schema**:
  - Top-level: `title_id = "415607F7"`
  - Array of tables `[[achievements]]` (59 entries, `1,000G` total):
    - `id` (integer): Xbox 360 achievement ID (`6..68`, 59 total)
    - `gamerscore` (integer): Gamerscore value (`0..100`)
    - `flags` (integer): Raw Xbox 360 XDBF achievement flags (`9` = public `show_unachieved`, `1` = secret achievement: IDs `51`, `52`, `53`)
    - `label_<lang>`, `description_<lang>`, `locked_<lang>` for all 5 languages present in `default.xex`: `english`, `german`, `french`, `spanish`, `italian`.
  - Trailing `\r\n` found in original GH3 XDBF `unachieved_description` strings (IDs `21`, `30`, `32`) is trimmed before TOML escaping.
  - Real exported size on Nintendo Switch: **`57,740` bytes**, SHA-256 `00b768beb0b77bc63f06cc9e34bb531dbd7f908320d33a7abcc77160ac06a4dd`.

### Mandatory Standalone Independence (`CONFIRMADO`)
- Boots and runs with neither GH3-NS Launcher nor PortZone installed.
- Any I/O or XDBF error is caught and logged non-fatally; GH3-NS never aborts boot or interrupts gameplay.
- Corrupt `names.toml` (`CORRUPT{{{BROKEN`) is safely overwritten via `.tmp` + rename on boot without affecting `415607F7.toml`.

## 3. Verification Evidence

### Host Unit Tests (ASan + UBSan) (`CONFIRMADO`)
Compiled with `clang++ -std=c++20 -Wall -Wextra -Werror -fsanitize=address,undefined` (`tests/test_achievements_names.cpp`):
- TOML escaping, trailing CR/LF trimming, multi-language generation, atomic `.tmp` + rename, idempotent unchanged skip, corrupt-file repair, and read-only failure resilience: **PASS**.

### Physical Nintendo Switch Standalone & Real Gameplay Unlock (`CONFIRMADO`)
Tested exclusively in isolated directories (`/switch/p7-iso/`, `/switch/p7-unlock/`) without touching `/switch/gh3-nx/`:
1. **Boot 1 (Fresh Profile, No Launcher / No PortZone)**:
   - Log: `achievements_names: 59 achievement(s), 5 language(s) (written=true, unchanged=false, 44.15 ms)`
   - Exported `names.toml`: `57,740` bytes (`SHA-256: 00b768beb0b77bc63f06cc9e34bb531dbd7f908320d33a7abcc77160ac06a4dd`).
2. **Boot 2 (Corrupt `names.toml` Recovery)**:
   - Replaced `names.toml` with `CORRUPT{{{BROKEN`.
   - GH3 booted cleanly to main menu and repaired `names.toml` byte-for-byte identical to Boot 1 (`written=true, unchanged=false, 58.41 ms`).
3. **Boot 3 (Idempotent Cached Boot)**:
   - Log: `achievements_names: 59 achievement(s), 5 language(s) (written=false, unchanged=true, 17.35 ms)` — zero write when already up to date.
4. **Real Gameplay Unlock & Reboot Persistence**:
   - On isolated fresh profile `u_fresh`, played Quickplay *Talk Dirty to Me* to 10 genuine `SONG FAILED` screens (`10/10` confirmed via OCR).
   - ReXGlue legitimately unlocked Secret Achievement **ID 53 (`Blowin' It`, `5G`, `flags=1`)** and wrote `u_fresh/achievements/415607F7.toml`:
     ```toml
     # Achievement unlock state - managed by ReXGlue runtime

     [unlocked.53]
     filetime = 134428000662508419
     ```
   - Rebooted GH3-NS (Boot 2) and confirmed `415607F7.toml` remained byte-for-byte identical with `[unlocked.53]` preserved.

## 4. Controlled Performance Comparison (`CONFIRMADO`)

Identical conditions on physical Switch (`192.168.1.43`): *Slow Ride* (Easy), stock handheld clocks (`1020.0 / 460.8 / 1331.2 MHz`), 720p handheld, identical stock `gh3.toml`, identical warm shader cache (`/switch/p41-a1/cache`), `GH3SWAP1` 20s steady-state capture + UDP audio probe:

| Run | Build / SHA-256 (prefix) | Boot-to-Menu | `achievements_names` | Fresh FPS | Mean (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Audio Invalid |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| `cand-ab-warm` | Candidate A+B (`dc79da7a`) | `45.242 s` | N/A | `30.000` | `33.333` | `33.331` | `33.430` | `33.583` | `0` |
| `p7-ach-warm-first` | Phase 7 (`47e6093d`, `written=true`) | `43.391 s` | `59.01 ms` | `29.799` | `33.558` | `33.335` | `33.509` | `33.752` | `0` |
| `p7-ach-warm-cached` | Phase 7 (`47e6093d`, `unchanged=true`) | `45.854 s` | `25.83 ms` | `29.950` | `33.389` | `33.334` | `33.529` | `33.678` | `0` |

- Startup cost is `~44–59 ms` on first write and `~17–26 ms` on cached boots.
- Steady-state gameplay frametime delta vs. Candidate A+B (cached boot): `Δp50 = +0.003 ms`, `Δp95 = +0.099 ms`, `Δp99 = +0.095 ms` (within run-to-run variance; zero runtime I/O during gameplay).
- `combined4` remains the mandatory gate prior to any public release (`PENDIENTE`).

## 5. Community Compatibility & Upstream Proposal

- **Original Request**: [`guillermedev75/gh3-nx#1`](https://github.com/guillermedev75/gh3-nx/issues/1) (*"names.toml for achievement names in PortZone"*, opened `2026-12-03` by `JohnUzoka`).
- **Format Compatibility (`CONFIRMADO` — PASS)**: Unmodified `JohnUzoka/portzone-nx` `v0.2.0` `src/achievements.cpp` compiled with ASan/UBSan parsed our real Switch-exported `names.toml` + real `415607F7.toml` cleanly across all 5 languages (`en-US`, `de`, `fr`, `es`, `it`): `named=true`, `59` achievements, `3` unlocked (`Perfectionist`, `Silver Streaker`, `Bronze Streaker`), `25G / 1000G`, with locked secret descriptions kept empty.
- **Live PortZone Switch Blocker (`CONFIRMADO` — BLOCKED externally)**: Official `portzone.nro` `v0.2.0` (`SHA-256: 7ebdd2de8cddc3241545477900f1919cdafa00c317fc3d73b26b077dfde90312`) lists `gh3-nx` under `Manual` because upstream `portzone-nx/store/manifests.json["manifests"]["gh3-nx"]` is `null` (no `portzone.json` manifest published yet). Consequently, PortZone's `portFolders()` cannot locate `sdmc:/switch/gh3-nx/` automatically without an upstream `portzone.json` manifest or a PortZone-managed `InstallRecord`.
- **Brief Upstream Contribution Proposal (Not Submitted)**:
  - Add `src/achievements_names.{h,cpp}` and invoke `gh3::achievements_names::SyncNames(runtime())` once in `Gh3App::OnPostSetup()` to export `<user_data_root>/achievements/names.toml` from `default.xex` XDBF using ReXGlue's existing `XdbfGameDataWrapper`.
  - Pair with a minimal `portzone.json` manifest (if `guillermedev75/gh3-nx` opts in) pointing `binary` to `sdmc:/switch/gh3-nx/gh3-nx.nro` so PortZone discovers `<user_data_root>/achievements/{names.toml,415607F7.toml}` automatically.

## 6. Acceptance Criteria (GH3-NS)

| Criterion | Status | Classification | Evidence |
|---|---|---|---|
| `BUILD PASS` | PASS | CONFIRMADO | Deterministic Switch NRO (`run1 == run2`, `47e6093d...`) |
| `HOST TEST PASS` | PASS | CONFIRMADO | `test_achievements_names` ASan+UBSan PASS |
| `HARDWARE PASS` | PASS | CONFIRMADO | Physical Switch `192.168.1.43` Boots 1–3 + perf + gameplay |
| `ACHIEVEMENT METADATA PASS` | PASS | CONFIRMADO | `57,740 B` `names.toml`, 59 achievements, 5 languages, 1000G |
| `ACHIEVEMENT ID MAPPING PASS` | PASS | CONFIRMADO | Real IDs `46`/`36`/`35` + fresh ID `53` mapped accurately |
| `REXGLUE PROGRESS PASS` | PASS | CONFIRMADO | `415607F7.toml` untouched by export; sole unlock source of truth |
| `REAL ACHIEVEMENT UNLOCK PASS` | PASS | CONFIRMADO | 10 real fails -> `[unlocked.53]` (`Blowin' It`, 5G) persisted across reboot |
| `STANDALONE GAME PASS` | PASS | CONFIRMADO | Ran without Launcher or PortZone; auto-repaired corrupt `names.toml` |
| `GAMEPLAY REGRESSION PASS` | PASS | CONFIRMADO | `29.950 FPS`, `p95=33.529 ms`, `0` invalid audio vs `30.000 FPS` A+B |
| `INTEGRITY PASS` | PASS | CONFIRMADO | 78/78 protected SHA-256 files unchanged (`changes: []`) |
