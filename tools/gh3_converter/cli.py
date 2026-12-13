"""Command-line interface for the Clone Hero -> GH3 Switch DLC converter."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys

from .pipeline import (
    SongValidationError,
    convert_song_folder,
    discover_song_folders,
    report_to_json,
)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="gh3_convert",
        description=(
            "Convert Clone Hero song folders (.chart / .mid + audio stems) into "
            "unpacked Xbox 360 / GH3 Switch DLC packages ready for "
            "sdmc:/switch/gh3-nx/gh3/0000000000000000/415607F7/00000002/."
        ),
    )
    ap.add_argument(
        "input",
        nargs="?",
        type=Path,
        help="Path to a Clone Hero song folder (or library root with --batch). "
             "Defaults to $GH3_CLONE_HERO_SONGS if set.",
    )
    ap.add_argument(
        "-o", "--out",
        type=Path,
        help="Output DLC package directory (single song) or parent directory (--batch).",
    )
    ap.add_argument(
        "--batch",
        action="store_true",
        help="Convert every song folder found under the input directory.",
    )
    ap.add_argument("--dlc-id", default=None, help="Override generated GH3 song short ID (<=26 ASCII chars).")
    ap.add_argument("--dl-name", default=None, help="Override generated dl<digits> package name.")
    ap.add_argument(
        "--open-notes",
        choices=("green", "drop"),
        default="green",
        help="How to handle Clone Hero open notes (unsupported in GH3): map to green (default) or drop.",
    )
    ap.add_argument("--quality", type=int, default=60, help="XMA1 encoding quality 1-100 (default: 60).")
    ap.add_argument("--sample-rate", type=int, choices=(44100, 48000), default=44100, help="Output XMA1 sample rate.")
    ap.add_argument("--dry-run", action="store_true", help="Validate chart/audio and print report without encoding.")
    ap.add_argument("--json-report", action="store_true", help="Print structured JSON conversion report.")
    return ap


def _print_human_report(r) -> None:
    print(f"OK: {r.title} - {r.artist}")
    print(f"  DLC ID / Package : {r.dlc_id} / {r.dl_name}")
    print(f"  Format / Duration: {r.source_format} / {r.audio_duration_s:.1f}s (lead-in pad: +{r.pad_seconds}s)")
    print(f"  Guitar Diffs     : {', '.join(r.guitar_difficulties) or 'none'} | notes={r.note_counts}")
    if r.rhythm_difficulties:
        print(f"  Rhythm/Bass Diffs: {', '.join(r.rhythm_difficulties)}")
    print(f"  Audio Streams    : {', '.join(r.audio_streams)} | BPM points: {r.bpm_changes}")
    print(f"  Star Power       : {r.star_power_phrases} | Forced HOPO flips: {r.forced_hopo_notes}")
    for w in r.warnings:
        print(f"  [warning] {w}")


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    inp = args.input
    if inp is None:
        env_dir = os.environ.get("GH3_CLONE_HERO_SONGS")
        if env_dir:
            inp = Path(env_dir)
        else:
            ap.error("Provide an input song path or set GH3_CLONE_HERO_SONGS")

    if not args.dry_run and args.out is None:
        ap.error("--out is required unless --dry-run is specified")

    if not (1 <= args.quality <= 100):
        ap.error("--quality must be between 1 and 100")

    if args.batch:
        songs = discover_song_folders(inp)
        if not songs:
            print(f"Error: no Clone Hero songs found under {inp}", file=sys.stderr)
            return 2
        used_crcs: set[int] = set()
        used_dls: set[str] = set()
        results = []
        failures = []
        for sdir in songs:
            try:
                # Dry-run or compute subfolder name from dlc_id
                rep = convert_song_folder(
                    sdir,
                    None if args.dry_run else (args.out / "__placeholder__"),
                    open_notes_policy=args.open_notes,
                    quality=args.quality,
                    sample_rate=args.sample_rate,
                    dry_run=True,
                    used_dlc_crcs=used_crcs,
                    used_dl_names=used_dls,
                )
                if not args.dry_run:
                    rep = convert_song_folder(
                        sdir,
                        args.out / rep.dlc_id,
                        dlc_id=rep.dlc_id,
                        dl_name=rep.dl_name,
                        open_notes_policy=args.open_notes,
                        quality=args.quality,
                        sample_rate=args.sample_rate,
                        dry_run=False,
                    )
                results.append(rep)
                if not args.json_report:
                    _print_human_report(rep)
            except (SongValidationError, FileNotFoundError, ValueError, RuntimeError) as exc:
                failures.append({"song": sdir.name, "error": str(exc)})
                if not args.json_report:
                    print(f"FAIL: {sdir.name}: {exc}", file=sys.stderr)
        if args.json_report:
            print(json.dumps({
                "converted": [asdict(r) for r in results],
                "failed": failures,
            }, indent=2, ensure_ascii=False))
        return 0 if not failures else 1

    try:
        rep = convert_song_folder(
            inp,
            args.out,
            dlc_id=args.dlc_id,
            dl_name=args.dl_name,
            open_notes_policy=args.open_notes,
            quality=args.quality,
            sample_rate=args.sample_rate,
            dry_run=args.dry_run,
        )
    except (SongValidationError, FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json_report:
        print(report_to_json(rep))
    else:
        _print_human_report(rep)
    return 0
