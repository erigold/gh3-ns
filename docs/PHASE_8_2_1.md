# GH3-NS — Phase 8.2.1: Guitar Tap Mode

## Verdict

**GO** — Eligible for Phase 9 consolidation (`Combined4` remains a mandatory pre-release gate in Phase 9).

---

## 1. Objective & Scope

Phase 8.2.1 completes Phase 8.2 by introducing a third control modality — **Guitar Tap** — to resolve the physical ergonomics issue identified during Phase 8.2 hardware testing (simultaneously holding multi-button chords such as `A+B` while manually strumming on the D-Pad).

- **Preserved base candidates (untouched):**
  - GH3-NS Phase 8.2: `2d1452a4175d235a389b92cc2bb3502fd79886d9`
  - Launcher Phase 8.2: `b19d94c1fe4b8e3fb08f43ebb84011c156871527`
- **Isolated worktrees & branches (no merge/push to `main`):**
  - GH3-NS: `feature/guitar-tap-mode` (`/Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-guitar-tap`)
  - Launcher: `feature/guitar-tap-mode` (`/Users/erickhernandezgutierrez/Developer/GH3-NS/gh3-ns-launcher-guitar-tap`), commit `9aaa7bbc128b595d0f8c7d59b826be00d214ce5a`
- **Strict exclusions respected:** No Motion Strumming, no chart queries or auto-strum assistance, no button remapping, no renderer/shader/cache changes, no Installer/PortZone/original port modifications, zero writes to `/switch/gh3-nx/`.

---

## 2. Targeted Investigation & Architecture

Direct inspection of GH3's recompiled Xbox 360 input paths (`sub_82112898` `check_for_star_power_CFunc`, `sub_82101178` `GuitarGetAnalogueInfo`, `sub_82100F10`) and LZSS-decompressed `control_whammy_pitchshift` (`0x16AEEC` in `qb.pab.xen`) confirmed how GH3 separates **Class 7 (standard gamepad, `sub_type = 0x01`)** from **Class 8 (guitar, `sub_type = 0x07`)**:

| Subsystem | Class 7 (`sub_type = 0x01`: Controller & Guitar Tap) | Class 8 (`sub_type = 0x07`: Guitar Strumming) |
|---|---|---|
| **Frets & note input** | Native `ZL / L / R / ZR / A` (`LT / LB / RB / RT / A`); GH3's native tap/chord/sustain/HOPO engine fires notes directly from fret transitions without strumming | `A / B / Y / X / L` + manual `D-Pad Down/Up` strum (`GuitarAltCapabilities` / `GuitarAltState`) |
| **Whammy** | `control_whammy_pitchshift` reads `leftlength` / `rightlength` (byte quantization `trunc((RX + 32767) / 256)`, `128` center, `±50` deadzone, divided by `77`) | `control_whammy_pitchshift` reads `rightx` normalized against `-0.76` rest (`GuitarAltWhammy`) |
| **Star Power** | `check_for_star_power_CFunc` (`loc_82112E78`) checks rising edge (`sub_82278050`) of `select` (`X_INPUT_GAMEPAD_BACK`, Switch `Minus`) or `D-Pad` | Tilt axis `thumb_ry == 32767` + `Back` |

### Architecture Used (Zero Invasive Gameplay Hooks)

Rather than synthesizing artificial strum pulses or reading song charts, **Guitar Tap** reuses 100% of GH3's native Class-7 gamepad chord/sustain/HOPO engine while attaching the existing detached Joy-Con motion pipeline from Phase 8.2:

