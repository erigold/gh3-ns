#!/usr/bin/env python3
"""Build and verify static site assets for the GH3 Switch Official Portal (GitHub Pages ready).

Produces a 100% self-contained static directory (default: out/web_converter_poc/,
or --out out/site for GitHub Pages) containing ONLY:
  - index.html, styles.css, app.js, audio_browser.js, worker.js
  - xma1.wasm        (freestanding C99 -> wasm32 from tools/gh3_converter/xma/)
  - core_bundle.zip  (pure Python tools/gh3_converter/core/*.py for Pyodide VFS)
  - build-manifest.json (SHA-256 hashes & pinned dependency metadata)
  - .nojekyll        (disables Jekyll processing on GitHub Pages)
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = Path(__file__).resolve().parent
CORE_DIR = REPO_ROOT / "tools" / "gh3_converter" / "core"
XMA_BUILD = REPO_ROOT / "tools" / "gh3_converter" / "xma" / "build_wasm.sh"
DEFAULT_OUT = REPO_ROOT / "out" / "web_converter_poc"

STATIC_ASSETS = (
    "index.html",
    "styles.css",
    "app.js",
    "audio_browser.js",
    "worker.js",
)
ALLOWED_SITE_FILES = set(STATIC_ASSETS) | {
    "xma1.wasm",
    "core_bundle.zip",
    "build-manifest.json",
    ".nojekyll",
}
PINNED_PYODIDE_VERSION = "0.27.5"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_poc(out_dir: Path = DEFAULT_OUT, *, verify: bool = False) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    wasm_out = out_dir / "xma1.wasm"
    subprocess.run(["bash", str(XMA_BUILD), str(wasm_out)], check=True)

    # Bundle pure-Python core modules into a deterministic ZIP for Pyodide VFS
    bundle_path = out_dir / "core_bundle.zip"
    py_files = sorted(p for p in CORE_DIR.glob("*.py") if p.is_file())
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zi_root = zipfile.ZipInfo("gh3_converter/__init__.py", date_time=(2026, 1, 1, 0, 0, 0))
        zf.writestr(zi_root, b"")
        for p in py_files:
            rel = f"gh3_converter/core/{p.name}"
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zf.writestr(zi, p.read_bytes())

    for asset in STATIC_ASSETS:
        shutil.copy2(WEB_SRC / asset, out_dir / asset)

    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    manifest_files = {}
    for fname in sorted(ALLOWED_SITE_FILES - {"build-manifest.json"}):
        fp = out_dir / fname
        manifest_files[fname] = {
            "bytes": fp.stat().st_size,
            "sha256": _sha256_file(fp),
        }
    manifest = {
        "portal": "gh3-ns",
        "pyodide_version": PINNED_PYODIDE_VERSION,
        "requires_coop_coep": False,
        "relative_paths_only": True,
        "files": manifest_files,
    }
    (out_dir / "build-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )

    if verify:
        verify_static_site(out_dir)

    return {fname: (out_dir / fname).stat().st_size for fname in sorted(ALLOWED_SITE_FILES)}


def verify_static_site(site_dir: Path) -> None:
    """Verify GitHub Pages readiness: allowlisted files, WASM magic, relative URLs, no COOP/COEP."""
    actual = {p.name for p in site_dir.iterdir() if p.is_file()}
    extra = actual - ALLOWED_SITE_FILES
    missing = ALLOWED_SITE_FILES - actual
    if extra or missing:
        raise AssertionError(f"Static site file mismatch: missing={sorted(missing)} extra={sorted(extra)}")
    dirs = [p.name for p in site_dir.iterdir() if p.is_dir()]
    if dirs:
        raise AssertionError(f"Unexpected subdirectories in static site output: {dirs}")

    wasm_bytes = (site_dir / "xma1.wasm").read_bytes()
    if wasm_bytes[:8] != b"\x00asm\x01\x00\x00\x00":
        raise AssertionError("xma1.wasm does not have a valid WebAssembly v1 header")

    # Verify zero root-absolute asset references that would break under /gh3-ns/
    abs_pat = re.compile(r"""(?:src|href)\s*=\s*["']/[^/]|(?:fetch|Worker|importScripts)\(\s*["']/""")
    for fname in ("index.html", "app.js", "audio_browser.js", "worker.js"):
        text = (site_dir / fname).read_text(encoding="utf-8")
        m = abs_pat.search(text)
        if m:
            raise AssertionError(f"Root-absolute path found in {fname}: {m.group(0)!r} (breaks /gh3-ns/)")
        if "SharedArrayBuffer" in text:
            raise AssertionError(f"SharedArrayBuffer found in {fname} (incompatible with stock GitHub Pages headers)")

    # Verify pinned Pyodide version appears in worker.js
    worker_txt = (site_dir / "worker.js").read_text(encoding="utf-8")
    if f"pyodide/v{PINNED_PYODIDE_VERSION}/" not in worker_txt:
        raise AssertionError(f"Expected pinned Pyodide v{PINNED_PYODIDE_VERSION} in worker.js")

    # Verify manifest SHA-256 integrity
    manifest = json.loads((site_dir / "build-manifest.json").read_text(encoding="utf-8"))
    for fname, info in manifest["files"].items():
        actual_sha = _sha256_file(site_dir / fname)
        if actual_sha != info["sha256"]:
            raise AssertionError(f"Manifest SHA-256 mismatch for {fname}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build static portal assets for GH3 Switch.")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--verify", action="store_true", help="Run GitHub Pages static site verification")
    args = ap.parse_args()

    sizes = build_poc(args.out, verify=args.verify)
    total = sum(sizes.values())
    print("Built GH3 Switch static portal in", args.out)
    for k, v in sizes.items():
        print(f"  {k:22s} {v:8d} bytes")
    print(f"  {'TOTAL (local assets)':22s} {total:8d} bytes")
    if args.verify:
        print("Static site verification: PASS")


if __name__ == "__main__":
    main()
