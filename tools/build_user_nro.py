#!/usr/bin/env python3
"""Reproducible single-command GH3 Switch NRO builder from a clean default.xex.

Inputs:
  --xex <path/to/default.xex>            User's legally dumped GH3 Xbox 360 default.xex
  --runtime-sdk <path/to/bundle.tar.gz>  Prebuilt game-free GH3 Runtime SDK (tarball or dir)
  --out <output_dir>                     Destination for gh3.nro, SD package, and metrics JSON

Pipeline (never touches DATA/ and never reuses pre-existing generated/ or guest objects):
  1. Validate default.xex SHA-256, size, and XEX2 header against supported_dumps.json.
  2. Verify Runtime SDK manifest and Docker toolchain ABI match.
  3. Run ReXGlue codegen from scratch (+ split_register.py + llamadas_diretas.py).
  4. Compile all guest units (gh3_recomp + 10 Switch job-wait units) from scratch in Docker.
  5. Link guest objects against the prebuilt Runtime SDK and package gh3.nro.
  6. Run check_nro.py and section-level NRO inspection (plus optional reference comparison).
  7. Assemble ready-to-copy SD card layout (gh3.nro, gh3.toml, LICENSES.txt, game/).
  8. Write complete structured telemetry to <out>/build-metrics.json.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import resource
import shlex
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_size_bytes(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        if p.is_file() and not p.is_symlink():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def inspect_nro(path: Path) -> dict:
    b = path.read_bytes()
    if len(b) < 0x80:
        raise ValueError(f"NRO too small: {len(b)} bytes")
    magic = b[16:20]
    if magic != b"NRO0":
        raise ValueError(f"Invalid NRO magic: {magic!r}")
    nro_size = struct.unpack_from("<I", b, 24)[0]
    text_off, text_sz, ro_off, ro_sz, data_off, data_sz, bss_sz = struct.unpack_from("<7I", b, 32)
    build_id = b[64:96].hex()
    aset_magic = b[nro_size:nro_size + 4] if len(b) >= nro_size + 4 else b""
    info: dict = {
        "path": str(path),
        "total_bytes": len(b),
        "sha256": hashlib.sha256(b).hexdigest(),
        "nro_size": nro_size,
        "build_id": build_id,
        "sections": {
            "text": {
                "offset": text_off,
                "size": text_sz,
                "sha256": hashlib.sha256(b[text_off:text_off + text_sz]).hexdigest(),
            },
            "rodata": {
                "offset": ro_off,
                "size": ro_sz,
                "sha256": hashlib.sha256(b[ro_off:ro_off + ro_sz]).hexdigest(),
            },
            "data": {
                "offset": data_off,
                "size": data_sz,
                "sha256": hashlib.sha256(b[data_off:data_off + data_sz]).hexdigest(),
            },
            "bss": {"size": bss_sz},
        },
        "aset": {
            "present": aset_magic == b"ASET",
            "size": len(b) - nro_size,
            "sha256": hashlib.sha256(b[nro_size:]).hexdigest(),
        },
    }
    if aset_magic == b"ASET" and len(b) >= nro_size + 56:
        icon_off, icon_sz, nacp_off, nacp_sz, romfs_off, romfs_sz = struct.unpack_from("<6Q", b, nro_size + 8)
        icon = b[nro_size + icon_off:nro_size + icon_off + icon_sz]
        nacp = b[nro_size + nacp_off:nro_size + nacp_off + nacp_sz]
        info["aset"]["icon"] = {"size": icon_sz, "sha256": hashlib.sha256(icon).hexdigest()}
        info["aset"]["nacp"] = {
            "size": nacp_sz,
            "sha256": hashlib.sha256(nacp).hexdigest(),
            "title": nacp[0:0x200].split(b"\x00", 1)[0].decode(errors="replace"),
            "author": nacp[0x200:0x300].split(b"\x00", 1)[0].decode(errors="replace"),
            "version": nacp[0x3060:0x3070].split(b"\x00", 1)[0].decode(errors="replace"),
        }
        info["aset"]["romfs_size"] = romfs_sz
    return info


def compare_nros(built_path: Path, ref_path: Path) -> dict:
    built = inspect_nro(built_path)
    ref = inspect_nro(ref_path)
    section_diff = {}
    for sec in ("text", "rodata", "data"):
        b_s = built["sections"][sec]
        r_s = ref["sections"][sec]
        section_diff[sec] = {
            "size_equal": b_s["size"] == r_s["size"],
            "built_size": b_s["size"],
            "ref_size": r_s["size"],
            "sha256_equal": b_s["sha256"] == r_s["sha256"],
        }
    return {
        "byte_identical": built["sha256"] == ref["sha256"],
        "total_size_equal": built["total_bytes"] == ref["total_bytes"],
        "built_sha256": built["sha256"],
        "ref_sha256": ref["sha256"],
        "build_id_equal": built["build_id"] == ref["build_id"],
        "sections": section_diff,
        "icon_equal": built["aset"].get("icon", {}).get("sha256") == ref["aset"].get("icon", {}).get("sha256"),
        "nacp_equal": built["aset"].get("nacp", {}).get("sha256") == ref["aset"].get("nacp", {}).get("sha256"),
        "built_nacp": built["aset"].get("nacp", {}),
        "ref_nacp": ref["aset"].get("nacp", {}),
    }


def resolve_rexglue(explicit: Path | None) -> Path:
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.extend([
        ROOT / "out" / "sdk-install-local" / "bin" / "rexglue",
        ROOT / "out" / "sdk-install" / "bin" / "rexglue",
        ROOT / "tools" / "rexglue" / "mac-arm64" / "bin" / "rexglue",
    ])
    which_rg = shutil.which("rexglue")
    if which_rg:
        candidates.append(Path(which_rg))
    for c in candidates:
        if c and c.is_file() and os.access(c, os.X_OK):
            return c.resolve()
    raise FileNotFoundError(
        "rexglue binary not found. Pass --rexglue <path> or run tools/build_host_sdk.sh --sdk-only."
    )


def validate_xex(xex_path: Path, supported_dumps: list[dict]) -> dict:
    if not xex_path.is_file():
        raise FileNotFoundError(f"default.xex not found: {xex_path}")
    with xex_path.open("rb") as f:
        magic = f.read(4)
    if magic != b"XEX2":
        raise ValueError(f"Invalid XEX2 header ({magic!r}) in {xex_path}")
    size = xex_path.stat().st_size
    digest = sha256_file(xex_path)
    matched = next((d for d in supported_dumps if d["sha256"].lower() == digest), None)
    if not matched:
        expected = ", ".join(d["sha256"] for d in supported_dumps)
        raise ValueError(
            f"Unsupported default.xex SHA-256: {digest} ({size} bytes). Expected one of: {expected}"
        )
    return {
        "sha256": digest,
        "size": size,
        "title_id": matched["title_id"],
        "release": matched["release"],
    }


def extract_or_use_sdk(sdk_arg: Path, workdir: Path) -> tuple[Path, dict]:
    if sdk_arg.is_dir():
        sdk_dir = sdk_arg.resolve()
    elif sdk_arg.is_file():
        extract_root = workdir / "sdk_extracted"
        extract_root.mkdir(parents=True, exist_ok=True)
        with tarfile.open(sdk_arg, "r:*") as tf:
            tf.extractall(extract_root, filter="data")
        subdirs = [p for p in extract_root.iterdir() if p.is_dir()]
        sdk_dir = subdirs[0] if len(subdirs) == 1 and (subdirs[0] / "manifest.json").is_file() else extract_root
    else:
        raise FileNotFoundError(f"Runtime SDK not found: {sdk_arg}")

    manifest_path = sdk_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Runtime SDK missing manifest.json: {sdk_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    manifest_map = {e["path"]: e for e in manifest["files"]}
    for rel in ("lib/libgh3_runtime_open.a", "lib/sdk/librexruntime.a", "lib/nvk/libvulkan.a"):
        p = sdk_dir / rel
        if not p.is_file():
            raise FileNotFoundError(f"Runtime SDK missing required library: {rel}")
        if rel not in manifest_map:
            raise ValueError(f"Runtime SDK manifest is missing {rel}")
    for rel, entry in manifest_map.items():
        p = sdk_dir / rel
        if not p.resolve().is_relative_to(sdk_dir) or not p.is_file():
            raise ValueError(f"Invalid Runtime SDK path: {rel}")
        if p.stat().st_size != entry["size"] or sha256_file(p) != entry["sha256"]:
            raise ValueError(f"Runtime SDK integrity mismatch for {rel}")
    return sdk_dir, manifest


def run_docker_step(
    docker_image: str,
    mounts: list[tuple[Path, str, bool]],
    shell_script: str,
) -> dict:
    """Run a command inside Docker and capture wall time + cgroup peak memory."""
    wrapper = (
        "set -euo pipefail\n"
        f"{shell_script}\n"
        'PEAK=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null || '
        'cat /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null || echo 0)\n'
        'echo "__GH3_CGROUP_MEMORY_PEAK__=$PEAK"\n'
    )
    cmd = ["docker", "run", "--rm", "--platform", "linux/amd64"]
    for host_p, cont_p, ro in mounts:
        mode = ":ro" if ro else ""
        cmd.extend(["-v", f"{host_p.resolve()}:{cont_p}{mode}"])
    cmd.extend([docker_image, "bash", "-c", wrapper])

    t0 = time.monotonic()
    res = subprocess.run(cmd, text=True, capture_output=True)
    elapsed = round(time.monotonic() - t0, 3)

    peak_bytes = 0
    filtered_stdout = []
    for line in res.stdout.splitlines():
        if line.startswith("__GH3_CGROUP_MEMORY_PEAK__="):
            try:
                peak_bytes = int(line.split("=", 1)[1].strip())
            except ValueError:
                peak_bytes = 0
        else:
            filtered_stdout.append(line)

    if res.returncode != 0:
        tail_out = "\n".join(filtered_stdout[-40:])
        tail_err = "\n".join(res.stderr.splitlines()[-40:])
        raise RuntimeError(
            f"Docker step failed (exit {res.returncode}) after {elapsed}s.\n"
            f"--- stdout ---\n{tail_out}\n--- stderr ---\n{tail_err}"
        )

    return {
        "elapsed_seconds": elapsed,
        "cgroup_peak_ram_bytes": peak_bytes,
        "cgroup_peak_ram_mib": round(peak_bytes / (1024 * 1024), 2) if peak_bytes else 0.0,
        "stdout_tail": "\n".join(filtered_stdout[-15:]),
    }


def write_install_readme(path: Path, xex_sha: str, nro_sha: str) -> None:
    path.write_text(
        f"""GH3 Switch — SD Card Installation Package
