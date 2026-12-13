"""Automated public test suite for tools/gh3_converter (100% synthetic fixtures & audio)."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import wave

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from gh3_converter.audio import discover_audio_stems, ensure_xma1_encoder
from gh3_converter.cli import main as cli_main
from gh3_converter.core.chart_parser import parse_chart
from gh3_converter.core.crc import DL_NUM_MIN, derive_song_ids, gh3_encrypt_fsb, qb_crc
from gh3_converter.core.fsb import build_dat_xen
from gh3_converter.core.gh3_builder import build_dlc_package_files, compute_pad_seconds
from gh3_converter.core.ini_parser import parse_song_ini
from gh3_converter.core.ir import TempoMap, convert_track_to_gh3
from gh3_converter.core.midi_parser import parse_midi
from gh3_converter.pipeline import SongValidationError, convert_song_folder


def _write_sine_wav(path: Path, duration_s: float = 6.0, freq_hz: float = 440.0, rate: int = 44100) -> None:
    n = int(duration_s * rate)
    samples = bytearray()
    for i in range(n):
        v = int(12000 * math.sin(2.0 * math.pi * freq_hz * (i / rate)))
        samples.extend(struct.pack("<hh", v, v))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(bytes(samples))


def _make_synthetic_midi(path: Path) -> None:
    """Build a minimal valid SMF (.mid) with variable BPM, 4/4 -> 3/4 TS, PART GUITAR, SP, HOPO, open/tap."""
    def vlq(v: int) -> bytes:
        out = [v & 0x7F]
        v >>= 7
        while v:
            out.append((v & 0x7F) | 0x80)
            v >>= 7
        return bytes(reversed(out))

    def mtrk(events: list[tuple[int, bytes]]) -> bytes:
        events_sorted = sorted(events, key=lambda x: x[0])
        body = bytearray()
        prev = 0
        for tick, payload in events_sorted:
            body.extend(vlq(max(0, tick - prev)))
            body.extend(payload)
            prev = tick
        body.extend(b"\x00\xFF\x2F\x00")
        return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)

    # Track 0: tempo (120 BPM at 0 -> 150 BPM at tick 1920) & TS (4/4 -> 3/4)
    t0 = mtrk([
        (0, b"\xFF\x58\x04\x04\x02\x18\x08"),
        (0, b"\xFF\x51\x03" + (500000).to_bytes(3, "big")),
        (1920, b"\xFF\x58\x04\x03\x02\x18\x08"),
        (1920, b"\xFF\x51\x03" + (400000).to_bytes(3, "big")),
    ])

    # Track 1: EVENTS
    t_ev = mtrk([
        (0, b"\xFF\x03\x06EVENTS"),
        (0, b"\xFF\x01\x0F[section Intro]"),
        (1920, b"\xFF\x01\x10[section Chorus]"),
    ])

    # Track 2: PART GUITAR (Easy 60..64 + Expert 96..100 + SP 116 + Force HOPO 101 + Phase Shift Open/Tap)
    g_ev = [
        (0, b"\xFF\x03\x0BPART GUITAR"),
        # Star Power phrase 480..2400
        (480, bytes([0x90, 116, 100])), (2400, bytes([0x80, 116, 0])),
        # Easy notes
        (480, bytes([0x90, 60, 100])), (600, bytes([0x80, 60, 0])),
        (960, bytes([0x90, 61, 100])), (1440, bytes([0x80, 61, 0])),  # sustain
        (1920, bytes([0x90, 62, 100])), (2040, bytes([0x80, 62, 0])),
        # Expert notes: G, forced HOPO R (far away), tap Y (via pitch 104), Phase Shift Open
        (480, bytes([0x90, 96, 100])), (600, bytes([0x80, 96, 0])),
        (960, bytes([0x90, 101, 100])), (1080, bytes([0x80, 101, 0])),
        (960, bytes([0x90, 97, 100])), (1080, bytes([0x80, 97, 0])),
        (1440, bytes([0x90, 104, 100])), (1560, bytes([0x80, 104, 0])),
        (1440, bytes([0x90, 98, 100])), (1560, bytes([0x80, 98, 0])),
        (1920, b"\xF0\x08PS\x00\x00\x03\x01\x01\xF7"),
        (1920, bytes([0x90, 96, 100])), (2040, bytes([0x80, 96, 0])),
        (2040, b"\xF0\x08PS\x00\x00\x03\x01\x00\xF7"),
    ]
    t_g = mtrk(g_ev)

    # Track 3: PART DRUMS (unsupported -> ignored with explicit warning)
    t_d = mtrk([
        (0, b"\xFF\x03\x0APART DRUMS"),
        (480, bytes([0x90, 96, 100])), (540, bytes([0x80, 96, 0])),
    ])

    hdr = b"MThd" + struct.pack(">IHHH", 6, 1, 4, 480)
    path.write_bytes(hdr + t0 + t_ev + t_g + t_d)


SAMPLE_CHART = """\ufeff[Song]
{
  Name = "Synthetic Chart Test"
  Artist = "Unit Test Band"
  Year = ", 2026"
  Resolution = 192
  Offset = 0
}
[SyncTrack]
{
  0 = TS 4
  0 = B 120000
  768 = TS 3
  768 = B 150000
}
[Events]
{
  0 = E "section Intro"
  768 = E "section Riff"
}
[EasySingle]
{
  192 = N 0 0
  192 = S 2 768
  384 = N 1 192
  576 = N 2 0
  768 = N 7 0
}
[ExpertSingle]
{
  192 = N 0 0
  192 = S 2 768
  256 = N 1 0
  384 = N 2 0
  384 = N 5 0
  576 = N 3 0
  576 = N 6 0
  768 = N 7 0
}
[ExpertDrums]
{
  192 = N 0 0
}
"""


def test_deterministic_ids_and_dat_sorting():
    a1, d1 = derive_song_ids("My Song", "My Artist", "Charter")
    a2, d2 = derive_song_ids(" my song ", "MY ARTIST", "charter")
    assert (a1, d1) == (a2, d2)
    assert len(a1) <= 26
    assert d1.startswith("dl")
    assert DL_NUM_MIN <= int(d1[2:]) < 2_000_000_000

    # Verify .dat.xen entries are sorted by ascending QBKey CRC
    dat = build_dat_xen(a1, ["preview", "song", "guitar", "rhythm"], 12345)
    cnt, fsb_len = struct.unpack_from(">II", dat, 0)
    assert cnt == 4 and fsb_len == 12345
    keys = [struct.unpack_from(">I", dat, 8 + i * 20)[0] for i in range(cnt)]
    assert keys == sorted(keys)

    # Verify GH3 FSB encryption is deterministic and non-identity
    plain = b"FSB3\x00\x01\x02\x03testpayload"
    enc = gh3_encrypt_fsb(plain)
    assert enc != plain and len(enc) == len(plain)
    assert enc == gh3_encrypt_fsb(plain)


def test_chart_parser_variable_bpm_sp_hopo_tap_open():
    chart = parse_chart(SAMPLE_CHART)
    assert chart.resolution == 192
    assert len(chart.tempos) == 2
    assert chart.tempos[0].bpm == pytest.approx(120.0)
    assert chart.tempos[1].bpm == pytest.approx(150.0)
    assert len(chart.time_sigs) == 2
    assert chart.time_sigs[1].numerator == 3
    assert set(chart.guitar.keys()) == {"easy", "expert"}
    assert "drums" in chart.unsupported_instruments

    tmap = TempoMap(chart.resolution, chart.tempos)
    pad_s = compute_pad_seconds(chart, tmap)
    assert pad_s == 3  # first note at 0.5s -> pad 3s so first note >= 3.0s

    notes_green, sp_green, st_green = convert_track_to_gh3(
        chart.guitar["expert"], tmap, pad_s * 1000, open_notes_policy="green", source_format="chart"
    )
    assert len(notes_green) // 3 == 5
    assert st_green["open_converted"] == 1
    assert st_green["tap_converted"] == 1
    assert st_green["forced_hopo"] >= 2  # forced flip + tap note
    assert len(sp_green) == 1 and sp_green[0][2] >= 3

    notes_drop, _, st_drop = convert_track_to_gh3(
        chart.guitar["expert"], tmap, pad_s * 1000, open_notes_policy="drop", source_format="chart"
    )
    assert len(notes_drop) // 3 == 4
    assert st_drop["open_dropped"] == 1


def test_midi_parser_variable_bpm_sysex_hopo_and_sp(tmp_path: Path):
    mid_path = tmp_path / "notes.mid"
    _make_synthetic_midi(mid_path)
    chart = parse_midi(mid_path.read_bytes())
    assert chart.resolution == 480
    assert len(chart.tempos) == 2
    assert chart.tempos[0].bpm == pytest.approx(120.0)
    assert chart.tempos[1].bpm == pytest.approx(150.0)
    assert set(chart.guitar.keys()) == {"easy", "expert"}
    assert "drums" in chart.unsupported_instruments
    assert len(chart.sections) == 2

    tmap = TempoMap(chart.resolution, chart.tempos)
    notes, sp, st = convert_track_to_gh3(
        chart.guitar["expert"], tmap, 3000, open_notes_policy="green", source_format="mid"
    )
    assert len(notes) // 3 == 4
    assert st["open_converted"] == 1
    assert st["tap_converted"] == 1
    assert st["forced_hopo"] >= 2
    assert len(sp) == 1


def test_ini_parser_bom_tags_and_fields():
    ini = "\ufeff[song]\nname = <color=#ff0>Test Song</color>\nartist = Test Artist\nyear = 2024\ndelay = 150\npreview_start_time = 12000\n"
    m = parse_song_ini(ini)
    assert m.title == "Test Song"
    assert m.artist == "Test Artist"
    assert m.year == "2024"
    assert m.delay_ms == 150
    assert m.preview_start_ms == 12000


def test_end_to_end_single_and_multistem_conversion_reproducible(tmp_path: Path):
    # Ensure bundled GPL-3.0 xma1_enc compiles cleanly
    xma_exe = ensure_xma1_encoder(tmp_path / "tools")
    assert xma_exe.is_file()

    # Build a synthetic multi-stem .chart song folder
    song_dir = tmp_path / "synth_song"
    song_dir.mkdir()
    (song_dir / "notes.chart").write_text(SAMPLE_CHART, encoding="utf-8")
    (song_dir / "song.ini").write_text(
        "[song]\nname = Synthetic Riff\nartist = Synth Unit\nyear = 2026\n",
        encoding="utf-8",
    )
    _write_sine_wav(song_dir / "song.wav", duration_s=5.0, freq_hz=220.0)
    _write_sine_wav(song_dir / "guitar.wav", duration_s=5.0, freq_hz=440.0)
    _write_sine_wav(song_dir / "rhythm.wav", duration_s=5.0, freq_hz=330.0)

    plan = discover_audio_stems(song_dir)
    assert len(plan.backing) == 1 and len(plan.guitar) == 1 and len(plan.rhythm) == 1

    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    r1 = convert_song_folder(song_dir, out1, xma_encoder_path=xma_exe)
    r2 = convert_song_folder(song_dir, out2, xma_encoder_path=xma_exe)

    assert r1.dlc_id == r2.dlc_id
    assert r1.dl_name == r2.dl_name
    assert r1.audio_streams == ["preview", "song", "guitar", "rhythm"]
    assert r1.guitar_difficulties == ["easy", "expert"]
    assert r1.pad_seconds == 3

    # Verify all 9 required DLC files exist and are bit-exact reproducible across runs
    expected_files = {
        f"{r1.dl_name}.pak.xen",
        f"{r1.dl_name}_text.pak.xen",
        f"{r1.dl_name}_text_f.pak.xen",
        f"{r1.dl_name}_text_g.pak.xen",
        f"{r1.dl_name}_text_i.pak.xen",
        f"{r1.dl_name}_text_s.pak.xen",
        f"{r1.dlc_id}_song.pak.xen",
        f"{r1.dlc_id}.fsb.xen",
        f"{r1.dlc_id}.dat.xen",
    }
    assert {p.name for p in out1.iterdir()} == expected_files
    for name in expected_files:
        h1 = hashlib.sha256((out1 / name).read_bytes()).hexdigest()
        h2 = hashlib.sha256((out2 / name).read_bytes()).hexdigest()
        assert h1 == h2, f"Non-deterministic output in {name}"


def test_validation_errors_and_batch_collision_prevention(tmp_path: Path):
    # Missing chart
    empty_dir = tmp_path / "empty_song"
    empty_dir.mkdir()
    with pytest.raises(SongValidationError, match="Missing notes.chart or notes.mid"):
        convert_song_folder(empty_dir, None, dry_run=True)

    # Unsupported-only chart (no 5-fret guitar)
    drums_only = tmp_path / "drums_only"
    drums_only.mkdir()
    (drums_only / "notes.chart").write_text(
        "[Song]\n{\n Resolution = 192\n}\n[SyncTrack]\n{\n 0 = B 120000\n}\n[ExpertDrums]\n{\n 192 = N 0 0\n}\n",
        encoding="utf-8",
    )
    with pytest.raises(SongValidationError, match="No compatible 5-fret guitar track"):
        convert_song_folder(drums_only, None, dry_run=True)

    # Batch dry-run with two identical titles/artists must avoid ID collisions
    batch_root = tmp_path / "batch"
    for name in ("copy_a", "copy_b"):
        d = batch_root / name
        d.mkdir(parents=True)
        (d / "notes.chart").write_text(SAMPLE_CHART, encoding="utf-8")
        _write_sine_wav(d / "song.wav", duration_s=4.0)

    rc = cli_main([str(batch_root), "--batch", "--dry-run", "--json-report"])
    assert rc == 0

    # Direct collision-prevention check via shared sets
    used_crcs: set[int] = set()
    used_dls: set[str] = set()
    ra = convert_song_folder(batch_root / "copy_a", None, dry_run=True, used_dlc_crcs=used_crcs, used_dl_names=used_dls)
    rb = convert_song_folder(batch_root / "copy_b", None, dry_run=True, used_dlc_crcs=used_crcs, used_dl_names=used_dls)
    assert ra.dlc_id != rb.dlc_id
    assert ra.dl_name != rb.dl_name
