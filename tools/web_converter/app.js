// SPDX-License-Identifier: GPL-3.0-or-later
//
// Main client-side controller for the GH3 Switch Official Portal & Custom Song Converter.
// Runs 100% locally in the browser using a Web Worker (Pyodide + freestanding xma1.wasm)
// and Web Audio API. Zero files are ever transmitted to any server.

import { AUDIO_EXTS, classifyAudioStems, prepareAudioStreams } from "./audio_browser.js";

const $ = (id) => document.getElementById(id);

const ui = {
  dropzone: $("dropzone"),
  folderInput: $("folderInput"),
  zipInput: $("zipInput"),
  pickFolderBtn: $("pickFolderBtn"),
  pickZipBtn: $("pickZipBtn"),
  previewBox: $("previewBox"),
  previewTitle: $("previewTitle"),
  previewArtist: $("previewArtist"),
  previewMeta: $("previewMeta"),
  previewDiffs: $("previewDiffs"),
  previewAudio: $("previewAudio"),
  previewWarnings: $("previewWarnings"),
  openNotes: $("openNotes"),
  quality: $("quality"),
  qualityVal: $("qualityVal"),
  convertBtn: $("convertBtn"),
  cancelBtn: $("cancelBtn"),
  resetBtn: $("resetBtn"),
  progressWrap: $("progressWrap"),
  progressFill: $("progressFill"),
  progressLabel: $("progressLabel"),
  progressPct: $("progressPct"),
  statusBanner: $("statusBanner"),
  resultBox: $("resultBox"),
  resultMeta: $("resultMeta"),
  downloadLink: $("downloadLink"),
  sdPathCode: $("sdPathCode"),
  copyPathBtn: $("copyPathBtn"),
  logEl: $("logEl"),
};

let worker = null;
let workerBusy = false;
let activeAbort = null;
let activeDownloadUrl = null;
let currentSelection = null; // { kind: "folder"|"zip", folderName, audioEntries, plan, parseMs }
let lastInitMetrics = null;

function log(line) {
  const ts = new Date().toISOString().slice(11, 23);
  ui.logEl.textContent += `[${ts}] ${line}\n`;
  ui.logEl.scrollTop = ui.logEl.scrollHeight;
}

function setStatus(text, kind = "") {
  ui.statusBanner.className = `status-banner${kind ? " " + kind : ""}`;
  ui.statusBanner.textContent = text;
  ui.statusBanner.classList.remove("hidden");
}

function setProgress(percent, label) {
  ui.progressWrap.classList.remove("hidden");
  const p = Math.max(0, Math.min(100, Math.round(percent)));
  ui.progressFill.style.width = `${p}%`;
  ui.progressPct.textContent = `${p}%`;
  if (label) ui.progressLabel.textContent = label;
}

function resetProgress() {
  ui.progressWrap.classList.add("hidden");
  ui.progressFill.style.width = "0%";
  ui.progressPct.textContent = "0%";
  ui.progressLabel.textContent = "";
}

function ensureWorker() {
  if (!worker) {
    worker = new Worker("./worker.js");
  }
  return worker;
}

function terminateWorker() {
  if (worker) {
    worker.terminate();
    worker = null;
    lastInitMetrics = null;
  }
}

function revokeDownloadUrl() {
  if (activeDownloadUrl) {
    URL.revokeObjectURL(activeDownloadUrl);
    activeDownloadUrl = null;
  }
}

function clearSelection() {
  if (workerBusy) cancelActiveJob();
  revokeDownloadUrl();
  currentSelection = null;
  ui.previewBox.classList.add("hidden");
  ui.resultBox.classList.add("hidden");
  ui.statusBanner.classList.add("hidden");
  resetProgress();
  ui.folderInput.value = "";
  ui.zipInput.value = "";
  ui.convertBtn.disabled = true;
  ui.cancelBtn.classList.add("hidden");
}

