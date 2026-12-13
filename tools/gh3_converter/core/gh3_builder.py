"""Pure GH3 DLC package builder (metadata PAK, song MidQB PAK, audio FSB3+DAT).

Operates strictly in memory on IR + encoded XmaStream objects (WASM-ready).
"""
from __future__ import annotations

import math

from .crc import derive_song_ids, qb_crc
from .fsb import XmaStream, build_encrypted_audio_pair
from .ir import (
    DIFFICULTIES,
    ConversionReport,
    SongChart,
    SongMetadata,
    TempoMap,
    build_fretbars_and_timesigs,
    convert_track_to_gh3,
)
from .pak import build_pak
from .qb import QBWriter

TEXT_PAK_LOCALES = ("", "_f", "_g", "_i", "_s")


def compute_pad_seconds(chart: SongChart, tmap: TempoMap) -> int:
    """Compute integer lead-in seconds so the first note arrives at >= 3.0 s (GH3 highway fade-in)."""
    first_tick: int | None = None
    for part in (chart.guitar, chart.rhythm):
        for track in part.values():
            if track.notes:
                t0 = min(n.tick for n in track.notes)
                if first_tick is None or t0 < first_tick:
                    first_tick = t0
    if first_tick is None:
        return 0
    first_sec = tmap.tick_to_seconds(first_tick)
    if first_sec >= 3.0:
        return 0
    return max(0, int(math.ceil(3.0 - first_sec)))


def _build_empty_script_pak(dl_name: str) -> bytes:
    """Build clean-room dl<N>.pak.xen containing an empty valid 28-byte GH3 QB header."""
    empty_qb = QBWriter().build([])
    unk1 = qb_crc(f"1ni76fm\\{dl_name}.qb")
    return build_pak([
        (".qb", unk1, dl_name, empty_qb),
        (".last", "chunk.last", "chunk", b"\xAB" * 4),
    ])


def _build_text_pak(dl_name: str, dlc_id: str, meta: SongMetadata, rhythm_is_guitar: bool) -> bytes:
    unk1 = qb_crc(f"1o99lm\\{dl_name}.qb")
    unk2 = qb_crc(f"7buqvk{dl_name}")
    song_crc = qb_crc(dlc_id)
    year_str = f", {meta.year}" if meta.year else ""

    props_struct = [
        ("qbkey", "checksum", dlc_id),
        ("string", "name", dlc_id),
        ("stringw", "title", meta.title),
        ("stringw", "artist", meta.artist),
        ("stringw", "year", year_str),
        ("qbkeystring", "artist_text", "artist_text_as_made_famous_by" if meta.cover else "artist_text_by"),
        ("int", "original_artist", 0 if meta.cover else 1),
        ("qbkey", "version", "gh3"),
        ("int", "leaderboard", 1),
        ("int", "gem_offset", 0),
        ("int", "input_offset", 0),
        ("qbkey", "singer", "none"),
        ("qbkey", "keyboard", "false"),
        ("int", "band_playback_volume", 0),
        ("int", "guitar_playback_volume", 0),
        ("string", "countoff", "HiHat01"),
        ("int", "rhythm_track", 1 if rhythm_is_guitar else 0),
    ]

    sections = [
        ("struct", "GH3_Download_Songs", unk1, [
            ("string", "prefix", "download"),
            ("int", "num_tiers", 1),
            ("struct", "tier1", [
                ("stringw", "title", "Downloaded songs"),
                ("array", "songs", ("qbkey", [song_crc])),
                ("qbkey", 0, "unlockall"),
                ("qbkey", "level", "load_z_artdeco"),
            ]),
        ]),
        ("array", "download_songlist", unk1, ("qbkey", [song_crc])),
        ("struct", "download_songlist_props", unk1, [
            ("struct", song_crc, props_struct),
        ]),
    ]
    qb_bytes = QBWriter().build(sections)
    return build_pak([
        (".qb", unk1, unk2, qb_bytes),
        (".last", "chunk.last", "chunk", b"\xAB" * 4),
    ])


