// SPDX-License-Identifier: GPL-3.0-or-later
//
// Pure-browser audio decoding, stem classification, resampling, lead-in padding,
// and preview slicing using Web Audio API (zero server processing).

export const AUDIO_EXTS = new Set([".ogg", ".opus", ".mp3", ".wav", ".flac", ".m4a"]);

const EXT_RANK = { ".wav": 0, ".flac": 1, ".opus": 2, ".ogg": 3, ".m4a": 4, ".mp3": 5 };
const BACKING_STEMS = new Set([
  "song", "drums", "drums_1", "drums_2", "drums_3", "drums_4",
  "vocals", "vocals_1", "vocals_2", "keys", "crowd", "backing",
]);
const GUITAR_STEMS = new Set(["guitar"]);
const RHYTHM_STEMS = new Set(["rhythm", "bass"]);
const PREVIEW_STEMS = new Set(["preview"]);

function extOf(name) {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

function stemOf(name) {
  const dot = name.lastIndexOf(".");
  return (dot >= 0 ? name.slice(0, dot) : name).toLowerCase();
}

/**
 * Mirror tools/gh3_converter/audio.py discover_audio_stems() rules exactly.
 * @param {Array<{name: string, file: File}>} audioEntries
 */
export function classifyAudioStems(audioEntries) {
  const sorted = [...audioEntries]
    .filter((e) => AUDIO_EXTS.has(extOf(e.name)))
    .sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase()));

  const byStem = new Map();
  for (const e of sorted) {
    const stem = stemOf(e.name);
    if (byStem.has(stem)) {
      const prev = byStem.get(stem);
      const rNew = EXT_RANK[extOf(e.name)] ?? 9;
      const rPrev = EXT_RANK[extOf(prev.name)] ?? 9;
      if (rNew < rPrev) byStem.set(stem, e);
    } else {
      byStem.set(stem, e);
    }
  }

  const backing = [];
  const guitar = [];
  const rhythm = [];
  const unclassified = [];
  let preview = null;

  for (const stem of [...byStem.keys()].sort()) {
    const entry = byStem.get(stem);
    if (PREVIEW_STEMS.has(stem)) preview = entry;
    else if (BACKING_STEMS.has(stem)) backing.push(entry);
    else if (GUITAR_STEMS.has(stem)) guitar.push(entry);
    else if (RHYTHM_STEMS.has(stem)) rhythm.push(entry);
    else unclassified.push(entry);
  }

  // Case 1: Standard backing present -> ignore stray full-mix files
  if (backing.length > 0) {
    return { backing, guitar, rhythm, preview };
  }
  // Case 2: Guitar/rhythm + unclassified full-mix
  if (unclassified.length > 0 && (guitar.length > 0 || rhythm.length > 0)) {
    return { backing: unclassified, guitar, rhythm, preview };
  }
  // Case 3: Guitar-only or unclassified-only -> route to backing 'song' stream
  const sole = unclassified.length > 0 ? unclassified : [...guitar, ...rhythm];
  return { backing: sole, guitar: [], rhythm: [], preview };
}

/**
 * Decode an audio file in browser and resample to targetSampleRate stereo Float32 channels.
 */
async function decodeAndResample(file, targetSampleRate) {
  const raw = await file.arrayBuffer();
  const AudioCtx = globalThis.AudioContext || globalThis.webkitAudioContext;
  const ctx = new AudioCtx();
  let decoded;
  try {
    decoded = await ctx.decodeAudioData(raw.slice(0));
  } catch (err) {
    throw new Error(
      `Browser failed to decode "${file.name}" via Web Audio API (${err?.message || err}). ` +
      `Chromium and Firefox support WAV/MP3/OGG/OPUS/FLAC; Safari lacks Ogg Vorbis/Opus without a WASM decoder.`
    );
  } finally {
    await ctx.close().catch(() => {});
  }

  // Exact match when source is already stereo at targetSampleRate (avoids unnecessary OfflineAudioContext resampler shift!)
  if (decoded.sampleRate === targetSampleRate && decoded.numberOfChannels === 2) {
    return {
      left: new Float32Array(decoded.getChannelData(0)),
      right: new Float32Array(decoded.getChannelData(1)),
      length: decoded.length,
      sampleRate: targetSampleRate,
      durationSec: decoded.length / targetSampleRate,
    };
  }
  if (decoded.sampleRate === targetSampleRate && decoded.numberOfChannels === 1) {
    const mono = new Float32Array(decoded.getChannelData(0));
    return {
      left: mono,
      right: new Float32Array(mono),
      length: decoded.length,
      sampleRate: targetSampleRate,
      durationSec: decoded.length / targetSampleRate,
    };
  }

  const outFrames = Math.max(1, Math.round(decoded.duration * targetSampleRate));
  const offline = new OfflineAudioContext(2, outFrames, targetSampleRate);
  const src = offline.createBufferSource();
  src.buffer = decoded;
  src.connect(offline.destination);
  src.start(0);
  const rendered = await offline.startRendering();
  return {
    left: rendered.getChannelData(0),
    right: rendered.getChannelData(1),
    length: rendered.length,
    sampleRate: targetSampleRate,
    durationSec: rendered.length / targetSampleRate,
  };
}

