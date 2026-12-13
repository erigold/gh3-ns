"""Pure parser for Clone Hero / Moonscraper .chart files."""
from __future__ import annotations

from collections import defaultdict
import re

from .ir import (
    DiffTrack,
    RawNote,
    SectionMarker,
    SongChart,
    StarPowerTickSpan,
    TempoPoint,
    TimeSigPoint,
)

_GUITAR_SECTIONS = {
    "EasySingle": "easy",
    "MediumSingle": "medium",
    "HardSingle": "hard",
    "ExpertSingle": "expert",
}
_BASS_SECTIONS = {
    "EasyDoubleBass": "easy",
    "MediumDoubleBass": "medium",
    "HardDoubleBass": "hard",
    "ExpertDoubleBass": "expert",
}
_RHYTHM_SECTIONS = {
    "EasyDoubleRhythm": "easy",
    "MediumDoubleRhythm": "medium",
    "HardDoubleRhythm": "hard",
    "ExpertDoubleRhythm": "expert",
}
_UNSUPPORTED_PREFIXES = (
    ("Drums", "drums"),
    ("Keyboard", "keys"),
    ("GHLGuitar", "ghl_guitar"),
    ("GHLBass", "ghl_bass"),
)


def _extract_sections(text: str) -> dict[str, list[str]]:
    if text.startswith("\ufeff"):
        text = text[1:]
    sections: dict[str, list[str]] = {}
    cur_name: str | None = None
    in_brace = False
    buf: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if not in_brace:
            if line.startswith("[") and line.endswith("]"):
                cur_name = line[1:-1].strip()
            elif line == "{" and cur_name is not None:
                in_brace = True
                buf = []
        else:
            if line == "}":
                if cur_name is not None:
                    sections[cur_name] = buf
                cur_name = None
                in_brace = False
                buf = []
            else:
                buf.append(line)
    return sections


def _parse_note_section(lines: list[str]) -> DiffTrack:
    by_tick_frets: dict[int, list[tuple[int, int]]] = defaultdict(list)
    flip_ticks: set[int] = set()
    tap_ticks: set[int] = set()
    sp_spans: list[StarPowerTickSpan] = []

    for line in lines:
        if "=" not in line:
            continue
        lhs, rhs = line.split("=", 1)
        try:
            tick = int(lhs.strip())
        except ValueError:
            continue
        parts = rhs.strip().split()
        if len(parts) < 3:
            continue
        kind = parts[0].upper()
        try:
            code = int(parts[1])
            length = int(parts[2])
        except ValueError:
            continue
        if kind == "N":
            if 0 <= code <= 4 or code == 7:
                by_tick_frets[tick].append((code, max(0, length)))
            elif code == 5:
                flip_ticks.add(tick)
            elif code == 6:
                tap_ticks.add(tick)
        elif kind == "S" and code == 2:
            sp_spans.append(StarPowerTickSpan(tick, max(1, length)))

    notes: list[RawNote] = []
    for tick in sorted(by_tick_frets):
        entries = by_tick_frets[tick]
        frets = tuple(sorted({c for c, _ in entries}))
        sustain = max(l for _, l in entries)
        notes.append(RawNote(
            tick=tick,
            sustain_ticks=sustain,
            frets=frets,
            is_tap=(tick in tap_ticks),
            flip_hopo=(tick in flip_ticks),
        ))
    return DiffTrack(notes=notes, star_power=sp_spans)


def parse_chart(text: str) -> SongChart:
    """Parse a Clone Hero .chart string into the canonical SongChart IR."""
    secs = _extract_sections(text)
    if "Song" not in secs and "SyncTrack" not in secs:
        raise ValueError("Invalid .chart file: missing [Song] and [SyncTrack] sections")

    chart_meta: dict[str, str] = {}
    resolution = 192
    offset_s = 0.0
    for line in secs.get("Song", []):
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"')
        chart_meta[key] = val
        kl = key.lower()
        if kl == "resolution":
            try:
                resolution = max(1, int(val))
            except ValueError:
                pass
        elif kl == "offset":
            try:
                offset_s = float(val)
            except ValueError:
                pass

    tempos: list[TempoPoint] = []
    time_sigs: list[TimeSigPoint] = []
    for line in secs.get("SyncTrack", []):
        if "=" not in line:
            continue
        lhs, rhs = line.split("=", 1)
        try:
            tick = int(lhs.strip())
        except ValueError:
            continue
        parts = rhs.strip().split()
        if len(parts) < 2:
            continue
        kind = parts[0].upper()
        if kind == "B":
            try:
                milli_bpm = int(parts[1])
                if milli_bpm > 0:
                    tempos.append(TempoPoint(tick, milli_bpm / 1000.0))
            except ValueError:
                pass
        elif kind == "TS":
            try:
                num = int(parts[1])
                den_pow = int(parts[2]) if len(parts) >= 3 else 2
                den = 1 << max(0, min(5, den_pow))
                time_sigs.append(TimeSigPoint(tick, num, den))
            except ValueError:
                pass

    sections_out: list[SectionMarker] = []
    for line in secs.get("Events", []):
        if "=" not in line:
            continue
        lhs, rhs = line.split("=", 1)
        try:
            tick = int(lhs.strip())
        except ValueError:
            continue
        m = re.match(r'^E\s+"section\s+([^"]+)"', rhs.strip(), re.I)
        if m:
            sections_out.append(SectionMarker(tick, m.group(1).strip()))

    guitar: dict[str, DiffTrack] = {}
    for sec_name, diff in _GUITAR_SECTIONS.items():
        if sec_name in secs:
            tr = _parse_note_section(secs[sec_name])
            if tr.notes:
                guitar[diff] = tr

    rhythm: dict[str, DiffTrack] = {}
    rhythm_is_guitar = False
    for sec_name, diff in _RHYTHM_SECTIONS.items():
        if sec_name in secs:
            tr = _parse_note_section(secs[sec_name])
            if tr.notes:
                rhythm[diff] = tr
                rhythm_is_guitar = True
    if not rhythm:
        for sec_name, diff in _BASS_SECTIONS.items():
            if sec_name in secs:
                tr = _parse_note_section(secs[sec_name])
                if tr.notes:
                    rhythm[diff] = tr

    unsupported: set[str] = set()
    for sec_name in secs:
        for suffix, label in _UNSUPPORTED_PREFIXES:
            if sec_name.endswith(suffix):
                unsupported.add(label)

    return SongChart(
        resolution=resolution,
        offset_s=offset_s,
        tempos=tempos or [TempoPoint(0, 120.0)],
        time_sigs=time_sigs or [TimeSigPoint(0, 4, 4)],
        sections=sections_out,
        guitar=guitar,
        rhythm=rhythm,
        rhythm_is_guitar=rhythm_is_guitar,
        unsupported_instruments=sorted(unsupported),
        source_format="chart",
        chart_meta=chart_meta,
    )