def build_mid_qb_bytes(
    dlc_id: str,
    chart: SongChart,
    meta: SongMetadata,
    audio_duration_s: float,
    pad_seconds: int,
    *,
    open_notes_policy: str = "green",
) -> tuple[bytes, dict]:
    """Serialize SongChart into GH3 big-endian songs\\<dlc_id>.mid.qb bytes + conversion stats."""
    offset_s = chart.offset_s + (meta.delay_ms / 1000.0)
    tmap = TempoMap(chart.resolution, chart.tempos, offset_s=offset_s)
    pad_ms = pad_seconds * 1000
    file_id = qb_crc(f"songs\\{dlc_id}.mid.qb")

    # Determine end of song in seconds (max of audio duration and last note + 2s)
    max_note_s = 0.0
    for part in (chart.guitar, chart.rhythm):
        for tr in part.values():
            if tr.notes:
                last_n = max(tr.notes, key=lambda n: n.tick + n.sustain_ticks)
                max_note_s = max(max_note_s, tmap.tick_to_seconds(last_n.tick + last_n.sustain_ticks))
    effective_end_s = max(audio_duration_s, max_note_s + 2.0)
    end_ms = int(math.floor(effective_end_s * 1000.0)) + pad_ms

    fretbars, timesigs = build_fretbars_and_timesigs(tmap, chart.time_sigs, effective_end_s, pad_seconds)

    sections = []

    def add_arr(suffix: str, akind: str, aitems) -> None:
        sections.append(("array", f"{dlc_id}{suffix}", file_id, (akind, aitems)))

    total_stats = {
        "open_converted": 0,
        "open_dropped": 0,
        "tap_converted": 0,
        "forced_hopo": 0,
        "note_counts": {},
        "sp_counts": {},
    }

    def emit_part(prefix: str, part_map: dict, add_end_hack: bool = False) -> None:
        for d in DIFFICULTIES:
            tr = part_map.get(d)
            if tr is not None and tr.notes:
                flat_notes, sp_list, st = convert_track_to_gh3(
                    tr,
                    tmap,
                    pad_ms,
                    open_notes_policy=open_notes_policy,
                    source_format=chart.source_format,
                    hopo_ticks_override=meta.hopo_frequency_ticks,
                )
                if prefix == "":
                    total_stats["open_converted"] += st["open_converted"]
                    total_stats["open_dropped"] += st["open_dropped"]
                    total_stats["tap_converted"] += st["tap_converted"]
                    total_stats["forced_hopo"] += st["forced_hopo"]
                    total_stats["note_counts"][d] = len(flat_notes) // 3
                    total_stats["sp_counts"][d] = len(sp_list)
            else:
                flat_notes, sp_list = [], []
                if prefix == "":
                    total_stats["note_counts"][d] = 0
                    total_stats["sp_counts"][d] = 0

            if add_end_hack:
                # Ensure GH3 plays through the end of the audio even after the last lead note
                last_r_ms = flat_notes[-3] if flat_notes else -1
                if end_ms > last_r_ms:
                    flat_notes.extend((end_ms, 1, 1))

            add_arr(f"_song_{prefix}{d}", "int", flat_notes)
            add_arr(f"_{prefix}{d}_star", "array", [("int", x) for x in sp_list])
            add_arr(f"_{prefix}{d}_starbattlemode", "array", [("int", x) for x in sp_list])

    emit_part("", chart.guitar, add_end_hack=False)
    emit_part("rhythm_", chart.rhythm, add_end_hack=True)
    emit_part("guitarcoop_", {}, add_end_hack=False)
    emit_part("rhythmcoop_", {}, add_end_hack=False)

    for s in ("_faceoffp1", "_faceoffp2", "_bossbattlep1", "_bossbattlep2"):
        add_arr(s, "array", [])

    add_arr("_timesig", "array", [("int", ts) for ts in timesigs])
    add_arr("_fretbars", "int", fretbars)

    # Practice section markers
    markers = []
    if chart.sections:
        seen_ms: set[int] = set()
        for sm in sorted(chart.sections, key=lambda x: x.tick):
            ms = tmap.tick_to_ms(sm.tick, pad_ms)
            if ms in seen_ms or not sm.name:
                continue
            seen_ms.add(ms)
            markers.append([("int", "time", ms), ("stringw", "marker", sm.name)])
    if not markers:
        markers = [
            [("int", "time", 0), ("stringw", "marker", "Intro")],
            [("int", "time", max(1000, end_ms // 2)), ("stringw", "marker", "Main Section")],
        ]
    add_arr("_markers", "struct", markers)

    for bg in ("scripts", "anim", "triggers", "cameras", "lightshow", "crowd", "drums", "performance"):
        add_arr(f"_{bg}_notes", "array", [])
    for bg in ("scripts", "anim", "triggers", "cameras", "lightshow", "crowd", "drums", "performance"):
        add_arr(f"_{bg}", "struct", [])

    return QBWriter().build(sections), total_stats


def build_dlc_package_files(
    chart: SongChart,
    meta: SongMetadata,
    xma_streams: list[XmaStream],
    audio_duration_s: float,
    pad_seconds: int,
    *,
    dlc_id: str | None = None,
    dl_name: str | None = None,
    open_notes_policy: str = "green",
) -> tuple[dict[str, bytes], ConversionReport]:
    """Build all unpacked GH3 Xbox 360 / Switch DLC files purely in memory."""
    auto_dlc, auto_dl = derive_song_ids(meta.title, meta.artist, meta.charter)
    final_dlc = (dlc_id or auto_dlc).lower()
    final_dl = (dl_name or auto_dl).lower()
    if not final_dl.startswith("dl") or not final_dl[2:].isdigit():
        raise ValueError(f"dl_name must match dl<digits>, got {final_dl!r}")
    if len(final_dlc) > 26:
        raise ValueError(f"dlc_id must be <= 26 chars, got {final_dlc!r}")

    mid_qb, st = build_mid_qb_bytes(
        final_dlc,
        chart,
        meta,
        audio_duration_s,
        pad_seconds,
        open_notes_policy=open_notes_policy,
    )

    song_pak = build_pak([
        (".qb", qb_crc(f"songs\\{final_dlc}.mid.qb"), qb_crc(final_dlc), mid_qb),
        (".last", "chunk.last", "chunk", b"\xAB" * 4),
    ])
    script_pak = _build_empty_script_pak(final_dl)
    text_pak = _build_text_pak(final_dl, final_dlc, meta, chart.rhythm_is_guitar)

    files: dict[str, bytes] = {
        f"{final_dl}.pak.xen": script_pak,
        f"{final_dlc}_song.pak.xen": song_pak,
    }
    for loc in TEXT_PAK_LOCALES:
        files[f"{final_dl}_text{loc}.pak.xen"] = text_pak

    if xma_streams:
        fsb_xen, dat_xen = build_encrypted_audio_pair(final_dlc, xma_streams)
        files[f"{final_dlc}.fsb.xen"] = fsb_xen
        files[f"{final_dlc}.dat.xen"] = dat_xen

    warnings: list[str] = []
    present_g = [d for d in DIFFICULTIES if st["note_counts"].get(d, 0) > 0]
    missing_g = [d for d in DIFFICULTIES if d not in present_g]
    if missing_g:
        warnings.append(f"Missing guitar difficulties left empty: {', '.join(missing_g)}")
    if st["open_converted"]:
        warnings.append(f"Converted {st['open_converted']} open note(s) to Green (policy={open_notes_policy})")
    if st["open_dropped"]:
        warnings.append(f"Dropped {st['open_dropped']} open note(s) (policy={open_notes_policy})")
    if st["tap_converted"]:
        warnings.append(f"Converted {st['tap_converted']} tap note(s) to forced HOPOs (GH3 has no tap notes)")
    if chart.unsupported_instruments:
        warnings.append(f"Ignored unsupported instrument track(s): {', '.join(chart.unsupported_instruments)}")

    report = ConversionReport(
        dlc_id=final_dlc,
        dl_name=final_dl,
        title=meta.title,
        artist=meta.artist,
        source_format=chart.source_format,
        pad_seconds=pad_seconds,
        audio_duration_s=round(audio_duration_s, 2),
        guitar_difficulties=present_g,
        rhythm_difficulties=[d for d in DIFFICULTIES if d in chart.rhythm and chart.rhythm[d].notes],
        audio_streams=[s.slot for s in xma_streams],
        bpm_changes=len(chart.tempos),
        star_power_phrases=st["sp_counts"],
        note_counts=st["note_counts"],
        open_notes_converted=st["open_converted"],
        open_notes_dropped=st["open_dropped"],
        tap_notes_converted=st["tap_converted"],
        forced_hopo_notes=st["forced_hopo"],
        unsupported_instruments=list(chart.unsupported_instruments),
        warnings=warnings,
    )
    return files, report
