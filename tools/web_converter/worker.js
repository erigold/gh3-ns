// SPDX-License-Identifier: GPL-3.0-or-later
//
// Web Worker running:
//   1. Pyodide with unmodified tools/gh3_converter/core/*.py (from core_bundle.zip)
//   2. Freestanding xma1.wasm (55 KB, compiled from Onyx's GPL-3.0 xma_encode.c)
//   3. Python stdlib zipfile to assemble the downloadable <dlc_id>.zip DLC package

const DEFAULT_PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/";

let pyodide = null;
let xmaInstance = null;
let initMetrics = null;

async function ensureInitialized(pyodideBaseUrl = DEFAULT_PYODIDE_URL) {
  if (pyodide && xmaInstance) return initMetrics;
  const t0 = performance.now();
  self.postMessage({ type: "status", message: "Loading Pyodide + XMA1 WebAssembly..." });

  const wasmPromise = fetch("./xma1.wasm").then(async (r) => {
    if (!r.ok) throw new Error(`Failed to fetch xma1.wasm: ${r.status}`);
    const buf = await r.arrayBuffer();
    const { instance } = await WebAssembly.instantiate(buf, {
      env: {
        sin: Math.sin,
        cos: Math.cos,
        atan: Math.atan,
        exp: Math.exp,
        log10: Math.log10,
        pow: Math.pow,
      },
    });
    return { instance, bytes: buf.byteLength };
  });

  const bundlePromise = fetch("./core_bundle.zip").then(async (r) => {
    if (!r.ok) throw new Error(`Failed to fetch core_bundle.zip: ${r.status}`);
    return await r.arrayBuffer();
  });

  importScripts(`${pyodideBaseUrl}pyodide.js`);
  const tPy0 = performance.now();
  pyodide = await loadPyodide({ indexURL: pyodideBaseUrl });
  const pyodideLoadMs = performance.now() - tPy0;

  const [wasmRes, bundleBuf] = await Promise.all([wasmPromise, bundlePromise]);
  xmaInstance = wasmRes.instance;

  pyodide.unpackArchive(bundleBuf, "zip", { extractDir: "/gh3_src" });
  pyodide.runPython(`
import sys
if "/gh3_src" not in sys.path:
    sys.path.insert(0, "/gh3_src")
from dataclasses import asdict
import io, json, zipfile
from gh3_converter.core.chart_parser import parse_chart
from gh3_converter.core.crc import derive_song_ids
from gh3_converter.core.fsb import XmaStream
from gh3_converter.core.gh3_builder import build_dlc_package_files, compute_pad_seconds
from gh3_converter.core.ini_parser import parse_song_ini
from gh3_converter.core.ir import SongMetadata, TempoMap
from gh3_converter.core.midi_parser import parse_midi
`);

  initMetrics = {
    totalInitMs: Math.round(performance.now() - t0),
    pyodideLoadMs: Math.round(pyodideLoadMs),
    xmaWasmBytes: wasmRes.bytes,
    coreBundleBytes: bundleBuf.byteLength,
  };
  self.postMessage({ type: "ready", metrics: initMetrics });
  return initMetrics;
}

/**
 * Stream-encode interleaved Int16 stereo PCM to XMA1 via xma1.wasm.
 */
function encodeStreamWasm(pcm16, channels, sampleRate, quality) {
  const e = xmaInstance.exports;
  const totalFrames = Math.floor(pcm16.length / channels);
  const enc = e.wasm_xma1_new(channels, sampleRate, quality);
  if (!enc) throw new Error("wasm_xma1_new failed");

  const chunkFrames = 16384;
  const inPtr = e.wasm_alloc(chunkFrames * channels * 2);
  if (!inPtr) {
    e.wasm_xma1_free(enc);
    throw new Error("wasm_alloc failed for PCM chunk");
  }

  try {
    for (let off = 0; off < totalFrames; off += chunkFrames) {
      const n = Math.min(chunkFrames, totalFrames - off);
      new Int16Array(e.memory.buffer, inPtr, n * channels).set(
        pcm16.subarray(off * channels, (off + n) * channels)
      );
      const rc = e.wasm_xma1_push_i16(enc, inPtr, n, channels);
      if (rc !== 0) throw new Error(`wasm_xma1_push_i16 failed: ${rc}`);
    }
  } finally {
    e.wasm_free(inPtr);
  }

  const infoPtr = e.wasm_alloc(32);
  const rc = e.wasm_xma1_finish_pack(enc, infoPtr);
  if (rc !== 0) {
    e.wasm_free(infoPtr);
    e.wasm_xma1_free(enc);
    throw new Error(`wasm_xma1_finish_pack failed: ${rc}`);
  }

  const info = new Uint32Array(e.memory.buffer, infoPtr, 8);
  const outPtr = info[0];
  const outLen = info[1];
  const seekPtr = info[2];
  const seekLen = info[3];
  const samples = info[4];
  const frames = info[5];
  const trimEnd = info[6];
  const lastFrameBit = info[7];

  const dataCopy = new Uint8Array(outLen);
  dataCopy.set(new Uint8Array(e.memory.buffer, outPtr, outLen));
  const seekCopy = Array.from(new Uint32Array(e.memory.buffer, seekPtr, seekLen));
  const heapBytes = e.wasm_heap_bytes();

  e.wasm_free(outPtr);
  e.wasm_free(seekPtr);
  e.wasm_free(infoPtr);
  e.wasm_xma1_free(enc);

  return {
    data: dataCopy,
    seek: seekCopy,
    samples,
    frames,
    trim_end: trimEnd,
    last_frame_bit: lastFrameBit,
    subframes: Math.floor((512 - trimEnd + 127) / 128),
    channels,
    sample_rate: sampleRate,
    heapBytes,
  };
}

