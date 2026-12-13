"""GH3 FSB3 (XMA1) container builder and sorted .dat.xen stream index writer."""
from __future__ import annotations

from dataclasses import dataclass
import struct

from .crc import gh3_encrypt_fsb, qb_crc


@dataclass(frozen=True)
class XmaStream:
    """Encoded XMA1 stream ready to pack into a GH3 FSB3 container."""

    slot: str           # "preview", "song", "guitar", or "rhythm"
    name: str           # ASCII stream label inside FSB3 header (e.g. "ch_song.xma")
    data: bytes
    samples: int
    channels: int
    sample_rate: int
    last_frame_bit: int
    subframes: int
    seek: list[int]


def build_fsb3_xma(streams: list[XmaStream]) -> bytes:
    """Pack one or more XMA1 streams into an unencrypted GH3 FSB3 container."""
    if not streams:
        raise ValueError("FSB3 requires at least one audio stream")
    song_headers = bytearray()
    song_bodies = bytearray()
    for st in streams:
        seek_count = len(st.seek)
        hdr_size = 64 + 8 + 32 + 4 * seek_count
        name_bytes = st.name.encode("ascii", errors="replace")[:30].ljust(30, b"\x00")
        mode = 0x01100000 | (0x20 if st.channels == 1 else 0x40)
        subframe_data = st.subframes * 0x10 + 3
        seek_size = 8 + 4 * seek_count

        sh = bytearray()
        sh.extend(struct.pack("<H", hdr_size))
        sh.extend(name_bytes)
        sh.extend(struct.pack(
            "<IIIIIIHHHH",
            st.samples,
            len(st.data),
            0,
            max(0, st.samples - 1),
            mode,
            st.sample_rate,
            255,  # defvol
            128,  # defpan
            255,  # defpri
            st.channels,
        ))
        # min/max distance float constants stored big-endian (GH3 FSB3 convention)
        sh.extend(struct.pack(">II", 0x0000803F, 0x00401C46))
        sh.extend(struct.pack(
            "<IIIIIIII",
            0,                  # varfreq
            0,                  # varvolpan
            32,                 # loopstart (first frame bit pos)
            st.last_frame_bit,  # loopend
            subframe_data,      # subframes
            seek_size,          # seek_size
            1,                  # xma streams
            seek_count,         # seek_count
        ))
        for sv in st.seek:
            sh.extend(struct.pack("<I", sv))
        assert len(sh) == hdr_size
        song_headers.extend(sh)
        song_bodies.extend(st.data)

    fsb_hdr = struct.pack(
        "<4sIIIII",
        b"FSB3",
        len(streams),
        len(song_headers),
        len(song_bodies),
        0x30001,
        0,
    )
    return fsb_hdr + bytes(song_headers) + bytes(song_bodies)


def build_dat_xen(dlc_id: str, slot_names: list[str], fsb_len: int) -> bytes:
    """Build GH3 .dat.xen big-endian stream index sorted by ascending QBKey CRC."""
    entries = [(qb_crc(f"{dlc_id}_{slot}"), idx) for idx, slot in enumerate(slot_names)]
    entries.sort(key=lambda item: item[0])
    out = bytearray(struct.pack(">II", len(entries), fsb_len))
    for key, idx in entries:
        out.extend(struct.pack(">IIIII", key, idx, 0, 0, 0))
    return bytes(out)


def build_encrypted_audio_pair(dlc_id: str, streams: list[XmaStream]) -> tuple[bytes, bytes]:
    """Return (fsb_xen_bytes, dat_xen_bytes) for a list of ordered XmaStream entries."""
    fsb_raw = build_fsb3_xma(streams)
    fsb_xen = gh3_encrypt_fsb(fsb_raw)
    dat_xen = build_dat_xen(dlc_id, [s.slot for s in streams], len(fsb_xen))
    return fsb_xen, dat_xen
