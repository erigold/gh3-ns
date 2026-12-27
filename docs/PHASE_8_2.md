# GH3-NS — Phase 8.2: Controller Settings & Motion Sensitivity

**Verdict:** **GO** (approved for Phase 9 consolidation; `Combined4` remains a mandatory pre-publication gate in Phase 9).

**Date:** 2026-12-27  
**Base Candidates (preserved untouched):**
- GH3-NS base commit: `b1d59e454f9303730ab07a8faef86c985dac76f4` (`feature/shader-cache-preparation`)
- GH3-NS Launcher base commit: `365c59d1b02061e4e4b9a0f33216ab084104c7bc` (`feature/backup-restore`)

**Isolated Experimental Worktrees & Branches:**
- GH3-NS worktree: `gh3-ns-controller-sensitivity` — branch `feature/controller-motion-sensitivity`
- Launcher worktree: `gh3-ns-launcher-controller-sensitivity` — branch `feature/controller-motion-sensitivity` (commit `b19d94c1fe4b8e3fb08f43ebb84011c156871527`)

---

## 1. Objective & Scope Guardrails

Phase 8.2 makes the **existing** GH3-NS control modalities selectable and exposes independent **Whammy Sensitivity** and **Star Power Sensitivity** controls via `gh3.toml` and **GH3-NS Launcher**, without introducing new strumming mechanisms or altering the renderer, shader pipeline, audio mixer, or existing button mappings.

Strictly upheld constraints:
- **No Motion Strumming via accelerometer/gyroscope** (`feature/motion-strumming-research` not merged; `StrummingMode::JoyConMotion` remains blocked).
- **No strumming sensitivity** added.
- **No button mapping changes** in either modality.
- **Controller** remains the default control mode (`input_guitar_alt = false`).
- **No modifications** to renderer, shaders, SPIR-V/pipeline caches, Installer, PortZone, original port, or `/switch/gh3-nx/` (78/78 protected files verified unchanged).
- **No push, publish, or merge to `main`**.

---

## 2. Inventory of Existing Capabilities & Verified Button Mappings

Audited directly in `patches/rexglue-local/0005`–`0019` and `sdk/include/rex/input/guitar_alt.h`, `guitar_motion.h`, `switch/guitar_motion_sensor.h`, `sdk/src/input/input_system.cpp`, and `sdk/src/input/switch/switch_input_driver.cpp`:

| Capability | Existing CVar | Type | Default | Exact Behavior |
|---|---|---|---|---|
| **Control Mode** | `input_guitar_alt` | `bool` | `false` | `false` = **Controller** (traditional Xbox gamepad, default). `true` = **Guitar / Strumming** (`XINPUT_DEVSUBTYPE_GUITAR = 0x07` on `user 0`, existing button strumming). |
| **Physical Motion Master** | `input_guitar_motion_physical` | `bool` | `false` | Enables Switch SixAxis motion worker when `input_guitar_alt = true`. Ignored in Controller mode or if conflicting synthetic providers are set. |
| **Motion Whammy Channel** | `input_guitar_motion_physical_whammy` | `bool` | `true` | Independent enable for detached Joy-Con R motion Whammy (`GuitarMotionAxis::kY`, inverted). Right-stick RX Whammy fallback always remains active. |
| **Motion Star Power Channel** | `input_guitar_motion_physical_star_power` | `bool` | `true` | Independent enable for detached Joy-Con L motion Star Power tilt (`GuitarMotionAxis::kX`, inverted, sensor fusion enabled). Minus (`Back`) fallback always remains active. |
| **Star Power Base Angle** | `input_guitar_motion_physical_star_power_deg` | `double` | `25.0` | Base physical lift threshold (degrees) for Star Power activation (`10.0..90.0`). |
| **Whammy Base Deadzone** | `input_guitar_motion_whammy_dead_deg` | `double` | `10.0` | Base physical deadzone (degrees) for Whammy rest stability (`0.0..30.0`). |
| **Whammy Base Full Angle** | `input_guitar_motion_physical_whammy_full_deg` | `double` | `30.0` | Base physical full-travel angle (degrees) for 100% Whammy (`20.0..90.0`). |

