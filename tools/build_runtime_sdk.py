#!/usr/bin/env python3
"""Build, package, and audit the game-free GH3 Switch Runtime SDK bundle.

Compiles the open-source CMake target ``gh3_runtime_open`` inside Docker without
mounting ``generated/`` or ``extracted/``, packages it with the prebuilt ReXGlue
Switch SDK libraries, Mesa/NVK driver libraries, guest-build headers, linker
scripts, license/corresponding-source notices, and a complete SHA-256 manifest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Exact 18 ReXGlue Switch static libraries linked by gh3 (verified from cmake/switch.cmake).
SDK_SWITCH_LIBS = [
    "libSPIRV-Tools-opt.a",
    "libSPIRV-Tools-link.a",
    "libSPIRV-Tools.a",
    "libSPIRV.a",
    "librexruntime.a",
    "librexgpu-xenos.a",
    "libaes128.a",
    "libmspack.a",
    "libo1heap.a",
    "liblibavcodec.a",
    "liblibavutil.a",
    "libspdlog.a",
    "libfmt.a",
    "libxxhash.a",
    "libglslang.a",
    "libMachineIndependent.a",
    "libGenericCodeGen.a",
    "libOSDependent.a",
    "libOGLCompiler.a",
]

NVK_DRIVER_LIBS = [
    "libvulkan.a",
    "libnak_rs.a",
]

# Open-source hook symbols permitted in libgh3_runtime_open.a (guest_waits.h + NEON kernels).
ALLOWED_GUEST_HOOK_SYMBOLS = {
    "sub_82172718",
    "sub_82172758",
    "sub_824CE958",
    "sub_8272C7C0",
    "sub_823CC530",
}

FORBIDDEN_ARCHIVE_PATTERNS = [
    re.compile(r"(^|/)default\.xex$", re.I),
    re.compile(r"(^|/)generated/", re.I),
    re.compile(r"(^|/)extracted/", re.I),
    re.compile(r"gh3_recomp\.\d+\.cpp", re.I),
    re.compile(r"\.(pak|fsb|dat|xex|iso|mid|chart)\.xen$", re.I),
]

LINK_WRAP_FLAGS = [
    "-Wl,--wrap=audoutAppendAudioOutBuffer",
    "-Wl,--wrap=threadCreate,--wrap=threadClose",
    "-Wl,--wrap=nvFenceWait,--wrap=nvGpuChannelKickoff,--wrap=nvMapCreate",
    "-Wl,--wrap=nvAddressSpaceAllocFixed,--wrap=nvioctlNvhostAsGpu_MapBufferEx",
    "-Wl,--wrap=armDCacheClean,--wrap=nwindowQueueBuffer,--wrap=bqDequeueBuffer",
    "-Wl,--wrap=svcSleepThread",
]

JOB_WAIT_UNITS = [36, 53, 59, 67, 72, 75, 80, 100, 116, 117, 125]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], cwd: Path | None = None, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        check=True,
        text=True,
        capture_output=capture,
    )


def git_rev(repo: Path, short: bool = False) -> str:
    try:
        args = ["git", "-C", str(repo), "rev-parse"]
        if short:
            args.append("--short=7")
        args.append("HEAD")
        return run_cmd(args, capture=True).stdout.strip()
    except Exception:
        return "unknown"


def parse_supported_dumps(header_path: Path) -> list[dict]:
    text = header_path.read_text(encoding="utf-8")
    pattern = re.compile(
        r'\{\s*"([0-9a-fA-F]{64})"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*(\d+)\s*\}'
    )
    dumps = []
    for m in pattern.finditer(text):
        dumps.append(
            {
                "sha256": m.group(1).lower(),
                "title_id": m.group(2),
                "release": m.group(3),
                "xex_size": int(m.group(4)),
            }
        )
    if not dumps:
        raise RuntimeError(f"No supported dumps parsed from {header_path}")
    return dumps


def probe_docker_toolchain(docker_image: str) -> dict:
    script = r"""