=========================================

1. Copy the entire `switch/gh3-nx/` folder onto the root of your Switch SD card
   (`sdmc:/switch/gh3-nx/`).
2. Copy your own Guitar Hero III (Xbox 360) files into `sdmc:/switch/gh3-nx/game/`:
   - `sdmc:/switch/gh3-nx/game/default.xex` (SHA-256: {xex_sha})
   - `sdmc:/switch/gh3-nx/game/DATA/`
3. Launch Homebrew Menu via Title Takeover (hold R while opening an installed game;
   never Applet Mode) and start `gh3-nx.nro`.

Built NRO SHA-256: {nro_sha}
""",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build gh3.nro from a clean default.xex + Runtime SDK")
    parser.add_argument("--xex", type=Path, required=True, help="Path to user's original default.xex")
    parser.add_argument("--runtime-sdk", type=Path, required=True, help="Runtime SDK tarball (.tar.gz) or directory")
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument("--rexglue", type=Path, default=None, help="Path to rexglue codegen executable")
    parser.add_argument("--docker-image", default="gh3-switch-clang")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--nro-name", default="Guitar Hero III: Legends of Rock")
    parser.add_argument("--nro-author", default="Guillerme Manhaes")
    parser.add_argument("--nro-version", default="")
    parser.add_argument("--compare-nro", type=Path, default=None, help="Optional reference NRO to diff sections against")
    parser.add_argument("--keep-workdir", action="store_true", help="Keep temporary build workspace after completion")
    args = parser.parse_args(argv)

    t_total_0 = time.monotonic()
    args.out.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="gh3_user_build_", dir=str(args.out.resolve())))
    metrics: dict = {
        "started_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "RUNNING",
        "inputs": {
            "xex_size_bytes": args.xex.stat().st_size if args.xex.is_file() else 0,
            "runtime_sdk_is_tarball": args.runtime_sdk.is_file(),
            "runtime_sdk_bytes": args.runtime_sdk.stat().st_size if args.runtime_sdk.is_file() else 0,
            "docker_image": args.docker_image,
            "jobs": args.jobs,
        },
        "steps": {},
    }

    try:
        # Step 1: Extract/verify Runtime SDK
        print("[1/8] Loading and verifying Runtime SDK...")
        t0 = time.monotonic()
        sdk_dir, manifest = extract_or_use_sdk(args.runtime_sdk, workdir)
        metrics["steps"]["sdk_verify_seconds"] = round(time.monotonic() - t0, 3)
        metrics["runtime_sdk"] = {
            "bundle_name": manifest["bundle_name"],
            "version": manifest["version"],
            "abi_version": manifest["abi"]["abi_version"],
            "required_gcc_version": manifest["abi"]["gcc_lto_exact_version_required"],
            "runtime_sdk_sha256": sha256_file(args.runtime_sdk) if args.runtime_sdk.is_file() else None,
        }

        # Step 2: Validate default.xex against supported_dumps.json
        print("[2/8] Validating default.xex SHA-256 and XEX2 header...")
        t0 = time.monotonic()
        supported_dumps = json.loads((sdk_dir / "config" / "supported_dumps.json").read_text(encoding="utf-8"))
        xex_info = validate_xex(args.xex, supported_dumps)
        metrics["xex"] = xex_info
        metrics["steps"]["xex_validate_seconds"] = round(time.monotonic() - t0, 3)
        print(f"      OK: {xex_info['release']} ({xex_info['sha256'][:16]}...)")

        # Verify Docker GCC exact version matches Runtime SDK LTO contract
        gcc_check = run_docker_step(
            args.docker_image,
            [],
            'echo "GCC=$(/opt/devkitpro/devkitA64/bin/aarch64-none-elf-g++ -dumpfullversion -dumpversion)"',
        )
        docker_gcc = ""
        for line in gcc_check["stdout_tail"].splitlines():
            if line.startswith("GCC="):
                docker_gcc = line.split("=", 1)[1].strip()
        req_gcc = manifest["abi"]["gcc_lto_exact_version_required"]
        if docker_gcc != req_gcc:
            raise RuntimeError(f"GCC LTO ABI mismatch: Docker has {docker_gcc}, Runtime SDK requires {req_gcc}")

        # Step 3: Codegen from scratch (ZERO DATA/, ZERO pre-existing generated/)
        print("[3/8] Running ReXGlue codegen from clean default.xex...")
        rexglue_bin = resolve_rexglue(args.rexglue)
        cg_root = workdir / "codegen"
        (cg_root / "extracted").mkdir(parents=True)
        (cg_root / "config").mkdir(parents=True)
        (cg_root / "generated" / "default").mkdir(parents=True)
        shutil.copy2(args.xex, cg_root / "extracted" / "default.xex")
        shutil.copy2(sdk_dir / "config" / "gh3_functions.toml", cg_root / "config" / "gh3_functions.toml")
        shutil.copy2(sdk_dir / "config" / "gh3_manifest.toml", cg_root / "gh3_manifest.toml")

        t0 = time.monotonic()
        cg_log = cg_root / "codegen.stdout"
        with cg_log.open("w", encoding="utf-8") as lf:
            proc = subprocess.run(
                [str(rexglue_bin), "codegen", "gh3_manifest.toml"],
                cwd=str(cg_root),
                stdout=lf,
                stderr=subprocess.STDOUT,
                check=False,
            )
        if proc.returncode != 0:
            tail = "\n".join(cg_log.read_text(encoding="utf-8", errors="replace").splitlines()[-30:])
            raise RuntimeError(f"rexglue codegen failed (exit {proc.returncode}):\n{tail}")
        t_rexglue = round(time.monotonic() - t0, 3)

        # Post-codegen transform matching CMakeLists.txt gh3_codegen POST_BUILD (split_register.py).
        # Note: llamadas_diretas.py is NOT run by default because production Switch builds and
        # prepare_switch_job_waits.py expect standard weak sub_* call sites unless explicitly opted in.
        t_post0 = time.monotonic()
        gen_dir = cg_root / "generated" / "default"
        subprocess.run(
            [sys.executable, str(sdk_dir / "tools" / "split_register.py"), str(gen_dir / "gh3_register.cpp")],
            check=True,
        )
        recomp_cpps = sorted(str(p) for p in gen_dir.glob("gh3_recomp.*.cpp"))
        if not recomp_cpps:
            raise RuntimeError("Codegen produced zero gh3_recomp.*.cpp files")
        t_post = round(time.monotonic() - t_post0, 3)
        t_codegen_total = round(time.monotonic() - t0, 3)

        # Measure host child RSS peak (macOS returns bytes, Linux returns KiB)
        ru_rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        codegen_peak_mib = round(ru_rss / (1024 * 1024), 2) if sys.platform == "darwin" else round(ru_rss / 1024, 2)
        gen_cpp_files = list(gen_dir.glob("*.cpp"))
        gen_bytes = dir_size_bytes(gen_dir)
        metrics["steps"]["codegen"] = {
            "rexglue_seconds": t_rexglue,
            "postprocess_seconds": t_post,
            "total_seconds": t_codegen_total,
            "host_child_peak_ram_mib": codegen_peak_mib,
            "generated_cpp_count": len(gen_cpp_files),
            "generated_bytes": gen_bytes,
            "generated_mib": round(gen_bytes / (1024 * 1024), 2),
        }
        print(f"      OK: {len(gen_cpp_files)} .cpp ({round(gen_bytes/(1024*1024),1)} MiB) in {t_codegen_total}s")

        # Step 4: Compile guest objects (gh3_recomp) from scratch in Docker (ZERO DATA/ mounted!)
        print(f"[4/8] Compiling {len(gen_cpp_files)} guest units (gh3_recomp) from scratch in Docker (-j {args.jobs})...")
        build_dir = workdir / "build_switch"
        build_dir.mkdir(parents=True)
        nro_version = args.nro_version or manifest["version"]
        job_waits_flag = "ON" if manifest["abi"]["switch_job_waits"] else "OFF"

        compile_stats = run_docker_step(
            args.docker_image,
            [
                (sdk_dir, "/sdk", True),
                (gen_dir, "/generated", True),
                (build_dir, "/build", False),
            ],
            (
                "test ! -e /extracted && test ! -e /data\n"
                "cmake -S /sdk/tools -B /build -G Ninja "
                "-DCMAKE_BUILD_TYPE=Release "
                "-DCMAKE_TOOLCHAIN_FILE=/sdk/cmake/switch-rexglue-gcc.cmake "
                "-DGH3_RUNTIME_SDK=/sdk "
                "-DGH3_GENERATED_DIR=/generated "
                f"-DGH3_SWITCH_JOB_WAITS={job_waits_flag} "
                f"-DGH3_LTO_JOBS={args.jobs} "
                f'{shlex.quote("-DGH3_NRO_NAME=" + args.nro_name)} '
                f'{shlex.quote("-DGH3_NRO_AUTHOR=" + args.nro_author)} '
                f'{shlex.quote("-DGH3_NRO_VERSION=" + nro_version)}\n'
                f"cmake --build /build --target gh3_recomp -j {args.jobs}\n"
            ),
        )
        obj_bytes = dir_size_bytes(build_dir)
        metrics["steps"]["guest_compile"] = {
            **compile_stats,
            "build_dir_bytes": obj_bytes,
            "build_dir_mib": round(obj_bytes / (1024 * 1024), 2),
        }
        print(
            f"      OK: compiled in {compile_stats['elapsed_seconds']}s "
            f"(peak RAM {compile_stats['cgroup_peak_ram_mib']} MiB, objects {round(obj_bytes/(1024*1024),1)} MiB)"
        )

        # Step 5: Link gh3 + package gh3.nro in Docker
        print(f"[5/8] Linking guest objects with Runtime SDK and packaging gh3.nro (-flto={args.jobs})...")
        link_stats = run_docker_step(
            args.docker_image,
            [
                (sdk_dir, "/sdk", True),
                (gen_dir, "/generated", True),
                (build_dir, "/build", False),
            ],
            f"cmake --build /build --target gh3 -j {args.jobs}\n",
        )
        metrics["steps"]["link_and_package"] = link_stats
        print(
            f"      OK: linked + packaged in {link_stats['elapsed_seconds']}s "
            f"(peak RAM {link_stats['cgroup_peak_ram_mib']} MiB)"
        )

        # Measure peak temp workspace size BEFORE cleanup
        temp_peak_bytes = dir_size_bytes(workdir)
        metrics["temp_workspace_peak_bytes"] = temp_peak_bytes
        metrics["temp_workspace_peak_mib"] = round(temp_peak_bytes / (1024 * 1024), 2)

        built_nro = build_dir / "gh3.nro"
        if not built_nro.is_file():
            raise RuntimeError(f"Expected gh3.nro not produced: {built_nro}")

        # Step 6: Validate gh3.nro with check_nro.py + section inspection
        print("[6/8] Running check_nro.py and section-level inspection...")
        chk = subprocess.run(
            [sys.executable, str(sdk_dir / "tools" / "check_nro.py"), str(built_nro)],
            text=True,
            capture_output=True,
            check=True,
        )
        out_nro = args.out / "gh3.nro"
        shutil.copy2(built_nro, out_nro)
        nro_info = inspect_nro(out_nro)
        nro_info["check_nro_output"] = chk.stdout.strip()
        metrics["nro"] = nro_info
        if args.compare_nro and args.compare_nro.is_file():
            metrics["reference_comparison"] = compare_nros(out_nro, args.compare_nro)

        # Step 7: Assemble SD installation package
        print("[7/8] Preparing SD card installation layout...")
        sd_pkg = args.out / "sd" / "switch" / "gh3-nx"
        (sd_pkg / "game").mkdir(parents=True, exist_ok=True)
        shutil.copy2(out_nro, sd_pkg / "gh3-nx.nro")
        shutil.copy2(sdk_dir / "config" / "gh3.toml", sd_pkg / "gh3.toml")
        shutil.copy2(sdk_dir / "LICENSES.txt", sd_pkg / "LICENSES.txt")
        write_install_readme(sd_pkg / "README-INSTALL.txt", xex_info["sha256"], nro_info["sha256"])

        # Step 8: Record aggregate metrics
        peak_ram_mib = max(
            codegen_peak_mib,
            compile_stats["cgroup_peak_ram_mib"],
            link_stats["cgroup_peak_ram_mib"],
        )
        metrics["summary"] = {
            "total_seconds": round(time.monotonic() - t_total_0, 3),
            "codegen_seconds": t_codegen_total,
            "guest_compile_seconds": compile_stats["elapsed_seconds"],
            "link_and_package_seconds": link_stats["elapsed_seconds"],
            "peak_ram_mib": peak_ram_mib,
            "temp_workspace_peak_mib": metrics["temp_workspace_peak_mib"],
            "nro_bytes": nro_info["total_bytes"],
            "nro_sha256": nro_info["sha256"],
            "sd_package_dir": str(sd_pkg),
        }
        metrics["status"] = "PASS"
        print(f"[8/8] DONE in {metrics['summary']['total_seconds']}s — gh3.nro SHA-256: {nro_info['sha256']}")
    except Exception as exc:
        metrics["status"] = "FAIL"
        metrics["error"] = str(exc)
        metrics["total_seconds"] = round(time.monotonic() - t_total_0, 3)
        (args.out / "build-metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
        raise
    finally:
        if not args.keep_workdir:
            shutil.rmtree(workdir, ignore_errors=True)

    (args.out / "build-metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