function cancelActiveJob() {
  if (!workerBusy) return;
  log("Cancellation requested by user -> terminating Web Worker & aborting decode.");
  if (activeAbort) {
    activeAbort.abort();
    activeAbort = null;
  }
  terminateWorker();
  workerBusy = false;
  ui.cancelBtn.classList.add("hidden");
  ui.convertBtn.disabled = !currentSelection;
  resetProgress();
  setStatus("Conversion cancelled. You can adjust options or start again — no data was sent anywhere.", "err");
}

function pickFolderInputs(fileEntries) {
  let ini = null;
  let chart = null;
  let midi = null;
  const audio = [];
  let folderName = "custom_song";

  for (const item of fileEntries) {
    const name = item.name;
    const low = name.toLowerCase();
    if (item.relPath && item.relPath.includes("/")) {
      const parts = item.relPath.split("/").filter(Boolean);
      if (parts.length >= 2) folderName = parts[parts.length - 2];
    }
    if (low === "song.ini") ini = item;
    else if (low === "notes.chart" || (low.endsWith(".chart") && !chart)) chart = item;
    else if (low === "notes.mid" || (low.endsWith(".mid") && !midi)) midi = item;
    else {
      const dot = low.lastIndexOf(".");
      if (dot >= 0 && AUDIO_EXTS.has(low.slice(dot))) audio.push(item);
    }
  }
  if (!chart && !midi) {
    throw new Error("Selected folder does not contain notes.chart or notes.mid.");
  }
  if (audio.length === 0) {
    throw new Error("Selected folder contains a chart but no supported audio files (.ogg, .opus, .mp3, .wav, .flac, .m4a).");
  }
  return { folderName, ini, chart, midi, audio };
}

function renderPreview(plan, audioEntries) {
  const stems = classifyAudioStems(audioEntries);
  const streamSlots = ["preview", "song"];
  if (stems.guitar.length > 0) streamSlots.push("guitar");
  if (stems.rhythm.length > 0) streamSlots.push("rhythm");

  ui.previewTitle.textContent = plan.title || plan.folder_name || "Untitled Song";
  const yearPart = plan.year ? ` (${plan.year})` : "";
  const charterPart = plan.charter ? ` · Charter: ${plan.charter}` : "";
  ui.previewArtist.textContent = `${plan.artist || "Unknown Artist"}${yearPart}${charterPart}`;

  ui.previewMeta.innerHTML = "";
  const metaCards = [
    ["GH3 Song ID", plan.dlc_id],
    ["Package ID", plan.dl_name],
    ["Chart Format", `.${plan.source_format}`],
    ["BPM Changes", String(plan.bpm_changes)],
    ["Auto Lead-in", plan.pad_seconds > 0 ? `+${plan.pad_seconds} s` : "0 s (already >= 3 s)"],
    ["Audio Mode", streamSlots.length > 2 ? `Multi-stem (${streamSlots.length} streams)` : "Single track (2 streams)"],
  ];
  for (const [label, val] of metaCards) {
    const div = document.createElement("div");
    div.className = "meta-item";
    const sp = document.createElement("span");
    sp.textContent = label;
    const code = document.createElement("code");
    code.textContent = val;
    div.append(sp, code);
    ui.previewMeta.appendChild(div);
  }

  ui.previewDiffs.innerHTML = "";
  const diffs = ["easy", "medium", "hard", "expert"];
  for (const d of diffs) {
    const count = (plan.note_counts && plan.note_counts[d]) || 0;
    const spCount = (plan.star_power_phrases && plan.star_power_phrases[d]) || 0;
    const pill = document.createElement("div");
    pill.className = `diff-pill${count === 0 ? " empty" : ""}`;
    const cap = d[0].toUpperCase() + d.slice(1);
    pill.textContent = count > 0
      ? `Guitar ${cap}: ${count} notes · ${spCount} SP`
      : `Guitar ${cap}: —`;
    ui.previewDiffs.appendChild(pill);
  }
  if (plan.rhythm_difficulties && plan.rhythm_difficulties.length > 0) {
    const pill = document.createElement("div");
    pill.className = "diff-pill";
    pill.textContent = `Bass/Rhythm: ${plan.rhythm_difficulties.join(", ")}`;
    ui.previewDiffs.appendChild(pill);
  }

  const audioNames = audioEntries.map((a) => a.name).sort();
  ui.previewAudio.textContent = `Detected audio (${audioNames.length}): ${audioNames.join(", ")} -> FSB3 slots: ${streamSlots.join(", ")}`;

  if (plan.warnings && plan.warnings.length > 0) {
    ui.previewWarnings.innerHTML = "";
    const title = document.createElement("strong");
    title.textContent = "Compatibility notes:";
    const ul = document.createElement("ul");
    for (const w of plan.warnings) {
      const li = document.createElement("li");
      li.textContent = w;
      ul.appendChild(li);
    }
    ui.previewWarnings.append(title, ul);
    ui.previewWarnings.classList.remove("hidden");
  } else {
    ui.previewWarnings.classList.add("hidden");
  }

  ui.previewBox.classList.remove("hidden");
  ui.convertBtn.disabled = false;
}

