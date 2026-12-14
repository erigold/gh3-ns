#!/usr/bin/env python3
"""Prepare the Game Builder's host tools from pinned, verified archives."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4
import zipfile


ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'config' / 'game-builder-dependencies.json'
RECEIPT = '.gh3-environment.json'


def host_key():
    return {
        ('Darwin', 'arm64'): 'darwin-arm64',
        ('Windows', 'amd64'): 'windows-x64',
        ('Windows', 'x86_64'): 'windows-x64',
    }.get((platform.system(), platform.machine().lower()))


def data(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def resolve(profile, local_lock=None):
    catalog = data(CATALOG)
    if catalog['schema_version'] != 1 or profile not in catalog['profiles']:
        raise ValueError(f'No dependency profile for {profile or "this host"}')
    spec = catalog['profiles'][profile]
    pinned = dict(spec['archives'])
    local = {}
    if local_lock:
        lock = data(local_lock)
        if lock['schema_version'] != 1 or lock['host'] != profile:
            raise ValueError(f'Local archive lock is for a different host: {local_lock}')
        local = lock['archives']
        if local.keys() - spec['local'].keys():
            raise ValueError('Local archive lock contains names outside the local dependency list')
    for name in local:
        entry = local[name]
        source = (local_lock.parent / entry['path']).resolve()
        pinned[name] = spec['local'][name] | {
            'source': str(source), 'filename': source.name,
            'size': entry['size'], 'sha256': entry['sha256'],
        }
    for name, item in pinned.items():
        if not re.fullmatch(r'[0-9a-f]{64}', item['sha256']) or not isinstance(item['size'], int) or item['size'] < 1:
            raise ValueError(f'Invalid SHA-256 or byte count for {name}')
    return pinned, spec['local'].keys() - local.keys()


def pin_local(profile, destination, devkitpro, rexglue):
    if destination.exists():
        raise FileExistsError(f'Local lock already exists: {destination}')
    resolve(profile)
    entries = {}
    for name, path in (('devkitpro', devkitpro), ('rexglue', rexglue)):
        source = path.resolve()
        if not source.is_file() or not (tarfile.is_tarfile(source) or zipfile.is_zipfile(source)):
            raise ValueError(f'{name} must be a local tar or ZIP archive: {source}')
        entries[name] = {
            'path': str(source.relative_to(destination.parent.resolve()))
            if source.is_relative_to(destination.parent.resolve()) else str(source),
            'size': source.stat().st_size,
            'sha256': sha256(source),
        }
    destination.parent.mkdir(parents=True, exist_ok=True)
    write_json(destination, {'schema_version': 1, 'host': profile, 'archives': entries})


def valid_blob(path, item):
    return (path.is_file() and not path.is_symlink() and path.stat().st_size == item['size']
            and sha256(path) == item['sha256'])


def https(request):
    url = request.full_url
    if urlsplit(url).scheme != 'https':
        raise ValueError(f'Expected HTTPS: {url}')
    response = urlopen(request, timeout=30)
    if urlsplit(response.geturl()).scheme != 'https':
        response.close()
        raise ValueError(f'Insecure redirect for {url}')
    return response


def open_source(item):
    if 'source' in item:
        return Path(item['source']).open('rb')
    request = Request(item['url'])
    if item.get('registry') == 'ghcr-anonymous':
        blob_url = urlsplit(item['url'])
        match = re.fullmatch(r'/v2/([a-z0-9/]+)/blobs/sha256:([0-9a-f]{64})', blob_url.path)
        if blob_url.netloc != 'ghcr.io' or not match or match[2] != item['sha256']:
            raise ValueError('Invalid pinned GHCR blob')
        query = urlencode({'scope': f'repository:{match[1]}:pull', 'service': 'ghcr.io'})
        with https(Request(f'https://ghcr.io/token?{query}')) as response:
            token = json.load(response)['token']
        # The anonymous registry credential is only sent to the registry.
        request.add_unredirected_header('Authorization', f'Bearer {token}')
    return https(request)


def acquire(cache, name, item, offline):
    path = cache / item['sha256']
    if valid_blob(path, item):
        print(f'{name} {item["version"]} · verified cache', flush=True)
        return path
    if offline and 'source' not in item:
        raise ValueError(f'{name}: missing or corrupt cached archive in offline mode')
    for attempt in range(2):
        try:
            with tempfile.NamedTemporaryFile(dir=cache, prefix='.download-', delete=False) as target:
                partial = Path(target.name)
            try:
                with open_source(item) as source, partial.open('wb') as target:
                    remaining = item['size']
                    for chunk in iter(lambda: source.read(1 << 20), b''):
                        remaining -= len(chunk)
                        if remaining < 0:
                            raise ValueError('archive exceeds pinned size')
                        target.write(chunk)
                if not valid_blob(partial, item):
                    raise ValueError('archive is incomplete or failed SHA-256 verification')
                partial.replace(path)
                print(f'{name} {item["version"]} · verified {item["size"]} bytes', flush=True)
                return path
            finally:
                partial.unlink(missing_ok=True)
        except (OSError, ValueError, HTTPException) as error:
            print(f'{name}: attempt {attempt + 1}/2: {error}', file=sys.stderr, flush=True)
            if attempt == 1:
                raise ValueError(f'{name}: could not obtain the pinned archive') from error


def extract_blob(blob, filename, dest):
    if not filename.lower().endswith('.zip'):
        with tarfile.open(blob, 'r:*') as archive:
            archive.extractall(dest, filter='data')
        return
    with zipfile.ZipFile(blob) as archive:
        for info in archive.infolist():
            name = PurePosixPath(info.filename)
            mode = info.external_attr >> 16
            if (name.is_absolute() or '..' in name.parts or '\\' in info.filename or ':' in info.filename
                    or not name.parts or stat.S_IFMT(mode) not in (0, stat.S_IFDIR, stat.S_IFREG)):
                raise ValueError(f'Invalid ZIP member: {info.filename}')
            path = dest.joinpath(*name.parts)
            if info.is_dir():
                path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, path.open('xb') as target:
                    shutil.copyfileobj(source, target)
                if mode & 0o111 and os.name != 'nt':
                    path.chmod(0o755)


def verify_signature(root, signature):
    path = root / signature['path']
    if signature['type'] == 'apple-code-signing':
        requirement = f'anchor apple generic and certificate leaf[subject.OU] = "{signature["identity"]}"'
        subprocess.run(['/usr/bin/codesign', '--verify', '--deep', '--strict', f'-R={requirement}', str(path)],
                       check=True)
    elif signature['type'] == 'authenticode':
        result = subprocess.run([
            'powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
            '$signature = Get-AuthenticodeSignature -LiteralPath $env:GH3_SIGNED_FILE; '
            'if ($signature.Status -ne "Valid") { throw $signature.Status }; '
            '$signature.SignerCertificate.Subject',
        ], env=os.environ | {'GH3_SIGNED_FILE': str(path)}, check=True, text=True, capture_output=True)
        if signature['identity'] not in result.stdout:
            raise ValueError(f'Unexpected signing identity for {path.name}')
    else:
        raise ValueError(f'Unknown signature type: {signature["type"]}')


def inventory(root):
    entries = {}
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root).as_posix()
        if relative == RECEIPT or path.name == '.DS_Store':
            continue
        if path.is_symlink():
            entries[relative] = {'link': os.readlink(path)}
        elif path.is_file():
            entries[relative] = {
                'size': path.stat().st_size, 'sha256': sha256(path),
                'executable_bits': path.stat().st_mode & 0o111,
            }
    return entries


@contextmanager
def install_lock(path):
    with path.open('ab') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def managed_env(root, archives):
    keys = {
        'PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'SDKROOT', 'DEVELOPER_DIR', 'MAKE', 'MAKEFLAGS',
        'DEVKITARM', 'DEVKITPRO', 'DEVKITA64', 'GCC_EXEC_PREFIX', 'COMPILER_PATH', 'LIBRARY_PATH', 'CMAKE_PREFIX_PATH',
    }
    env = {key: value for key, value in os.environ.items()
           if key not in keys and not key.startswith('DYLD_')}
    tools = {name: root / name / item['executable'] for name, item in archives.items()}
    system = [str(Path(os.environ['SystemRoot']) / 'System32')] if os.name == 'nt' else ['/usr/bin', '/bin', '/usr/sbin', '/sbin']
    env['PATH'] = os.pathsep.join([str(tool.parent) for tool in tools.values()] + system)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if 'devkitpro' in tools:
        env['DEVKITPRO'] = str(root / 'devkitpro' / 'devkitpro')
    if 'make' in tools:
        env['MAKE'] = 'make'
    return env, tools


def prepare(home, profile, archives, offline):
    # Local source paths are transport details. Moving a byte-identical archive keeps the identity.
    pinned = {name: {key: value for key, value in item.items() if key != 'source'}
              for name, item in archives.items()}
    identity = hashlib.sha256(json.dumps(pinned, sort_keys=True).encode()).hexdigest()
    cache = home / 'archives'
    root = home / 'environments' / f'{profile}-{identity[:16]}'
    cache.mkdir(parents=True, exist_ok=True)
    root.parent.mkdir(parents=True, exist_ok=True)
    with install_lock(root.with_suffix('.lock')):
        if root.exists():
            try:
                stored = data(root / RECEIPT)
                expected_files = {name: info for name, info in stored['files'].items()
                                  if PurePosixPath(name).name != '.DS_Store'}
                if stored['lock_sha256'] == identity and expected_files == inventory(root):
                    print(f'Environment verified: {root}')
                    return root
            except (OSError, ValueError, KeyError):
                pass
            print(f'Environment failed integrity check: {root}', file=sys.stderr)
        with tempfile.TemporaryDirectory(dir=root.parent, prefix='.prepare-') as stage_dir:
            stage = Path(stage_dir)
            env, tools = managed_env(stage, archives)
            for name, item in archives.items():
                target = stage / name
                target.mkdir()
                extract_blob(acquire(cache, name, item, offline), item['filename'], target)
                if 'signature' in item:
                    verify_signature(target, item['signature'])
                    print(f'{name} · signature verified')
                actual = subprocess.check_output([str(tools[name]), *item['version_args']], env=env, text=True)
                if actual.strip().partition('\n')[0] != item['version_prefix']:
                    raise ValueError(f'{name}: expected {item["version_prefix"]}, got {actual.strip()}')
            write_json(stage / RECEIPT, {'host': profile, 'lock_sha256': identity, 'archives': pinned,
                                       'files': inventory(stage)})
            if root.exists():
                quarantine = root.with_name(f'{root.name}.corrupt-{uuid4().hex[:8]}')
                root.rename(quarantine)
                print(f'Corrupt environment preserved at {quarantine}', file=sys.stderr)
            stage.rename(root)
    print(f'Environment ready: {root}')
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(os.environ.get(
        'GH3_BUILDER_HOME', Path.home() / 'Library' / 'Caches' / 'GH3GameBuilder'
        if platform.system() == 'Darwin' else Path.home() / '.cache' / 'gh3-game-builder')))
    parser.add_argument('--local-lock', type=Path, help='Private devkitA64 and ReXGlue archive pins')
    parser.add_argument('--offline', action='store_true')
    commands = parser.add_subparsers(dest='command', required=True)
    plan = commands.add_parser('plan')
    plan.add_argument('--host', choices=['darwin-arm64', 'windows-x64'])
    pin = commands.add_parser('pin-local')
    pin.add_argument('--devkitpro', type=Path, required=True)
    pin.add_argument('--rexglue', type=Path, required=True)
    pin.add_argument('--out', type=Path, required=True)
    commands.add_parser('prepare')
    for command in ('build', 'sdk'):
        commands.add_parser(command).add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        profile = getattr(args, 'host', None) or host_key()
        if args.command == 'pin-local':
            pin_local(profile, args.out, args.devkitpro, args.rexglue)
            print(f'Local archive lock: {args.out}')
            return 0
        archives, missing = resolve(profile, args.local_lock)
        if args.command == 'plan':
            print(json.dumps({'host': profile,
                              'versions': {name: item['version'] for name, item in archives.items()},
                              'missing_local_archives': sorted(missing),
                              'archive_bytes': sum(item['size'] for item in archives.values())},
                             indent=2))
            return 0
        if args.command == 'sdk':
            docker = shutil.which('docker')
            if docker is None:
                raise FileNotFoundError('The Runtime SDK maintainer build requires the Docker baseline')
            archives = {'python': archives['python']}
        elif missing:
            raise ValueError(f'Provide a local archive lock for: {", ".join(sorted(missing))}')
        if args.command == 'build' and profile != 'darwin-arm64':
            raise ValueError('The existing native NRO builder supports macOS ARM64. Windows dependency resolution is experimental.')
        root = prepare(args.root.resolve(), profile, archives, args.offline)
        if args.command == 'prepare':
            return 0
        env, tools = managed_env(root, archives)
        arguments = args.arguments[1:] if args.arguments[:1] == ['--'] else args.arguments
        if args.command == 'build':
            if any(arg == '--experimental-gcc' for arg in arguments):
                raise ValueError('The portable reference uses the GCC version pinned in the Runtime SDK')
            command = [str(tools['python']), str(ROOT / 'tools' / 'build_user_nro.py'), *arguments,
                       '--native-toolchain', '--devkitpro', env['DEVKITPRO'], '--rexglue', str(tools['rexglue'])]
        else:
            env['PATH'] += os.pathsep + str(Path(docker).parent)
            command = [str(tools['python']), str(ROOT / 'tools' / 'build_runtime_sdk.py'), *arguments]
        return subprocess.run(command, env=env).returncode
    except (OSError, ValueError, KeyError, tarfile.TarError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        print(f'Game Builder environment: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
