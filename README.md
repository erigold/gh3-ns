<h1 align="center">Guitar Hero III: Legends of Rock — Nintendo Switch port</h1>

This is an unofficial port of the Xbox 360 version of **Guitar Hero III: Legends of Rock** (2007). The port runs the original game's logic by statically recompiling its PowerPC executable to C++ with [ReXGlue](https://github.com/rexglue/rexglue-sdk) and building it for ARM64. The native Vulkan renderer runs on Mesa/NVK on Switch and on MoltenVK on Apple Silicon macOS. The Switch work here targets playable Quickplay at 720p.

This repository is a fork of [Guillerme Manhaes's original gh3-nx port](https://github.com/guillermedev75/gh3-nx).

> [!IMPORTANT]
> Use your own Xbox 360 disc and a supported dump. The original executable, game data, generated C++, compiled guest-code objects, and NRO remain on your machine. The SD package is for personal use.

## Current status

- The validated public-source Switch build boots in Switch Application Mode and passes a **4-game global PERF PASS** at 720p handheld (`29.952` new frames/s baseline; `29.933` new frames/s re-verified on `feature/custom-songs`, `p99` 33.63–33.67 ms, zero gaps >= 100 ms, 100% Full Combo on *Slow Ride* and *Hit Me With Your Best Shot*), with stage, HUD, controls, audio, and A/V sync verified on physical hardware.
- First-run cold-cache gameplay (0 KiB initial cache) completes a full song in Backyard Bash with the highway and notes visible from the start, zero SD I/O stalls on the render ring thread, and all three cache layers (`0x107` pipeline manifest, NVK driver cache, and optimized SPIR-V modules) persisted automatically for subsequent launches.
- **Custom Songs & Clone Hero Converter** are supported and verified end to end on physical Nintendo Switch using the original GH3 DLC engine: convert Clone Hero song folders (`.chart` / `.mid` + audio stems + `song.ini`) with [tools/gh3_convert.py](tools/gh3_convert.py) and drop the output folders into the Switch user data directory with no NRO recompile required.
- The native renderer and the emulated Xenos backend are available on macOS. Use windowed mode for host tests. Resizing can stall the MoltenVK drawable.
- The Switch performance configuration skips the bloom pass while preserving real depth-only shadow maps and properly cleared dynamic 256×512 crowd impostors (fixing the prior `gh3_native_skip_shadows` filter that skipped the crowd impostor alias clears, alongside the T24 4× alias height cap fix). Physical guitar tilt remains unverified.

## Switch performance checkpoint

The [December 12, 2026 PERF PASS checkpoint](docs/sessions/2026-12-12-switch-perf-pass.md) was measured on a physical Nintendo Switch OLED (Mariko) in handheld mode at **1280 × 720** internal scene and display output, with verified sys-clk clocks of **1785 MHz CPU, 614.4 MHz GPU, and 1600 MHz RAM**, NVK unified queue, a two-vblank handheld frame cap (`30 FPS` nominal), texture sign specialization enabled (`0x107` cache), the Switch achievement-toast repaint fix (`0011`), non-blocking log/cache writers (`0012` + `CacheWriterThread`), and guest job waits with `--gh3_recovery_vblank_step=2`.

| Measurement (December 12, 2026 integrated candidate) | Result |
| --- | --- |
| Four complete Quickplay games (`814.6 s` active gameplay) | **29.952 new frames/s** (`24,399 / 24,437` swaps, `1.56 / 1k` misses) |
| Frametimes across all 4 games | **33.33 ms p50**, **33.54–33.56 ms p95**, **33.63–33.69 ms p99** |
| Tail latency and worst 1-second window | **0 gaps >= 100 ms** (`max 66.87 ms`), worst 1 s **27–29 FPS** |
| Backyard Bash validation (*Slow Ride* / Easy) | **29.875 new frames/s**, **100% Full Combo** (`287/287`, 5★), `p99 33.69 ms` |
| Present fence wait (including after achievements) | **0.0 ms / 10 s** (0 waits across all runs) |
| First run with empty cache (0 KiB, Backyard Bash *Slow Ride*) | **29.175 new frames/s**, **287/287 notes completed** (highway visible from start, 0 SD stalls, 3 `0x107` cache layers saved) |
| Thermals (60 °C safety ceiling preserved) | **45.4–46.2 °C** maximum SoC temperature (`44.9–45.5 °C` board) |
| Audio & PCM sync | **48,323 PCM packets** (4 warm games) + **16,202** (cold), **0 invalid**, **0 logged audio errors** |

FPS counts newly accepted frontbuffers after PM4 submit. Compared against the earlier [December 8, 2026 checkpoint](docs/sessions/2026-12-08-switch-30fps.md) (`29.85 new frames/s`, `5.16 / 1k` misses, `23 FPS` worst second, and unexplained post-achievement `66.6 ms` p99 regressions), the integrated public-source build resolves both the achievement-toast Vulkan queue contention and residual `step(2,2)` vblank overshoots while making cold-cache startup playable end to end.

Clean-checkout verification on the public source tree passes `tools/setup_sdk.sh --check` (`16` `project8-sw` patches + `14` local patches on ReXGlue `f5337cd`), passes the host `pytest` suite (including `tests/test_custom_songs.py` catalog robustness tests), and builds a validated `NRO0` from scratch via Docker.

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

### Prepare a portable macOS ARM64 environment

The bootstrap command obtains the pinned Python, CMake, Ninja and GNU Make in the user cache. The pinned Make binary requires macOS 26 or newer. Supply authorized archives of devkitA64 15.2.0 with its Switch sysroot and tools, and the project's patched ReXGlue. The Runtime SDK and original XEX remain local inputs.

```bash
tools/bootstrap_game_builder.sh pin-local \
  --devkitpro /path/to/devkitpro-macos-arm64.tar.gz \
  --rexglue /path/to/rexglue-macos-arm64.tar.gz \
  --out out/builder-local-lock.json
tools/bootstrap_game_builder.sh --local-lock out/builder-local-lock.json build -- \
  --xex extracted/default.xex \
  --runtime-sdk /path/to/local/gh3-runtime-sdk.tar.gz \
  --out out/user-nro-portable
```

Use short paths without spaces for the toolchain cache and build output. The GCC 15.2 LTO makefile can split paths with spaces. The input XEX path can contain spaces and accented characters. See the [portable builder record](docs/sessions/2026-12-14-portable-game-builder.md) for archive layouts, offline recovery and the Windows x64 status.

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

### Controls

- macOS keyboard uses **1–5** for frets, **Up/Down** to strum, and **Enter** for Start when launched with `run-gh3.command`.
- The public Switch build uses the ReXGlue controller mapping and the original game's gamepad layout.
- The validated checkpoint's alternate guitar mapping used **A/B/Y/X/L** for the five frets, **Up/Down** on the D-pad to strum, **Plus** for Start, and **Minus** for Star Power.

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
- **Modular WebAssembly-ready core & official static web portal:** pure conversion logic (`tools/gh3_converter/core/`) has zero OS or filesystem dependencies, keeping `ffmpeg` isolated in [tools/gh3_converter/audio.py](tools/gh3_converter/audio.py). A verified 100% client-side web portal lives in [tools/web_converter/](tools/web_converter/) using Pyodide (`v0.27.5`, MPL-2.0) in a Web Worker, Web Audio API, and a freestanding 55 KB `xma1.wasm` build ([tools/gh3_converter/xma/build_wasm.sh](tools/gh3_converter/xma/build_wasm.sh)). It supports Clone Hero folders and `.zip` archives, metadata/difficulty previews, real progress, cancellation, and GitHub Pages hosting under `/gh3-ns/` ([.github/workflows/pages.yml](.github/workflows/pages.yml), manual `workflow_dispatch` only until release approval). Build and test locally under simulated `/gh3-ns/` hosting with:

```bash
python3 tools/web_converter/serve.py --port 8765 --base-path /gh3-ns
```

### Known limitations

- Catalog merging reads uncompressed `dl<N>_text.pak.xen` containers (matching standard Xbox 360 GH3 DLC, Onyx, and `tools/gh3_convert.py` output); compressed `.pak.xen` catalog metadata is not merged.
- Audio must be in GH3 Xbox 360 encrypted FSB3/XMA1 format paired with a matching `.dat.xen` index.
- If two packages define the exact same song checksum, the merger deduplicates deterministically by sorted folder name (the later folder wins).
- Do not manually edit `_gh3ns_catalog_cache/`; it is managed automatically by the port.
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

**Build and runtime.** [devkitPro](https://devkitpro.org/), [devkitA64](https://github.com/devkitPro/buildscripts), and [libnx](https://github.com/switchbrew/libnx) provide the Switch toolchain and runtime support. The graphics stack uses [Vulkan](https://www.khronos.org/vulkan/), [glslang](https://github.com/KhronosGroup/glslang), and [SPIRV-Tools](https://github.com/KhronosGroup/SPIRV-Tools). The macOS path uses [MoltenVK](https://github.com/KhronosGroup/MoltenVK) and [SDL](https://github.com/libsdl-org/SDL). ReXGlue uses its pinned [FFmpeg dependency](https://github.com/wmarti/FFmpeg) for audio decoding.

**Custom Songs and converter.** [Onyx Music Game Toolkit](https://github.com/mtolly/onyx) by Michael Tolly (`mtolly/onyx`, GPL-3.0) served as the technical reference for Neversoft PAK containers, big-endian GH3 QB metadata/chart structures, and GH3 FSB3/DAT packaging. The multi-song catalog merger ([src/custom_songs.h](src/custom_songs.h), [src/custom_songs.cpp](src/custom_songs.cpp)) and the Python converter ([tools/gh3_convert.py](tools/gh3_convert.py), [tools/gh3_converter/](tools/gh3_converter/)) are clean-room implementations; the standalone C99 XMA1 encoder in [tools/gh3_converter/xma/](tools/gh3_converter/xma/) (`xma_encode.c`, `xma_encode.h`, `xma_tables.h`) is bundled directly from `mtolly/onyx` under GPL-3.0. See [NOTICE](NOTICE) for the full breakdown of copied code versus technical references.

**Development and validation.** [Ghidra](https://ghidra-sre.org/) and REA were used for local binary analysis. [sys-clk](https://github.com/retronx-team/sys-clk), [nxlink](https://github.com/switchbrew/switch-tools), DBI FTP, and a T16C build of [sys-botbase](https://github.com/olliz0r/sys-botbase) supported clock validation, NRO transfer, and repeatable input. [Claude Code](https://www.anthropic.com/claude-code) assisted the original port. [OpenAI Codex](https://openai.com/codex/) assisted checkpoint reconstruction, hardware validation, and consolidation. **Google Gemini / Antigravity** assisted the December 2026 PERF PASS closure, Custom Songs reverse engineering, SDK DLC fix (`0014`), catalog merger implementation, and hardware verification.

## Roadmap

With 720p Switch performance, independent Custom Songs catalog merging, and the CLI Clone Hero song converter verified on physical hardware, the next milestone is packaging the WebAssembly-ready converter core and C99 XMA1 encoder into an optional browser-based conversion UI.

## License

The port is licensed under GPL-3.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Guitar Hero III and related marks belong to their respective owners, who have no affiliation with this project.