function runWorkerRequest(w, payload, transfers, expectedTypes, signal) {
  return new Promise((resolve, reject) => {
    const onAbort = () => reject(new DOMException("Conversion cancelled by user.", "AbortError"));
    if (signal) {
      if (signal.aborted) { onAbort(); return; }
      signal.addEventListener("abort", onAbort, { once: true });
    }
    w.onmessage = (ev) => {
      const m = ev.data;
      if (m.type === "progress") {
        setProgress(m.percent, m.detail);
        log(`${m.stage}: ${m.detail}`);
      } else if (m.type === "ready") {
        lastInitMetrics = m.metrics;
        log(`Worker ready in ${m.metrics.totalInitMs} ms (Pyodide ${m.metrics.pyodideLoadMs} ms, xma1.wasm ${m.metrics.xmaWasmBytes} B)`);
      } else if (expectedTypes.includes(m.type)) {
        if (signal) signal.removeEventListener("abort", onAbort);
        resolve(m);
      } else if (m.type === "error") {
        if (signal) signal.removeEventListener("abort", onAbort);
        reject(new Error(m.message));
      }
    };
    w.onerror = (err) => {
      if (signal) signal.removeEventListener("abort", onAbort);
      reject(new Error(err.message || "Web Worker error"));
    };
    w.postMessage(payload, transfers);
  });
}

/**
 * Step 1: Load and preview a Clone Hero folder OR a .zip archive inside the Web Worker.
 */
