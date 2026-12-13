"""Uncompressed Neversoft GH3 PAK container writer."""
from __future__ import annotations

import struct

from .crc import qb_crc


def _pak_pad_len(n: int) -> int:
    rem = n % 0x10
    aligned = n if rem == 0 else (n // 0x10 + 1) * 0x10
    return aligned + 0x10


def build_pak(nodes: list[tuple[int | str, int | str, int | str, bytes]]) -> bytes:
    """Build an uncompressed Neversoft GH3 PAK container.

    Each node is (file_type_crc, fn_key_crc, fn_crc, payload_bytes).
    Matches the layout verified on Xbox 360 / GH3 Switch DLC packages.
    """
    data_start = 0x1000
    pos = data_start
    headers = bytearray()
    bodies = bytearray()
    for i, (ft, fn_key, fn_crc, data) in enumerate(nodes):
        size = len(data)
        rel_off = pos - 32 * i
        headers.extend(struct.pack(
            ">8I",
            qb_crc(ft),
            rel_off,
            size,
            0,
            qb_crc(fn_key),
            qb_crc(fn_crc),
            0,
            0,
        ))
        padded_len = _pak_pad_len(size)
        bodies.extend(data)
        bodies.extend(b"\x00" * (padded_len - size))
        pos = _pak_pad_len(pos + size)
    if len(headers) > data_start:
        raise ValueError(f"Too many PAK nodes ({len(nodes)}) for 0x1000 header")
    headers.extend(b"\x00" * (data_start - len(headers)))
    return bytes(headers) + bytes(bodies) + (b"\xAB" * 0xCF0)
