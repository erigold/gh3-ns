"""Pure parser for Clone Hero song.ini metadata."""
from __future__ import annotations

import configparser
import re

from .ir import SongMetadata


def _parse_int(val: str, default: int = 0) -> int:
    cleaned = re.sub(r"[^0-9-]", "", val or "")
    if not cleaned or cleaned == "-":
        return default
    try:
        return int(cleaned)
    except ValueError:
        return default


def _clean_text(val: str) -> str:
    # Strip Clone Hero rich-text color/style tags like <color=#fff>...</color> or <b>
    s = re.sub(r"<[^>]+>", "", val or "")
    return s.strip()


def parse_song_ini(text: str, fallback_title: str = "Untitled") -> SongMetadata:
    """Parse song.ini contents into SongMetadata (pure, no filesystem access)."""
    # Strip UTF-8 BOM if present
    if text.startswith("\ufeff"):
        text = text[1:]

    kv: dict[str, str] = {}
    cp = configparser.RawConfigParser(strict=False, interpolation=None)
    try:
        cp.read_string(text)
        for sec in cp.sections():
            if sec.lower() == "song":
                kv = {k.lower().strip(): v.strip() for k, v in cp.items(sec)}
                break
    except configparser.Error:
        # Lenient line-by-line fallback for malformed song.ini files
        in_song = False
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            if line.startswith("[") and line.endswith("]"):
                in_song = line[1:-1].strip().lower() == "song"
                continue
            if in_song and "=" in line:
                k, v = line.split("=", 1)
                kv[k.strip().lower()] = v.strip()

    title = _clean_text(kv.get("name", "")) or fallback_title
    artist = _clean_text(kv.get("artist", "")) or "Unknown Artist"
    album = _clean_text(kv.get("album", ""))
    year_raw = _clean_text(kv.get("year", ""))
    m_yr = re.search(r"\b(19\d{2}|20\d{2})\b", year_raw)
    year = m_yr.group(1) if m_yr else year_raw[:16]
    charter = _clean_text(kv.get("charter", "") or kv.get("frets", ""))
    genre = _clean_text(kv.get("genre", ""))
    delay_ms = _parse_int(kv.get("delay", "0"), 0)
    preview_start_ms = _parse_int(kv.get("preview_start_time", "-1"), -1)
    song_length_ms = _parse_int(kv.get("song_length", "0"), 0)
    hopo_freq = _parse_int(kv.get("hopo_frequency", "0"), 0)

    return SongMetadata(
        title=title,
        artist=artist,
        album=album,
        year=year,
        charter=charter,
        genre=genre,
        delay_ms=delay_ms,
        preview_start_ms=preview_start_ms,
        song_length_ms=song_length_ms,
        hopo_frequency_ticks=hopo_freq,
    )
