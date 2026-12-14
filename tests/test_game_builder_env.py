import hashlib
import io
import json
from pathlib import Path
import subprocess
import zipfile

import pytest

from tools import game_builder_env as env


def pinned(body):
    return {'filename': 'fixture.zip', 'size': len(body),
            'sha256': hashlib.sha256(body).hexdigest(), 'version': '1'}


def test_host_resolution_and_required_private_archives(monkeypatch):
    monkeypatch.setattr(env.platform, 'system', lambda: 'Windows')
    monkeypatch.setattr(env.platform, 'machine', lambda: 'AMD64')
    assert env.host_key() == 'windows-x64'
    archives, missing = env.resolve(env.host_key())
    assert archives['cmake']['signature']['type'] == 'authenticode'
    assert archives['python']['executable'].endswith('.exe')
    assert missing == {'devkitpro', 'rexglue'}
    with pytest.raises(ValueError, match='No dependency profile'):
        env.resolve('linux-x64')


def test_local_lock_is_host_specific_and_cannot_replace_public_pins(tmp_path):
    lock = tmp_path / 'pins.json'
    lock.write_text(json.dumps({'schema_version': 1, 'host': 'windows-x64', 'archives': {}}))
    with pytest.raises(ValueError, match='different host'):
        env.resolve('darwin-arm64', lock)
    lock.write_text(json.dumps({'schema_version': 1, 'host': 'windows-x64', 'archives': {'cmake': {}}}))
    with pytest.raises(ValueError, match='outside the local dependency list'):
        env.resolve('windows-x64', lock)


def test_private_archive_pins_record_the_local_hashes(tmp_path):
    source = tmp_path / 'private tool.zip'
    with zipfile.ZipFile(source, 'w') as archive:
        archive.writestr('fixture', 'not a real tool')
    lock = tmp_path / 'pins.json'
    env.pin_local('darwin-arm64', lock, source, source)
    archives, missing = env.resolve('darwin-arm64', lock)
    assert not missing
    assert archives['devkitpro']['version_prefix'] == '15.2.0'
    assert archives['devkitpro']['source'] == str(source)
    assert archives['devkitpro']['sha256'] == env.sha256(source)
    assert env.data(lock)['archives']['rexglue']['path'] == source.name
    with pytest.raises(FileExistsError):
        env.pin_local('darwin-arm64', lock, source, source)


def test_interrupted_archive_is_retried_and_never_published(tmp_path, monkeypatch):
    expected = b'complete'
    item = pinned(expected)
    bodies = iter([expected[:2], expected])
    monkeypatch.setattr(env, 'open_source', lambda _: io.BytesIO(next(bodies)))
    path = env.acquire(tmp_path, 'fixture', item, offline=False)
    assert path.read_bytes() == expected
    assert list(tmp_path.iterdir()) == [path]


def test_corrupt_cached_archive_fails_offline_and_recovers_online(tmp_path, monkeypatch):
    expected = b'complete'
    item = pinned(expected)
    path = tmp_path / item['sha256']
    path.write_bytes(b'incurred')  # Same size, different digest.
    with pytest.raises(ValueError, match='corrupt cached archive'):
        env.acquire(tmp_path, 'fixture', item, offline=True)
    monkeypatch.setattr(env, 'open_source', lambda _: io.BytesIO(expected))
    assert env.acquire(tmp_path, 'fixture', item, offline=False) == path
    assert path.read_bytes() == expected


def test_installed_environment_is_repaired_from_verified_archive(tmp_path, monkeypatch):
    archive_path = tmp_path / 'fixture.zip'
    with zipfile.ZipFile(archive_path, 'w') as archive:
        executable = zipfile.ZipInfo('bin/tool')
        executable.external_attr = 0o100755 << 16
        archive.writestr(executable, b'healthy')
    item = pinned(archive_path.read_bytes()) | {
        'source': str(archive_path), 'executable': 'bin/tool',
        'version_prefix': '1', 'version_args': ['--version'],
    }
    monkeypatch.setattr(env.subprocess, 'check_output', lambda *_args, **_opts: '1\n')
    home = tmp_path / 'cache with spaces'
    prefix = env.prepare(home, 'darwin-arm64', {'fixture': item}, offline=True)
    tool = prefix / 'fixture' / 'bin' / 'tool'
    archive_path.unlink()
    (tool.parent / '.DS_Store').write_bytes(b'finder metadata')
    assert env.prepare(home, 'darwin-arm64', {'fixture': item}, offline=True) == prefix
    assert not list(prefix.parent.glob('*.corrupt-*'))
    tool.write_bytes(b'changed')
    assert env.prepare(home, 'darwin-arm64', {'fixture': item}, offline=True) == prefix
    assert tool.read_bytes() == b'healthy'
    assert len(list(prefix.parent.glob('*.corrupt-*'))) == 1


def test_sdk_uses_the_docker_builder_without_native_archive_pins(tmp_path, monkeypatch):
    monkeypatch.setattr(env, 'host_key', lambda: 'darwin-arm64')
    monkeypatch.setattr(env.sys, 'argv', ['game_builder_env.py', '--root', str(tmp_path), 'sdk', '--', '--help'])
    monkeypatch.setattr(env.shutil, 'which', lambda _: '/path/to/technical/docker')

    def prepare(home, profile, archives, offline):
        assert home == tmp_path
        assert profile == 'darwin-arm64'
        assert set(archives) == {'python'}
        return home

    def run(command, *, env):
        assert Path(command[1]).name == 'build_runtime_sdk.py'
        assert command[2:] == ['--help']
        assert str(Path('/path/to/technical')) in env['PATH']
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(env, 'prepare', prepare)
    monkeypatch.setattr(env.subprocess, 'run', run)
    assert env.main() == 0


@pytest.mark.parametrize('name', ['../outside', '/absolute', 'C:/outside'])
def test_zip_extraction_rejects_paths_outside_the_component(tmp_path, name):
    blob = tmp_path / 'fixture.zip'
    with zipfile.ZipFile(blob, 'w') as archive:
        archive.writestr(name, b'fixture')
    destination = tmp_path / 'component'
    destination.mkdir()
    with pytest.raises(ValueError, match='Invalid ZIP member'):
        env.extract_blob(blob, 'fixture.zip', destination)
    assert not list(destination.iterdir())
