"""Pure Standard MIDI File (.mid) parser for Clone Hero / Rock Band charts.

Zero external dependencies — operates purely on bytes (WASM-ready).
"""
from __future__ import annotations

from collections import defaultdict
import re
import struct

from .ir import (
    DiffTrack,
    RawNote,
    SectionMarker,
    SongChart,
    StarPowerTickSpan,
    TempoPoint,
    TimeSigPoint,
)

# Standard 5-fret MIDI note base per difficulty:
# Green..Orange = base..base+4, Force HOPO = base+5, Force Strum = base+6
_DIFF_BASES = {
    "easy": 60,
    "medium": 72,
    "hard": 84,
    "expert": 96,
}

_UNSUPPORTED_TRACKS = {
    "PART DRUMS": "drums",
    "PART VOCALS": "vocals",
    "HARM1": "vocals",
    "HARM2": "vocals",
    "HARM3": "vocals",
    "PART KEYS": "keys",
    "PART REAL_KEYS_X": "keys",
    "PART REAL_GUITAR": "pro_guitar",
    "PART REAL_BASS": "pro_bass",
    "PART GUITAR GHL": "ghl_guitar",
}


def _read_vlq(data: bytes, pos: int) -> tuple[int, int]:
    val = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            break
    return val, pos


def _parse_midi_tracks(data: bytes) -> tuple[int, list[tuple[str, list[tuple[int, str, object]]]]]:
    if len(data) < 14 or data[:4] != b"MThd":
        raise ValueError("Invalid MIDI file: missing MThd header")
    _, hdr_len, _fmt, ntrks, division = struct.unpack_from(">4sIHHH", data, 0)
    if division & 0x8000:
        raise ValueError("SMPTE MIDI timecode division is not supported")
    resolution = max(1, division)

    pos = 8 + hdr_len
    parsed_tracks: list[tuple[str, list[tuple[int, str, object]]]] = []

    for _ in range(ntrks):
        if pos + 8 > len(data) or data[pos : pos + 4] != b"MTrk":
            break
        tlen = struct.unpack_from(">I", data, pos + 4)[0]
        tdata = data[pos + 8 : pos + 8 + tlen]
        pos += 8 + tlen

        i = 0
        abs_tick = 0
        running = 0
        tname = ""
        events: list[tuple[int, str, object]] = []

        while i < len(tdata):
            delta, i = _read_vlq(tdata, i)
            abs_tick += delta
            if i >= len(tdata):
                break
            b = tdata[i]
            if b == 0xFF:
                if i + 2 > len(tdata):
                    break
                mtype = tdata[i + 1]
                i += 2
                mlen, i = _read_vlq(tdata, i)
                mbytes = tdata[i : i + mlen]
                i += mlen
                if mtype == 0x03 and not tname:
                    tname = mbytes.decode("latin1", errors="ignore").strip()
                elif mtype == 0x01:
                    events.append((abs_tick, "text", mbytes.decode("latin1", errors="ignore").strip()))
                elif mtype == 0x51 and len(mbytes) == 3:
                    us_per_q = (mbytes[0] << 16) | (mbytes[1] << 8) | mbytes[2]
                    if us_per_q > 0:
                        events.append((abs_tick, "tempo", 60_000_000.0 / us_per_q))
                elif mtype == 0x58 and len(mbytes) >= 2:
                    num = mbytes[0]
                    den = 1 << min(5, mbytes[1])
                    events.append((abs_tick, "timesig", (num, den)))
                elif mtype == 0x2F:
                    break
            elif b in (0xF0, 0xF7):
                i += 1
                mlen, i = _read_vlq(tdata, i)
                sbytes = tdata[i : i + mlen]
                i += mlen
                events.append((abs_tick, "sysex", sbytes))
            else:
                if b & 0x80:
                    running = b
                    i += 1
                st = running & 0xF0
                if st in (0xC0, 0xD0):
                    i += 1
                elif st in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                    if i + 2 > len(tdata):
                        break
                    d1, d2 = tdata[i], tdata[i + 1]
                    i += 2
                    if st == 0x90 and d2 > 0:
                        events.append((abs_tick, "note_on", d1))
                    elif st == 0x80 or (st == 0x90 and d2 == 0):
                        events.append((abs_tick, "note_off", d1))
                else:
                    break
        parsed_tracks.append((tname, events))

    return resolution, parsed_tracks


def _span_contains(spans: list[tuple[int, int]], tick: int) -> bool:
    for s, e in spans:
        if s <= tick < e:
            return True
    return False