function mixWithLeadIn(decodedList, totalFrames, padFrames) {
  const left = new Float32Array(totalFrames);
  const right = new Float32Array(totalFrames);
  for (const d of decodedList) {
    const limit = Math.min(d.length, totalFrames - padFrames);
    for (let i = 0; i < limit; i++) {
      left[padFrames + i] += d.left[i];
      right[padFrames + i] += d.right[i];
    }
  }
  return { left, right };
}

function quantizeI16(left, right, scale = 1.0) {
  const n = left.length;
  const out = new Int16Array(n * 2);
  for (let i = 0; i < n; i++) {
    let l = left[i] * scale;
    let r = right[i] * scale;
    if (l > 1.0) l = 1.0; else if (l < -1.0) l = -1.0;
    if (r > 1.0) r = 1.0; else if (r < -1.0) r = -1.0;
    // Match IEEE-754 PCM16 scaling (32768 for negative, 32767 for positive)
    const sl = l < 0 ? Math.round(l * 32768) : Math.round(l * 32767);
    const sr = r < 0 ? Math.round(r * 32768) : Math.round(r * 32767);
    out[i * 2] = Math.max(-32768, Math.min(32767, sl));
    out[i * 2 + 1] = Math.max(-32768, Math.min(32767, sr));
  }
  return out;
}

function buildPreviewI16(allDecoded, rawMaxFrames, sampleRate, previewStartMs, durationSec = 30.0) {
  const fullL = new Float32Array(rawMaxFrames);
  const fullR = new Float32Array(rawMaxFrames);
  for (const d of allDecoded) {
    const lim = Math.min(d.length, rawMaxFrames);
    for (let i = 0; i < lim; i++) {
      fullL[i] += d.left[i];
      fullR[i] += d.right[i];
    }
  }
  let peak = 1.0;
  for (let i = 0; i < rawMaxFrames; i++) {
    const a = Math.max(Math.abs(fullL[i]), Math.abs(fullR[i]));
    if (a > peak) peak = a;
  }
  const scale = peak > 1.0 ? 0.98 / peak : 1.0;

  let startSec = previewStartMs > 0 ? previewStartMs / 1000.0 : Math.min(30.0, (rawMaxFrames / sampleRate) * 0.25);
  const totalSec = rawMaxFrames / sampleRate;
  if (startSec + 5.0 > totalSec) startSec = 0.0;
  const clipSec = Math.min(durationSec, Math.max(1.0, totalSec - startSec));
  const startFrame = Math.min(rawMaxFrames, Math.round(startSec * sampleRate));
  const clipFrames = Math.max(1, Math.min(Math.round(clipSec * sampleRate), rawMaxFrames - startFrame));
  const fadeIn = Math.min(Math.round(0.5 * sampleRate), Math.floor(clipFrames / 4));
  const fadeOut = Math.min(Math.round(1.5 * sampleRate), Math.floor(clipFrames / 4));

  const outL = new Float32Array(clipFrames);
  const outR = new Float32Array(clipFrames);
  for (let i = 0; i < clipFrames; i++) {
    let gain = scale;
    if (fadeIn > 0 && i < fadeIn) gain *= i / fadeIn;
    if (fadeOut > 0 && i >= clipFrames - fadeOut) gain *= (clipFrames - 1 - i) / fadeOut;
    outL[i] = fullL[startFrame + i] * gain;
    outR[i] = fullR[startFrame + i] * gain;
  }
  return quantizeI16(outL, outR, 1.0);
}