set -e
echo "gxx=$(/opt/devkitpro/devkitA64/bin/aarch64-none-elf-g++ --version | head -n 1)"
echo "gxx_dumpversion=$(/opt/devkitpro/devkitA64/bin/aarch64-none-elf-g++ -dumpfullversion -dumpversion)"
echo "ld=$(/opt/devkitpro/devkitA64/bin/aarch64-none-elf-ld --version | head -n 1)"
echo "cmake=$(cmake --version | head -n 1)"
echo "ninja=$(ninja --version)"
echo "python3=$(python3 --version)"
echo "libnx_specs_sha256=$(sha256sum /opt/devkitpro/libnx/switch.specs | awk '{print $1}')"
echo "elf2nro_sha256=$(sha256sum /opt/devkitpro/tools/bin/elf2nro | awk '{print $1}')"
echo "nacptool_sha256=$(sha256sum /opt/devkitpro/tools/bin/nacptool | awk '{print $1}')"
"""
    res = run_cmd(
        ["docker", "run", "--rm", "--platform", "linux/amd64", docker_image, "sh", "-c", script],
        capture=True,
    )
    info: dict[str, str] = {"docker_image": docker_image}
    for line in res.stdout.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k.strip()] = v.strip()
    return info


def build_runtime_open_archive(
    build_dir: Path,
    driver_sdk: Path,
    docker_image: str,
    jobs: int,
    job_waits: bool,
) -> tuple[Path, Path, float]:
    """Compile CMake target gh3_runtime_open inside Docker without generated/ or extracted/."""
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    driver_real = driver_sdk.resolve()
    sdk_real = (ROOT / "sdk").resolve()
    t0 = time.monotonic()
    cmd = [
        "docker", "run", "--rm", "--platform", "linux/amd64",
        "-v", f"{ROOT / 'CMakeLists.txt'}:/src/CMakeLists.txt:ro",
        "-v", f"{ROOT / 'cmake'}:/src/cmake:ro",
        "-v", f"{ROOT / 'src'}:/src/src:ro",
        "-v", f"{sdk_real}:/src/sdk:ro",
        "-v", f"{driver_real}:/driver-sdk:ro",
        "-v", f"{build_dir.resolve()}:/build",
        docker_image,
        "sh", "-ec",
        (
            "test ! -e /src/generated && test ! -e /src/extracted && "
            "cmake -S /src -B /build -G Ninja "
            "-DCMAKE_BUILD_TYPE=Release "
            "-DGH3_SWITCH=ON "
            "-DGH3_RUNTIME_OPEN_ONLY=ON "
            f"-DGH3_SWITCH_JOB_WAITS={'ON' if job_waits else 'OFF'} "
            "-DCMAKE_TOOLCHAIN_FILE=/src/cmake/switch-rexglue-gcc.cmake "
            "-DREXSDK_DIR=/src/sdk "
            "-DREXGLUE_SWITCH_NVK_SDK=/driver-sdk && "
            f"cmake --build /build --target gh3_runtime_open -j {jobs}"
        ),
    ]
    run_cmd(cmd)
    elapsed = round(time.monotonic() - t0, 3)

    archive = build_dir / "libgh3_runtime_open.a"
    version_h = build_dir / "rexglue-sdk" / "include" / "rex" / "version.h"
    if not archive.is_file():
        raise RuntimeError(f"Expected archive missing: {archive}")
    if not version_h.is_file():
        raise RuntimeError(f"Expected generated header missing: {version_h}")
    return archive, version_h, elapsed


def write_distribution_md(path: Path, git_sha: str, sdk_sha: str, version: str) -> None:
    content = f"""# GH3 Switch Runtime SDK — Distribution & Corresponding Source

- **Bundle version:** `{version}`
- **gh3-ns repository:** `https://github.com/erigold/gh3-ns` (commit `{git_sha}`)
- **ReXGlue SDK base commit:** `{sdk_sha}` (+ patches in `patches/` of `erigold/gh3-ns`)
- **Mesa/NVK Switch driver:** built from `tools/build_mesa.sh` and `patches/mesa-switch/` in `erigold/gh3-ns`

## Content Guarantee

This Runtime SDK bundle contains **zero proprietary game files, zero `default.xex` bytes,
zero `DATA/` assets, and zero recompiled guest functions**. It was built inside an isolated
container with neither `generated/` nor `extracted/` mounted.

Users must supply their own legally dumped Guitar Hero III Xbox 360 `default.xex` (verified
against `config/supported_dumps.json`) and `DATA/` directory locally to build and run the port.