1. **Device identity (`GetCapabilities`)**: `kGuitarTap` keeps native `sub_type = 0x01` (identical to `Controller`), so GH3 runs its native Class-7 fret, chord-window tolerance, sustain, repeated-note, and HOPO logic unmodified.
2. **Motion Whammy (`GuitarTapWhammyAxis`)**: Projects the existing detached Joy-Con R Whammy carrier `[0, 32767]` into `thumb_rx ∈ [13057, 32513]` (`rx_byte ∈ [179, 255]` → `rightlength ∈ (0, 1]`), returning `0` when idle. Physical right-stick deflection wins whenever `|thumb_rx| >= tap_rx`, and physical left-stick Whammy passes through untouched.
3. **Motion Star Power (`GuitarTapState`)**: When detached Joy-Con L tilt reaches `motion.ry == 32767` (with calibrated rest, `ApplyStarPowerSensitivity`, and neutral re-arming), ORs `X_INPUT_GAMEPAD_BACK` into `gamepad.buttons`. GH3's native rising-edge check triggers Star Power once per lift while preserving physical `Minus` and `D-Pad` fallbacks.
4. **Hardware-Validated Whammy Sensor Fusion Fix (discovered during physical Switch testing)**:
   - Initial physical testing in `p821_tap_human.log` showed that while Star Power (`Joy-Con L`) worked continuously with zero issues, Whammy (`Joy-Con R`) failed to activate initially after shifting from menu grip (`-116.9°`) to gameplay grip (`~175°`) and dropped out intermittently during wrist shakes.
   - Root cause: `hidEnableSixAxisSensorFusion` was previously enabled only on `Joy-Con L` (`!side`), leaving `Joy-Con R` on raw `sample.acceleration`. Fast Whammy wrist shakes generated `1.3–1.8g` linear acceleration (`> 1.25g` gate for `> 100 ms`), tripping `awaiting_neutral_ = true` and locking out Whammy for `8–90 s` until returning motionless within `±5°` of the original menu angle.
   - Minimal fix (`0021-xinput-guitar-tap-mode.patch`):
     - Enable `hidEnableSixAxisSensorFusion` for both detached Joy-Cons in `HidNpadStyleTag_NpadJoyDual` and use fused gravity for `kWhammy` (with automatic fallback to `sample.acceleration` when `direction` is unset).
     - Match `kWhammy` pose timeout (`250 ms`) and neutral zone (`range_.start_deg`) to `kStarPower`, and add quiet rest re-anchoring for continuous Whammy (`0.5 s` quiet hold when recovering from `awaiting_neutral_`; `3.0 s` quiet hold when transitioning to a new neutral grip, without affecting active shakes or sustained bends).
   - Post-fix physical telemetry (`p821_tap_fixed.log`): `awaiting_neutral=true` dropped to **0 / 1,466 samples** across an entire gameplay session including physical Joy-Con disconnect & reconnect.

---

## 3. Final TOML Configuration (`gh3.toml`)

```toml
# Control Mode (input_control_mode takes precedence over legacy input_guitar_alt when set):
#   "controller"       -> Controller (default for new installs; ZL/L/R/ZR/A, no strum, motion off)
#   "guitar_strumming" -> Guitar Strumming (A/B/Y/X/L + D-Pad strum + optional Joy-Con motion)
#   "guitar_tap"       -> Guitar Tap (Controller frets without strum + optional Joy-Con motion)
#   "" (absent/empty)  -> Legacy fallback: input_guitar_alt = false -> Controller, true -> Guitar Strumming
input_control_mode = "controller"
input_guitar_alt = false

# Independent detached Joy-Con motion (active in guitar_strumming or guitar_tap):
input_guitar_motion_physical = false
input_guitar_motion_physical_whammy = true
input_guitar_motion_physical_star_power = true

# Independent sensitivity multipliers (float, safe range 0.50 .. 2.00, default 1.00):
input_guitar_motion_whammy_sensitivity = 1.0
input_guitar_motion_star_power_sensitivity = 1.0
input_guitar_motion_physical_star_power_deg = 25.0
input_guitar_motion_physical_whammy_full_deg = 30.0
```

### Precedence & Backward Compatibility

