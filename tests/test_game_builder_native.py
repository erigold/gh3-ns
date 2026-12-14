"""Checks for the native builder's toolchain boundary."""
import json
from pathlib import Path

import pytest

from tools import build_user_nro


def test_builder_rejects_unknown_runtime_abi_before_using_sdk(tmp_path: Path):
    (tmp_path / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "abi": {"abi_version": 2}}), encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Runtime SDK ABI version"):
        build_user_nro.extract_or_use_sdk(tmp_path, tmp_path)


def test_native_rejects_mixed_lto_versions(tmp_path: Path):
    lib = tmp_path / "lib"
    lib.mkdir()
    (lib / "libexample.a").write_bytes(b"!<arch>\n.gnu.lto_.opts\0")

    with pytest.raises(ValueError, match="LTO"):
        build_user_nro.check_native_gcc_version("16.1.0", "15.2.0", tmp_path, experimental=True)


def test_native_requires_explicit_opt_in_for_mismatched_gcc(tmp_path: Path):
    with pytest.raises(ValueError, match="15.2.0"):
        build_user_nro.check_native_gcc_version("16.1.0", "15.2.0", tmp_path, experimental=False)


def test_packaging_preserves_users_game_directory(tmp_path: Path):
    out = tmp_path / "out"
    package = out / "sd" / "switch" / "gh3-nx"
    data = package / "game" / "DATA"
    data.mkdir(parents=True)
    (data / "personal-data").write_bytes(b"keep")
    sdk = tmp_path / "sdk"
    (sdk / "config").mkdir(parents=True)
    (sdk / "config" / "gh3.toml").write_text("", encoding="utf-8")
    (sdk / "LICENSES.txt").write_text("Runtime license", encoding="utf-8")
    nro = tmp_path / "gh3.nro"
    nro.write_bytes(b"new build")

    result = build_user_nro.package_sd(out, nro, sdk, "xex-hash", "nro-hash")

    assert result == package
    assert (data / "personal-data").read_bytes() == b"keep"
    assert (package / "gh3-nx.nro").read_bytes() == b"new build"