### Verified Existing Button Mappings (Preserved 100% Unchanged)
- **Controller Mode (`input_guitar_alt = false`, default):** Standard Xbox 360 gamepad mapping via `SwitchInputDriver` (`input_xbox_layout = false` by letter: A/B/X/Y, L/ZL/R/ZR, D-Pad, sticks, Plus/Minus). Motion sensors are completely inactive.
- **Guitar / Strumming Mode (`input_guitar_alt = true`, `kGuitarAltButtons = 0xF13F`):**
  - **Frets:** `A` (Green), `B` (Red), `Y` (Yellow), `X` (Blue), `L` (Orange)
  - **Strum / Menu Nav:** `D-Pad Down` / `D-Pad Up` (plus `D-Pad Left`/`Right`)
  - **Menu / Pause:** `Plus` (`Start`)
  - **Star Power (button fallback):** `Minus` (`Back`)
  - **Whammy (stick fallback):** Right Stick X (`thumb_rx` merged via `std::max(stick_rx, motion.whammy)` into `GuitarAltWhammy`)

Reusing `input_guitar_alt` directly avoids introducing any redundant CVar for modality selection.

---

## 3. Justified Motion Sensitivity Design & Safe Ranges

All sensitivity math lives strictly inside GH3-NS (`include/rex/input/guitar_motion.h` and `src/input/input_system.cpp`). The Launcher owns **zero** sensor or angle logic.

### New CVars (`kInitOnly`, `double`, range `[0.5, 2.0]`, default `1.0`)
- `input_guitar_motion_whammy_sensitivity` (default `1.0`)
- `input_guitar_motion_star_power_sensitivity` (default `1.0`)

### Sanitization & Invalid-Config Handling (`SanitizeGuitarMotionSensitivity`)
- Missing property in `gh3.toml` → `1.0` (exact historical baseline).
- Non-finite (`NaN`, `±Inf`) or `<= 0.0` → falls back to `1.0` with warning log.
- `< 0.50` → clamped to `0.50`; `> 2.00` → clamped to `2.00` (with warning log).
- Wrong TOML type (e.g. string) → rejected safely by TOML loader/Launcher without corrupting configuration.

### Piecewise-Linear Threshold Scaling (Exact Baseline at `1.00`, Safe Rest Floor at `2.00`)

Higher sensitivity lowers the required gesture angle while maintaining safe rest-stability floors above natural detached-grip settle (`~12°` on Joy-Con L, `~6–7°` wrist jitter on Joy-Con R):

| Sensitivity | UI Label | Star Power Trigger (`base = 25.0°`) | Star Power Neutral / Hysteresis | Whammy Deadzone (`base = 10.0°`) | Whammy Full (`base = 30.0°`) |
|---:|---|---:|---:|---:|---:|
| **`0.50`** | `50% (Low)` | **`40.0°`** | `15.0°` (`25.0°` margin) | **`12.0°`** | **`48.0°`** |
| **`0.60`** | `60% (Low)` | **`37.0°`** | `15.0°` (`22.0°` margin) | **`11.6°`** | **`44.4°`** |
| **`1.00`** | **`100% (Default)`** | **`25.0°`** *(exact baseline)* | `15.0°` (`10.0°` margin) | **`10.0°`** *(exact baseline)* | **`30.0°`** *(exact baseline)* |
| **`1.50`** | `150% (High)` | **`21.0°`** | `15.0°` (`6.0°` margin) | **`8.75°`** | **`24.0°`** |
| **`1.60`** | `160% (High)` | **`20.2°`** | `15.0°` (`5.2°` margin) | **`8.5°`** | **`22.8°`** |
| **`2.00`** | `200% (Max)` | **`17.0°`** | `12.0°` (`5.0°` margin) | **`7.5°`** *(safe rest floor)* | **`18.0°`** |

