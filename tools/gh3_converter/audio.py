"""System audio backend: ffmpeg decoding/stem mixing + bundled GPL-3.0 xma1_enc.

Isolated from tools/gh3_converter/core/ so a future WebAssembly/browser build can
swap ONLY this module for Web Audio API + xma_encode.wasm.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from .core.fsb import XmaStream

AUDIO_EXTENSIONS = (".opus", ".ogg", ".wav", ".flac", ".mp3", ".m4a")
BACKING_STEM_NAMES = {
    "song", "drums", "drums_1", "drums_2", "drums_3", "drums_4",
    "vocals", "vocals_1", "vocals_2", "keys", "crowd", "backing",
}
GUITAR_STEM_NAMES = {"guitar"}
RHYTHM_STEM_NAMES = {"rhythm", "bass"}
PREVIEW_STEM_NAMES = {"preview"}


@dataclass(frozen=True)
class StemPlan:
    backing: list[Path]
    guitar: list[Path]
    rhythm: list[Path]
    preview: Path | None
    all_mix_for_preview: list[Path]
    ignored_audio: list[Path]


def discover_audio_stems(song_dir: Path) -> StemPlan:
    """Classify audio files in a Clone Hero song folder into GH3 streams (read-only)."""
    audio_files = sorted(
        f for f in song_dir.iterdir()
        if f.is_file() and f.suffix.lower() in AUDIO_EXTENSIONS
    )
    if not audio_files:
        raise FileNotFoundError(f"No supported audio files found in {song_dir}")

    # Deduplicate same stem name with multiple extensions (prefer lossless/higher quality order)
    ext_rank = {".wav": 0, ".flac": 1, ".opus": 2, ".ogg": 3, ".m4a": 4, ".mp3": 5}
    by_stem: dict[str, Path] = {}
    ignored: list[Path] = []
    for f in audio_files:
        stem = f.stem.lower()
        if stem in by_stem:
            prev = by_stem[stem]
            if ext_rank.get(f.suffix.lower(), 9) < ext_rank.get(prev.suffix.lower(), 9):
                ignored.append(prev)
                by_stem[stem] = f
            else:
                ignored.append(f)
        else:
            by_stem[stem] = f

    backing: list[Path] = []
    guitar: list[Path] = []
    rhythm: list[Path] = []
    preview: Path | None = None
    unclassified: list[Path] = []

    for stem, path in sorted(by_stem.items()):
        if stem in PREVIEW_STEM_NAMES:
            preview = path
        elif stem in BACKING_STEM_NAMES:
            backing.append(path)
        elif stem in GUITAR_STEM_NAMES:
            guitar.append(path)
        elif stem in RHYTHM_STEM_NAMES:
            rhythm.append(path)
        else:
            unclassified.append(path)

    # Case 1: Standard multi-stem or song.* present -> ignore stray full-mix files (e.g. SongName.wav)
    if backing:
        ignored.extend(unclassified)
        all_mix = backing + guitar + rhythm
        return StemPlan(
            backing=backing,
            guitar=guitar,
            rhythm=rhythm,
            preview=preview,
            all_mix_for_preview=all_mix,
            ignored_audio=sorted(ignored),
        )

    # Case 2: No backing stem, but guitar + rhythm/bass exist alongside unclassified (e.g. Paranoid.wav + guitar.ogg)
    if unclassified and (guitar or rhythm):
        backing = list(unclassified)
        all_mix = backing + guitar + rhythm
        return StemPlan(
            backing=backing,
            guitar=guitar,
            rhythm=rhythm,
            preview=preview,
            all_mix_for_preview=all_mix,
            ignored_audio=sorted(ignored),
        )

    # Case 3: Only guitar.* (common Clone Hero single-stem convention) or only unclassified audio file(s)
    # Map to backing 'song' stream so missing notes does NOT mute the entire song.
    sole_backing = unclassified if unclassified else (guitar + rhythm)
    return StemPlan(
        backing=sole_backing,
        guitar=[],
        rhythm=[],
        preview=preview,
        all_mix_for_preview=sole_backing,
        ignored_audio=sorted(ignored),
    )


def probe_duration_seconds(paths: list[Path]) -> float:
    """Return max audio duration in seconds across paths via ffprobe."""
    if not shutil.which("ffprobe"):
        raise RuntimeError("ffprobe not found on PATH; install ffmpeg to convert audio")
    best = 0.0
    for p in paths:
        r = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(p),
            ],
            capture_output=True, text=True, check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            try:
                best = max(best, float(r.stdout.strip()))
            except ValueError:
                pass
    if best <= 0.0:
        raise RuntimeError(f"Could not determine audio duration for {[p.name for p in paths]}")
    return best


def ensure_xma1_encoder(build_dir: Path | None = None) -> Path:
    """Ensure the bundled GPL-3.0 C99 xma1_enc binary is compiled and up to date."""
    xma_src_dir = Path(__file__).resolve().parent / "xma"
    repo_root = Path(__file__).resolve().parents[2]
    out_dir = build_dir or (repo_root / "out/tools")
    exe = out_dir / "xma1_enc"

    srcs = [
        xma_src_dir / "xma1_enc.c",
        xma_src_dir / "xma_encode.c",
        xma_src_dir / "xma_encode.h",
        xma_src_dir / "xma_tables.h",
    ]
    for s in srcs:
        if not s.is_file():
            raise FileNotFoundError(f"Missing bundled XMA1 encoder source: {s}")

    newest_src = max(s.stat().st_mtime for s in srcs)
    if exe.is_file() and exe.stat().st_mtime >= newest_src:
        return exe

    cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if not cc:
        raise RuntimeError("No C compiler (cc/clang/gcc) found to build xma1_enc")
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_exe = out_dir / f".xma1_enc.{exe.name}.tmp"
    subprocess.run(
        [
            cc, "-O3", "-std=c99", "-I", str(xma_src_dir),
            str(xma_src_dir / "xma1_enc.c"),
            str(xma_src_dir / "xma_encode.c"),
            "-lm", "-o", str(tmp_exe),
        ],
        check=True,
    )
    tmp_exe.replace(exe)
    return exe


def _mix_to_wav(
    inputs: list[Path],
    out_wav: Path,
    *,
    sample_rate: int = 44100,
    pad_seconds: int = 0,
    clip_start_s: float | None = None,
    clip_duration_s: float | None = None,
    fade_in_s: float = 0.0,
    fade_out_s: float = 0.0,
) -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found on PATH; install ffmpeg to convert audio")
    cmd = ["ffmpeg", "-y", "-v", "error"]
    for p in inputs:
        if clip_start_s is not None and clip_start_s > 0:
            cmd.extend(["-ss", f"{clip_start_s:.3f}"])
        if clip_duration_s is not None and clip_duration_s > 0:
            cmd.extend(["-t", f"{clip_duration_s:.3f}"])
        cmd.extend(["-i", str(p)])

    filters: list[str] = []
    if len(inputs) > 1:
        in_labels = "".join(f"[{i}:a]" for i in range(len(inputs)))
        # normalize=0 preserves original stem gain without attenuating backing tracks
        filters.append(f"{in_labels}amix=inputs={len(inputs)}:duration=longest:dropout_transition=0:normalize=0[m]")
        cur = "[m]"
    else:
        cur = "[0:a]"

    chain: list[str] = [f"aresample={sample_rate}", "aformat=sample_fmts=s16:channel_layouts=stereo"]
    if pad_seconds > 0:
        delay_ms = pad_seconds * 1000
        chain.append(f"adelay={delay_ms}|{delay_ms}")
    if fade_in_s > 0:
        chain.append(f"afade=t=in:st=0:d={fade_in_s:.2f}")
    if fade_out_s > 0 and clip_duration_s and clip_duration_s > fade_out_s:
        fade_st = max(0.0, clip_duration_s - fade_out_s)
        chain.append(f"afade=t=out:st={fade_st:.2f}:d={fade_out_s:.2f}")
    # Prevent clipping when summing multiple stems
    if len(inputs) > 1:
        chain.append("alimiter=limit=0.98")

    filters.append(f"{cur}{','.join(chain)}[out]")
    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[out]",
        "-c:a", "pcm_s16le",
        str(out_wav),
    ])
    r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed mixing {[p.name for p in inputs]}: {r.stderr.strip()}")


def _encode_wav_to_xma(xma_exe: Path, slot: str, wav_path: Path, quality: int, tmp_dir: Path) -> XmaStream:
    xma_bin = tmp_dir / f"{slot}.xma1"
    meta_json = tmp_dir / f"{slot}.json"
    r = subprocess.run(
        [str(xma_exe), str(wav_path), str(xma_bin), str(meta_json), str(quality)],
        capture_output=True, text=True, check=False,
    )
    if r.returncode != 0:
        raise RuntimeError(f"xma1_enc failed on {slot}: {r.stderr.strip()}")
    meta = json.loads(meta_json.read_text())
    return XmaStream(
        slot=slot,
        name=f"ch_{slot}.xma",
        data=xma_bin.read_bytes(),
        samples=int(meta["samples"]),
        channels=int(meta["channels"]),
        sample_rate=int(meta["sample_rate"]),
        last_frame_bit=int(meta["last_frame_bit"]),
        subframes=int(meta["subframes"]),
        seek=[int(x) for x in meta["seek"]],
    )


def encode_song_audio_streams(
    stem_plan: StemPlan,
    audio_duration_s: float,
    *,
    pad_seconds: int = 0,
    preview_start_ms: int = -1,
    sample_rate: int = 44100,
    quality: int = 60,
    xma_encoder_path: Path | None = None,
) -> list[XmaStream]:
    """Mix stems and encode ordered GH3 XMA1 streams: preview, song, [guitar], [rhythm]."""
    xma_exe = xma_encoder_path or ensure_xma1_encoder()

    # Determine preview clip bounds (25s with 2s fade-in + 5s fade-out)
    preview_dur = min(25.0, max(8.0, audio_duration_s))
    if stem_plan.preview is not None:
        prev_inputs = [stem_plan.preview]
        prev_start = 0.0
    else:
        prev_inputs = stem_plan.all_mix_for_preview
        if preview_start_ms >= 0 and (preview_start_ms / 1000.0) < max(0.0, audio_duration_s - 6.0):
            prev_start = preview_start_ms / 1000.0
        else:
            prev_start = min(30.0, max(0.0, audio_duration_s * 0.25))
        if prev_start + preview_dur > audio_duration_s:
            preview_dur = max(5.0, audio_duration_s - prev_start)

    jobs: list[tuple[str, dict]] = [
        ("preview", dict(
            inputs=prev_inputs,
            pad_seconds=0,
            clip_start_s=prev_start,
            clip_duration_s=preview_dur,
            fade_in_s=2.0 if preview_dur >= 8.0 else 0.5,
            fade_out_s=5.0 if preview_dur >= 10.0 else 1.0,
        )),
        ("song", dict(inputs=stem_plan.backing, pad_seconds=pad_seconds)),
    ]
    if stem_plan.guitar:
        jobs.append(("guitar", dict(inputs=stem_plan.guitar, pad_seconds=pad_seconds)))
    if stem_plan.rhythm:
        jobs.append(("rhythm", dict(inputs=stem_plan.rhythm, pad_seconds=pad_seconds)))

    with tempfile.TemporaryDirectory(prefix="gh3conv_") as tmp:
        tmp_dir = Path(tmp)

        def run_one(slot: str, kw: dict) -> XmaStream:
            wav_p = tmp_dir / f"{slot}.wav"
            _mix_to_wav(kw["inputs"], wav_p, sample_rate=sample_rate, **{k: v for k, v in kw.items() if k != "inputs"})
            return _encode_wav_to_xma(xma_exe, slot, wav_p, quality, tmp_dir)

        with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
            futs = [(slot, pool.submit(run_one, slot, kw)) for slot, kw in jobs]
            return [f.result() for _, f in futs]
