#!/usr/bin/env python3
"""Build static assets for the Phase 4.1 client-side web converter PoC.

Produces (under out/web_converter_poc/, ignored by Git):
  - xma1.wasm        (compiled from tools/gh3_converter/xma/ via build_wasm.sh)
  - core_bundle.zip  (pure Python tools/gh3_converter/core/*.py for Pyodide VFS)
  - index.html, audio_browser.js, worker.js (copied from tools/web_converter/)
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = Path(__file__).resolve().parent
CORE_DIR = REPO_ROOT / "tools" / "gh3_converter" / "core"
XMA_BUILD = REPO_ROOT / "tools" / "gh3_converter" / "xma" / "build_wasm.sh"
DEFAULT_OUT = REPO_ROOT / "out" / "web_converter_poc"


def build_poc(out_dir: Path = DEFAULT_OUT) -> dict[str, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    wasm_out = out_dir / "xma1.wasm"
    subprocess.run(["bash", str(XMA_BUILD), str(wasm_out)], check=True)

    # Bundle pure-Python core modules into a deterministic ZIP for Pyodide VFS
    bundle_path = out_dir / "core_bundle.zip"
    py_files = sorted(p for p in CORE_DIR.glob("*.py") if p.is_file())
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        # Include minimal gh3_converter/__init__.py so package imports work identically
        zi_root = zipfile.ZipInfo("gh3_converter/__init__.py", date_time=(2026, 1, 1, 0, 0, 0))
        zf.writestr(zi_root, b"")
        for p in py_files:
            rel = f"gh3_converter/core/{p.name}"
            zi = zipfile.ZipInfo(rel, date_time=(2026, 1, 1, 0, 0, 0))
            zf.writestr(zi, p.read_bytes())

    for asset in ("index.html", "audio_browser.js", "worker.js"):
        shutil.copy2(WEB_SRC / asset, out_dir / asset)

    sizes = {
        "xma1.wasm": wasm_out.stat().st_size,
        "core_bundle.zip": bundle_path.stat().st_size,
        "index.html": (out_dir / "index.html").stat().st_size,
        "audio_browser.js": (out_dir / "audio_browser.js").stat().st_size,
        "worker.js": (out_dir / "worker.js").stat().st_size,
    }
    return sizes


if __name__ == "__main__":
    sizes = build_poc()
    total = sum(sizes.values())
    print("Built web converter PoC in", DEFAULT_OUT)
    for k, v in sizes.items():
        print(f"  {k:20s} {v:8d} bytes")
    print(f"  {'TOTAL (local assets)':20s} {total:8d} bytes")