Formulas (`include/rex/input/guitar_motion.h`):
- **Star Power (`ApplyStarPowerSensitivity`):**
  - `s < 1.0`: `base + (1.0 - s) * 2.0 * 15.0` (`0.5 -> +15°` → `40.0°`)
  - `s >= 1.0`: `base - (s - 1.0) * 8.0` (`2.0 -> -8°` → `17.0°`, clamped to `[17.0°, 90.0°]`)
  - Neutral zone automatically respects `min(15.0°, star_power_deg - 5.0°)` so hysteresis is always `>= 5.0°`.
- **Whammy (`ApplyWhammySensitivity`):**
  - `s < 1.0`: `dead = base_dead + (1.0 - s) * 2.0 * 2.0` (`12.0°` at `0.5`), `full = base_full + (1.0 - s) * 2.0 * 18.0` (`48.0°` at `0.5`)
  - `s >= 1.0`: `dead = max(7.5°, base_dead - (s - 1.0) * 2.5)` (`7.5°` at `2.0`), `full = max(dead + 8.0°, base_full - (s - 1.0) * 12.0)` (`18.0°` at `2.0`)

---

## 4. Definitive `gh3.toml` Configuration & Backward Compatibility

Documented in [`switch/gh3.toml`](../switch/gh3.toml):

```toml
# Control Mode & Detached Joy-Con Motion (Phase 8.2). Restart GH3 after changing settings.
# - Control Mode:
#     input_guitar_alt = false  -> Controller (default traditional gamepad mode)
#     input_guitar_alt = true   -> Guitar / Strumming (D-Pad Down/Up strum + A/B/Y/X/L frets)
# - Independent Joy-Con motion (requires input_guitar_alt = true and input_guitar_motion_physical = true):
#     input_guitar_motion_physical_whammy = true|false
#     input_guitar_motion_physical_star_power = true|false
# - Motion sensitivity multipliers (float, range 0.50 .. 2.00, default 1.00; higher = easier activation):
#     input_guitar_motion_whammy_sensitivity = 1.00
#     input_guitar_motion_star_power_sensitivity = 1.00
# input_guitar_alt = false
# input_guitar_motion_physical = false
# input_guitar_motion_physical_whammy = true
# input_guitar_motion_physical_star_power = true
input_guitar_motion_whammy_sensitivity = 1.0
input_guitar_motion_star_power_sensitivity = 1.0
input_guitar_motion_physical_star_power_deg = 25.0
input_guitar_motion_physical_whammy_full_deg = 30.0
```

**Backward Compatibility:**
- Legacy `gh3.toml` files without `input_guitar_motion_whammy_sensitivity` or `input_guitar_motion_star_power_sensitivity` default to `1.0`, reproducing the exact previously approved thresholds (`25.0°`, `10.0°..30.0°`).
- Legacy `gh3.toml` files without `input_guitar_alt` default to **Controller** mode (`false`).
- Unknown user keys, comments, inline comments, CRLF line endings, and `[sections]` are preserved untouched by the Launcher's transactional TOML patcher.

---

## 5. Minimal Changes Implemented