| `input_control_mode` | `input_guitar_alt` | Resolved Mode (User 0) | Notes |
|---|---|---|---|
| Absent or `""` | `false` (or absent) | **Controller** | New installs & legacy default unchanged |
| Absent or `""` | `true` | **Guitar Strumming** | Existing Guitar Strumming installs never changed silently |
| `"controller"` | `false` or `true` | **Controller** | Explicit mode overrides legacy flag |
| `"guitar_strumming"` | `false` or `true` | **Guitar Strumming** | Explicit mode overrides legacy flag |
| `"guitar_tap"` | `false` or `true` | **Guitar Tap** | Explicit mode overrides legacy flag |
| Any | Any | **Controller** (User >= 1) | Secondary players unaffected |

When the Launcher saves settings on a Phase 8.2.1+ verified build, it writes both `input_control_mode` and consistent `input_guitar_alt` (`true` only for `guitar_strumming`, `false` for `controller` and `guitar_tap`), while preserving all unknown keys, comments, formatting, and SHA-256 verified backups.

---

## 4. Minimal Changes Implemented

### GH3-NS (`feature/guitar-tap-mode`)
- `patches/rexglue-local/0021-xinput-guitar-tap-mode.patch` (added to `patches/rexglue-local/series`):
  - `include/rex/input/guitar_alt.h`: `GuitarControlMode`, `ResolveGuitarControlMode`, `ControlModeSupportsMotion`, `GuitarTapWhammyAxis`, `GuitarTapState`.
  - `src/input/input_system.cpp`: `input_control_mode` CVar, startup mode log, Class-7 `GuitarTapState` routing + shared `GuitarMotionWorker` enablement for `kGuitarStrumming` and `kGuitarTap`.
  - `src/input/switch/switch_input_driver.cpp` & `include/rex/input/switch/guitar_motion_sensor.h`: 6-DOF hardware sensor fusion for detached Joy-Con R + continuous Whammy neutral/grip re-anchoring.
- `switch/gh3.toml`: documented `input_control_mode` values & precedence; Controller remains default.
- `tests/test_guitar_tap_mode.py` & `tests/test_switch_perf_config.py`: host C++23 & TOML tests.

### GH3-NS Launcher (`feature/guitar-tap-mode`, commit `9aaa7bbc128b595d0f8c7d59b826be00d214ce5a`)
- `src/install/manifest.hpp`: added `BuildCapabilities::guitarTap` and registered `0.5.0-p821-guitar-tap` (`acfedc28a755876252c47a1e878d123225d88ed4f81171196abf512e93a810e4`, `65,853,494` bytes).
- `src/settings/manager.hpp`, `src/settings/manager.cpp`: added `ControlMode::GuitarTap`, `controlModeSupportsMotion`, `nextControlMode`, `input_control_mode` parsing/precedence/writing, capability gating (`caps.guitarTap`).
- `resources/i18n/en.json`, `tools/catalog.py`: added `setModeTap`, concise English descriptions (`setModeDescController`, `setModeDescGuitar`, `setModeDescTap`), and `setTapLockedNotice`.
- `src/ui/view.hpp`, `src/ui/view.cpp`, `src/platform/switch/main.cpp`: 3-way `Control Mode` selector with live mode description directly under the row; preserved all sensitivity/reset/discard/restore/transactional-save behavior; isolated NextLoad cache path derived from install root.
- `tests/settings.cpp`, `tools/preview.cpp`: added Phase 8.2.1 unit tests and Settings preview renders.

---

## 5. Reproducible Artifacts (Double Build `run1 == run2`)

| Artifact | Version | Size (bytes) | Reproducible (`run1 == run2`) | SHA-256 |
|---|---|---|---|---|
| **GH3-NS NRO** | `0.5.0-p821-guitar-tap` | `65,853,494` | YES (`check_nro.py` OK) | `acfedc28a755876252c47a1e878d123225d88ed4f81171196abf512e93a810e4` |
| **GH3-NS Launcher NRO** | `0.4.0-p821` | `10,358,840` | YES (`tools/check.py` OK) | `b58cd3c999824f4b37af6ebe63e9bcaf4075999743884c9c307ba05942588802` |

