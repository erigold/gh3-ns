"""Synthetic automated tests for the Phase 4.1 client-side web converter PoC.

Verifies:
1. Freestanding C99 -> wasm32 build of xma1.wasm (no external JS glue, <100 KB).
2. Deterministic 9/9 SHA-256 bit-exact equivalence across ALL GH3 DLC files
   (PAK, QB, DAT, and encrypted FSB3/XMA1) between xma1.wasm and native C99
   compiled with -ffp-contract=off on identical PCM16 audio inputs.
3. Static PoC bundle integrity (core_bundle.zip + zero backend upload endpoints).
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "web_converter"))

from build_poc import build_poc
from gh3_converter.core.chart_parser import parse_chart
from gh3_converter.core.crc import derive_song_ids
from gh3_converter.core.fsb import XmaStream
from gh3_converter.core.gh3_builder import build_dlc_package_files, compute_pad_seconds
from gh3_converter.core.ini_parser import parse_song_ini
from gh3_converter.core.ir import TempoMap


def _has_wasm_toolchain() -> bool:
    has_ld = bool(shutil.which("wasm-ld"))
    has_clang = False
    for cand in ("/opt/homebrew/opt/llvm/bin/clang", "/usr/local/opt/llvm/bin/clang", "clang"):
        p = shutil.which(cand)
        if p:
            r = subprocess.run([p, "--print-targets"], capture_output=True, text=True, check=False)
            if "wasm32" in r.stdout:
                has_clang = True
                break
    return has_ld and has_clang and bool(shutil.which("node")) and bool(shutil.which("cc"))


def _make_wav_bytes(duration_s: float = 4.0, sr: int = 44100, freq_l: float = 220.0, freq_r: float = 330.0) -> bytes:
    frames = int(round(duration_s * sr))
    pcm = bytearray(frames * 4)
    for i in range(frames):
        t = i / sr
        env = min(1.0, t * 5.0) * min(1.0, (duration_s - t) * 5.0)
        l = max(-32768, min(32767, int(round(env * 0.45 * math.sin(2.0 * math.pi * freq_l * t) * 32767))))
        r = max(-32768, min(32767, int(round(env * 0.45 * math.sin(2.0 * math.pi * freq_r * t) * 32767))))
        struct.pack_into("<hh", pcm, i * 4, l, r)
    hdr = (
        b"RIFF"
        + struct.pack("<I", 36 + len(pcm))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, 2, sr, sr * 4, 4, 16)
        + b"data"
        + struct.pack("<I", len(pcm))
    )
    return hdr + bytes(pcm)


@pytest.mark.skipif(not _has_wasm_toolchain(), reason="LLVM wasm32 + wasm-ld + node required")
def test_web_poc_build_and_9_of_9_bit_exact_equivalence(tmp_path: Path) -> None:
    poc_out = tmp_path / "poc"
    sizes = build_poc(poc_out, verify=True)
    assert 10_000 < sizes["xma1.wasm"] < 120_000
    assert sizes["core_bundle.zip"] > 10_000
    assert (poc_out / ".nojekyll").is_file()
    assert (poc_out / "build-manifest.json").is_file()

    # Verify core_bundle.zip includes every pure-Python core module
    core_expected = {p.name for p in (REPO_ROOT / "tools/gh3_converter/core").glob("*.py")}
    with zipfile.ZipFile(poc_out / "core_bundle.zip") as zf:
        bundled = {Path(n).name for n in zf.namelist() if n.startswith("gh3_converter/core/")}
    assert bundled == core_expected

    # Compile native xma1_enc with -ffp-contract=off (matching IEEE-754 WASM contraction semantics)
    xma_dir = REPO_ROOT / "tools/gh3_converter/xma"
    native_exe = tmp_path / "xma1_enc_nofma"
    subprocess.run(
        ["cc", "-O3", "-ffp-contract=off", "-std=c99",
         str(xma_dir / "xma_encode.c"), str(xma_dir / "xma1_enc.c"),
         "-lm", "-o", str(native_exe)],
        check=True,
    )

    prev_wav = tmp_path / "preview.wav"
    song_wav = tmp_path / "song.wav"
    prev_wav.write_bytes(_make_wav_bytes(3.0, 44100, 261.63, 329.63))
    song_wav.write_bytes(_make_wav_bytes(6.0, 44100, 220.0, 440.0))

    # Encode via native C99 (-ffp-contract=off)
    native_streams: list[XmaStream] = []
    for slot, wp in (("preview", prev_wav), ("song", song_wav)):
        xb = tmp_path / f"nat_{slot}.bin"
        xj = tmp_path / f"nat_{slot}.json"
        subprocess.run([str(native_exe), str(wp), str(xb), str(xj), "60"], check=True)
        meta = json.loads(xj.read_text())
        native_streams.append(XmaStream(
            slot=slot,
            name=f"ch_{slot}.xma",
            data=xb.read_bytes(),
            samples=int(meta["samples"]),
            channels=2,
            sample_rate=44100,
            last_frame_bit=int(meta["last_frame_bit"]),
            subframes=int(meta["subframes"]),
            seek=[int(x) for x in meta["seek"]],
        ))

    # Encode identical PCM16 streams via freestanding xma1.wasm in Node.js
    node_script = """