### A. GH3-NS (`feature/controller-motion-sensitivity`)
- [`patches/rexglue-local/0020-xinput-guitar-motion-sensitivity.patch`](../patches/rexglue-local/0020-xinput-guitar-motion-sensitivity.patch) + [`patches/rexglue-local/series`](../patches/rexglue-local/series):
  - `include/rex/input/guitar_motion.h`: added `kGuitarMotionSensitivityMin/Default/Max`, `SanitizeGuitarMotionSensitivity`, `ApplyStarPowerSensitivity`, and `ApplyWhammySensitivity`.
  - `src/input/input_system.cpp`: added `input_guitar_motion_whammy_sensitivity` and `input_guitar_motion_star_power_sensitivity` CVars (`double`, `range(0.5, 2.0)`, `kInitOnly`), sanitized and applied them to `GuitarMotionOptions` / `SyntheticDualGuitarMotion`, and logged effective thresholds on startup.
  - `src/input/switch/switch_input_driver.cpp`: fixed physical Joy-Con disconnect/reconnect recovery (`Channel::Close(bool keep_rest = false)`): physical disconnects (`!present` or `source != requested`) now call `Close(false)` so the reconnected Joy-Con cleanly re-learns its new neutral grip after 250 ms quiet hold instead of rejecting samples forever against a stale pre-disconnect `rest_deg`; transient wireless packet drops (`sample stream stopped`) retain `Close(true)`.
- [`switch/gh3.toml`](../switch/gh3.toml): documented Control Mode, independent motion flags, and sensitivity multipliers/ranges with Controller default preserved.
- [`tests/test_joycon_motion_sensitivity.py`](../tests/test_joycon_motion_sensitivity.py) + [`tests/test_switch_perf_config.py`](../tests/test_switch_perf_config.py): added comprehensive host unit/regression tests.

### B. GH3-NS Launcher (`feature/controller-motion-sensitivity`, commit `b19d94c1fe4b8e3fb08f43ebb84011c156871527`)
- `src/install/manifest.hpp`: added `bool motionSensitivity = false;` to `BuildCapabilities`, registered `0.5.0-p82-controls` (`a30e6348...`, `{true, false, true, true}`) and `0.5.0-p81-cache-prep` (`15fb8e5b...`, `{true, false, true, false}`).
- `src/install/manager.hpp`, `src/install/manager.cpp`: added optional `DiscoveryConfig::nroOverride` so isolated `--nro=` verification hashes and reports the exact target executable's capabilities without affecting standard installations.
- `src/settings/manager.hpp`, `src/settings/manager.cpp`: added `ControlMode { Controller, GuitarStrumming }`, `whammySensitivityPct` & `starPowerSensitivityPct` (`50%..200%`, `10%` steps, default `100%`), clamping on load (`hadClampedSensitivity`), capability gating (`caps.motionSensitivity`), validation (`Controller` + motion ON rejected; out-of-range rejected; motion strumming remains blocked), and transactional TOML patching preserving unknown keys & comments.
- `src/ui/navigation.hpp`, `src/ui/view.hpp`, `src/ui/view.cpp`, `src/platform/switch/main.cpp`: expanded Settings Manager to 6 setting rows (`Control Mode`, `Motion Whammy`, `Whammy Sensitivity`, `Motion Star Power`, `Star Power Sensitivity`, `Game Language`) + 5 action buttons (`Apply`, `Reset Sens.`, `Discard`, `Restore Previous`, `Back`), reusing existing backup/rollback/SHA-256 verification.
- `resources/i18n/en.json`, `tools/catalog.py`: added all English catalog keys (`<= 76` chars, zero `{...}`).
- `tests/settings.cpp`, `tests/navigation.cpp`, `tests/install.cpp`, `tools/preview.cpp`: updated and expanded host tests and Settings UI previews.

---

## 6. Host Test Verification

### GH3-NS Host Suite (`pytest`, 13/13 PASS in `2.26 s`)
- `tests/test_joycon_motion_sensitivity.py` — **2/2 PASS**:
  - Control modes preserved (`UseGuitarAlt`, `kGuitarAltButtons`, `GuitarAltCapabilities`).
  - Sanitization of defaults, `< 0.5`, `> 2.0`, `0.0`, negative, `NaN`, `±Inf`.
  - Strict monotonicity & exact `1.0` baseline for Star Power (`40.0° / 25.0° / 21.0° / 17.0°`) and Whammy (`12..48° / 10..30° / 8.75..24° / 7.5..18°`).
  - Rest stability at max `2.00` (6° jitter produces zero triggers), simultaneous Whammy + Star Power + button strumming + stick fallback, and Joy-Con R physical reconnect regression (`136° -> Reset(false) -> 180°` re-calibrates quietly and modulates Whammy).