## License & Corresponding Source Obligations

- **GH3 Switch native renderer (`src/native/`):** GNU General Public License v3.0 (GPL-3.0).
  Complete corresponding source is available in `https://github.com/erigold/gh3-ns` at commit `{git_sha}`.
- **ReXGlue SDK (`sdk/`):** BSD-3-Clause with third-party components (FFmpeg LGPL/GPL,
  SPIRV-Tools Apache-2.0, glslang BSD/MIT, fmt MIT, spdlog MIT, SIMDe MIT, ImGui MIT,
  toml++ MIT, xxHash BSD-2-Clause, o1heap MIT, mspack LGPL-2.1).
- **Mesa/NVK (`lib/nvk/`):** MIT / Apache-2.0 / compatible open-source licenses; exact patches
  and build script live in `patches/mesa-switch/` and `tools/build_mesa.sh`.
- `LICENSES.txt` contains the project license and notices. See the component
  sources for their respective license texts and corresponding-source terms.
"""
    path.write_text(content, encoding="utf-8")


def write_guest_build_cmake(path: Path) -> None:
    nro_author = (ROOT / "cmake" / "nro-author.txt").read_text(encoding="utf-8").strip()
    content = r"""# Standalone Switch guest builder consuming a prebuilt GH3 Runtime SDK bundle.