let pendingChartState = null;

self.onmessage = async (ev) => {
  const msg = ev.data;
  try {
    if (msg.type === "init") {
      await ensureInitialized(msg.pyodideBaseUrl || DEFAULT_PYODIDE_URL);
      return;
    }

    if (msg.type === "parse_chart") {
      await ensureInitialized(msg.pyodideBaseUrl || DEFAULT_PYODIDE_URL);
      const t0 = performance.now();
      pyodide.globals.set("_ini_bytes", msg.iniBytes ? new Uint8Array(msg.iniBytes) : null);
      pyodide.globals.set("_chart_bytes", msg.chartBytes ? new Uint8Array(msg.chartBytes) : null);
      pyodide.globals.set("_mid_bytes", msg.midBytes ? new Uint8Array(msg.midBytes) : null);
      pyodide.globals.set("_folder_name", msg.folderName || "custom_song");
      pyodide.globals.set("_open_policy", msg.openNotesPolicy || "green");
      pyodide.globals.set("_override_dlc_id", msg.dlcId || "");
      pyodide.globals.set("_override_dl_name", msg.dlName || "");

      const planJson = pyodide.runPython(`
# Mirror tools/gh3_converter/pipeline.py load_song_folder() identically
if _chart_bytes is not None:
    _chart = parse_chart(bytes(_chart_bytes).decode("utf-8-sig", errors="replace"))
    if not _chart.guitar and _mid_bytes is not None:
        _chart = parse_midi(bytes(_mid_bytes))
elif _mid_bytes is not None:
    _chart = parse_midi(bytes(_mid_bytes))
else:
    raise ValueError("Missing notes.chart or notes.mid")

if not _chart.guitar:
    _unsup = ", ".join(_chart.unsupported_instruments) if _chart.unsupported_instruments else "none"
    raise ValueError(f"No compatible 5-fret guitar track found (unsupported tracks present: {_unsup})")

if _ini_bytes is not None:
    _meta = parse_song_ini(bytes(_ini_bytes).decode("utf-8-sig", errors="replace"), fallback_title=_folder_name)
else:
    _meta = SongMetadata(
        title=_chart.chart_meta.get("Name", _folder_name),
        artist=_chart.chart_meta.get("Artist", "Unknown Artist"),
        year=_chart.chart_meta.get("Year", "").lstrip(", "),
        charter=_chart.chart_meta.get("Charter", ""),
    )

if _meta.title == _folder_name and _chart.chart_meta.get("Name"):
    _meta.title = _chart.chart_meta["Name"]
if _meta.artist == "Unknown Artist" and _chart.chart_meta.get("Artist"):
    _meta.artist = _chart.chart_meta["Artist"]
if not _meta.year and _chart.chart_meta.get("Year"):
    _meta.year = _chart.chart_meta["Year"].lstrip(", ").strip()

_cand_dlc, _cand_dl = derive_song_ids(_meta.title, _meta.artist, _meta.charter)
_dlc_id = _override_dlc_id or _cand_dlc
_dl_name = _override_dl_name or _cand_dl

_offset_s = _chart.offset_s + (_meta.delay_ms / 1000.0)
_tmap = TempoMap(_chart.resolution, _chart.tempos, offset_s=_offset_s)
_pad_s = compute_pad_seconds(_chart, _tmap)

json.dumps({
    "dlc_id": _dlc_id,
    "dl_name": _dl_name,
    "title": _meta.title,
    "artist": _meta.artist,
    "year": _meta.year,
    "pad_seconds": _pad_s,
    "delay_ms": _meta.delay_ms,
    "preview_start_ms": _meta.preview_start_ms,
    "source_format": _chart.source_format,
    "guitar_difficulties": sorted(_chart.guitar.keys()),
    "rhythm_difficulties": sorted(_chart.rhythm.keys()),
    "bpm_changes": len(_chart.tempos),
    "unsupported_instruments": list(_chart.unsupported_instruments),
})
`);
      pendingChartState = JSON.parse(planJson);
      self.postMessage({
        type: "chart_parsed",
        plan: pendingChartState,
        parseMs: Math.round(performance.now() - t0),
      });
      return;
    }

    if (msg.type === "encode_and_package") {
      if (!pendingChartState) throw new Error("No parsed chart state in worker");
      const quality = msg.quality || 60;
      const tEnc0 = performance.now();
      const encodedList = [];
      let peakWasmHeap = 0;

      for (let i = 0; i < msg.streams.length; i++) {
        const s = msg.streams[i];
        self.postMessage({
          type: "status",
          message: `Encoding XMA1 WASM (${i + 1}/${msg.streams.length}): ${s.name}`,
        });
        const pcm16 = new Int16Array(s.pcm16Buffer);
        const enc = encodeStreamWasm(pcm16, s.channels, s.sampleRate, quality);
        if (enc.heapBytes > peakWasmHeap) peakWasmHeap = enc.heapBytes;
        encodedList.push({ slot: s.name, ...enc });
      }
      const xmaEncodeMs = performance.now() - tEnc0;

      self.postMessage({ type: "status", message: "Building GH3 PAK/QB/FSB3/DAT & ZIP..." });
      const tPkg0 = performance.now();
      pyodide.globals.set("_encoded_streams_js", encodedList);
      pyodide.globals.set("_audio_duration_s", msg.durationSec);

      const outProxy = pyodide.runPython(`
_xma_streams = []
for _item in _encoded_streams_js.to_py():
    _slot = _item["slot"]
    _xma_streams.append(XmaStream(
        slot=_slot,
        name=f"ch_{_slot}.xma",
        data=bytes(_item["data"]),
        samples=int(_item["samples"]),
        channels=int(_item["channels"]),
        sample_rate=int(_item["sample_rate"]),
        last_frame_bit=int(_item["last_frame_bit"]),
        subframes=int(_item["subframes"]),
        seek=[int(x) for x in _item["seek"]],
    ))

_files, _rep_obj = build_dlc_package_files(
    _chart,
    _meta,
    _xma_streams,
    float(_audio_duration_s),
    int(_pad_s),
    dlc_id=_dlc_id,
    dl_name=_dl_name,
    open_notes_policy=_open_policy,
)

_zbuf = io.BytesIO()
with zipfile.ZipFile(_zbuf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as _zf:
    for _fname in sorted(_files.keys()):
        _zi = zipfile.ZipInfo(f"{_dlc_id}/{_fname}", date_time=(2026, 1, 1, 0, 0, 0))
        _zf.writestr(_zi, _files[_fname])

_zip_bytes = _zbuf.getvalue()
_rep_dict = asdict(_rep_obj)
_rep_dict["files"] = {k: len(v) for k, v in sorted(_files.items())}
_rep_dict["zip_bytes"] = len(_zip_bytes)
(_zip_bytes, json.dumps(_rep_dict))
`);
      const zipPy = outProxy.get(0);
      const reportJson = outProxy.get(1);
      const zipU8 = zipPy.toJs({ create_proxies: false });
      zipPy.destroy();
      outProxy.destroy();

      const packageMs = performance.now() - tPkg0;
      const report = JSON.parse(reportJson);
      const zipBuffer = zipU8.buffer.slice(zipU8.byteOffset, zipU8.byteOffset + zipU8.byteLength);

      self.postMessage(
        {
          type: "done",
          zipBuffer,
          filename: `${report.dlc_id}.zip`,
          report,
          metrics: {
            ...initMetrics,
            xmaEncodeMs: Math.round(xmaEncodeMs),
            packageMs: Math.round(packageMs),
            peakWasmHeapBytes: peakWasmHeap,
          },
        },
        [zipBuffer]
      );
    }
  } catch (err) {
    self.postMessage({ type: "error", message: String(err?.message || err) });
  }
};