async function inspectSelectedInput(inputSpec, opts = {}) {
  if (workerBusy) cancelActiveJob();
  revokeDownloadUrl();
  ui.resultBox.classList.add("hidden");
  ui.previewBox.classList.add("hidden");
  ui.logEl.textContent = "";

  workerBusy = true;
  activeAbort = new AbortController();
  ui.convertBtn.disabled = true;
  ui.cancelBtn.classList.remove("hidden");

  try {
    const w = ensureWorker();
    const openNotesPolicy = opts.openNotesPolicy || ui.openNotes.value || "green";

    if (inputSpec.kind === "zip") {
      setStatus(`Inspecting ZIP archive "${inputSpec.file.name}" locally...`);
      setProgress(10, `Reading ${inputSpec.file.name}...`);
      const zipBuf = await inputSpec.file.arrayBuffer();
      const resp = await runWorkerRequest(
        w,
        {
          type: "unpack_zip_and_parse",
          pyodideBaseUrl: opts.pyodideBaseUrl || undefined,
          zipBuffer: zipBuf,
          zipName: inputSpec.file.name,
          openNotesPolicy,
          dlcId: opts.dlcId || "",
          dlName: opts.dlName || "",
        },
        [zipBuf],
        ["zip_parsed"],
        activeAbort.signal
      );

      const audioEntries = resp.audioFiles.map((a) => ({
        name: a.name,
        file: new File([a.buffer], a.name),
      }));
      currentSelection = {
        kind: "zip",
        folderName: resp.plan.folder_name,
        audioEntries,
        plan: resp.plan,
        parseMs: resp.parseMs,
      };
      renderPreview(resp.plan, audioEntries);
    } else {
      const inputs = pickFolderInputs(inputSpec.entries);
      setStatus(`Validating "${inputs.folderName}" locally...`);
      setProgress(12, `Reading chart from ${inputs.folderName}...`);
      const iniBytes = inputs.ini ? await inputs.ini.file.arrayBuffer() : null;
      const chartBytes = inputs.chart ? await inputs.chart.file.arrayBuffer() : null;
      const midBytes = inputs.midi ? await inputs.midi.file.arrayBuffer() : null;
      const transfers = [];
      if (iniBytes) transfers.push(iniBytes);
      if (chartBytes) transfers.push(chartBytes);
      if (midBytes) transfers.push(midBytes);

      const resp = await runWorkerRequest(
        w,
        {
          type: "parse_chart",
          pyodideBaseUrl: opts.pyodideBaseUrl || undefined,
          iniBytes,
          chartBytes,
          midBytes,
          folderName: inputs.folderName,
          openNotesPolicy,
          dlcId: opts.dlcId || "",
          dlName: opts.dlName || "",
        },
        transfers,
        ["chart_parsed"],
        activeAbort.signal
      );

      currentSelection = {
        kind: "folder",
        folderName: inputs.folderName,
        audioEntries: inputs.audio,
        plan: resp.plan,
        parseMs: resp.parseMs,
      };
      renderPreview(resp.plan, inputs.audio);
    }

    resetProgress();
    setStatus(`Validated "${currentSelection.plan.title}" (${currentSelection.plan.dlc_id}). Review preview and click Convert.`, "ok");
    return currentSelection.plan;
  } catch (err) {
    resetProgress();
    if (err?.name !== "AbortError") {
      setStatus(`Validation error: ${err.message}`, "err");
      log(`ERROR: ${err.message}`);
    }
    throw err;
  } finally {
    workerBusy = false;
    activeAbort = null;
    ui.cancelBtn.classList.add("hidden");
    ui.convertBtn.disabled = !currentSelection;
  }
}

/**
 * Step 2: Run full audio decode + XMA1 WASM encode + GH3 DLC ZIP packaging for the previewed song.
 */
