"""Unit tests for Phase 5.2 Runtime SDK & reproducible Game Builder scripts."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from tools import build_runtime_sdk, build_user_nro

ROOT = Path(__file__).resolve().parent.parent


def _make_fake_nro(
    text: bytes = b"\x00" * 0x1000,
    rodata: bytes = b"\x11" * 0x1000,
    data: bytes = b"\x22" * 0x1000,
    bss_size: int = 0x2000,
    title: str = "Guitar Hero III: Legends of Rock",
    author: str = "Test Author",
    version: str = "0.5.0-test",
) -> bytes:
    header = bytearray(0x80)
    header[16:20] = b"NRO0"
    nro_size = len(text) + len(rodata) + len(data)
    assert len(text) >= 0x80
    text_buf = bytearray(text)
    text_buf[0:0x80] = header
    struct.pack_into("<I", text_buf, 24, nro_size)
    struct.pack_into(
        "<7I",
        text_buf,
        32,
        0,
        len(text_buf),
        len(text_buf),
        len(rodata),
        len(text_buf) + len(rodata),
        len(data),
        bss_size,
    )
    text_buf[64:96] = hashlib.sha256(title.encode() + version.encode()).digest()

    icon = b"\xff\xd8\xff\xe0FAKEJPEG"
    nacp = bytearray(0x4000)
    nacp[0:len(title.encode())] = title.encode()
    nacp[0x200:0x200 + len(author.encode())] = author.encode()
    nacp[0x3060:0x3060 + len(version.encode())] = version.encode()

    aset = bytearray(0x38)
    aset[0:4] = b"ASET"
    icon_off = 0x38
    nacp_off = icon_off + len(icon)
    struct.pack_into("<6Q", aset, 8, icon_off, len(icon), nacp_off, len(nacp), 0, 0)
    return bytes(text_buf) + rodata + data + bytes(aset) + icon + bytes(nacp)


def test_parse_supported_dumps_reads_header():
    dumps = build_runtime_sdk.parse_supported_dumps(ROOT / "src" / "supported_dumps.h")
    assert len(dumps) >= 1
    assert dumps[0]["sha256"] == "dd2ca1ab1452c69d06484653fac43d5b3efe5c4bfa87655bf8dddfa6429b873e"
    assert dumps[0]["title_id"] == "0x415607F7"
    assert dumps[0]["xex_size"] == 10858496


def test_validate_xex_accepts_matching_and_rejects_bad(tmp_path: Path):
    payload = b"XEX2" + b"\x00" * 60
    good = tmp_path / "default.xex"
    good.write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    dumps = [{"sha256": digest, "title_id": "0x415607F7", "release": "Synthetic", "xex_size": len(payload)}]

    info = build_user_nro.validate_xex(good, dumps)
    assert info["sha256"] == digest
    assert info["size"] == len(payload)

    bad_magic = tmp_path / "bad_magic.xex"
    bad_magic.write_bytes(b"NOPE" + b"\x00" * 60)
    with pytest.raises(ValueError, match="Invalid XEX2 header"):
        build_user_nro.validate_xex(bad_magic, dumps)

    bad_hash = tmp_path / "bad_hash.xex"
    bad_hash.write_bytes(b"XEX2" + b"\xff" * 60)
    with pytest.raises(ValueError, match="Unsupported default.xex SHA-256"):
        build_user_nro.validate_xex(bad_hash, dumps)


def test_inspect_and_compare_nros_detects_nacp_vs_code_diffs(tmp_path: Path):
    nro_a = tmp_path / "a.nro"
    nro_b = tmp_path / "b.nro"
    nro_a.write_bytes(_make_fake_nro(version="0.5.0-a"))
    nro_b.write_bytes(_make_fake_nro(version="0.5.0-b"))

    info_a = build_user_nro.inspect_nro(nro_a)
    assert info_a["aset"]["nacp"]["version"] == "0.5.0-a"
    assert info_a["sections"]["rodata"]["size"] == 0x1000

    diff = build_user_nro.compare_nros(nro_a, nro_b)
    assert diff["total_size_equal"] is True
    assert diff["byte_identical"] is False
    assert diff["nacp_equal"] is False
    assert diff["sections"]["rodata"]["sha256_equal"] is True
    assert diff["sections"]["data"]["sha256_equal"] is True


def test_forbidden_archive_patterns_block_game_artifacts():
    for bad in (
        "gh3-runtime-sdk/default.xex",
        "gh3-runtime-sdk/generated/default/gh3_init.h",
        "gh3-runtime-sdk/extracted/DATA/songs/test.pak.xen",
        "gh3-runtime-sdk/gh3_recomp.0.cpp",
    ):
        assert any(p.search(bad) for p in build_runtime_sdk.FORBIDDEN_ARCHIVE_PATTERNS), bad

    for ok in (
        "gh3-runtime-sdk/lib/libgh3_runtime_open.a",
        "gh3-runtime-sdk/config/gh3_functions.toml",
        "gh3-runtime-sdk/LICENSES.txt",
    ):
        assert not any(p.search(ok) for p in build_runtime_sdk.FORBIDDEN_ARCHIVE_PATTERNS), ok


def test_guest_abi_header_exists_and_declares_minimal_contract():
    text = (ROOT / "src" / "guest_abi.h").read_text(encoding="utf-8")
    assert "PPCImageConfig" in text
    assert "PPCFuncMappings" in text
    assert "generated/" not in text


def test_standalone_runtime_sdk_uses_official_nro_author(tmp_path: Path):
    author = "Guillerme Manhaes (original) / erigold (GH3-NS)"
    cmake = tmp_path / "CMakeLists.txt"
    build_runtime_sdk.write_guest_build_cmake(cmake)

    assert (ROOT / "cmake" / "nro-author.txt").read_text(encoding="utf-8").splitlines() == [author]
    assert f'set(GH3_NRO_AUTHOR "{author}" CACHE STRING "NACP author")' in cmake.read_text(encoding="utf-8")