- `tests/test_joycon_independent_motion.py`, `tests/test_joycon_dual_motion.py`, `tests/test_switch_perf_config.py`, `tests/test_spirv_cache.py`, `tests/test_async_gate.py`, `tests/test_save_language_compat.py` — **11/11 PASS**.

### GH3-NS Launcher Host Suite (`ctest` with ASan + UBSan, 11/11 PASS in `4.79 s`)
- `lifecycle`, `host_smoke`, `resources_and_binary`, `navigation`, `installation_manager`, `settings_manager`, `custom_songs`, `update_manager`, `achievements_viewer`, `render`, `backup_restore` — **11/11 PASS**.
- Verified Controller default, Guitar Strumming buttons-only, independent motion combinations, sensitivity stepping/bounds/clamping/reset, capability gating (`0.5.0-69d4437` & `0.5.0-p81-cache-prep` vs `0.5.0-p82-controls`), invalid TOML type rejection, unknown key & comment preservation, Switch FAT32 `EEXIST` replace + rollback, and exact byte-for-byte `Restore Previous`.

---

## 7. Physical Nintendo Switch OLED Validation (720p Handheld, Stock Clocks)

All hardware tests ran in isolated `/switch/p82/` on physical Nintendo Switch OLED (`192.168.1.43`, 720p handheld, stock clocks `1020.0 / 460.8 / 1331.2 MHz`). `/switch/gh3-nx/` was never modified.

### A. GH3-NS Launcher Hardware Validation & Screenshots
Real Switch OLED captures stored in `out/p82/hw/launcher_shots/`:
- `02_launcher_status_verified.png` & `10_final_status_a30e6348.png`: verified **`0.5.0-p82-controls (manifest SHA-256)`**, `READY`, `Valid NRO (SHA-256 matched) - 62.8 MiB`.
- `03_settings_controller_default.png`: default `< Controller >`, `Off (Guitar mode)`, `< 100% (Default) >`, `< English >`, `SAVED`.
- `04_settings_guitar_custom_pending.png`: `< Guitar Strumming >`, `Motion Whammy: On`, `Whammy Sensitivity: < 150% (High) >`, `Motion Star Power: On`, `Star Power Sensitivity: < 60% (Low) >`, `UNSAVED`.
- `05_settings_applied_saved.png`: `SAVED`, `Settings saved & SHA-256 verified. Launch GH3 to apply.`, `Verified backup available (SHA-256)`.
- `06_settings_reset_sensitivity.png`: `Reset Sens.` resets both sensitivities cleanly to `100% (Default)`.
- `07_settings_restored_previous.png`: `Restore Previous` restores `150% (High)` and `60% (Low)` with SHA-256 verification.
- `08_launcher_confirm_launch.png` & `09_gh3_booted_from_launcher.png`: NextLoad confirmation (`GH3-NS 0.5.0-p82-controls`) and clean GH3 boot.
- `11_final_settings_persisted_160.png`: confirmed `160% (High)` persisted cleanly across GH3 restart in Launcher Settings; NextLoad startup log confirmed GH3 read sensitivities directly from `/switch/p82/gh3.toml` (`sp_sens=0.60 -> 37.0 deg, wh_sens=1.50 -> 8.8..24.0 deg`).
- Also confirmed backward capability gating on `0.5.0-69d4437`: sensitivity controls safely locked (`100% (Default - requires Phase 8.2+)`) and coupled-motion warning preserved.

### B. Physical Human Joy-Con & Control Mode Sessions (Sessions A–E)