async function convertCurrentSelection(opts = {}) {
  if (!currentSelection) throw new Error("No song selected.");
  if (workerBusy) throw new Error("A conversion is already running.");

  revokeDownloadUrl();
  ui.resultBox.classList.add("hidden");
  workerBusy = true;
  activeAbort = new AbortController();
  ui.convertBtn.disabled = true;
  ui.cancelBtn.classList.remove("hidden");

  const tTotal0 = performance.now();
  try {
    const plan = currentSelection.plan;
    const quality = Number(opts.quality || ui.quality.value || 60);
    const openNotesPolicy = opts.openNotesPolicy || ui.openNotes.value || "green";
    const sampleRate = Number(opts.sampleRate || 44100);

    setStatus(`Converting "${plan.title}" locally in your browser...`);
    setProgress(25, "Decoding audio stems via Web Audio API...");

    const audioRes = await prepareAudioStreams(currentSelection.audioEntries, {
      sampleRate,
      padSeconds: plan.pad_seconds,
      previewStartMs: plan.preview_start_ms,
      signal: activeAbort.signal,
      onProgress: (msg, frac = 0.5) => {
        setProgress(25 + Math.round(frac * 20), msg);
        log(msg);
      },
    });
    log(`Audio prepared in ${Math.round(audioRes.decodeMs)} ms (${audioRes.streams.length} streams, ${audioRes.durationSec.toFixed(2)} s)`);

    // Ensure Worker is alive (if user cancelled earlier, re-parse chart cleanly first)
    const w = ensureWorker();
    const transfers = [];
    const wireStreams = audioRes.streams.map((s) => {
      const buf = s.pcm16.buffer.slice(s.pcm16.byteOffset, s.pcm16.byteOffset + s.pcm16.byteLength);
      transfers.push(buf);
      return { name: s.name, pcm16Buffer: buf, channels: s.channels, sampleRate: s.sampleRate };
    });

    const done = await runWorkerRequest(
      w,
      {
        type: "encode_and_package",
        streams: wireStreams,
        durationSec: audioRes.durationSec,
        quality,
        openNotesPolicy,
      },
      transfers,
      ["done"],
      activeAbort.signal
    );

    const totalMs = Math.round(performance.now() - tTotal0);
    const jsHeapMb = performance.memory ? +(performance.memory.usedJSHeapSize / 1048576).toFixed(1) : null;
    done.metrics = {
      ...(lastInitMetrics || {}),
      ...done.metrics,
      parseMs: currentSelection.parseMs,
      decodeMs: Math.round(audioRes.decodeMs),
      totalMs,
      jsHeapMb,
    };

    const blob = new Blob([done.zipBuffer], { type: "application/zip" });
    activeDownloadUrl = URL.createObjectURL(blob);
    ui.downloadLink.href = activeDownloadUrl;
    ui.downloadLink.download = done.filename;
    ui.downloadLink.textContent = `Download ${done.filename} (${(done.report.zip_bytes / 1048576).toFixed(2)} MB)`;

    const sdPath = `sdmc:/switch/gh3-nx/gh3/0000000000000000/415607F7/00000002/${done.report.dlc_id}/`;
    ui.sdPathCode.textContent = sdPath;
    ui.resultMeta.textContent =
      `Converted in ${(totalMs / 1000).toFixed(2)} s · ${done.report.audio_streams.length} FSB3 streams (${done.report.audio_streams.join(", ")}) · ` +
      `WASM heap ${(done.metrics.peakWasmHeapBytes / 1048576).toFixed(1)} MB` +
      (jsHeapMb ? ` · JS heap ${jsHeapMb} MB` : "");

    ui.resultBox.classList.remove("hidden");
    setProgress(100, `Done: ${done.filename}`);
    setStatus(`Success! "${done.report.title}" is ready to download and install on Switch.`, "ok");
    log(`DONE in ${totalMs} ms -> ${done.filename} (${done.report.zip_bytes} B) | metrics=${JSON.stringify(done.metrics)}`);
    return done;
  } catch (err) {
    if (err?.name !== "AbortError") {
      setStatus(`Conversion failed: ${err.message}`, "err");
      log(`ERROR: ${err.message}`);
    }
    throw err;
  } finally {
    workerBusy = false;
    activeAbort = null;
    ui.cancelBtn.classList.add("hidden");
    ui.convertBtn.disabled = !currentSelection;
  }
}

/* ---------- Drag & Drop helpers (folders + .zip archives) ---------- */

async function readDroppedEntries(dataTransfer) {
  const items = Array.from(dataTransfer.items || []);
  const files = Array.from(dataTransfer.files || []);
  if (files.length === 1 && files[0].name.toLowerCase().endsWith(".zip")) {
    return { kind: "zip", file: files[0] };
  }

  const collected = [];
  const walkEntry = (entry, prefix = "") => new Promise((resolve, reject) => {
    if (entry.isFile) {
      entry.file((file) => {
        collected.push({ name: file.name, relPath: prefix + file.name, file });
        resolve();
      }, reject);
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      const readAll = () => {
        reader.readEntries(async (batch) => {
          if (!batch.length) { resolve(); return; }
          for (const child of batch) {
            await walkEntry(child, `${prefix}${entry.name}/`);
          }
          readAll();
        }, reject);
      };
      readAll();
    } else {
      resolve();
    }
  });

  const entries = items.map((it) => it.webkitGetAsEntry && it.webkitGetAsEntry()).filter(Boolean);
  if (entries.length > 0) {
    for (const e of entries) await walkEntry(e, "");
    if (collected.length === 1 && collected[0].name.toLowerCase().endsWith(".zip")) {
      return { kind: "zip", file: collected[0].file };
    }
    return { kind: "folder", entries: collected };
  }

  return {
    kind: "folder",
    entries: files.map((f) => ({ name: f.name, relPath: f.webkitRelativePath || f.name, file: f })),
  };
}

