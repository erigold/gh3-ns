import subprocess

from tools.build_user_nro import resolve_rexglue


def test_rexglue_cli_runs():
    exe = resolve_rexglue(None)
    out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60, check=True)
    assert "0.10.0" in out.stdout + out.stderr
