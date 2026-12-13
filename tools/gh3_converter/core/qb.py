"""Big-endian Neversoft GH3 QB binary serializer."""
from __future__ import annotations

import struct
from typing import Any

from .crc import qb_crc

TYPE_INTEGER = 0x01
TYPE_FLOAT = 0x02
TYPE_STRING = 0x03
TYPE_STRINGW = 0x04
TYPE_STRUCT = 0x0A
TYPE_ARRAY = 0x0C
TYPE_QBKEY = 0x0D
TYPE_QBKEYSTRING = 0x1A

QB_HEADER_GH3 = bytes([
    0x1C, 0x08, 0x02, 0x04, 0x10, 0x04, 0x08, 0x0C, 0x0C, 0x08,
    0x02, 0x04, 0x14, 0x02, 0x04, 0x0C, 0x10, 0x10, 0x0C, 0x00,
])

_ARRAY_TYPE_MAP = {
    "qbkey": TYPE_QBKEY,
    "int": TYPE_INTEGER,
    "float": TYPE_FLOAT,
    "struct": TYPE_STRUCT,
    "array": TYPE_ARRAY,
    "string": TYPE_STRING,
    "stringw": TYPE_STRINGW,
    "qbkeystring": TYPE_QBKEYSTRING,
}


def _pad4(b: bytes) -> bytes:
    rem = len(b) % 4
    return b if rem == 0 else b + b"\x00" * (4 - rem)


class QBWriter:
    """Serialize GH3 big-endian QB sections (structs and arrays) into bytes."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def _w32(self, v: int) -> None:
        self.buf.extend(struct.pack(">I", v & 0xFFFFFFFF))

    def _i32(self, v: int) -> None:
        self.buf.extend(struct.pack(">i", int(v)))

    def _f32(self, v: float) -> None:
        self.buf.extend(struct.pack(">f", float(v)))

    def _pad_to_4(self) -> None:
        rem = len(self.buf) % 4
        if rem:
            self.buf.extend(b"\x00" * (4 - rem))

    def _reserve(self) -> int:
        pos = len(self.buf)
        self._w32(0xDEADBEEF)
        return pos

    def _set_ptr(self, pos: int, val: int) -> None:
        struct.pack_into(">I", self.buf, pos, val & 0xFFFFFFFF)

    def _fill_ptr(self, pos: int) -> None:
        self._set_ptr(pos, len(self.buf))

    def _put_subarray(self, kind: str, items: list[Any]) -> None:
        if not items:
            self.buf.extend(bytes([0x00, 0x01, 0x00, 0x00]))
            self._w32(0)
            self._w32(0)
            return
        t = _ARRAY_TYPE_MAP[kind]
        self.buf.extend(bytes([0x00, 0x01, t, 0x00]))
        self._w32(len(items))
        if len(items) > 1:
            p = self._reserve()
            self._fill_ptr(p)
        if kind in ("qbkey", "qbkeystring"):
            for x in items:
                self._w32(qb_crc(x))
        elif kind == "int":
            for x in items:
                self._i32(x)
        elif kind == "float":
            for x in items:
                self._f32(x)
        elif kind == "struct":
            ptrs = [self._reserve() for _ in items]
            for p, st in zip(ptrs, items):
                self._fill_ptr(p)
                self._put_struct(st)
        elif kind == "array":
            ptrs = [self._reserve() for _ in items]
            for p, (sub_kind, sub_items) in zip(ptrs, items):
                self._fill_ptr(p)
                self._put_subarray(sub_kind, sub_items)
        elif kind == "string":
            ptrs = [self._reserve() for _ in items]
            for p, s in zip(ptrs, items):
                self._fill_ptr(p)
                b = s.encode("latin1", errors="replace") if isinstance(s, str) else s
                self.buf.extend(b + b"\x00")
            self._pad_to_4()
        elif kind == "stringw":
            ptrs = [self._reserve() for _ in items]
            for p, s in zip(ptrs, items):
                self._fill_ptr(p)
                self.buf.extend((s + "\x00").encode("utf-16-be"))
            self._pad_to_4()

    def _put_array(self, kind: str, items: list[Any]) -> int:
        p1 = self._reserve()
        p2 = self._reserve()
        self._fill_ptr(p1)
        self._put_subarray(kind, items)
        return p2

    def _put_struct(self, items: list[tuple[str, int | str, Any]]) -> None:
        self.buf.extend(bytes([0x00, 0x00, 0x01, 0x00]))
        prev = self._reserve()
        for kind, key, val in items:
            self._fill_ptr(prev)
            k = qb_crc(key)
            if kind == "qbkey":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_QBKEY, 0x00, 0x00]))
                self._w32(k)
                self._w32(qb_crc(val))
                prev = self._reserve()
            elif kind == "qbkeystring":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_QBKEYSTRING, 0x00, 0x00]))
                self._w32(k)
                self._w32(qb_crc(val))
                prev = self._reserve()
            elif kind == "int":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_INTEGER, 0x00, 0x00]))
                self._w32(k)
                self._i32(val)
                prev = self._reserve()
            elif kind == "float":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_FLOAT, 0x00, 0x00]))
                self._w32(k)
                self._f32(val)
                prev = self._reserve()
            elif kind == "string":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_STRING, 0x00, 0x00]))
                self._w32(k)
                start = self._reserve()
                prev = self._reserve()
                self._fill_ptr(start)
                b = val.encode("latin1", errors="replace") if isinstance(val, str) else val
                self.buf.extend(_pad4(b + b"\x00"))
            elif kind == "stringw":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_STRINGW, 0x00, 0x00]))
                self._w32(k)
                start = self._reserve()
                prev = self._reserve()
                self._fill_ptr(start)
                self.buf.extend(_pad4((val + "\x00").encode("utf-16-be")))
            elif kind == "array":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_ARRAY, 0x00, 0x00]))
                self._w32(k)
                akind, aitems = val
                prev = self._put_array(akind, aitems)
            elif kind == "struct":
                self.buf.extend(bytes([0x00, 0x80 | TYPE_STRUCT, 0x00, 0x00]))
                self._w32(k)
                p1 = self._reserve()
                prev = self._reserve()
                self._fill_ptr(p1)
                self._put_struct(val)
            else:
                raise ValueError(f"Unknown QB struct item kind: {kind!r}")
        self._set_ptr(prev, 0)

    def _put_section(self, kind: str, key: int | str, file_id: int | str, val: Any) -> None:
        k = qb_crc(key)
        fid = qb_crc(file_id)
        if kind == "struct":
            self.buf.extend(bytes([0x00, 0x20, TYPE_STRUCT, 0x00]))
            self._w32(k)
            self._w32(fid)
            p = self._reserve()
            self._w32(0)
            self._fill_ptr(p)
            self._put_struct(val)
        elif kind == "array":
            self.buf.extend(bytes([0x00, 0x20, TYPE_ARRAY, 0x00]))
            self._w32(k)
            self._w32(fid)
            akind, aitems = val
            p = self._put_array(akind, aitems)
            self._set_ptr(p, 0)
        else:
            raise ValueError(f"Unknown QB section kind: {kind!r}")

    def build(self, sections: list[tuple[str, int | str, int | str, Any]]) -> bytes:
        self.buf = bytearray()
        self._w32(0)
        p_size = self._reserve()
        self.buf.extend(QB_HEADER_GH3)
        for kind, key, file_id, val in sections:
            self._put_section(kind, key, file_id, val)
        self._set_ptr(p_size, len(self.buf))
        return bytes(self.buf)
