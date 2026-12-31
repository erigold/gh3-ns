<h1 align="center">Guitar Hero III: Legends of Rock — Nintendo Switch port</h1>

This is an unofficial port of the Xbox 360 version of **Guitar Hero III: Legends of Rock** (2007). The port runs the original game's logic by statically recompiling its PowerPC executable to C++ with [ReXGlue](https://github.com/rexglue/rexglue-sdk) and building it for ARM64. The native Vulkan renderer runs on Mesa/NVK on Switch and on MoltenVK on Apple Silicon macOS. The Switch work here targets playable Quickplay at 720p.

This repository is a fork of [Guillerme Manhaes's original gh3-nx port](https://github.com/guillermedev75/gh3-nx).

> [!IMPORTANT]
> Use your own Xbox 360 disc and a supported dump. The original executable, game data, generated C++, compiled guest-code objects, and NRO remain on your machine. The SD package is for personal use.

## Installation options

**Web installer for players.** The official web installer checks your own game files in the browser, packages GH3-NS for installation or update, and provides the custom song converter. [Open the web installer](https://erigold.github.io/gh3-ns-installer/) · [Installation guide and supported browsers](https://github.com/erigold/gh3-ns-installer/blob/main/docs/INSTALL.md)

**Local build for developers and advanced users.** Build the port with your own supported `default.xex`, then copy the local package to your Switch microSD along with your game data. [Build from source](#build-from-source) · [Game Builder with a local Runtime SDK](#build-an-nro-from-a-local-runtime-sdk) · [Install the local package](#install-on-switch)

This repository hosts the port, Game Builder, and command-line song converter. The browser tools and their deployment live in the independent installer repository. [Installer source](https://github.com/erigold/gh3-ns-installer)

## Current status (`0.7.2` — Maintenance)

- **Resume HUD & dynamic vertex rendering hotfix (`0.7.2`):** Fixes intermittent HUD, ROCK meter, and highway corruption after resuming from long pauses ([issue #2](https://github.com/erigold/gh3-ns/issues/2)) by hashing small dynamic vertex and index ranges (`<= 8192 B`) directly from cached guest RAM instead of trust-skipping via `ChangeDetector`, while also superseding the `0.7.1` Downloaded Songs workaround. [Release notes](https://github.com/erigold/gh3-ns/releases/tag/v0.7.2)

- **Two-Player Local Multiplayer & Native Controller Support (`Phase 10.0` / `10.1`):** Supports two-player local multiplayer using the game's original local modes with independent inputs across all three control modes (`Controller`, `Guitar Strumming`, `Guitar Tap`), independent Joy-Con motion sensors (Whammy and Star Power) per player, and automatic Nintendo Switch native **Change Grip/Order** (`hidShowControllerSupport`) when entering local multiplayer with fewer than two controllers assigned. Representative 2P Pro Face-Off handheld stock sessions ran at `29.990 FPS` warm / `29.912 FPS` cold (`0` gaps `>= 100 ms`, `0` audio underruns) on Switch OLED. See [docs/PHASE_10_0.md](docs/PHASE_10_0.md) and [docs/PHASE_10_1.md](docs/PHASE_10_1.md).
- **Validated Stock 30 FPS Performance (Combined4 PASS):** Single-player baseline passes the mandatory 4-song Quickplay **Combined4** stock battery on physical Nintendo Switch OLED at **720p handheld** with verified **stock clocks** (**1020.0 MHz CPU / 460.8 MHz GPU / 1331.2 MHz MEM**): **`29.965 FPS`** aggregate across `799.437 s` (`23,984` swaps, `p95 = 33.479 ms`, `p99 = 33.590 ms`, `0` gaps `>= 100 ms`, `0` active-gameplay audio underruns, `4/4` 5-star songs, `38.6–42.7 °C` SoC). See [docs/PHASE_9.md](docs/PHASE_9.md).
- **Automatic Shader & Pipeline Cache Preparation (`Phase 8.1`):** First-run cold-cache gameplay and Star Power activation compile missing gameplay pipelines asynchronously via a hybrid background path while automatically persisting all three cache layers (`0x107` pipeline manifest, NVK driver cache, and optimized SPIR-V modules). Corrupted SPIR-V entries are automatically validated, discarded, and regenerated without missing draw calls. See [docs/SHADER_CACHE_PREPARATION.md](docs/SHADER_CACHE_PREPARATION.md).
- **Three Control Modes & Independent Motion Sensitivity (`Phase 8.2` / `8.2.1`):**
  - **Controller** (default): original Xbox 360 gamepad mapping (`ZL/L/R/ZR/A` frets, no manual strum).
  - **Guitar Strumming:** alternate guitar mapping (`A/B/Y/X/L` frets + D-Pad Up/Down manual strum + optional Joy-Con motion effects).
  - **Guitar Tap:** standard Controller fret/chord mapping (`ZL/L/R/ZR/A`, no manual strum) combined with independent Joy-Con motion **Whammy** (with 6-DOF fused orientation) and **Star Power**, independently configurable sensitivities (`0.50`–`2.00`), and automatic recalibration on Joy-Con reconnect. See [docs/PHASE_8_2.md](docs/PHASE_8_2.md) and [docs/PHASE_8_2_1.md](docs/PHASE_8_2_1.md).
- **Five Languages & Cross-Language Saves:** English, French, German, Italian, and Spanish are selectable via `user_language` in `gh3.toml` (or through the optional GH3-NS Launcher) while sharing a unified cross-language save profile without losing progress.
- **Custom Songs & Clone Hero Converter:** External custom songs run through the original Xbox 360 GH3 DLC subsystem with automatic multi-song catalog merging (`_gh3ns_catalog_cache`) and no NRO recompile required. Convert Clone Hero folders via [tools/gh3_convert.py](tools/gh3_convert.py) or the [web converter](https://erigold.github.io/gh3-ns-installer/converter/).
- **Standalone & Optional Launcher:** GH3-NS runs completely independently from Homebrew Menu (Application Mode). The optional [GH3-NS Launcher](https://github.com/erigold/gh3-ns-launcher) (`1.0.2`) adds installation verification, GUI settings, wireless custom song transfer, achievements viewer, backup/restore, and update notifications.
- **macOS host support:** The native Vulkan renderer (MoltenVK) and emulated Xenos backend are available on Apple Silicon macOS for development and host testing (use windowed mode).

## Switch performance checkpoint (`0.6.0` stock clocks)

Measured on a physical **Nintendo Switch OLED (Mariko)** in **720p handheld mode** at verified **stock clocks (1020.0 MHz CPU, 460.8 MHz GPU, 1331.2 MHz MEM)** (`sys-clk` verified stock across 110 telemetry samples), using the frozen reproducible `0.6.0` NRO and default `gh3.toml` stock profile (`gh3_frame_vblanks_handheld = 2`, `gpu_specialize_texture_signs = true`, `gh3_native_async_gameplay_pipelines = true`, `gh3_recovery_vblank_step = 2`, `gh3_mixer_pcm_credits = true`):

| Measurement (`0.6.0` Combined4 Stock — `p9-combined4-r6`) | Result |
| --- | --- |
| Four complete Quickplay games (`799.437 s` active gameplay) | **29.965 new frames/s** (`23,955 / 23,984` fresh frames; historical gate `>= 29.900 FPS`) |
| Frametimes across all 4 games | **33.334 ms p50**, **33.479 ms p95**, **33.590 ms p99**, **66.692 ms p99.9** |
| Tail latency & gaps | **0 gaps >= 100 ms** (`max 67.002 ms`), `29` frames `> 50 ms` (`0.12%`), worst 1 s **26–27 FPS** |
| Song completion (Easy Quickplay replay) | **4/4 Passed, 5★ every song** (*Hit Me* 50,175 & 53,425 / 240 FC; *Slow Ride* 74,416 / 280 streak; *Talk Dirty* 93,173 / 367 streak) |
| Clocks & Thermals (`60 °C` ceiling) | **1020.0 / 460.8 / 1331.2 MHz** (110/110 stock), **38.6–42.7 °C** SoC (`40.4–43.6 °C` board) |
| Memory footprint | **442 MB** peak guest RAM, **3,281 MB** peak process memory |
| Audio & PCM sync | **51,689 PCM packets**, **0 invalid**, **0 missing gameplay frames**, **0 active-gameplay underruns** |
| Historical OC checkpoint reference | [December 12, 2026 OC PERF PASS](docs/sessions/2026-12-12-switch-perf-pass.md) · [December 20, 2026 Stock Release](docs/sessions/2026-12-20-stock-30fps-release.md) |

> [!NOTE]
> Performance figures are validated specifically on Nintendo Switch OLED (Mariko) in 720p handheld mode at stock clocks. Performance on other Switch hardware revisions or resolutions is not extrapolated from these measurements.

Clean-checkout verification on the public source tree passes `tools/setup_sdk.sh --check` (`16` `project8-sw` patches + `21` local patches on ReXGlue `f5337cd`), passes the host `pytest` suite (`39/39`), and produces bit-for-bit reproducible `NRO0` builds.

The [porting playbook](docs/porting-playbook.md) preserves the original author's October 2026 measurements and methods alongside the December 2026 Switch findings.

## Build from source

You need an Apple Silicon Mac for the documented host build and code generation, CMake 3.25 or newer, Ninja, Python 3, Clang, Git, Docker for the amd64 Switch toolchain, and a supported Xbox 360 dump. The container provides devkitA64, libnx, Switch portlibs, and shader tools. Put your original `default.xex` and `DATA/` in `extracted/`. The list of supported executables is in [src/supported_dumps.h](src/supported_dumps.h).

```bash
python3 -m venv .venv
.venv/bin/python -m pip install pytest
tools/setup_sdk.sh
tools/build_host_sdk.sh
.venv/bin/python -m pytest -q tests
GH3_BUILD_DIR=out/build/mac-arm64-p8sdk python3 tools/boot_test.py --frames 300 --timeout 180
GH3_BUILD_DIR=out/build/mac-arm64-p8sdk ./run-gh3.command --gh3_renderer=native
```

`tools/setup_sdk.sh` applies the pinned `project8-sw` series and the local patch series (`patches/rexglue-local/series`) to ReXGlue v0.10.0 (`f5337cd`). `tools/build_host_sdk.sh` generates the C++ from your executable.

```bash
docker build --platform linux/amd64 -t gh3-switch-clang docker/switch
tools/build_mesa.sh
docker run --rm --platform linux/amd64 \
  -e GH3_GIT_SHA=$(git rev-parse --short=7 HEAD) -v "$PWD:/project" -w /project \
  gh3-switch-clang sh -ec '
    cmake -S . -B build/switch -G Ninja -DCMAKE_BUILD_TYPE=Release \
      -DGH3_SWITCH=ON -DGH3_SWITCH_JOB_WAITS=ON \
      -DCMAKE_TOOLCHAIN_FILE=/project/cmake/switch-rexglue-gcc.cmake \
      -DREXSDK_DIR=/project/sdk -DREXGLUE_SWITCH_NVK_SDK=/project/out/driver-sdk
    cmake --build build/switch --target gh3 -j 6
  '
python3 tools/check_nro.py build/switch/gh3.nro
tools/make_sd_package.sh --nro build/switch/gh3.nro
```

For the validated 30 FPS handheld Switch profile, pair the `-DGH3_SWITCH_JOB_WAITS=ON` build with:

```toml
gh3_frame_vblanks_handheld = 2
gpu_specialize_texture_signs = true
gh3_native_pipeline_prewarm_incremental = false
gh3_recovery_worker_wait = true
gh3_recovery_wake_one = true
gh3_recovery_vblank_step = 2
gh3_mixer_pcm_credits = true
log_flush_level = "warn"
log_flush_interval = 8
```

The repo's generic icon is sufficient for packaging. You can generate a local icon from your own dump with `python3 tools/make_icon.py`. Docker's devkitA64 image tag and package repositories can change. Keep the toolchain image ID and input hashes with any measurements you want to reproduce byte for byte.

### Build an NRO from a local Runtime SDK

`tools/build_user_nro.py` validates the original `default.xex`, generates and compiles the guest from scratch, and links it with the game-free Runtime SDK. The builder uses ReXGlue on the host and devkitA64 in Docker by default. The NRO and SD directory are local outputs. Copy your own game files into the SD directory when installing.

```bash
python3 tools/build_user_nro.py \
  --xex extracted/default.xex \
  --runtime-sdk /path/to/local/gh3-runtime-sdk.tar.gz \
  --out out/user-nro-clean
```

See the [Phase 5.2 build record](docs/sessions/2026-12-13-game-builder.md) for the SDK boundary, toolchain, build metrics, and Switch results. The Runtime SDK remains a local build input.

On macOS arm64, use Python 3.12+, CMake, Ninja, a native patched ReXGlue executable and a devkitPro prefix matching the Runtime SDK. The prefix needs devkitA64, libnx, switch-tools, `switch-libexpat`, `switch-zlib` and `switch-libzstd`.

```bash
python3 tools/build_user_nro.py \
  --native-toolchain --devkitpro /path/to/devkitpro \
  --rexglue /path/to/native/rexglue \
  --xex extracted/default.xex \
  --runtime-sdk /path/to/local/gh3-runtime-sdk.tar.gz \
  --out out/user-nro-native
```

The builder verifies the SDK's GCC version, Switch ABI and libnx linker specs. The physical Switch ABBA comparison at Backyard Bash found no systematic regression attributable to the native builder. Intervals over 50 ms occurred in both builds. See the [native build and distribution notes](docs/sessions/2026-12-14-native-game-builder.md) for the toolchain pins, input hashes and performance measurements.

## Install on Switch

Add your original game files to the local package, then copy the `gh3-nx` directory to `sdmc:/switch/`.

```bash
mkdir -p out/sd/switch/gh3-nx/game
cp -R extracted/default.xex extracted/DATA out/sd/switch/gh3-nx/game/
```

```text
sdmc:/switch/gh3-nx/
  gh3-nx.nro
  gh3.toml
  LICENSES.txt
  game/
    default.xex
    DATA/
```

Start Homebrew Menu in **Application Mode** by holding **R** while launching an installed title. Then launch `gh3-nx.nro`. Album runs in Applet Mode and lacks the resources this port needs. The startup check confirms the SHA-256 of `game/default.xex` against the executable used for code generation.

### Controls, Motion Sensitivity & Languages (`gh3.toml`)

- **macOS keyboard:** **1–5** for frets, **Up/Down** to strum, and **Enter** for Start when launched with `run-gh3.command`.
- **Switch control modes (`input_control_mode` in `gh3.toml`):**
  - `"controller"` *(default for clean installs)*: standard Xbox 360 gamepad mapping (**ZL/L/R/ZR/A** frets, no manual strum, **Minus** Star Power, right stick Whammy).
  - `"guitar_strumming"`: alternate guitar mapping (**A/B/Y/X/L** frets, **D-Pad Up/Down** manual strum, **Plus** Start, **Minus** Star Power) with optional Joy-Con motion effects.
  - `"guitar_tap"`: standard gamepad fret/chord layout (**ZL/L/R/ZR/A**, no manual strum) with optional Joy-Con motion Whammy and Star Power.
  - Legacy `input_guitar_alt = true` configurations continue to work automatically when `input_control_mode` is omitted or empty.
- **Independent Joy-Con motion effects & sensitivity:**
  - `input_guitar_motion_physical = true|false` (master switch for physical Joy-Con motion in `guitar_strumming` or `guitar_tap`).
  - `input_guitar_motion_physical_whammy = true|false` (Joy-Con R 6-DOF tilt Whammy; fallback stick always preserved).
  - `input_guitar_motion_physical_star_power = true|false` (Joy-Con tilt Star Power; **Minus** button always preserved).
  - `input_guitar_motion_whammy_sensitivity = 1.0` (safe range `0.50`–`2.00`; higher values require less tilt).
  - `input_guitar_motion_star_power_sensitivity = 1.0` (safe range `0.50`–`2.00`; higher values require less lift).
  - Motion strumming via accelerometer/gyroscope is intentionally **not** included.
- **Languages (`user_language` in `gh3.toml`):** `1` English, `3` German, `4` French, `5` Spanish, `6` Italian. Switching languages preserves the same save slot (`Progress`).

## Custom Songs

Guitar Hero III on Switch supports external custom songs through the original Xbox 360 GH3 DLC subsystem — no gameplay engine rewrite and **no NRO recompile** per new song.

### Compatible package format

Each custom song lives in its own unpacked Xbox 360 GH3 DLC folder containing the standard Neversoft GH3 DLC files (such as the unpacked output produced by [Onyx Music Game Toolkit](https://github.com/mtolly/onyx)):

- `dl<N>.pak.xen` — DLC script package (optional or empty GH3 QB header).
- `dl<N>_text.pak.xen` (plus optional localized variants `_text_f`, `_text_g`, `_text_i`, `_text_s`) — uncompressed Neversoft PAK with big-endian GH3 QB metadata (`GH3_Download_Songs`, `download_songlist`, `download_songlist_props`).
- `dlc<id>_song.pak.xen` — song chart (`songs\dlc<id>.mid.qb`: notes, difficulties, fretbars, time signatures, Star Power, markers).
- `dlc<id>.fsb.xen` and `dlc<id>.dat.xen` — GH3-encrypted FSB3/XMA1 multi-stream audio (`preview`, `song`, `guitar`, `rhythm`) and sorted `.dat` stream table.

### Installation path

Copy each song folder under the game's ReXGlue user-data DLC directory (Title ID `415607F7`, Marketplace Content type `00000002`):

```text
sdmc:/switch/gh3-nx/gh3/0000000000000000/415607F7/00000002/
  my_custom_song_01/
    dl100001.pak.xen
    dl100001_text.pak.xen
    dlc100001_song.pak.xen
    dlc100001.fsb.xen
    dlc100001.dat.xen
  my_custom_song_02/
    ...
```

If `--user_data_root` is overridden in `gh3.toml` or launch arguments, place the `0000000000000000/415607F7/00000002/` hierarchy under that directory instead. Original disc files under `game/` and saved progress under `B13EBABEBABEBABE/415607F7/00000001/` remain untouched.

### Adding, updating, and removing songs

- **Add a song:** copy its unpacked folder into `.../0000000000000000/415607F7/00000002/` and launch GH3. Open **Quickplay → Setlist → L (Downloads)** (`DOWNLOADED SONGS`).
- **Update a song:** replace the files inside its folder; the changed file size/mtime automatically invalidates and rebuilds the merged catalog on the next launch.
- **Remove a song:** delete its folder; the catalog rebuilds automatically on next boot (and deletes `_gh3ns_catalog_cache/` when fewer than two packages remain).

### Automatic catalog cache (`_gh3ns_catalog_cache`)

Stock GH3 only loads the single highest-numbered `dl<N>_text.pak.xen` across mounted DLC packages, which hides songs from other folders. At startup (`OnPostSetup`), [src/custom_songs.cpp](src/custom_songs.cpp) scans all song folders under `.../415607F7/00000002/`:

- **0 or 1 package:** no synthetic cache is created (any stale `_gh3ns_catalog_cache/` is removed), and GH3 loads the single package directly.
- **2 or more packages:** extracts `download_songlist_props` from every valid package (including legitimate multi-song Xbox 360 DLC packs), deduplicates by song checksum, sorts alphabetically by title, and writes a merged `dl2000000000.pak.xen` + 5 localized `dl2000000000_text*.pak.xen` into `_gh3ns_catalog_cache/` using atomic `.tmp` → rename writes.
- **Fast-path & crash recovery:** a `.manifest_sig` signature file is written last; unchanged libraries skip rebuild in under 1 ms, while any interrupted or truncated write is detected and rebuilt cleanly on the next boot.
- **Fault isolation:** incomplete folders or corrupted/malformed PAK/QB files are skipped without blocking boot or preventing valid custom songs and original disc songs from loading.

### Clone Hero Song Converter (`tools/gh3_convert.py`)

This repository includes a standalone CLI converter ([tools/gh3_convert.py](tools/gh3_convert.py) and [tools/gh3_converter/](tools/gh3_converter/)) that converts Clone Hero song folders into unpacked Xbox 360 / GH3 Switch DLC packages ready to copy directly into `.../0000000000000000/415607F7/00000002/`.

**Prerequisites:** `ffmpeg` on `PATH` and a C99 compiler (`cc`) to auto-build the bundled standalone XMA1 encoder (`out/tools/xma1_enc`) on first run.

```bash
# Convert a single Clone Hero song folder
python3 tools/gh3_convert.py /path/to/song-folder --out /path/to/output/my_song

# Batch-convert a library directory (or set GH3_CLONE_HERO_SONGS)
python3 tools/gh3_convert.py --batch /path/to/songs-root --out /path/to/output-root --json-report

# Validate chart/audio compatibility without encoding
python3 tools/gh3_convert.py /path/to/song-folder --dry-run
```

**Supported Clone Hero features:**

- **Charts:** `.chart` (Moonscraper / Clone Hero) and `.mid` (Rock Band / Clone Hero MIDI) with variable BPM, time signatures, sections, Star Power phrases, forced HOPO/strum flags (mapped to GH3's bit-5 HOPO flip), and all available 5-fret guitar and bass/rhythm difficulties (`easy`, `medium`, `hard`, `expert`).
- **Audio:** `.ogg`, `.opus`, `.mp3`, `.wav`, and `.flac` — both single-track (`song.*` / `guitar.*`) and multi-stem (`song.*` + `guitar.*` + `rhythm.*`/`bass.*` + `drums*` + `vocals*` + `keys*`), encoded into GH3-encrypted FSB3/XMA1 with sorted `.dat.xen` stream tables and automatic lead-in padding (`>= 3 s` before the first note).
- **Deterministic & reproducible:** stable collision-safe IDs (`ch_<slug>_<hash8>` + `dl<digits>`), bit-exact reproducible output, and automatic collision deduplication in `--batch` mode.
- **Explicit handling of unsupported features:**
  - Tap notes are converted to forced HOPOs (reported in warnings).
  - Open notes default to green (`--open-notes green`, or `--open-notes drop` to omit).
  - Non-GH3 tracks (drums, vocals, keys, 6-fret GHL guitar) are ignored with explicit warnings; songs without any 5-fret guitar track fail cleanly with a descriptive error.
  - Missing difficulties (e.g. Expert-only charts) are preserved accurately as empty tracks rather than synthesized silently.
- **WebAssembly-ready core.** The pure Python conversion core keeps `ffmpeg` in the native audio path. The freestanding XMA1 build and native/WASM equivalence tests remain part of this repository. [Audio code](tools/gh3_converter/audio.py) · [WASM build script](tools/gh3_converter/xma/build_wasm.sh)
- **Web song converter.** Convert Clone Hero folders and ZIP archives in the browser with Pyodide, the Web Audio API, and the XMA1 WebAssembly encoder. [Open the web converter](https://erigold.github.io/gh3-ns-installer/converter/)

### Known limitations

- **Distribution.** The verified `0.7.2` NRO is available through GitHub Releases and the web installer. Installation still requires your own supported Xbox 360 Multi5 game files. [GH3-NS v0.7.2](https://github.com/erigold/gh3-ns/releases/tag/v0.7.2)
- **Hardware coverage:** 30 FPS stock performance is validated on Nintendo Switch OLED (Mariko) in 720p handheld mode (`1020 / 460.8 / 1331.2 MHz`). Other Switch revisions (Erista/Lite) and non-720p resolutions are not extrapolated from these measurements.
- **Audio & Custom Songs:** Catalog merging reads uncompressed `dl<N>_text.pak.xen` containers (matching standard Xbox 360 GH3 DLC, Onyx, and `tools/gh3_convert.py` output); compressed `.pak.xen` catalog metadata is not merged. Audio must be in GH3 Xbox 360 encrypted FSB3/XMA1 format paired with a matching `.dat.xen` index.
- If two custom song packages define the exact same song checksum, the merger deduplicates deterministically by sorted folder name (the later folder wins).
- Do not manually edit `_gh3ns_catalog_cache/`; it is managed automatically by the port.
- Physical USB/wireless guitar controllers and accelerometer-based motion strumming are not supported.
- This repository does not distribute songs, charts, audio, or proprietary game scripts.

## How the original port was built

The initial port used an agent harness driven by short `claude -p` sessions gated by executable acceptance commands. The harness covered boot, frame captures, renderer parity, and skipped draws. The [porting playbook](docs/porting-playbook.md) records reusable findings.

- Splitting ReXGlue's roughly 60,000-call registration function reduced the registration rebuild from minutes to seconds.
- Static lookup of indirect-call targets was checked against runtime failures.
- The macOS windowed launch avoids a MoltenVK drawable stall observed with fullscreen immediate present.
- The native renderer expands rect, quad, and point lists on Metal, where geometry shaders are unavailable.
- The native renderer handles the original game's reuse of multisampled EDRAM for the stage.
- Scripted input and profiling over FTP provided repeatable gameplay and timing evidence.

## Credits

**Original port and renderer.** Guillerme Manhaes and contributors to [gh3-nx](https://github.com/guillermedev75/gh3-nx), [ReXGlue](https://github.com/rexglue/rexglue-sdk) and its [Xenia](https://github.com/xenia-project/xenia) lineage, [project8-sw](https://github.com/R-drg/project8-sw) by R-drg, [nfsmw-nx](https://github.com/StevensND/nfsmw-nx) by StevensND, and [mesa-switch](https://github.com/danfromtico/mesa-switch) for NVK on Horizon. See [NOTICE](NOTICE) for copied code and its licenses.

**Build and runtime.** [devkitPro](https://github.com/devkitPro), [devkitA64](https://github.com/devkitPro/buildscripts), and [libnx](https://github.com/switchbrew/libnx) provide the Switch toolchain and runtime support. The graphics stack uses [Vulkan](https://www.khronos.org/vulkan/), [glslang](https://github.com/KhronosGroup/glslang), and [SPIRV-Tools](https://github.com/KhronosGroup/SPIRV-Tools). The macOS path uses [MoltenVK](https://github.com/KhronosGroup/MoltenVK) and [SDL](https://github.com/libsdl-org/SDL). ReXGlue uses its pinned [FFmpeg dependency](https://github.com/wmarti/FFmpeg) for audio decoding.

**Custom Songs and converter.** [Onyx Music Game Toolkit](https://github.com/mtolly/onyx) by Michael Tolly (`mtolly/onyx`, GPL-3.0) served as the technical reference for Neversoft PAK containers, big-endian GH3 QB metadata/chart structures, and GH3 FSB3/DAT packaging. The multi-song catalog merger ([src/custom_songs.h](src/custom_songs.h), [src/custom_songs.cpp](src/custom_songs.cpp)) and the Python converter ([tools/gh3_convert.py](tools/gh3_convert.py), [tools/gh3_converter/](tools/gh3_converter/)) are clean-room implementations; the standalone C99 XMA1 encoder in [tools/gh3_converter/xma/](tools/gh3_converter/xma/) (`xma_encode.c`, `xma_encode.h`, `xma_tables.h`) is bundled directly from `mtolly/onyx` under GPL-3.0. See [NOTICE](NOTICE) for the full breakdown of copied code versus technical references.

**Development and validation.** [Ghidra](https://ghidra-sre.org/) and REA were used for local binary analysis. [sys-clk](https://github.com/retronx-team/sys-clk), [nxlink](https://github.com/switchbrew/switch-tools), DBI FTP, and a T16C build of [sys-botbase](https://github.com/olliz0r/sys-botbase) supported clock validation, NRO transfer, and repeatable input. [Claude Code](https://www.anthropic.com/claude-code) assisted the original port. [OpenAI Codex](https://openai.com/codex/) assisted checkpoint reconstruction, hardware validation, and consolidation. **Google Gemini / Antigravity** assisted the December 2026 PERF PASS closure, Custom Songs reverse engineering, SDK DLC fix (`0014`), catalog merger implementation, and hardware verification.

## Release status

`0.7.2` is a maintenance hotfix for the `0.7.x` release line. The optional GH3-NS Launcher remains at `1.0.2`. The release validation for the underlying multiplayer and stock-clock features is documented in [Phase 9](docs/PHASE_9.md), [Phase 10.0](docs/PHASE_10_0.md), and [Phase 10.1](docs/PHASE_10_1.md).

**Maintenance mode:** Active feature development of GH3-NS is concluded. Future updates are limited to concrete, reproducible defect fixes prioritizing stability, compatibility, and data integrity.

## License

The port is licensed under GPL-3.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Guitar Hero III and related marks belong to their respective owners, who have no affiliation with this project.
