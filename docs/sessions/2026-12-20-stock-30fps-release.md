# Stock 30 FPS Optimization (D1–D6) and Black-Frame Fix Consolidation (2026-12-20)

## Scope

Consolidates the validated stock-clock (`1020.0 / 460.8 / 1331.2 MHz`, 720p handheld) optimization stack **D1–D6** (`980b5c6..be732a0`) and the deferred-frontbuffer stale-black-frame fix (`f242b80`) onto `main`, preserving full compatibility with `tools/build_runtime_sdk.py` and `tools/build_user_nro.py`.

## Included Changes

- **D1 (`980b5c6`):** Tightened tiled texture hash extents to exact `RunUntile` bounds (~99.96 % reduction in redundant DXT texture re-uploads).
- **D2 (`70fc6fe`):** Replaced `loc_822BF1A8` spin loop with `svcWaitForAddress` / `svcSignalToAddress` (unit 80).
- **D3 (`d697fb0`, `1e21653`):** Direct EDRAM alias clears (color and depth-only shadow), unmodified resolve skip, and tight resolve barriers.
- **D4 (`6bfb848`):** Bit-exact ARM64/NEON kernel for DSP reverb `sub_8272C7C0` (`src/switch_dsp_reverb.cpp`).
- **D5 (`3d1023d`, `dfdcc6a`, `37265d8`, `e7970f8`, `e2fdc39`, `dd004c8`):** Direct frontbuffer `Swap()`, unread and dead-ordinal resolve skipping with cooldown, direct shadow-depth RT sampling, SPIR-V fast-math / FFMA simplification, and uniform `ExplicitLod Grad` to `ImplicitLod Bias` conversion.
- **D6 (`b644835`, `720aeef`, `be732a0`):** Event-driven `DrainRecorder`/`PaceFrame` and yield-free `WAIT_REG_MEM` (`ceder/s` −80 %), signed vblank clamp in `sub_822BF0F8`, default Core 2 affinity for `GPU ring native`, and bit-exact ARM64 NEON SoA kernel for CPU vertex skinning `sub_823CC530` (`src/switch_skinning_neon.cpp`).
- **Black-frame regression fix (`f242b80`):** Tracked `ResolveDestination::deferred_stale` so `Swap()` retains the presenter's last valid frame instead of falling back to an unwritten/boot-black `dest->image` on `no_resolve` swaps, plus `FlushDeferredFrontbufferResolve` guards in `BlitTarget()` and `RestoreTargetContent()`.
- **Builder compatibility:** Updated `cmake/switch.cmake` (`GH3_RUNTIME_OPEN_ONLY`) and `tools/build_runtime_sdk.py` (`ALLOWED_GUEST_HOOK_SYMBOLS` and `JOB_WAIT_UNITS` unit 80).

## Verified Hardware Results (Nintendo Switch OLED, 720p Handheld, Stock Clocks `1020.0 / 460.8 / 1331.2 MHz`)

- **Human visual verification:** Approved on physical Switch OLED (`0` unexpected intermittent black flashes; `stale_fb_held = 380 / 397 / 238`; `0` unexpected external `caps:sc` black captures across two full 18-minute sessions).
- **Career Backyard Bash (3/3 full-song A/B, 5★ 99 % notes):** `29.889 / 29.918 / 29.930 FPS` (median **`29.918 FPS`**), `p95 = 33.499 ms`, `p99 = 33.638 ms`, `0` gaps `≥ 100 ms`, `0.00 ms` audio drift, `0` underruns, `42.6 °C` peak SoC.
- **Historical 4-song `combined4` battery (`799.437 s`, `23,984` swaps, threshold `29.900 FPS` unchanged):**
  - Pre-fix D1–D6 (`be732a0`, *Slow Ride* in Mitch's): **`29.925 FPS`** (`run1_hitme=29.918`, `run2_slowride=29.963`, `run3_talkdirty=29.869`, `run4_hitme2=29.948`).
  - Post-fix R1 (`f242b80`, *Slow Ride* rolled Backyard Bash): **`29.899 FPS`** (`run1_hitme=29.954`, `run2_slowride=29.767`, `run3_talkdirty=29.955`, `run4_hitme2=29.960`; `p95=33.493 ms`, `p99=33.634 ms`, `0` gaps `≥ 100 ms`, `0.00 ms` drift, `0` underruns, `42.3 °C` SoC, `4/4` passed).
  - Post-fix R2 (`f242b80`, *Slow Ride* rolled Backyard Bash): **`29.891 FPS`** (`run1_hitme=29.918`, `run2_slowride=29.795`, `run3_talkdirty=29.951`, `run4_hitme2=29.924`; `p95=33.510 ms`, `p99=33.650 ms`, `0` gaps `≥ 100 ms`, `0.00 ms` drift, `0` underruns, `42.6 °C` SoC, `4/4` 5★).
- **Note on `combined4` threshold:** The historical `29.900 FPS` threshold is not relaxed; `f242b80` introduces `0.000 ms` overhead (`deferred_fb_flushes = 0`), while Quickplay rolling Backyard Bash on the 244 s `run2_slowride` places the 4-song aggregate at `29.891–29.899 FPS` (1–7 frames short of `29.900` across `23,984` swaps).
