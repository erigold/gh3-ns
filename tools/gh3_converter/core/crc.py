"""Neversoft QBKey CRC-32, stable DLC ID derivation, and GH3 FSB stream cipher."""
from __future__ import annotations

import hashlib
import re
import unicodedata
import zlib

# Reversed-bit byte lookup table for GH3 FSB3 stream cipher
_REV_BYTE = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))
_GH3_FSB_KEY = b"5atu6w4zaw"

# dl<N> numeric range reserved for converted songs:
# Well above official GH3 DLC (~dl1..dl999) and safely below _gh3ns_catalog_cache (dl2000000000).
DL_NUM_MIN = 100_000_000
DL_NUM_SPAN = 1_800_000_000  # 100,000,000 .. 1,899,999,999


def qb_crc(value: int | str | bytes) -> int:
    """Compute Neversoft QBKey CRC-32 (unreflected final XOR vs standard zlib)."""
    if isinstance(value, int):
        return value & 0xFFFFFFFF
    raw = value.lower().encode("latin1", errors="replace") if isinstance(value, str) else value.lower()
    return (zlib.crc32(raw) ^ 0xFFFFFFFF) & 0xFFFFFFFF


def gh3_encrypt_fsb(data: bytes) -> bytes:
    """Encrypt an FSB3 stream using the GH3 Xbox 360 bit-reversal + 10-byte repeating XOR cipher."""
    key = _GH3_FSB_KEY
    rev = _REV_BYTE
    out = bytearray(len(data))
    for i, b in enumerate(data):
        out[i] = rev[b] ^ key[i % 10]
    return bytes(out)


def _slug_ascii(text: str, max_len: int) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-z0-9]+", "", norm.lower())
    return cleaned[:max_len]


def derive_song_ids(
    title: str,
    artist: str,
    charter: str = "",
    *,
    salt: str = "",
) -> tuple[str, str]:
    """Derive deterministic, collision-resistant (dlc_id, dl_name) for a song.

    Constraints enforced:
    - dlc_id fits <= 26 ASCII chars so '<dlc_id>_song.pak.xen' (<= 39 chars) stays
      within Xbox 360 / GH3 short-name limits and is lowercase alphanumeric.
    - dl_name is 'dl<N>' with N in [100_000_000, 1_899_999_999], below GH3 Switch's
      merged catalog sentinel dl2000000000.
    """
    canonical = f"{artist.strip().lower()}|{title.strip().lower()}|{charter.strip().lower()}|{salt}"
    digest = hashlib.sha256(canonical.encode("utf-8")).digest()
    h64 = int.from_bytes(digest[:8], "big")
    dl_num = DL_NUM_MIN + (h64 % DL_NUM_SPAN)
    tag = digest[:4].hex()  # 8 hex chars
    slug = _slug_ascii(title, 12) or "song"
    dlc_id = f"ch_{slug}_{tag}"[:26]
    dl_name = f"dl{dl_num}"
    return dlc_id, dl_name
