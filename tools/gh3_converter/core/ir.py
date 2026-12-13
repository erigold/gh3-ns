"""Canonical intermediate representation (IR) and GH3 timing/HOPO math.

Pure Python, zero I/O — directly reusable for CLI and future WASM builds.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math

DIFFICULTIES = ("easy", "medium", "hard", "expert")
GH3_HOPO_THRESHOLD_BEATS = 1.0 / 2.95  # Matches GH3 default hammer_on_measure_scale (~1/2.95 beat)


@dataclass
class SongMetadata:
    title: str = "Untitled"
    artist: str = "Unknown Artist"
    album: str = ""
    year: str = ""
    charter: str = ""
    genre: str = ""
    delay_ms: int = 0
    preview_start_ms: int = -1
    song_length_ms: int = 0
    hopo_frequency_ticks: int = 0
    cover: bool = False


@dataclass(frozen=True)
class TempoPoint:
    tick: int
    bpm: float  # quarter notes per minute


@dataclass(frozen=True)
class TimeSigPoint:
    tick: int
    numerator: int
    denominator: int  # actual beat unit, e.g. 4 for 4/4, 8 for 6/8


@dataclass(frozen=True)
class RawNote:
    """One chord/single note at a specific tick."""

    tick: int
    sustain_ticks: int
    frets: tuple[int, ...]  # subset of 0..4 (G, R, Y, B, O); 7 represents open note before normalization
    force_hopo: bool = False
    force_strum: bool = False
    is_tap: bool = False
    flip_hopo: bool = False  # Clone Hero .chart N 5 toggles default HOPO/strum


@dataclass(frozen=True)
class StarPowerTickSpan:
    start_tick: int
    length_ticks: int


@dataclass(frozen=True)
class SectionMarker:
    tick: int
    name: str


@dataclass
class DiffTrack:
    notes: list[RawNote] = field(default_factory=list)
    star_power: list[StarPowerTickSpan] = field(default_factory=list)


@dataclass
class SongChart:
    resolution: int = 192
    offset_s: float = 0.0
    tempos: list[TempoPoint] = field(default_factory=lambda: [TempoPoint(0, 120.0)])
    time_sigs: list[TimeSigPoint] = field(default_factory=lambda: [TimeSigPoint(0, 4, 4)])
    sections: list[SectionMarker] = field(default_factory=list)
    guitar: dict[str, DiffTrack] = field(default_factory=dict)
    rhythm: dict[str, DiffTrack] = field(default_factory=dict)
    rhythm_is_guitar: bool = False  # True if rhythm track (rhythm_track=1), False if bass (rhythm_track=0)
    unsupported_instruments: list[str] = field(default_factory=list)
    source_format: str = "chart"
    chart_meta: dict[str, str] = field(default_factory=dict)


@dataclass
class ConversionReport:
    dlc_id: str
    dl_name: str
    title: str
    artist: str
    source_format: str
    pad_seconds: int
    audio_duration_s: float
    guitar_difficulties: list[str]
    rhythm_difficulties: list[str]
    audio_streams: list[str]
    bpm_changes: int
    star_power_phrases: dict[str, int]
    note_counts: dict[str, int]
    open_notes_converted: int = 0
    open_notes_dropped: int = 0
    tap_notes_converted: int = 0
    forced_hopo_notes: int = 0
    unsupported_instruments: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class TempoMap:
    """Piecewise-linear tick <-> seconds & beats converter."""

    def __init__(self, resolution: int, tempos: list[TempoPoint], offset_s: float = 0.0) -> None:
        self.resolution = max(1, int(resolution))
        self.offset_s = float(offset_s)
        # Deduplicate tempos at the same tick (last wins) and ensure tick 0 exists.
        by_tick: dict[int, float] = {}
        for tp in tempos:
            if tp.bpm > 0:
                by_tick[max(0, int(tp.tick))] = float(tp.bpm)
        if 0 not in by_tick:
            by_tick[0] = 120.0
        sorted_pts = sorted(by_tick.items())
        self.segments: list[tuple[int, float, float]] = []  # (tick, time_s, bpm)
        cur_t = self.offset_s
        prev_tick, prev_bpm = sorted_pts[0]
        self.segments.append((prev_tick, cur_t, prev_bpm))
        for tick, bpm in sorted_pts[1:]:
            dt = ((tick - prev_tick) / self.resolution) * (60.0 / prev_bpm)
            cur_t += dt
            self.segments.append((tick, cur_t, bpm))
            prev_tick, prev_bpm = tick, bpm

    def tick_to_seconds(self, tick: int) -> float:
        # Binary search last segment with seg_tick <= tick
        lo, hi = 0, len(self.segments) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.segments[mid][0] <= tick:
                lo = mid
            else:
                hi = mid - 1
        seg_tick, seg_t, bpm = self.segments[lo]
        return seg_t + ((tick - seg_tick) / self.resolution) * (60.0 / bpm)

    def tick_to_ms(self, tick: int, pad_ms: int = 0) -> int:
        return max(0, int(math.floor(self.tick_to_seconds(tick) * 1000.0)) + pad_ms)

    def seconds_to_tick(self, sec: float) -> int:
        if sec <= self.segments[0][1]:
            return self.segments[0][0]
        lo, hi = 0, len(self.segments) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.segments[mid][1] <= sec:
                lo = mid
            else:
                hi = mid - 1
        seg_tick, seg_t, bpm = self.segments[lo]
        beats = (sec - seg_t) * (bpm / 60.0)
        return seg_tick + int(round(beats * self.resolution))

    def bpm_at_tick(self, tick: int) -> float:
        lo, hi = 0, len(self.segments) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.segments[mid][0] <= tick:
                lo = mid
            else:
                hi = mid - 1
        return self.segments[lo][2]


def build_fretbars_and_timesigs(
    tmap: TempoMap,
    time_sigs: list[TimeSigPoint],
    end_seconds: float,
    pad_seconds: int = 0,
) -> tuple[list[int], list[list[int]]]:
    """Generate GH3 _fretbars (ms of every beat) and _timesig ([[ms, num, den], ...])."""
    res = tmap.resolution
    by_tick: dict[int, tuple[int, int]] = {}
    for ts in time_sigs:
        num = max(1, int(ts.numerator))
        den = int(ts.denominator)
        if den not in (1, 2, 4, 8, 16, 32):
            den = 4
        by_tick[max(0, int(ts.tick))] = (num, den)
    if 0 not in by_tick:
        by_tick[0] = (4, 4)
    ts_list = sorted(by_tick.items())

    pad_ms = pad_seconds * 1000
    # Emit pre-pad fretbars at initial tempo so beat grid starts cleanly at 0 ms
    fretbars: list[int] = []
    if pad_ms > 0:
        init_bpm = tmap.segments[0][2]
        beat_ms_f = 60000.0 / init_bpm
        t = 0.0
        while t < pad_ms - 1.0:
            fretbars.append(int(round(t)))
            t += beat_ms_f

    timesigs_out: list[list[int]] = []
    if pad_ms > 0:
        n0, d0 = ts_list[0][1]
        timesigs_out.append([0, n0, d0])
    for tick, (num, den) in ts_list:
        ms = tmap.tick_to_ms(tick, pad_ms)
        if timesigs_out and timesigs_out[-1][0] == ms:
            timesigs_out[-1] = [ms, num, den]
        else:
            timesigs_out.append([ms, num, den])

    # Walk measures from tick 0 until one beat past end_seconds
    target_ms = int(math.ceil(end_seconds * 1000.0)) + pad_ms + 1000
    cur_tick = 0
    ts_idx = 0
    max_bars = 20000
    for _ in range(max_bars):
        while ts_idx + 1 < len(ts_list) and ts_list[ts_idx + 1][0] <= cur_tick:
            ts_idx += 1
        num, den = ts_list[ts_idx][1]
        beat_ticks = max(1, int(round(res * (4.0 / den))))
        next_ts_tick = ts_list[ts_idx + 1][0] if ts_idx + 1 < len(ts_list) else None

        ms = tmap.tick_to_ms(cur_tick, pad_ms)
        if not fretbars or ms > fretbars[-1]:
            fretbars.append(ms)
        if ms >= target_ms:
            break
        nxt = cur_tick + beat_ticks
        if next_ts_tick is not None and cur_tick < next_ts_tick < nxt:
            cur_tick = next_ts_tick
        else:
            cur_tick = nxt

    if len(fretbars) < 2:
        fretbars = [0, 500, 1000]
    return fretbars, timesigs_out


def convert_track_to_gh3(
    track: DiffTrack,
    tmap: TempoMap,
    pad_ms: int,
    *,
    open_notes_policy: str = "green",
    source_format: str = "chart",
    hopo_ticks_override: int = 0,
) -> tuple[list[int], list[list[int]], dict[str, int]]:
    """Convert a DiffTrack into GH3 flat int note triples [ms, len_ms, bitmask] and SP triples."""
    stats = {"open_converted": 0, "open_dropped": 0, "tap_converted": 0, "forced_hopo": 0}
    if not track.notes:
        return [], [], stats

    # Group/deduplicate any notes landing on the exact same tick
    sorted_raw = sorted(track.notes, key=lambda n: n.tick)
    normalized: list[RawNote] = []
    for n in sorted_raw:
        frets_out: list[int] = []
        for f in n.frets:
            if f == 7:
                if open_notes_policy == "green":
                    frets_out.append(0)
                    stats["open_converted"] += 1
                else:
                    stats["open_dropped"] += 1
            elif 0 <= f <= 4:
                frets_out.append(f)
        if not frets_out:
            continue
        unique_frets = tuple(sorted(set(frets_out)))
        if n.is_tap:
            stats["tap_converted"] += 1
        normalized.append(RawNote(
            tick=n.tick,
            sustain_ticks=n.sustain_ticks,
            frets=unique_frets,
            force_hopo=n.force_hopo or n.is_tap,
            force_strum=n.force_strum and not n.is_tap,
            is_tap=n.is_tap,
            flip_hopo=n.flip_hopo,
        ))

    if not normalized:
        return [], [], stats

    # Compute source HOPO threshold (ticks) vs GH3 default HOPO threshold (1/2.95 beats)
    res = tmap.resolution
    if hopo_ticks_override > 0:
        src_hopo_ticks = hopo_ticks_override
    elif source_format == "chart":
        # Clone Hero / Moonscraper default: 65/192 beat (~0.3385 beat)
        src_hopo_ticks = int(round((65.0 / 192.0) * res))
    else:
        # Rock Band / MIDI default: 170/480 beat (~0.354 beat)
        src_hopo_ticks = int(round((170.0 / 480.0) * res))

    gh3_hopo_ticks = GH3_HOPO_THRESHOLD_BEATS * res

    # Sustain minimum threshold: 1/3 beat (shorter sustains become regular 1 ms notes)
    min_sustain_ticks = max(1, int(round(res / 3.0)))

    flat_notes: list[int] = []
    note_times_ms: list[int] = []

    for i, n in enumerate(normalized):
        pos_ms = tmap.tick_to_ms(n.tick, pad_ms)
        # Prevent duplicate ms timestamps (GH3 expects strictly increasing note ms)
        if note_times_ms and pos_ms <= note_times_ms[-1]:
            continue

        # Determine sustain length in ms
        if n.sustain_ticks >= min_sustain_ticks:
            end_ms = tmap.tick_to_ms(n.tick + n.sustain_ticks, pad_ms)
            # Clamp sustain so it does not collide with the next note
            if i + 1 < len(normalized):
                next_ms = tmap.tick_to_ms(normalized[i + 1].tick, pad_ms)
                end_ms = min(end_ms, max(pos_ms + 1, next_ms - 50))
            len_ms = max(1, end_ms - pos_ms)
        else:
            len_ms = 1

        # Compute HOPO default & GH3 bit 5 (0x20) flip for single notes
        is_single = len(n.frets) == 1
        force_bit = 0
        if is_single and i > 0:
            prev = normalized[i - 1]
            dt_ticks = n.tick - prev.tick
            diff_fret = not (len(prev.frets) == 1 and prev.frets[0] == n.frets[0])
            src_default_hopo = diff_fret and (dt_ticks <= src_hopo_ticks)
            gh3_default_hopo = diff_fret and (dt_ticks <= gh3_hopo_ticks)

            if n.force_hopo:
                desired_hopo = True
            elif n.force_strum:
                desired_hopo = False
            elif n.flip_hopo:
                desired_hopo = not src_default_hopo
            else:
                desired_hopo = src_default_hopo

            if desired_hopo != gh3_default_hopo:
                force_bit = 0x20
                stats["forced_hopo"] += 1

        mask = force_bit
        for f in n.frets:
            mask |= 1 << f

        flat_notes.extend((pos_ms, len_ms, mask))
        note_times_ms.append(pos_ms)

    # Star Power phrases: [start_ms, len_ms, note_count]
    sp_out: list[list[int]] = []
    for sp in sorted(track.star_power, key=lambda s: s.start_tick):
        s_ms = tmap.tick_to_ms(sp.start_tick, pad_ms)
        e_ms = tmap.tick_to_ms(sp.start_tick + max(1, sp.length_ticks), pad_ms)
        # Count notes whose timestamp falls inside [s_ms - 2, e_ms]
        count = sum(1 for t in note_times_ms if (s_ms - 2) <= t <= e_ms)
        if count > 0:
            sp_out.append([s_ms, max(1, e_ms - s_ms), count])

    return flat_notes, sp_out, stats