---

## 6. Host & Hardware Validation Evidence

### 6.1 Host Verification
- **GH3-NS (`pytest -v`)**: **19/19 PASS** (`test_guitar_tap_mode.py`, `test_joycon_motion_sensitivity.py`, `test_joycon_independent_motion.py`, `test_joycon_dual_motion.py`, `test_switch_perf_config.py`, `test_sd_package.py`) covering mode precedence, `GuitarTapWhammyAxis` quantization, 2/3-note chords, fallbacks, sensitivity scaling, 2.0g accelerated Whammy shakes, grip re-anchoring, and `check_no_game_content.sh` (`limpo`, 278 files).
- **GH3-NS Launcher (`ctest`, ASan + UBSan)**: **11/11 PASS** including `settings_manager` Phase 8.2.1 capability gating, 3-way cycling, TOML precedence, unknown-key preservation, transactional backup/restore, and visual preview renders (`build/p821-preview/19..21*.png`).

### 6.2 Physical Switch OLED Validation (720p Handheld, Stock Clocks, Isolated `/switch/p821/`)

1. **Launcher E2E & Real Switch Screenshots** (`out/p821/hw/launcher_shots/`):
   - `02_launcher_status_verified.png` & `11_final_status_acfedc28.png`: verified `READY` + `0.5.0-p821-guitar-tap (manifest SHA-256)`.
   - `03_settings_mode_controller.png`, `04_settings_mode_guitar_strumming.png`, `05_settings_mode_guitar_tap_pending.png`, `06_settings_guitar_tap_saved.png`, `08_settings_restored_guitar_tap.png`, `12_final_settings_guitar_tap_persisted.png`: confirmed all 3 Control Modes + English descriptions render cleanly with zero clipping/overlap, transactional `Apply`, `Reset Sens.`, and `Restore Previous` work with SHA-256 verification.
   - **NextLoad & Restart Persistence** (`nextload-gh3.log`):
     - `input: user 0 control mode=guitar_tap (input_control_mode='guitar_tap', input_guitar_alt=false)`
     - `guitar-motion: physical channels enabled (mode=guitar_tap, star_power=true, whammy=true, sp_sens=1.20 -> 23.4 deg, wh_sens=1.40 -> 9.0..25.2 deg)`
2. **Direct Human Ergonomic & Sensor Validation (Detached Joy-Cons)**:
   - **Run 1 (`p821_tap_human.log`)**: User confirmed all frets, 2/3-note chords, sustains, repeated notes, HOPOs, and Star Power worked smoothly and solved the ergonomic problem, while identifying initial/intermittent Whammy dropouts caused by raw acceleration + `awaiting_neutral_` lockout.
   - **Run 2 after 6-DOF fusion fix (`p821_tap_fixed.log`, 5,185 lines)**:
     - User confirmed: *"whammy y power star funcionaron perfecto, aun con reconexion a la switch, no hubo intermitencias"*.
     - Telemetry: `side=R` `1,466` samples with **`0` `awaiting_neutral=true` lockouts**, `332` active Whammy samples (`977` `rx != 0` transitions); `side=L` `1,467` samples with `46` active Star Power samples (`66` `BACK` transitions); full physical disconnect/reconnect of both Joy-Cons at `12:03:48–12:03:52` recovered cleanly on both channels.
3. **Controller & Guitar Strumming Regression** (`out/p821/hw/regression_logs/`):
   - `reg_controller.log`: `control mode=controller (input_control_mode='controller', input_guitar_alt=false)`, motion worker disabled.
   - `reg_guitar_strumming.log`: `control mode=guitar_strumming (input_control_mode='guitar_strumming', input_guitar_alt=true)`, `capabilities subtype=0x07 mask=0xF13F`, physical motion active.