# Compiles user-generated gh3_recomp C++ sources from default.xex and links them
# against libgh3_runtime_open.a + ReXGlue SDK + Mesa/NVK into gh3.nro.
cmake_minimum_required(VERSION 3.25)
project(gh3_user_build LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(GH3_RUNTIME_SDK "" CACHE PATH "Extracted GH3 Runtime SDK bundle directory")
set(GH3_GENERATED_DIR "" CACHE PATH "User-generated default.xex C++ directory")
set(GH3_SWITCH_JOB_WAITS ON CACHE BOOL "Apply Switch job waits to 11 guest units")
set(GH3_LTO_JOBS 6 CACHE STRING "GCC LTO link/compile parallelism")
set(GH3_NRO_NAME "Guitar Hero III: Legends of Rock" CACHE STRING "NACP title")
set(GH3_NRO_AUTHOR "@NRO_AUTHOR@" CACHE STRING "NACP author")
set(GH3_NRO_VERSION "0.6.0-builder" CACHE STRING "NACP version")
set(GH3_NRO_ICON "" CACHE FILEPATH "Optional custom 256x256 JPEG icon")

if(NOT EXISTS "${GH3_RUNTIME_SDK}/manifest.json")
    message(FATAL_ERROR "Invalid GH3_RUNTIME_SDK: missing manifest.json in '${GH3_RUNTIME_SDK}'")
endif()
if(NOT EXISTS "${GH3_GENERATED_DIR}/sources.cmake" OR NOT EXISTS "${GH3_GENERATED_DIR}/gh3_pch.h")
    message(FATAL_ERROR "Invalid GH3_GENERATED_DIR: missing sources.cmake or gh3_pch.h")
endif()

include("${GH3_GENERATED_DIR}/sources.cmake")
if(NOT GENERATED_SOURCES)
    message(FATAL_ERROR "sources.cmake produced empty GENERATED_SOURCES")
endif()

if(GH3_SWITCH_JOB_WAITS)
    find_package(Python3 REQUIRED COMPONENTS Interpreter)
    set(_jw_out "${CMAKE_CURRENT_BINARY_DIR}/guest-job-waits")
    set(_jw_script "${GH3_RUNTIME_SDK}/tools/prepare_switch_job_waits.py")
    foreach(_unit IN ITEMS 36 53 59 67 72 75 80 100 116 117 125)
        set(_src "${GH3_GENERATED_DIR}/gh3_recomp.${_unit}.cpp")
        list(REMOVE_ITEM GENERATED_SOURCES "${_src}")
        list(APPEND _jw_inputs "${_src}")
        list(APPEND _jw_outputs "${_jw_out}/gh3_recomp.${_unit}.cpp")
    endforeach()
    add_custom_command(
        OUTPUT ${_jw_outputs}
        COMMAND Python3::Interpreter "${_jw_script}" "${GH3_GENERATED_DIR}" "${_jw_out}"
        DEPENDS "${_jw_script}" ${_jw_inputs}
        VERBATIM)
    list(APPEND GENERATED_SOURCES ${_jw_outputs})
endif()

add_library(gh3_recomp OBJECT ${GENERATED_SOURCES})
target_compile_definitions(gh3_recomp PRIVATE
    REX_HAS_VULKAN=1
    SPDLOG_COMPILED_LIB
    SPDLOG_FMT_EXTERNAL)
target_include_directories(gh3_recomp PRIVATE
    "${GH3_RUNTIME_SDK}/include"
    "${GH3_RUNTIME_SDK}/include/src"
    "${GH3_GENERATED_DIR}"
    "${GH3_RUNTIME_SDK}/include/sdk"
    "${GH3_RUNTIME_SDK}/include/simde"
    "${GH3_RUNTIME_SDK}/include/simde/simde"
    "${GH3_RUNTIME_SDK}/include/fmt"
    "${GH3_RUNTIME_SDK}/include/spdlog"
    "${GH3_RUNTIME_SDK}/include/vulkan"
    "${GH3_RUNTIME_SDK}/include/vma")
target_include_directories(gh3_recomp SYSTEM PRIVATE
    "${GH3_RUNTIME_SDK}/include/tomlplusplus"
    "${GH3_RUNTIME_SDK}/include/spirv-tools")
target_precompile_headers(gh3_recomp PRIVATE "${GH3_GENERATED_DIR}/gh3_pch.h")
target_compile_options(gh3_recomp PRIVATE
    -fno-tree-slp-vectorize
    -fno-tree-vectorize
    -flto=${GH3_LTO_JOBS}
    -fno-fat-lto-objects)

# Executable links user-compiled guest objects against the prebuilt game-free Runtime SDK.
add_executable(gh3 $<TARGET_OBJECTS:gh3_recomp>)
set_target_properties(gh3 PROPERTIES LINKER_LANGUAGE CXX)

set(_sdk_lib "${GH3_RUNTIME_SDK}/lib/sdk")
set(_nvk_lib "${GH3_RUNTIME_SDK}/lib/nvk")
set(_open_lib "${GH3_RUNTIME_SDK}/lib/libgh3_runtime_open.a")

target_link_directories(gh3 PRIVATE "${_nvk_lib}")
target_link_options(gh3 PRIVATE
    -flto=${GH3_LTO_JOBS}
    -flto-partition=balanced
    "-Wl,--section-ordering-file,${GH3_RUNTIME_SDK}/config/orden_funciones.ld"
    "-Wl,--whole-archive,${_open_lib},${_sdk_lib}/librexruntime.a,${_sdk_lib}/librexgpu-xenos.a,--no-whole-archive"
    "LINKER:--wrap=audoutAppendAudioOutBuffer"
    "LINKER:--wrap=threadCreate,--wrap=threadClose"
    "LINKER:--wrap=nvFenceWait,--wrap=nvGpuChannelKickoff,--wrap=nvMapCreate"
    "LINKER:--wrap=nvAddressSpaceAllocFixed,--wrap=nvioctlNvhostAsGpu_MapBufferEx"
    "LINKER:--wrap=armDCacheClean,--wrap=nwindowQueueBuffer,--wrap=bqDequeueBuffer"
    "LINKER:--wrap=svcSleepThread")

target_link_libraries(gh3 PRIVATE
    "${_sdk_lib}/libSPIRV-Tools-opt.a"
    "${_sdk_lib}/libSPIRV-Tools-link.a"
    "${_sdk_lib}/libSPIRV-Tools.a"
    "${_sdk_lib}/librexruntime.a"
    "${_sdk_lib}/librexgpu-xenos.a"
    "${_sdk_lib}/libSPIRV-Tools-opt.a"
    "${_sdk_lib}/libSPIRV-Tools.a"
    "${_sdk_lib}/librexruntime.a"
    "${_sdk_lib}/libaes128.a"
    "${_sdk_lib}/libmspack.a"
    "${_sdk_lib}/libo1heap.a"
    "${_sdk_lib}/liblibavcodec.a"
    "${_sdk_lib}/liblibavutil.a"
    "${_sdk_lib}/libspdlog.a"
    "${_sdk_lib}/libfmt.a"
    "${_sdk_lib}/libxxhash.a"
    "${_sdk_lib}/libSPIRV.a"
    "${_sdk_lib}/libglslang.a"
    "${_sdk_lib}/libMachineIndependent.a"
    "${_sdk_lib}/libGenericCodeGen.a"
    "${_sdk_lib}/libOSDependent.a"
    "${_sdk_lib}/libOGLCompiler.a"
    vulkan nak_rs expat zstd z nx
    vulkan nak_rs expat zstd z nx
    stdc++ m)

if(NOT GH3_NRO_ICON)
    set(GH3_NRO_ICON "${GH3_RUNTIME_SDK}/config/icon.jpg")
endif()

find_program(REXGLUE_NACPTOOL nacptool HINTS "${DEVKITPRO}/tools/bin" NO_DEFAULT_PATH REQUIRED)
find_program(REXGLUE_ELF2NRO elf2nro HINTS "${DEVKITPRO}/tools/bin" NO_DEFAULT_PATH REQUIRED)

add_custom_command(TARGET gh3 POST_BUILD
    COMMAND "${REXGLUE_NACPTOOL}" --create "${GH3_NRO_NAME}" "${GH3_NRO_AUTHOR}" "${GH3_NRO_VERSION}"
        "${CMAKE_CURRENT_BINARY_DIR}/gh3.nacp"
    COMMAND "${CMAKE_COMMAND}" -E copy "$<TARGET_FILE:gh3>"
        "${CMAKE_CURRENT_BINARY_DIR}/gh3.stripped.elf"
    COMMAND "${CMAKE_STRIP}" --strip-all "${CMAKE_CURRENT_BINARY_DIR}/gh3.stripped.elf"
    COMMAND "${REXGLUE_ELF2NRO}" "${CMAKE_CURRENT_BINARY_DIR}/gh3.stripped.elf"
        "${CMAKE_CURRENT_BINARY_DIR}/gh3.nro"
        "--nacp=${CMAKE_CURRENT_BINARY_DIR}/gh3.nacp"
        "--icon=${GH3_NRO_ICON}"
    COMMENT "Packaging gh3.nro from Runtime SDK + user guest objects"
    VERBATIM)
"""
    path.write_text(content.replace("@NRO_AUTHOR@", nro_author), encoding="utf-8")


def copy_tree_clean(src: Path, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns(".DS_Store", "__pycache__", "*.pyc", ".git"),
    )


def audit_bundle(bundle_dir: Path, tarball: Path, docker_image: str) -> dict:
    """Audit extracted bundle, tarball members, and binary archive symbols."""
    findings: list[str] = []

    # 1. Run repo's check_no_game_content.sh on bundle_dir.
    res = subprocess.run(
        ["bash", str(ROOT / "tools" / "check_no_game_content.sh"), str(bundle_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        findings.append(f"check_no_game_content.sh failed: {res.stdout}\n{res.stderr}")

    # 2. Verify every member of tarball against forbidden patterns + manifest SHA-256.
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    manifest_files = {entry["path"]: entry for entry in manifest["files"]}

    tar_members = 0
    with tarfile.open(tarball, "r:gz") as tf:
        archive_files = set()
        for m in tf.getmembers():
            tar_members += 1
            for pat in FORBIDDEN_ARCHIVE_PATTERNS:
                if pat.search(m.name):
                    findings.append(f"Forbidden tarball member: {m.name}")
            if m.isdir():
                continue
            rel = m.name.removeprefix(f"{bundle_dir.name}/")
            if not m.isfile() or rel == m.name or rel in archive_files:
                findings.append(f"Unexpected tarball member: {m.name}")
                continue
            archive_files.add(rel)
            if rel == "manifest.json":
                with tf.extractfile(m) as f:
                    if f.read() != (bundle_dir / rel).read_bytes():
                        findings.append("Manifest in tarball differs from the SDK manifest")
                continue
            entry = manifest_files.get(rel)
            if entry is None or m.size != entry["size"]:
                findings.append(f"Unexpected tarball size or path: {m.name}")
                continue
            with tf.extractfile(m) as f:
                digest = hashlib.sha256()
                for block in iter(lambda: f.read(1 << 20), b""):
                    digest.update(block)
                if digest.hexdigest() != entry["sha256"]:
                    findings.append(f"Tarball SHA-256 mismatch for {rel}")
        for rel in manifest_files.keys() - archive_files:
            findings.append(f"Manifest file missing in tarball: {rel}")
        if "manifest.json" not in archive_files:
            findings.append("Tarball is missing its manifest")

    for rel, meta in manifest_files.items():
        fpath = bundle_dir / rel
        if not fpath.is_file():
            findings.append(f"Manifest file missing on disk: {rel}")
            continue
        actual_sha = sha256_file(fpath)
        if actual_sha != meta["sha256"]:
            findings.append(f"SHA-256 mismatch for {rel}: {actual_sha} != {meta['sha256']}")

    # 3. Inspect defined symbols in EVERY .a library using devkitA64 nm inside Docker.
    nm_script = r"""
set -e
NM=/opt/devkitpro/devkitA64/bin/aarch64-none-elf-nm
for lib in $(find /bundle/lib -name "*.a" | sort); do
  echo "===LIB:${lib#/bundle/}==="
  symbols=$("$NM" --defined-only "$lib") || exit 1
  printf '%s\n' "$symbols" | awk '$3 ~ /^(sub_82|__imp__sub_82|PPCImageConfig|PPCFuncMappings)/ {print $3}'
done
"""
    nm_res = run_cmd(
        [
            "docker", "run", "--rm", "--platform", "linux/amd64",
            "-v", f"{bundle_dir.resolve()}:/bundle:ro",
            docker_image, "sh", "-c", nm_script,
        ],
        capture=True,
    )
    current_lib = ""
    symbol_audit: dict[str, list[str]] = {}
    for line in nm_res.stdout.splitlines():
        if line.startswith("===LIB:") and line.endswith("==="):
            current_lib = line[7:-3]
            symbol_audit[current_lib] = []
        elif line.strip():
            sym = line.strip()
            symbol_audit.setdefault(current_lib, []).append(sym)
            if current_lib == "lib/libgh3_runtime_open.a" and sym in ALLOWED_GUEST_HOOK_SYMBOLS:
                continue
            findings.append(f"Unexpected guest symbol '{sym}' defined in {current_lib}")

    # 4. Scan libgh3_runtime_open.a for XEX2 magic / proprietary filename leakage.
    raw_open = (bundle_dir / "lib" / "libgh3_runtime_open.a").read_bytes()
    if b"XEX2" in raw_open:
        findings.append("XEX2 magic bytes found in libgh3_runtime_open.a")

    report = {
        "status": "PASS" if not findings else "FAIL",
        "check_no_game_content": res.stdout.strip(),
        "tar_members": tar_members,
        "manifest_file_count": len(manifest_files),
        "libraries_audited": len(symbol_audit),
        "allowed_guest_hooks_found": sorted(symbol_audit.get("lib/libgh3_runtime_open.a", [])),
        "unexpected_guest_symbols": len(findings),
        "findings": findings,
    }
    if findings:
        raise RuntimeError("Runtime SDK audit FAILED:\n" + "\n".join(findings))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and audit the GH3 Switch Runtime SDK bundle")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "runtime-sdk")
    parser.add_argument("--docker-image", default="gh3-switch-clang")
    parser.add_argument("--driver-sdk", type=Path, default=ROOT / "out" / "driver-sdk")
    parser.add_argument("--sdk-libs-dir", type=Path, default=ROOT / "sdk" / "out" / "switch-arm64")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--version", default="")
    parser.add_argument("--no-job-waits", action="store_true")
    args = parser.parse_args(argv)

    t_total_0 = time.monotonic()
    git_sha_full = git_rev(ROOT, short=False)
    git_sha_short = git_rev(ROOT, short=True)
    sdk_sha_full = git_rev(ROOT / "sdk", short=False)
    version = args.version or f"0.6.0-{git_sha_short}"
    job_waits = not args.no_job_waits

    args.out.mkdir(parents=True, exist_ok=True)
    build_dir = args.out / "_cmake-runtime-open"
    bundle_name = f"gh3-runtime-sdk-{version}"
    bundle_dir = args.out / bundle_name
    if bundle_dir.exists():
        shutil.rmtree(bundle_dir)

    print(f"[1/5] Probing Docker toolchain ({args.docker_image})...")
    toolchain_info = probe_docker_toolchain(args.docker_image)

    print("[2/5] Compiling CMake target gh3_runtime_open (ZERO generated/extracted mounted)...")
    open_archive, version_h, open_build_s = build_runtime_open_archive(
        build_dir=build_dir,
        driver_sdk=args.driver_sdk,
        docker_image=args.docker_image,
        jobs=args.jobs,
        job_waits=job_waits,
    )

    print(f"[3/5] Staging bundle {bundle_name}...")
    (bundle_dir / "lib" / "sdk").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "lib" / "nvk").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "include" / "src").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "config").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "tools").mkdir(parents=True, exist_ok=True)
    (bundle_dir / "cmake").mkdir(parents=True, exist_ok=True)

    # Libraries
    shutil.copy2(open_archive, bundle_dir / "lib" / "libgh3_runtime_open.a")
    for lib_name in SDK_SWITCH_LIBS:
        src = args.sdk_libs_dir / lib_name
        if not src.is_file():
            raise FileNotFoundError(f"Missing prebuilt SDK library: {src}")
        shutil.copy2(src, bundle_dir / "lib" / "sdk" / lib_name)
    driver_lib_dir = args.driver_sdk.resolve() / "lib"
    for lib_name in NVK_DRIVER_LIBS:
        src = driver_lib_dir / lib_name
        if not src.is_file():
            raise FileNotFoundError(f"Missing prebuilt NVK driver library: {src}")
        shutil.copy2(src, bundle_dir / "lib" / "nvk" / lib_name)

    # Headers needed by gh3_recomp compilation
    copy_tree_clean(ROOT / "sdk" / "include", bundle_dir / "include" / "sdk")
    shutil.copy2(version_h, bundle_dir / "include" / "sdk" / "rex" / "version.h")
    copy_tree_clean(ROOT / "sdk" / "switch_compat", bundle_dir / "include" / "switch_compat")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "simde" / "simde", bundle_dir / "include" / "simde" / "simde")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "fmt" / "include", bundle_dir / "include" / "fmt")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "spdlog" / "include", bundle_dir / "include" / "spdlog")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "vulkan-headers" / "include", bundle_dir / "include" / "vulkan")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "vulkan-memory-allocator" / "include", bundle_dir / "include" / "vma")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "tomlplusplus" / "include", bundle_dir / "include" / "tomlplusplus")
    copy_tree_clean(ROOT / "sdk" / "thirdparty" / "spirv-tools" / "include", bundle_dir / "include" / "spirv-tools")
    for hdr in ("switch_job_waits.h", "supported_dumps.h", "guest_abi.h"):
        shutil.copy2(ROOT / "src" / hdr, bundle_dir / "include" / "src" / hdr)

    # Configs, linker script, toolchain, and scripts
    shutil.copy2(ROOT / "config" / "gh3_functions.toml", bundle_dir / "config" / "gh3_functions.toml")
    shutil.copy2(ROOT / "gh3_manifest.toml", bundle_dir / "config" / "gh3_manifest.toml")
    shutil.copy2(ROOT / "switch" / "orden_funciones.ld", bundle_dir / "config" / "orden_funciones.ld")
    shutil.copy2(ROOT / "switch" / "gh3.toml", bundle_dir / "config" / "gh3.toml")
    shutil.copy2(ROOT / "switch" / "icon.jpg", bundle_dir / "config" / "icon.jpg")
    shutil.copy2(ROOT / "cmake" / "switch-rexglue-gcc.cmake", bundle_dir / "cmake" / "switch-rexglue-gcc.cmake")

    supported_dumps = parse_supported_dumps(ROOT / "src" / "supported_dumps.h")
    (bundle_dir / "config" / "supported_dumps.json").write_text(
        json.dumps(supported_dumps, indent=2) + "\n", encoding="utf-8"
    )

    for script_name in (
        "split_register.py",
        "llamadas_diretas.py",
        "prepare_switch_job_waits.py",
        "check_nro.py",
        "check_xex.py",
    ):
        shutil.copy2(ROOT / "tools" / script_name, bundle_dir / "tools" / script_name)
    write_guest_build_cmake(bundle_dir / "tools" / "CMakeLists.txt")

    # Licenses + corresponding source info
    licenses_text = (
        (ROOT / "LICENSE").read_text(encoding="utf-8")
        + "\n\n========================================================================\n\n"
        + (ROOT / "NOTICE").read_text(encoding="utf-8")
    )
    (bundle_dir / "LICENSES.txt").write_text(licenses_text, encoding="utf-8")
    write_distribution_md(bundle_dir / "DISTRIBUTION.md", git_sha_full, sdk_sha_full, version)

    # Build complete SHA-256 manifest of every file in the bundle
    file_entries = []
    total_uncompressed = 0
    for p in sorted(bundle_dir.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(bundle_dir).as_posix()
        sz = p.stat().st_size
        total_uncompressed += sz
        file_entries.append({"path": rel, "size": sz, "sha256": sha256_file(p)})

    manifest = {
        "schema_version": 1,
        "bundle_name": bundle_name,
        "version": version,
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": {
            "repository": "https://github.com/erigold/gh3-ns",
            "git_commit": git_sha_full,
            "sdk_commit": sdk_sha_full,
            "game_content_included": False,
        },
        "abi": {
            "abi_version": 1,
            "target_triple": "aarch64-none-elf",
            "cpu_flags": "-march=armv8-a+crc+crypto -mtune=cortex-a57 -mtp=soft",
            "guest_compile_flags": [
                "-O3", "-DNDEBUG", "-std=gnu++23",
                "-fno-tree-slp-vectorize", "-fno-tree-vectorize",
                "-flto=6", "-fno-fat-lto-objects",
            ],
            "switch_job_waits": job_waits,
            "job_wait_units": JOB_WAIT_UNITS if job_waits else [],
            "link_wrap_flags": LINK_WRAP_FLAGS,
            "external_guest_symbols": [
                "PPCImageConfig",
                "PPCFuncMappings",
                "__imp__sub_82172718",
                "__imp__sub_82172758",
                "__imp__sub_824CE958",
            ],
            "gcc_lto_exact_version_required": toolchain_info.get("gxx_dumpversion", "unknown"),
        },
        "toolchain": toolchain_info,
        "supported_dumps": supported_dumps,
        "build_stats": {
            "gh3_runtime_open_build_seconds": open_build_s,
            "file_count": len(file_entries),
            "uncompressed_bytes": total_uncompressed,
        },
        "files": file_entries,
    }
    (bundle_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    print(f"[4/5] Creating {bundle_name}.tar.gz and recording its SHA-256...")
    tarball = args.out / f"{bundle_name}.tar.gz"
    if tarball.exists():
        tarball.unlink()
    with tarfile.open(tarball, "w:gz", compresslevel=6) as tf:
        for p in sorted(bundle_dir.rglob("*")):
            arcname = f"{bundle_name}/{p.relative_to(bundle_dir).as_posix()}"
            info = tf.gettarinfo(str(p), arcname=arcname)
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mtime = 0
            if p.is_file():
                with p.open("rb") as f:
                    tf.addfile(info, f)
            else:
                tf.addfile(info)

    tar_sha = sha256_file(tarball)
    tar_size = tarball.stat().st_size

    print("[5/5] Auditing Runtime SDK bundle (files, tarball, binary symbols, game content)...")
    audit = audit_bundle(bundle_dir, tarball, args.docker_image)

    # Clean intermediate cmake build dir so we don't keep bloat
    shutil.rmtree(build_dir, ignore_errors=True)

    summary = {
        "bundle_dir": str(bundle_dir),
        "tarball": str(tarball),
        "tarball_bytes": tar_size,
        "tarball_mib": round(tar_size / (1024 * 1024), 2),
        "tarball_sha256": tar_sha,
        "uncompressed_bytes": total_uncompressed,
        "uncompressed_mib": round(total_uncompressed / (1024 * 1024), 2),
        "gh3_runtime_open_build_seconds": open_build_s,
        "total_seconds": round(time.monotonic() - t_total_0, 3),
        "audit": audit,
    }
    (args.out / "runtime-sdk-summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