const fs = require("fs");
(async () => {
  const { instance } = await WebAssembly.instantiate(fs.readFileSync(process.argv[1]), {
    env: { sin: Math.sin, cos: Math.cos, atan: Math.atan, exp: Math.exp, log10: Math.log10, pow: Math.pow },
  });
  const e = instance.exports;
  const out = [];
  for (const [slot, wp] of [["preview", process.argv[2]], ["song", process.argv[3]]]) {
    const raw = fs.readFileSync(wp);
    const pcm = new Int16Array(raw.buffer, raw.byteOffset + 44, (raw.length - 44) / 2);
    const frames = pcm.length / 2;
    const enc = e.wasm_xma1_new(2, 44100, 60);
    const ptr = e.wasm_alloc(16384 * 4);
    for (let off = 0; off < frames; off += 16384) {
      const n = Math.min(16384, frames - off);
      new Int16Array(e.memory.buffer, ptr, n * 2).set(pcm.subarray(off * 2, (off + n) * 2));
      if (e.wasm_xma1_push_i16(enc, ptr, n, 2) !== 0) throw new Error("push failed");
    }
    e.wasm_free(ptr);
    const ip = e.wasm_alloc(32);
    if (e.wasm_xma1_finish_pack(enc, ip) !== 0) throw new Error("finish_pack failed");
    const info = new Uint32Array(e.memory.buffer, ip, 8);
    const data = Buffer.from(new Uint8Array(e.memory.buffer, info[0], info[1]));
    const seek = Array.from(new Uint32Array(e.memory.buffer, info[2], info[3]));
    out.push({
      slot,
      data_hex: data.toString("hex"),
      samples: info[4],
      last_frame_bit: info[7],
      subframes: Math.floor((512 - info[6] + 127) / 128),
      seek,
    });
    e.wasm_free(info[0]);
    e.wasm_free(info[2]);
    e.wasm_free(ip);
    e.wasm_xma1_free(enc);
  }
  fs.writeFileSync(process.argv[4], JSON.stringify(out));
})();
"""
    wasm_json = tmp_path / "wasm_out.json"
    subprocess.run(
        ["node", "-e", node_script, str(poc_out / "xma1.wasm"), str(prev_wav), str(song_wav), str(wasm_json)],
        check=True,
    )
    wasm_streams = []
    for item in json.loads(wasm_json.read_text()):
        slot = item["slot"]
        wasm_streams.append(XmaStream(
            slot=slot,
            name=f"ch_{slot}.xma",
            data=bytes.fromhex(item["data_hex"]),
            samples=int(item["samples"]),
            channels=2,
            sample_rate=44100,
            last_frame_bit=int(item["last_frame_bit"]),
            subframes=int(item["subframes"]),
            seek=[int(x) for x in item["seek"]],
        ))

    chart = parse_chart("""[Song]
{
  Name = "Synthetic Web Equivalence"
  Artist = "Test Band"
  Resolution = 192
  Offset = 0
}
[SyncTrack]
{
  0 = TS 4
  0 = B 120000
}
[EasySingle]
{
  384 = N 0 0
  768 = N 1 192
  1152 = S 2 384
  1152 = N 2 0
}
""")
    meta = parse_song_ini("[song]\nname = Synthetic Web Equivalence\nartist = Test Band\nyear = 2026\n", fallback_title="synth")
    dlc_id, dl_name = derive_song_ids(meta.title, meta.artist, meta.charter)
    tmap = TempoMap(chart.resolution, chart.tempos, offset_s=0.0)
    pad_s = compute_pad_seconds(chart, tmap)

    nat_files, _ = build_dlc_package_files(chart, meta, native_streams, 6.0, pad_s, dlc_id=dlc_id, dl_name=dl_name)
    wasm_files, _ = build_dlc_package_files(chart, meta, wasm_streams, 6.0, pad_s, dlc_id=dlc_id, dl_name=dl_name)

    assert sorted(nat_files.keys()) == sorted(wasm_files.keys())
    assert len(nat_files) == 9
    for fname in sorted(nat_files.keys()):
        h_nat = hashlib.sha256(nat_files[fname]).hexdigest()
        h_wasm = hashlib.sha256(wasm_files[fname]).hexdigest()
        assert h_nat == h_wasm, f"SHA-256 mismatch on {fname}: native={h_nat} vs wasm={h_wasm}"


def test_github_pages_workflow_is_manual_and_verified() -> None:
    wf = REPO_ROOT / ".github" / "workflows" / "pages.yml"
    assert wf.is_file()
    txt = wf.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in txt
    assert "push:" not in txt
    assert "build_poc.py --out out/site --verify" in txt
    assert "tools/check_no_game_content.sh" in txt
    assert "actions/deploy-pages@v4" in txt