def _parse_five_fret_track(events: list[tuple[int, str, object]]) -> dict[str, DiffTrack]:
    # Collect note spans per pitch: pitch -> list of (start_tick, end_tick)
    active: dict[int, int] = {}
    note_spans: dict[int, list[tuple[int, int]]] = defaultdict(list)

    # Phase Shift SysEx: PS\x00\x00 <diff_byte> <event_type> <on_off> \xF7
    # diff_byte: 0=easy, 1=med, 2=hard, 3=expert, 0xFF=all
    # event_type: 0x01=open note, 0x04=tap note
    ps_open_active: dict[int, int] = {}
    ps_open_spans: dict[int, list[tuple[int, int]]] = defaultdict(list)
    ps_tap_active: dict[int, int] = {}
    ps_tap_spans: dict[int, list[tuple[int, int]]] = defaultdict(list)

    for tick, kind, payload in events:
        if kind == "note_on":
            pitch = int(payload)
            if pitch not in active:
                active[pitch] = tick
        elif kind == "note_off":
            pitch = int(payload)
            if pitch in active:
                start = active.pop(pitch)
                note_spans[pitch].append((start, max(start + 1, tick)))
        elif kind == "sysex":
            sb: bytes = payload  # type: ignore[assignment]
            idx = sb.find(b"PS\x00\x00")
            if idx >= 0 and idx + 7 <= len(sb):
                diff_b = sb[idx + 4]
                ev_type = sb[idx + 5]
                state = sb[idx + 6]
                target_diffs = [0, 1, 2, 3] if diff_b == 0xFF else ([diff_b] if diff_b in (0, 1, 2, 3) else [])
                for d_idx in target_diffs:
                    if ev_type == 0x01:
                        if state == 1 and d_idx not in ps_open_active:
                            ps_open_active[d_idx] = tick
                        elif state == 0 and d_idx in ps_open_active:
                            s = ps_open_active.pop(d_idx)
                            ps_open_spans[d_idx].append((s, max(s + 1, tick)))
                    elif ev_type == 0x04:
                        if state == 1 and d_idx not in ps_tap_active:
                            ps_tap_active[d_idx] = tick
                        elif state == 0 and d_idx in ps_tap_active:
                            s = ps_tap_active.pop(d_idx)
                            ps_tap_spans[d_idx].append((s, max(s + 1, tick)))

    # Star Power phrases (pitch 116)
    sp_spans = [StarPowerTickSpan(s, max(1, e - s)) for s, e in note_spans.get(116, [])]
    # Classic tap note spans (pitch 104)
    tap_104 = note_spans.get(104, [])

    out: dict[str, DiffTrack] = {}
    diff_order = ("easy", "medium", "hard", "expert")
    for d_idx, diff in enumerate(diff_order):
        base = _DIFF_BASES[diff]
        by_tick: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for fret in range(5):
            for s, e in note_spans.get(base + fret, []):
                code = 7 if (fret == 0 and _span_contains(ps_open_spans[d_idx], s)) else fret
                by_tick[s].append((code, max(0, e - s)))

        if not by_tick:
            continue

        hopo_spans = note_spans.get(base + 5, [])
        strum_spans = note_spans.get(base + 6, [])
        tap_spans = tap_104 + ps_tap_spans[d_idx]

        notes: list[RawNote] = []
        for tick in sorted(by_tick):
            entries = by_tick[tick]
            frets = tuple(sorted({c for c, _ in entries}))
            sustain = max(l for _, l in entries)
            notes.append(RawNote(
                tick=tick,
                sustain_ticks=sustain,
                frets=frets,
                force_hopo=_span_contains(hopo_spans, tick),
                force_strum=_span_contains(strum_spans, tick),
                is_tap=_span_contains(tap_spans, tick),
            ))
        out[diff] = DiffTrack(notes=notes, star_power=list(sp_spans))

    return out


def parse_midi(data: bytes) -> SongChart:
    """Parse a Standard MIDI File (.mid) into the canonical SongChart IR."""
    resolution, tracks = _parse_midi_tracks(data)

    tempos: list[TempoPoint] = []
    time_sigs: list[TimeSigPoint] = []
    sections: list[SectionMarker] = []
    guitar: dict[str, DiffTrack] = {}
    rhythm: dict[str, DiffTrack] = {}
    bass: dict[str, DiffTrack] = {}
    unsupported: set[str] = set()

    for idx, (tname, events) in enumerate(tracks):
        tu = tname.upper()
        if idx == 0 or not tu:
            for tick, kind, payload in events:
                if kind == "tempo":
                    tempos.append(TempoPoint(tick, float(payload)))
                elif kind == "timesig":
                    num, den = payload  # type: ignore[misc]
                    time_sigs.append(TimeSigPoint(tick, int(num), int(den)))

        if tu == "EVENTS":
            for tick, kind, payload in events:
                if kind == "text":
                    txt = str(payload)
                    m = re.match(r"^\[(?:section|prc_)\s*([^\]]+)\]$", txt, re.I)
                    if m:
                        name = m.group(1).replace("_", " ").strip().title()
                        sections.append(SectionMarker(tick, name))
        elif tu == "PART GUITAR":
            guitar = _parse_five_fret_track(events)
        elif tu == "PART RHYTHM":
            rhythm = _parse_five_fret_track(events)
        elif tu == "PART BASS":
            bass = _parse_five_fret_track(events)
        elif tu in _UNSUPPORTED_TRACKS:
            unsupported.add(_UNSUPPORTED_TRACKS[tu])

    rhythm_is_guitar = bool(rhythm)
    chosen_rhythm = rhythm if rhythm else bass

    return SongChart(
        resolution=resolution,
        offset_s=0.0,
        tempos=tempos or [TempoPoint(0, 120.0)],
        time_sigs=time_sigs or [TimeSigPoint(0, 4, 4)],
        sections=sections,
        guitar=guitar,
        rhythm=chosen_rhythm,
        rhythm_is_guitar=rhythm_is_guitar,
        unsupported_instruments=sorted(unsupported),
        source_format="mid",
    )