| Session | Mode & Settings | Telemetry Log & Measured Evidence | Physical Human Result |
|---|---|---|---|
| **Session A** | **Controller Mode (default)** (`input_guitar_alt=false`, motion OFF) | `human_a_controller.log` (`287 KB`): `0` guitar-alt/motion events, `0` audio underruns | **PASS** — traditional gamepad, sustained notes, button Star Power identical; zero sensor triggers |
| **Session B** | **Guitar Strumming (buttons only)** (`input_guitar_alt=true`, motion OFF) | `human_b_guitar_buttons.log` (`195 KB`): `0` audio underruns | **PASS** — D-Pad Down/Up strum + A/B/Y/X/L frets + Right-Stick Whammy + Minus Star Power intact; zero motion triggers |
| **Session C** | **Motion Sensitivity LOW (`0.50` / 50%)** (detached Joy-Cons) | `human_c2_motion_low.log` (`1.34 MB`): `sp_sens=0.50 -> 40.0 deg`, `wh_sens=0.50 -> 12.0..48.0 deg`; `93` Star Power active samples (`max 149.3°`), `109` Whammy active samples (`max 32767`), `0` underruns | **PASS** — required noticeably wider gesture as expected; zero involuntary activations at rest |
| **Session D** | **Motion Sensitivity DEFAULT (`1.00` / 100%)** + sustained notes + simultaneous + Joy-Con reconnect | `human_d_motion_default.log` (`1.36 MB`): zero false triggers, sustained + simultaneous effects worked cleanly; **discovered Whammy reconnect defect**: after pause + Joy-Con R reconnect (`10:48:25–31`), `Channel::Close()` preserved stale `rest_deg=136.3°`, leaving `calibrated=false` at the user's new `~180°` grip | **DEFECT FOUND & FIXED** (`Channel::Close(false)` on physical disconnect) |
| **Session E** | **Motion Sensitivity HIGH (`1.60` / 160%)** + **Fixed Joy-Con Disconnect/Reconnect** (detached Joy-Cons, `a30e6348...`) | `human_e_motion_high_reconnect.log` (`1.07 MB`): `sp_sens=1.60 -> 20.2 deg`, `wh_sens=1.60 -> 8.5..22.8 deg`; **before reconnect:** `R_calibrated=583`, `R_whammy_active=73`, `L_sp_active=3`; **after pause + disconnect/reconnect (`11:05:01–05`):** **`R_calibrated=810`**, **`R_whammy_active=54`**, **`L_sp_active=33`**; `0` underruns | **PASS** — clearly easier activation at `160%`, zero involuntary triggers at rest, and both Whammy & Star Power recovered cleanly after reconnect |

### C. Targeted Performance, Audio & Controls Regression (`p82-perf-reg`)
Executed on physical Switch OLED (720p handheld, stock clocks, `0.5.0-p82-controls`, Controller mode default, Backyard Bash / *Hit Me With Your Best Shot*):

| Metric | Result (`p82-perf-reg`) | Status |
|---|---|---|
| Fresh FPS (gameplay window) | **`29.922 FPS`** (`5,001` frames / `167.100 s`) | PASS |
| Frametime mean / p50 / p95 / p99 / max | `33.420` / `33.335` / `33.511` / `33.634` / `66.841 ms` | PASS |
| Frames `>= 100 ms` | **`0`** | PASS |
| Audio underruns (`game.log`) | **`0`** | PASS |
| Audio PCM capture (`pcm/manifest.json`) | `13,787` packets, **`0` invalid**, **`1` continuous segment** | PASS |
| Control dispatch (`playback_rep1.json`) | `0` delays > 20 ms (`max_dispatch_delay_ms = 10.03 ms`), **93% notes hit**, 51 streak | PASS |
| Thermals (`thermal.jsonl`) | Max SoC `40.8°C`, max Board `41.7°C` | PASS |

---

## 8. Reproducible Artifacts & Integrity Inventory