4. **Representative Performance, Audio & Control Latency Run (`p821-perf-reg`, Backyard Bash, 720p Handheld, Stock Clocks, Guitar Tap + Physical Motion)**:
   - Duration: `167.12 s` (`5,008` fresh frames)
   - **FPS**: `29.97` avg, `26.59` 1% low
   - **Frametime**: p50 `33.33 ms`, p95 `33.472 ms`, p99 `33.590 ms`, p99.9 `66.308 ms`, max `66.806 ms`
   - **Spikes**: `6` frames > 50 ms, `3` > 66.67 ms, **`0` > 100 ms**
   - **Audio**: `13,511` valid PCM packets (`0` invalid, `1` continuous segment, `0` underruns)
   - **Thermal**: SoC `36.8°C – 40.6°C`
   - **Automated Gameplay (Guitar Tap Class-7 frets)**: `93% NOTES HIT` (`26,472` pts, `34` note streak)
5. **Integrity Inventory (`out/p821/hw/inventory_p821.json`)**:
   - **`78/78` protected files exact SHA-256 & byte-size match** (`missing=0`, `extra=0`, `changed=0`, `PASS=True`) against `inventory_before.json`.

---

## 7. Acceptance Criteria Matrix (13/13 PASS)

| Criterion | Status | Evidence |
|---|---|---|
| `BUILD PASS` | **PASS** | Reproducible double builds (`run1 == run2`) for GH3-NS (`acfedc28...`) & Launcher (`b58cd3c9...`) |
| `HOST TEST PASS` | **PASS** | GH3-NS `19/19` pytest PASS; Launcher `11/11` CTest (ASan/UBSan) PASS |
| `GUITAR TAP HARDWARE PASS` | **PASS** | `p821_tap_fixed.log` + `p821-perf-reg` (`93%` notes hit) on physical Switch OLED |
| `CHORD INPUT PASS` | **PASS** | Native Class-7 engine validated on 2/3-note chords & timing offsets + C++23 tests |
| `SUSTAIN AND REPEATED NOTES PASS` | **PASS** | Physical gameplay & `p821_tap_fixed.log` (zero ghost/duplicate notes) |
| `HUMAN ERGONOMICS PASS` | **PASS** | Direct human confirmation that Guitar Tap resolves the Phase 8.2 chord ergonomics issue |
| `MOTION EFFECTS PASS` | **PASS** | Whammy (6-DOF fused, `0` lockouts) & Star Power + disconnect/reconnect verified physically |
| `CONTROLLER REGRESSION PASS` | **PASS** | `reg_controller.log` (`mode=controller`, `sub_type=0x01`, motion off) + host tests |
| `GUITAR STRUMMING REGRESSION PASS` | **PASS** | `reg_guitar_strumming.log` (`mode=guitar_strumming`, `subtype=0x07`, motion on) + host tests |
| `TOML COMPATIBILITY PASS` | **PASS** | Explicit `input_control_mode` precedence + legacy `input_guitar_alt` fallback verified |
| `LAUNCHER SETTINGS PASS` | **PASS** | 3-way selector + descriptions, transactional Apply/Reset/Restore, NextLoad persistence |
| `PERFORMANCE AND AUDIO PASS` | **PASS** | `p821-perf-reg`: `29.97` FPS, p99 `33.59 ms`, `0` frames > 100 ms, `0` audio underruns |
| `INTEGRITY PASS (78/78)` | **PASS** | `inventory_p821.json`: `78/78` protected files untouched (`missing=0, extra=0, changed=0`) |

---

## 8. Next Step

Phase 8.2.1 is complete on isolated branches `feature/guitar-tap-mode` in both repositories. Awaiting explicit authorization before proceeding to Phase 9 consolidation and mandatory `Combined4` release gating.
