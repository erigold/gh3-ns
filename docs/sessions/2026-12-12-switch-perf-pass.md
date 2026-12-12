# Switch 720p PERF PASS and Cold-Cache Validation (2026-12-12)

## Validated Candidate Build

- **NRO under hardware test:** `0x3dc1000` bytes (`NRO0` with asset section), SHA-256
  `8abec75646035b936cb5ea6106de061f839636e00402c779c829500d108b845b`.
- **Clean-checkout rebuild verification:** rebuilt from scratch on a clean 204-file checkout
  (`tools/setup_sdk.sh` applying 16 `project8-sw` patches on ReXGlue `f5337cd` + 12 local patches,
  `-DGH3_SWITCH=ON -DGH3_SWITCH_JOB_WAITS=ON`), producing a valid `NRO0` (`0x3db4000` bytes,
  SHA-256 `495d00daeca7cb7ba102900331c4d8773a919030372b37335de3c87bf975aacd`) with
  `tools/check_no_game_content.sh` = clean and 331 host `pytest` cases passing (zero new failures).
- **Hardware & clocks:** Nintendo Switch OLED (Mariko), handheld mode, Homebrew Application Mode,
  1280 × 720 internal scene and display output, verified sys-clk effective clocks
  **1785.0 MHz CPU / 614.4 MHz GPU / 1600.0 MHz RAM**, thermal safety ceiling kept at **60 °C**,
  stock `sys-clk` INI verified restored after every run.
- **Validated runtime flags:**
  `--gh3_frame_vblanks_handheld=2 --gpu_specialize_texture_signs=true --gh3_native_pipeline_prewarm_incremental=false --gh3_recovery_worker_wait=true --gh3_recovery_wake_one=true --gh3_recovery_vblank_step=2 --gh3_mixer_pcm_credits=true --log_flush_level=warn --log_flush_interval=8`

## Root Causes Resolved

1. **Achievement toast 60 Hz UI storm (`patches/rexglue-local/0011-switch-achievement-toast-repaint.patch`):**
   On Switch, `AchievementToastDialog` stayed registered in `ImGuiDrawer::dialogs_` forever after the
   first unlocked achievement and requested continuous UI repaints without a Switch frame pacer,
   saturating the unified Vulkan queue (`present fence wait` 8,700–9,500 ms/10 s) and starving guest
   scene production (empty slot `+92`, repeated frames in Backyard Bash). Detaching the toast dialog
   when its queue empties and disabling continuous UI repaints on Switch reduced `present fence wait`
   to **0.0 ms/10 s (0 waits)** across all runs, including runs unlocking multiple achievements.
2. **Residual `step(2,2)` vblank overshoots (`src/switch_job_waits.{h,cpp}`, `--gh3_recovery_vblank_step=2`):**
   Aligning the guest framerate lock step in `sub_822BF0F8` (unit 100) with the 2-vblank handheld
   cadence eliminated residual `step(2,2)` misses in both Mitch's Moose Lounge and Backyard Bash.
3. **Texture sign specialization validated in full-gameplay A/B (`--gpu_specialize_texture_signs=true`):**
   On identical NRO hardware runs in Backyard Bash (*Hit Me With Your Best Shot*, warm cache, 0 compiles),
   disabling sign specialization increased GPU time to 19.1–21.5 ms/frame with 15–97 GPU slow frames
   (>= 50 ms, peaks 38–43 ms) and 178.9 ms/s `libnx` fence wait; keeping sign specialization enabled held
   GPU time at 15.9–18.4 ms/frame with 0 GPU slow frames and 1.0 ms/s fence wait. Prewarm/driver cache
   versioning isolates sign-specialized caches (`0x107`) from generic caches (`0x103`).
4. **0 KiB cold-cache playability and SD stall removal (`0012-switch-nonblocking-file-sink.patch`, `CacheWriterThread`, `native_spirv_opt.h`, `native_shader_simplify.h`):**
   Removing three redundant SPIR-V validations on release builds (1.64× faster on 130 captured shaders,
   130/130 bit-exact), moving pipeline manifest and driver cache writes to a persistent background
   `CacheWriterThread`, and moving file log flushes to a bounded `NonBlockingFileSink` (with synchronous
   drain on `FlushLogging()`/`ShutdownLogging()`) eliminated all 129–164 ms SD stalls on the GPU ring
   thread while keeping synchronous pipeline compilation as a fallback so the highway and notes remain
   visible from the start. Global boot pre-translation of all 4,367 game microcodes was tested and
   discarded (caused concurrent SD contention and thermal rise).

## Hardware Acceptance Results (4 Complete Games + 0 KiB Cold Run)

All warm runs used the `0x107` cache created directly from 0 KiB by the cold run below.

| Run | Venue | New frames/s | `no_resolve` (`/1k`) | p50 / p95 / p99 (ms) | Worst 1 s (FPS) | Gaps >= 100 ms (max) | Peak SoC / Board | PCM packets (invalid) | Outcome |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1. *Hit Me With Your Best Shot* (Medium) | Mitch's Moose Lounge | 29.988 | 2 (0.39) | 33.33 / 33.55 / 33.65 | 28 | 0 (66.81 ms) | 45.5 / 44.9 °C | 10,485 (0) | 5★ (81,366, 171 streak) |
| 2. *Slow Ride* (Easy) | **Backyard Bash** | 29.875 | 30 (4.02) | 33.33 / 33.55 / 33.69 | 27 | 0 (66.83 ms) | 46.2 / 45.5 °C | 14,228 (0) | **100% FC** (287/287, 5★, 79,673) |
| 3. *Talk Dirty to Me* (Medium) | Mitch's Moose Lounge | 29.982 | 4 (0.60) | 33.33 / 33.56 / 33.65 | 28 | 0 (66.87 ms) | 46.2 / 45.5 °C | 13,041 (0) | Complete (460/460, 57,559) |
| 4. *Hit Me With Your Best Shot* (Medium) | Mitch's Moose Lounge | 29.988 | 2 (0.39) | 33.33 / 33.54 / 33.63 | 29 | 0 (66.64 ms) | 45.4 / 44.9 °C | 10,569 (0) | 5★ (65,892, 72 streak) |
| **4-Game Aggregate (814.6 s)** | Both | **29.952** | **38 (1.56)** | **33.33 / 33.54–33.56 / 33.63–33.69** | **27–29** | **0 (66.87 ms)** | **<= 46.2 °C** | **48,323 (0)** | **4/4 complete, 0 audio errors** |
| Cold 0 KiB: *Slow Ride* (Easy) | **Backyard Bash** | 29.175 | 68 (9.29) | 33.33 / 33.54 / 33.64 | 0 (compile) | 15 (2,066 ms) | 44.9 / 44.4 °C | 16,202 (0) | Complete (287/287, highway visible from start, 3 cache layers saved) |

- **Present fence wait:** `0.0 ms/10 s` (0 waits) across every 10-second window of all 4 warm games and the 0 KiB cold run.
- **Cold-cache persistence (`0x107`):** persisted `pipelines-107.bin` (138 entries, 140 KB), driver pipeline cache (`native-...-0107.cache`, 2,696 KB), and 129 optimized `.spv` modules on first play, growing to 158 prewarmed pipelines across venues/songs.
- **Audio & A/V sync:** zero logged audio errors across all five runs; PCM cue correlations `0.707–0.955` across the 4 warm games (`0.894` cold).