function checkAborted(signal) {
  if (signal && signal.aborted) {
    throw new DOMException("Conversion cancelled by user.", "AbortError");
  }
}

/**
 * Decode, mix, pad, and quantize all streams required for GH3 FSB3 encoding.
 * Returns { streams: Array<{name, pcm16: Int16Array, channels: 2, sampleRate}>, durationSec (pre-pad!), decodeMs }.
 */
export async function prepareAudioStreams(audioEntries, {
  sampleRate = 44100,
  padSeconds = 0,
  previewStartMs = 0,
  onProgress = () => {},
  signal = null,
} = {}) {
  const t0 = performance.now();
  checkAborted(signal);
  const stems = classifyAudioStems(audioEntries);
  if (stems.backing.length === 0 && stems.guitar.length === 0 && stems.rhythm.length === 0) {
    throw new Error("No supported audio files found in folder (.ogg, .opus, .mp3, .wav, .flac, .m4a).");
  }

  const allFiles = [
    ...stems.backing.map((e) => ({ group: "backing", entry: e })),
    ...stems.guitar.map((e) => ({ group: "guitar", entry: e })),
    ...stems.rhythm.map((e) => ({ group: "rhythm", entry: e })),
  ];

  const decodedByGroup = { backing: [], guitar: [], rhythm: [] };
  let rawMaxFrames = 0;
  for (let i = 0; i < allFiles.length; i++) {
    checkAborted(signal);
    const { group, entry } = allFiles[i];
    onProgress(`Decoding audio (${i + 1}/${allFiles.length}): ${entry.name}`, (i + 0.5) / allFiles.length);
    const dec = await decodeAndResample(entry.file, sampleRate);
    checkAborted(signal);
    decodedByGroup[group].push(dec);
    if (dec.length > rawMaxFrames) rawMaxFrames = dec.length;
  }

  const padFrames = Math.round(padSeconds * sampleRate);
  const totalFrames = Math.max(sampleRate, rawMaxFrames + padFrames);

  const backingMix = mixWithLeadIn(decodedByGroup.backing, totalFrames, padFrames);
  const guitarMix = decodedByGroup.guitar.length > 0 ? mixWithLeadIn(decodedByGroup.guitar, totalFrames, padFrames) : null;
  const rhythmMix = decodedByGroup.rhythm.length > 0 ? mixWithLeadIn(decodedByGroup.rhythm, totalFrames, padFrames) : null;

  const scaleFor = (mix, count) => {
    if (count <= 1) return 1.0;
    let peak = 1.0;
    for (let i = 0; i < mix.left.length; i++) {
      const a = Math.max(Math.abs(mix.left[i]), Math.abs(mix.right[i]));
      if (a > peak) peak = a;
    }
    return peak > 1.0 ? 0.98 / peak : 1.0;
  };

  let previewPcm16;
  if (stems.preview) {
    onProgress(`Decoding preview audio: ${stems.preview.name}`);
    const pDec = await decodeAndResample(stems.preview.file, sampleRate);
    previewPcm16 = quantizeI16(pDec.left, pDec.right, 1.0);
  } else {
    const allDecoded = [...decodedByGroup.backing, ...decodedByGroup.guitar, ...decodedByGroup.rhythm];
    previewPcm16 = buildPreviewI16(allDecoded, rawMaxFrames, sampleRate, previewStartMs, 30.0);
  }

  const streams = [
    { name: "preview", pcm16: previewPcm16, channels: 2, sampleRate },
    {
      name: "song",
      pcm16: quantizeI16(backingMix.left, backingMix.right, scaleFor(backingMix, decodedByGroup.backing.length)),
      channels: 2,
      sampleRate,
    },
  ];
  if (guitarMix) {
    streams.push({
      name: "guitar",
      pcm16: quantizeI16(guitarMix.left, guitarMix.right, scaleFor(guitarMix, decodedByGroup.guitar.length)),
      channels: 2,
      sampleRate,
    });
  }
  if (rhythmMix) {
    streams.push({
      name: "rhythm",
      pcm16: quantizeI16(rhythmMix.left, rhythmMix.right, scaleFor(rhythmMix, decodedByGroup.rhythm.length)),
      channels: 2,
      sampleRate,
    });
  }

  return {
    streams,
    durationSec: rawMaxFrames / sampleRate,
    decodeMs: performance.now() - t0,
  };
}
