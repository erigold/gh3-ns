"""End-to-end Clone Hero song folder -> unpacked GH3 Switch DLC folder pipeline."""
from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import shutil
import tempfile

from .audio import discover_audio_stems, encode_song_audio_streams, probe_duration_seconds
from .core.chart_parser import parse_chart
from .core.crc import derive_song_ids, qb_crc
from .core.gh3_builder import build_dlc_package_files, compute_pad_seconds
from .core.ini_parser import parse_song_ini
from .core.ir import ConversionReport, SongChart, SongMetadata, TempoMap
from .core.midi_parser import parse_midi


class SongValidationError(ValueError):
    """Raised when a Clone Hero song folder is missing required inputs or has invalid charts."""


def load_song_folder(song_dir: Path) -> tuple[SongChart, SongMetadata]:
    """Read and validate a Clone Hero song folder in strict read-only mode."""
    if not song_dir.is_dir():
        raise SongValidationError(f"Song directory does not exist: {song_dir}")

    files = {f.name.lower(): f for f in song_dir.iterdir() if f.is_file()}
    chart_file = files.get("notes.chart")
    mid_file = files.get("notes.mid")
    if chart_file is None and mid_file is None:
        raise SongValidationError(f"Missing notes.chart or notes.mid in {song_dir}")

    # Prefer notes.chart when both exist (Clone Hero default) unless notes.chart has no guitar track
    chart: SongChart
    if chart_file is not None:
        chart = parse_chart(chart_file.read_text(encoding="utf-8-sig", errors="replace"))
        if not chart.guitar and mid_file is not None:
            chart = parse_midi(mid_file.read_bytes())
    else:
        assert mid_file is not None
        chart = parse_midi(mid_file.read_bytes())

    if not chart.guitar:
        raise SongValidationError(
            f"No compatible 5-fret guitar track found in {song_dir} "
            f"(unsupported tracks present: {', '.join(chart.unsupported_instruments) or 'none'})"
        )

    ini_file = files.get("song.ini")
    if ini_file is not None:
        meta = parse_song_ini(ini_file.read_text(encoding="utf-8-sig", errors="replace"), fallback_title=song_dir.name)
    else:
        meta = SongMetadata(
            title=chart.chart_meta.get("Name", song_dir.name),
            artist=chart.chart_meta.get("Artist", "Unknown Artist"),
            year=chart.chart_meta.get("Year", "").lstrip(", "),
            charter=chart.chart_meta.get("Charter", ""),
        )

    # Backfill missing title/artist/year from [Song] inside .chart if song.ini left defaults
    if meta.title == song_dir.name and chart.chart_meta.get("Name"):
        meta.title = chart.chart_meta["Name"]
    if meta.artist == "Unknown Artist" and chart.chart_meta.get("Artist"):
        meta.artist = chart.chart_meta["Artist"]
    if not meta.year and chart.chart_meta.get("Year"):
        meta.year = chart.chart_meta["Year"].lstrip(", ").strip()

    return chart, meta


def convert_song_folder(
    song_dir: Path,
    out_dir: Path | None,
    *,
    dlc_id: str | None = None,
    dl_name: str | None = None,
    open_notes_policy: str = "green",
    quality: int = 60,
    sample_rate: int = 44100,
    dry_run: bool = False,
    used_dlc_crcs: set[int] | None = None,
    used_dl_names: set[str] | None = None,
    xma_encoder_path: Path | None = None,
) -> ConversionReport:
    """Convert one Clone Hero song directory into a GH3 Switch DLC directory."""
    chart, meta = load_song_folder(song_dir)
    stems = discover_audio_stems(song_dir)
    audio_dur = probe_duration_seconds(stems.all_mix_for_preview)

    offset_s = chart.offset_s + (meta.delay_ms / 1000.0)
    tmap = TempoMap(chart.resolution, chart.tempos, offset_s=offset_s)
    pad_seconds = compute_pad_seconds(chart, tmap)

    # Collision prevention for auto-derived IDs
    final_dlc = dlc_id
    final_dl = dl_name
    if final_dlc is None or final_dl is None:
        salt_idx = 0
        while True:
            cand_dlc, cand_dl = derive_song_ids(
                meta.title, meta.artist, meta.charter,
                salt="" if salt_idx == 0 else str(salt_idx),
            )
            use_dlc = final_dlc or cand_dlc
            use_dl = final_dl or cand_dl
            crc_ok = used_dlc_crcs is None or qb_crc(use_dlc) not in used_dlc_crcs
            dl_ok = used_dl_names is None or use_dl not in used_dl_names
            if crc_ok and dl_ok:
                final_dlc, final_dl = use_dlc, use_dl
                break
            salt_idx += 1

    if used_dlc_crcs is not None:
        used_dlc_crcs.add(qb_crc(final_dlc))
    if used_dl_names is not None:
        used_dl_names.add(final_dl)

    if dry_run:
        _, report = build_dlc_package_files(
            chart, meta, [], audio_dur, pad_seconds,
            dlc_id=final_dlc, dl_name=final_dl, open_notes_policy=open_notes_policy,
        )
        # Populate planned audio stream slots for dry-run inspection
        planned = ["preview", "song"]
        if stems.guitar:
            planned.append("guitar")
        if stems.rhythm:
            planned.append("rhythm")
        report.audio_streams = planned
        return report

    if out_dir is None:
        raise ValueError("out_dir is required unless --dry-run is set")

    xma_streams = encode_song_audio_streams(
        stems,
        audio_dur,
        pad_seconds=pad_seconds,
        preview_start_ms=meta.preview_start_ms,
        sample_rate=sample_rate,
        quality=quality,
        xma_encoder_path=xma_encoder_path,
    )

    files, report = build_dlc_package_files(
        chart, meta, xma_streams, audio_dur, pad_seconds,
        dlc_id=final_dlc, dl_name=final_dl, open_notes_policy=open_notes_policy,
    )

    # Atomic write: stage in sibling temp dir then replace/move files cleanly
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out_dir.parent, prefix=".gh3conv_stage_") as stage_str:
        stage = Path(stage_str)
        for fname, payload in files.items():
            (stage / fname).write_bytes(payload)
        if out_dir.exists():
            shutil.rmtree(out_dir)
        shutil.move(str(stage), str(out_dir))

    return report


def discover_song_folders(root: Path) -> list[Path]:
    """Find all Clone Hero song directories beneath root (read-only)."""
    found: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_dir():
            continue
        # Skip if any parent is already a song dir
        if any(parent in found for parent in p.parents):
            continue
        names = {f.name.lower() for f in p.iterdir() if f.is_file()}
        if "notes.chart" in names or "notes.mid" in names:
            found.append(p)
    # Also handle root itself being a single song folder
    if not found and root.is_dir():
        names = {f.name.lower() for f in root.iterdir() if f.is_file()}
        if "notes.chart" in names or "notes.mid" in names:
            found.append(root)
    return found


def report_to_json(report: ConversionReport) -> str:
    return json.dumps(asdict(report), indent=2, ensure_ascii=False)