/* ---------- UI Event Bindings ---------- */

ui.pickFolderBtn.addEventListener("click", () => ui.folderInput.click());
ui.pickZipBtn.addEventListener("click", () => ui.zipInput.click());

ui.folderInput.addEventListener("change", () => {
  const entries = Array.from(ui.folderInput.files || []).map((f) => ({
    name: f.name,
    relPath: f.webkitRelativePath || f.name,
    file: f,
  }));
  if (entries.length > 0) inspectSelectedInput({ kind: "folder", entries }).catch(() => {});
});

ui.zipInput.addEventListener("change", () => {
  const f = ui.zipInput.files && ui.zipInput.files[0];
  if (f) inspectSelectedInput({ kind: "zip", file: f }).catch(() => {});
});

ui.dropzone.addEventListener("dragover", (ev) => {
  ev.preventDefault();
  ui.dropzone.classList.add("dragover");
});
ui.dropzone.addEventListener("dragleave", () => ui.dropzone.classList.remove("dragover"));
ui.dropzone.addEventListener("drop", async (ev) => {
  ev.preventDefault();
  ui.dropzone.classList.remove("dragover");
  try {
    const spec = await readDroppedEntries(ev.dataTransfer);
    await inspectSelectedInput(spec);
  } catch (err) {
    setStatus(`Drop error: ${err.message}`, "err");
  }
});

ui.openNotes.addEventListener("change", async () => {
  if (!currentSelection || workerBusy || !worker) return;
  try {
    const resp = await runWorkerRequest(
      worker,
      { type: "update_policy", openNotesPolicy: ui.openNotes.value },
      [],
      ["policy_updated"],
      null
    );
    currentSelection.plan = resp.plan;
    renderPreview(resp.plan, currentSelection.audioEntries);
  } catch {}
});

ui.quality.addEventListener("input", () => {
  ui.qualityVal.textContent = ui.quality.value;
});

ui.convertBtn.addEventListener("click", () => {
  convertCurrentSelection().catch(() => {});
});
ui.cancelBtn.addEventListener("click", () => cancelActiveJob());
ui.resetBtn.addEventListener("click", () => clearSelection());

ui.copyPathBtn.addEventListener("click", async () => {
  const path = ui.sdPathCode.textContent;
  try {
    await navigator.clipboard.writeText(path);
    ui.copyPathBtn.textContent = "Copied!";
    setTimeout(() => { ui.copyPathBtn.textContent = "Copy Path"; }, 1800);
  } catch {
    ui.copyPathBtn.textContent = "Copy manually";
  }
});

// Clean programmatic hook for real-browser automated testing (drives the real UI state)
window.__gh3Portal = {
  inspectFolder: (entries, opts) => inspectSelectedInput({ kind: "folder", entries }, opts),
  inspectZip: (file, opts) => inspectSelectedInput({ kind: "zip", file }, opts),
  convert: (opts) => convertCurrentSelection(opts),
  cancel: () => cancelActiveJob(),
  reset: () => clearSelection(),
  getState: () => ({
    busy: workerBusy,
    hasSelection: Boolean(currentSelection),
    plan: currentSelection ? currentSelection.plan : null,
    status: ui.statusBanner.textContent,
    progress: ui.progressPct.textContent,
    downloadName: ui.downloadLink.download || null,
  }),
};
window.__gh3PortalReady = true;
