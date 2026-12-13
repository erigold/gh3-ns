import shutil
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

QB_HEADER_GH3 = bytes([
    0x1C, 0x08, 0x02, 0x04, 0x10, 0x04, 0x08, 0x0C, 0x0C, 0x08,
    0x02, 0x04, 0x14, 0x02, 0x04, 0x0C, 0x10, 0x10, 0x0C, 0x00,
])
EMPTY_QB = b"\x00\x00\x00\x00\x00\x00\x00\x1C" + QB_HEADER_GH3


def qb_crc(s: str) -> int:
    crc = 0xFFFFFFFF
    for ch in s.lower().encode("ascii"):
        crc ^= ch
        for _ in range(8):
            crc = (crc >> 1) ^ 0xEDB88320 if (crc & 1) else (crc >> 1)
    return crc & 0xFFFFFFFF


def _pak_pad(n: int) -> int:
    rem = n % 0x10
    aligned = n if rem == 0 else ((n // 0x10) + 1) * 0x10
    return aligned + 0x10


def _build_pak(nodes: list[tuple[int, int, int, bytes]]) -> bytes:
    data_start = 0x1000
    headers = bytearray()
    bodies = bytearray()
    pos = data_start
    for i, (ftype, fn_key, fn_crc, data) in enumerate(nodes):
        rel = pos - 32 * i
        headers += struct.pack(">IIIIIIII", ftype, rel, len(data), 0, fn_key, fn_crc, 0, 0)
        padded = _pak_pad(len(data))
        bodies += data + b"\x00" * (padded - len(data))
        pos += padded
    if len(headers) < data_start:
        headers += b"\x00" * (data_start - len(headers))
    return bytes(headers) + bytes(bodies) + b"\xAB" * 0xCF0


def _build_dl_text_qb(dl_name: str, songs: list[tuple[str, str, str]]) -> bytes:
    """Builds a valid GH3 dl<N>_text QB with one or more songs in download_songlist_props."""
    unk1 = qb_crc(f"1o99lm\\{dl_name}.qb")
    buf = bytearray()

    def be32(v: int):
        buf.extend(struct.pack(">I", v & 0xFFFFFFFF))

    def reserve() -> int:
        p = len(buf)
        be32(0xDEADBEEF)
        return p

    def fill(p: int):
        buf[p : p + 4] = struct.pack(">I", len(buf))

    def pad4():
        while len(buf) % 4 != 0:
            buf.append(0)

    def write_struct(items):
        buf.extend(b"\x00\x00\x01\x00")
        prev = reserve()
        for kind, key, val in items:
            fill(prev)
            buf.extend(bytes([0x00, 0x80 | kind, 0x00, 0x00]))
            be32(key)
            if kind in (0x01, 0x02, 0x0D, 0x1A, 0x1B, 0x1C):
                be32(val)
                prev = reserve()
            elif kind == 0x03:
                start = reserve()
                prev = reserve()
                fill(start)
                buf.extend(val.encode("ascii") + b"\x00")
                pad4()
            elif kind == 0x04:
                start = reserve()
                prev = reserve()
                fill(start)
                buf.extend(val.encode("utf-16-be") + b"\x00\x00")
                pad4()
            elif kind == 0x0A:
                p1 = reserve()
                prev = reserve()
                fill(p1)
                write_struct(val)
            else:
                raise AssertionError(f"unsupported kind {kind}")
        buf[prev : prev + 4] = struct.pack(">I", 0)

    be32(0)
    size_ptr = reserve()
    buf.extend(QB_HEADER_GH3)

    buf.extend(b"\x00\x20\x0A\x00")
    be32(qb_crc("download_songlist_props"))
    be32(unk1)
    p1 = reserve()
    be32(0)
    fill(p1)
    prop_entries = []
    for song_id, title, artist in songs:
        song_key = qb_crc(song_id)
        song_props = [
            (0x0D, qb_crc("checksum"), song_key),
            (0x03, qb_crc("name"), song_id),
            (0x04, qb_crc("title"), title),
            (0x04, qb_crc("artist"), artist),
            (0x01, qb_crc("hammer_on_measure_scale"), 0),
            (0x02, qb_crc("band_playback_volume"), struct.unpack(">I", struct.pack(">f", 0.0))[0]),
            (0x0D, 0, qb_crc("original_artist")),
        ]
        prop_entries.append((0x0A, song_key, song_props))
    write_struct(prop_entries)

    buf[size_ptr : size_ptr + 4] = struct.pack(">I", len(buf))
    return bytes(buf)


def _make_valid_script_qb(extra_words: int = 0) -> bytes:
    """Valid QB header with exact self-reported file size (28 + 4*extra_words)."""
    total = 28 + 4 * extra_words
    return struct.pack(">II", 0, total) + QB_HEADER_GH3 + (b"\x00\x00\x00\x00" * extra_words)


def _write_fake_pkg(dlc_root: Path, folder: str, dl_num: int,
                    songs: list[tuple[str, str, str]],
                    extra_script_bytes: bytes = EMPTY_QB):
    pkg_dir = dlc_root / folder
    pkg_dir.mkdir(parents=True, exist_ok=True)
    dl_name = f"dl{dl_num}"

    qb_text = _build_dl_text_qb(dl_name, songs)
    unk1_t = qb_crc(f"1o99lm\\{dl_name}.qb")
    unk2_t = qb_crc(f"7buqvk{dl_name}")
    pak_text = _build_pak([
        (qb_crc(".qb"), unk1_t, unk2_t, qb_text),
        (qb_crc(".last"), qb_crc("chunk.last"), qb_crc("chunk"), b"\xAB" * 4),
    ])
    (pkg_dir / f"{dl_name}_text.pak.xen").write_bytes(pak_text)

    unk1_s = qb_crc(f"1ni76fm\\{dl_name}.qb")
    unk2_s = qb_crc(dl_name)
    pak_script = _build_pak([
        (qb_crc(".qb"), unk1_s, unk2_s, extra_script_bytes),
        (qb_crc(".last"), qb_crc("chunk.last"), qb_crc("chunk"), b"\xAB" * 4),
    ])
    (pkg_dir / f"{dl_name}.pak.xen").write_bytes(pak_script)


def _extract_first_qb_from_pak(pak: bytes) -> bytes:
    ext_qb = qb_crc(".qb")
    off = 0
    while off + 32 <= len(pak):
        ext, rel, sz, _, _, _, _, flags = struct.unpack_from(">IIIIIIII", pak, off)
        if ext == ext_qb:
            return pak[off + rel : off + rel + sz]
        off += 192 if (flags & 0x20) else 32
    raise AssertionError("No .qb entry found in PAK")


HARNESS_CPP = r"""
#include "custom_songs.h"
#include <cstdio>
#include <string>

int main(int argc, char** argv) {
  if (argc < 2) return 2;
  std::string cmd = argv[1];
  if (cmd == "crc" && argc == 3) {
    std::printf("%08X\n", gh3::custom_songs::QbKeyCrc(argv[2]));
    return 0;
  }
  if (cmd == "sync" && argc == 3) {
    auto r = gh3::custom_songs::SyncCatalog(argv[2]);
    std::printf("pkgs=%zu songs=%zu rebuilt=%d removed=%d err=%s\n",
                r.packages_scanned, r.songs_merged,
                r.cache_rebuilt ? 1 : 0, r.cache_removed ? 1 : 0,
                r.error.c_str());
    return r.error.empty() ? 0 : 1;
  }
  return 2;
}
"""


def _build_harness(tmp_path: Path) -> Path:
    main_cpp = tmp_path / "harness.cpp"
    main_cpp.write_text(HARNESS_CPP)
    exe = tmp_path / "test_custom_songs_bin"
    subprocess.run(
        [
            "c++", "-std=c++23", "-Wall", "-Wextra", "-Werror",
            f"-I{ROOT / 'src'}",
            str(ROOT / "src" / "custom_songs.cpp"),
            str(main_cpp),
            "-o", str(exe),
        ],
        check=True,
    )
    return exe


def _run_sync(exe: Path, user_root: Path) -> dict[str, str]:
    out = subprocess.run([str(exe), "sync", str(user_root)], capture_output=True, text=True, check=True).stdout.strip()
    result = {}
    for tok in out.split():
        k, _, v = tok.partition("=")
        result[k] = v
    return result


def test_qb_key_crc_matches_gh3(tmp_path):
    exe = _build_harness(tmp_path)
    for text, expected in [
        ("slowride", "FC3DB2E8"),
        ("SlowRide", "FC3DB2E8"),
        ("songs\\slowride.mid.qb", "6957F991"),
        ("download_songlist_props", f"{qb_crc('download_songlist_props'):08X}"),
    ]:
        got = subprocess.run([str(exe), "crc", text], capture_output=True, text=True, check=True).stdout.strip()
        assert got == expected, f"QbKeyCrc({text!r}) = {got}, expected {expected}"


def test_sync_catalog_lifecycle_add_update_remove(tmp_path):
    exe = _build_harness(tmp_path)
    user_root = tmp_path / "user_data"
    dlc_root = user_root / "0000000000000000" / "415607F7" / "00000002"
    cache_dir = dlc_root / "_gh3ns_catalog_cache"

    # 0 packages -> no-op
    r0 = _run_sync(exe, user_root)
    assert r0["pkgs"] == "0" and r0["rebuilt"] == "0" and not cache_dir.exists()

    # 1 package -> GH3 loads directly, no merged cache created
    _write_fake_pkg(dlc_root, "pkg_b", 1001, [("dlc1001", "Zebra Riff", "Band Z")])
    r1 = _run_sync(exe, user_root)
    assert r1["pkgs"] == "1" and r1["rebuilt"] == "0" and not cache_dir.exists()

    # 2 packages -> merged dl2000000000 cache generated with both songs sorted alphabetically
    custom_script = _make_valid_script_qb(extra_words=4)
    _write_fake_pkg(dlc_root, "pkg_a", 1002, [("dlc1002", "Alpha Jam", "Band A")], extra_script_bytes=custom_script)
    r2 = _run_sync(exe, user_root)
    assert r2["pkgs"] == "2" and r2["songs"] == "2" and r2["rebuilt"] == "1"
    assert cache_dir.is_dir()

    expected_files = [
        "dl2000000000.pak.xen",
        "dl2000000000_text.pak.xen",
        "dl2000000000_text_f.pak.xen",
        "dl2000000000_text_g.pak.xen",
        "dl2000000000_text_i.pak.xen",
        "dl2000000000_text_s.pak.xen",
    ]
    for fn in expected_files:
        assert (cache_dir / fn).is_file(), f"missing {fn}"
    # No leftover .tmp files after atomic writes
    assert list(cache_dir.glob("*.tmp")) == []

    # Verify best_script_qb preservation
    merged_script_qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000.pak.xen").read_bytes())
    assert merged_script_qb == custom_script

    # Verify alphabetical order ("Alpha Jam" before "Zebra Riff")
    merged_text_qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000_text.pak.xen").read_bytes())
    assert struct.unpack_from(">I", merged_text_qb, 4)[0] == len(merged_text_qb)
    alpha_pos = merged_text_qb.find("Alpha Jam".encode("utf-16-be"))
    zebra_pos = merged_text_qb.find("Zebra Riff".encode("utf-16-be"))
    assert alpha_pos > 0 and zebra_pos > alpha_pos

    # Verify Spanish variant uses localized tier title
    merged_es_qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000_text_s.pak.xen").read_bytes())
    assert "Temas descargados".encode("utf-16-be") in merged_es_qb

    # Re-run unchanged -> fast-path cache hit
    r2_hit = _run_sync(exe, user_root)
    assert r2_hit["pkgs"] == "2" and r2_hit["songs"] == "2" and r2_hit["rebuilt"] == "0"

    # Update an existing song's title (same package count!) -> signature changes -> rebuilds!
    _write_fake_pkg(dlc_root, "pkg_b", 1001, [("dlc1001", "Beta Riff Updated", "Band Z")])
    r_upd = _run_sync(exe, user_root)
    assert r_upd["pkgs"] == "2" and r_upd["songs"] == "2" and r_upd["rebuilt"] == "1"
    upd_qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000_text.pak.xen").read_bytes())
    assert "Beta Riff Updated".encode("utf-16-be") in upd_qb
    assert "Zebra Riff".encode("utf-16-be") not in upd_qb

    # Add 3rd package -> rebuilds with 3 songs
    _write_fake_pkg(dlc_root, "pkg_c", 1003, [("dlc1003", "Middle Groove", "Band M")])
    r3 = _run_sync(exe, user_root)
    assert r3["pkgs"] == "3" and r3["songs"] == "3" and r3["rebuilt"] == "1"

    # Drop back to 1 package -> removes stale merged cache cleanly
    shutil.rmtree(dlc_root / "pkg_a")
    shutil.rmtree(dlc_root / "pkg_c")
    r_drop = _run_sync(exe, user_root)
    assert r_drop["pkgs"] == "1" and r_drop["removed"] == "1" and not cache_dir.exists()


def test_duplicate_song_ids_deduplicated(tmp_path):
    exe = _build_harness(tmp_path)
    user_root = tmp_path / "user_data"
    dlc_root = user_root / "0000000000000000" / "415607F7" / "00000002"
    cache_dir = dlc_root / "_gh3ns_catalog_cache"

    _write_fake_pkg(dlc_root, "01_old", 1001, [("dlc_dup", "Old Version", "Artist A")])
    _write_fake_pkg(dlc_root, "02_new", 1002, [("dlc_dup", "New Version", "Artist B")])
    r = _run_sync(exe, user_root)
    assert r["pkgs"] == "2" and r["songs"] == "1" and r["rebuilt"] == "1"
    qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000_text.pak.xen").read_bytes())
    assert "New Version".encode("utf-16-be") in qb
    assert "Old Version".encode("utf-16-be") not in qb


def test_corrupt_and_incomplete_packages_isolated(tmp_path):
    exe = _build_harness(tmp_path)
    user_root = tmp_path / "user_data"
    dlc_root = user_root / "0000000000000000" / "415607F7" / "00000002"
    cache_dir = dlc_root / "_gh3ns_catalog_cache"

    # 1. Incomplete folder (no dl*_text.pak.xen at all)
    (dlc_root / "incomplete_folder").mkdir(parents=True)
    (dlc_root / "incomplete_folder" / "readme.txt").write_text("partial download")

    # 2. Truncated / garbage dl*_text.pak.xen + corrupt huge base dl*.pak.xen (higher dl number!)
    corrupt_dir = dlc_root / "corrupt_pkg"
    corrupt_dir.mkdir(parents=True)
    (corrupt_dir / "dl9999999_text.pak.xen").write_bytes(b"\xFF" * 128)
    # Corrupt base PAK whose QB claims a mismatched size -> must NOT poison best_script_qb
    bad_script_qb = struct.pack(">II", 0, 999999) + QB_HEADER_GH3 + b"\xAA" * 64
    bad_base_pak = _build_pak([
        (qb_crc(".qb"), qb_crc("1ni76fm\\dl9999999.qb"), qb_crc("dl9999999"), bad_script_qb),
        (qb_crc(".last"), qb_crc("chunk.last"), qb_crc("chunk"), b"\xAB" * 4),
    ])
    (corrupt_dir / "dl9999999.pak.xen").write_bytes(bad_base_pak)

    # 3. Malicious QB with absurd array length (0x7FFFFFFF) -> must reject without OOM/crash
    malicious_dir = dlc_root / "malicious_qb_pkg"
    malicious_dir.mkdir(parents=True)
    mal_qb = bytearray(struct.pack(">II", 0, 64) + QB_HEADER_GH3)
    mal_qb += b"\x00\x20\x0C\x00" + struct.pack(">II", qb_crc("download_songlist"), 0)
    mal_qb += struct.pack(">II", 48, 0)  # p1=48, next=0
    mal_qb += b"\x00\x01\x0D\x00" + struct.pack(">II", 0x7FFFFFFF, 60)  # absurd len!
    mal_qb[4:8] = struct.pack(">I", len(mal_qb))
    mal_pak = _build_pak([
        (qb_crc(".qb"), qb_crc("1o99lm\\dl8888.qb"), qb_crc("7buqvkdl8888"), bytes(mal_qb)),
        (qb_crc(".last"), qb_crc("chunk.last"), qb_crc("chunk"), b"\xAB" * 4),
    ])
    (malicious_dir / "dl8888_text.pak.xen").write_bytes(mal_pak)

    # 4. Valid song alongside the corrupt/incomplete ones -> must survive and be merged into dl2000000000!
    valid_script = _make_valid_script_qb(extra_words=2)
    _write_fake_pkg(dlc_root, "valid_song", 1001, [("dlc1001", "Survivor Riff", "Good Band")],
                    extra_script_bytes=valid_script)

    r = _run_sync(exe, user_root)
    assert r["pkgs"] == "3" and r["songs"] == "1" and r["rebuilt"] == "1"
    merged_qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000_text.pak.xen").read_bytes())
    assert "Survivor Riff".encode("utf-16-be") in merged_qb
    # Verify corrupt base script was ignored and valid script was kept
    merged_script = _extract_first_qb_from_pak((cache_dir / "dl2000000000.pak.xen").read_bytes())
    assert merged_script == valid_script

    # Remove valid song leaving only corrupt packages -> stale cache cleaned cleanly, no error
    shutil.rmtree(dlc_root / "valid_song")
    r_all_bad = _run_sync(exe, user_root)
    assert r_all_bad["songs"] == "0" and r_all_bad["removed"] == "1" and not cache_dir.exists()


def test_legitimate_multi_song_dlc_preserved(tmp_path):
    exe = _build_harness(tmp_path)
    user_root = tmp_path / "user_data"
    dlc_root = user_root / "0000000000000000" / "415607F7" / "00000002"
    cache_dir = dlc_root / "_gh3ns_catalog_cache"

    # Simulated official 3-song DLC pack
    official_songs = [
        ("dlc10", "Official Track One", "Official Band"),
        ("dlc11", "Official Track Two", "Official Band"),
        ("dlc12", "Official Track Three", "Official Band"),
    ]
    _write_fake_pkg(dlc_root, "official_pack_01", 25, official_songs)
    orig_pak_bytes = (dlc_root / "official_pack_01" / "dl25_text.pak.xen").read_bytes()

    # Add 1 custom song
    _write_fake_pkg(dlc_root, "my_custom_song", 999001, [("dlc999001", "Custom Rock", "Homebrew")])

    r = _run_sync(exe, user_root)
    assert r["pkgs"] == "2" and r["songs"] == "4" and r["rebuilt"] == "1"
    merged_qb = _extract_first_qb_from_pak((cache_dir / "dl2000000000_text.pak.xen").read_bytes())
    for _, title, _ in official_songs + [("dlc999001", "Custom Rock", "Homebrew")]:
        assert title.encode("utf-16-be") in merged_qb
    # Original official DLC pack files are completely untouched
    assert (dlc_root / "official_pack_01" / "dl25_text.pak.xen").read_bytes() == orig_pak_bytes


def test_interrupted_cache_write_recovery(tmp_path):
    exe = _build_harness(tmp_path)
    user_root = tmp_path / "user_data"
    dlc_root = user_root / "0000000000000000" / "415607F7" / "00000002"
    cache_dir = dlc_root / "_gh3ns_catalog_cache"

    _write_fake_pkg(dlc_root, "pkg_1", 1001, [("dlc1001", "First Song", "Band 1")])
    _write_fake_pkg(dlc_root, "pkg_2", 1002, [("dlc1002", "Second Song", "Band 2")])
    assert _run_sync(exe, user_root)["rebuilt"] == "1"

    # Case A: simulated crash truncates dl2000000000_text.pak.xen to 0 bytes (even with .manifest_sig intact)
    (cache_dir / "dl2000000000_text.pak.xen").write_bytes(b"")
    r_trunc = _run_sync(exe, user_root)
    assert r_trunc["rebuilt"] == "1" and r_trunc["songs"] == "2"

    # Case B: simulated crash corrupts cached PAK bytes while keeping size >= 0x1000
    (cache_dir / "dl2000000000_text.pak.xen").write_bytes(b"\x00" * 0x2000)
    r_corrupt = _run_sync(exe, user_root)
    assert r_corrupt["rebuilt"] == "1" and r_corrupt["songs"] == "2"

    # Case C: missing .manifest_sig (crash before final signature write)
    (cache_dir / ".manifest_sig").unlink()
    r_nosig = _run_sync(exe, user_root)
    assert r_nosig["rebuilt"] == "1" and r_nosig["songs"] == "2"

    # Subsequent clean run hits fast-path again
    assert _run_sync(exe, user_root)["rebuilt"] == "0"


def test_build_and_patch_wiring():
    assert "src/custom_songs.cpp" in (ROOT / "CMakeLists.txt").read_text()
    assert "src/custom_songs.cpp" in (ROOT / "cmake/switch.cmake").read_text()
    app = (ROOT / "src/gh3_app.h").read_text()
    assert '#include "custom_songs.h"' in app
    assert "gh3::custom_songs::SyncCatalog" in app
    series = (ROOT / "patches/rexglue-local/series").read_text()
    assert "0014-content-manager-list-dlc.patch" in series
    assert "0015-weak-recovery-wake-one.patch" in series