### Deterministic Switch NRO Builds (`run1 == run2`)
| Artifact | Version | Size (bytes) | SHA-256 (`run1 == run2`) | Verification |
|---|---|---:|---|---|
| `gh3-p82-controls.nro` | `0.5.0-p82-controls` | `65,845,302` | `a30e6348bbef9644d0487fad23c78f3e7aa8973412759e718f66bff9e478c5f2` | `check_nro.py` PASS (`0x3ec3000 B`), `check_no_game_content.sh` clean (`275` files) |
| `gh3-ns-launcher.nro` | `0.4.0-p82` | `10,354,744` | `0d367b8a50d1979c1a6cf33135b01a5a566ec01f77beb706878ef94bb61f9792` | `tools/check.py` PASS, `-Wall -Wextra -Werror` clean |

### Protected-Files Integrity Inventory (78/78)
Post-validation `inventory.nro` run saved to `out/p82/hw/inventory_p82.json`, compared against baseline `inventory_before.json`:
- **Matched:** **`78 / 78`** (`missing = 0`, `extra = 0`, `changed = 0`, `PASS = True`).
- Stable `/switch/gh3-nx/gh3.toml` SHA-256 verified unchanged (`9f0a10e6101b339eff32499c2eeb213b61dfdbe94da25999a4edf074eae422e8`).
- Stable `/config/sys-clk/config.ini` SHA-256 verified unchanged (`5a1942cc16bb31f56dde4284d59552e9f59dee0b808740fe56e55cfc83bcbe29`).

---

## 9. Acceptance Criteria Summary

| Criterion | Result | Evidence |
|---|---|---|
| `BUILD PASS` | **PASS** | Deterministic `run1 == run2` NROs for both GH3-NS and Launcher |
| `HOST TEST PASS` | **PASS** | `13/13` GH3-NS pytest (`2.26 s`) + `11/11` Launcher CTest ASan/UBSan (`4.79 s`) |
| `CONTROLLER MODE PASS` | **PASS** | Default `input_guitar_alt = false`; host + Launcher + Switch Session A |
| `EXISTING STRUMMING MODE PASS` | **PASS** | Reuses `input_guitar_alt = true`; exact button mapping preserved; Switch Session B |
| `WHAMMY SENSITIVITY PASS` | **PASS** | Independent `0.50..2.00` (default `1.00`); Low/Med/High verified on Switch Sessions C/D/E |
| `STAR POWER SENSITIVITY PASS` | **PASS** | Independent `0.50..2.00` (default `1.00`); Low/Med/High verified on Switch Sessions C/D/E |
| `INPUT REGRESSION PASS` | **PASS** | Zero involuntary triggers, sustained notes, simultaneous effects, Joy-Con reconnect defect fixed & re-verified |
| `TOML COMPATIBILITY PASS` | **PASS** | Legacy defaults, invalid-type rejection, clamping, unknown keys & comments preserved |
| `LAUNCHER SETTINGS PASS` | **PASS** | All 6 rows + Reset Sensitivity + Backup/Restore + capability gating + NextLoad persistence verified on Switch |
| `HARDWARE PASS` | **PASS** | Physical Switch OLED 720p handheld stock clocks across all 5 human sessions + Launcher E2E |
| `PERFORMANCE REGRESSION PASS` | **PASS** | `29.922 FPS`, p99 `33.634 ms`, `0 >= 100 ms`, `0` audio underruns, `0` control delays > 20 ms |
| `INTEGRITY PASS (78/78)` | **PASS** | `78/78` protected files exact SHA-256 + byte-size match (`missing=0, extra=0, changed=0`) |

---

## 10. Verdict & Next Gate

**Verdict: GO for Phase 9 consolidation.**

All 12 acceptance criteria are satisfied with verified host and physical Nintendo Switch OLED evidence, including closure of the real-world Joy-Con reconnect Whammy defect caught during physical testing. No changes have been pushed or merged to `main`. Awaiting explicit authorization to proceed to Phase 9 (where `Combined4` remains mandatory prior to public release).
