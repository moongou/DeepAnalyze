#!/usr/bin/env python3
"""Generate/verify offline release manifests and consistent stopped-container backups."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess

SCHEMA_VERSION = 1
DATA_PARTS = ('configs', 'workspace', 'projects', 'logs', 'state', 'yutu_backups')


def file_digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else _legacy_digest(stream)


def _legacy_digest(stream) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(chunk)
    return digest.hexdigest()


def inventory(root: Path) -> dict:
    paths = tuple(path for path in root.rglob('*') if path.name not in {'manifest.json', 'snapshot.json'})
    if any(path.is_symlink() for path in paths):
        raise ValueError('Symlinks are not accepted in offline artifacts')
    return {path.relative_to(root).as_posix(): file_digest(path) for path in paths if path.is_file()}


def verify_manifest(root: Path, *, expected_platform: str = None, filename: str = 'manifest.json') -> dict:
    manifest = json.loads((root / filename).read_text(encoding='utf-8'))
    if manifest.get('storage_schema') != SCHEMA_VERSION:
        raise ValueError('Unsupported storage schema; use matching release recovery tools')
    if expected_platform and manifest.get('platform') != expected_platform:
        raise ValueError('Bundle architecture does not match Docker target')
    expected = manifest.get('files')
    if not isinstance(expected, dict) or not expected:
        raise ValueError('Manifest.json missing or empty files section')
    actual = inventory(root)
    missing = sorted(set(expected) - set(actual))
    extra = sorted(set(actual) - set(expected))
    modified = sorted(f for f in expected if f in actual and expected[f] != actual[f])
    if missing or extra or modified:
        details = []
        if missing:
            details.append(f'missing={missing}')
        if extra:
            details.append(f'extra={extra}')
        if modified:
            details.append(f'modified={modified}')
        raise ValueError(f"Manifest mismatch: {'; '.join(details)}")
    return manifest


def write_manifest(root: Path, *, platform: str, image_ref: str) -> None:
    manifest = {'storage_schema': SCHEMA_VERSION, 'platform': platform,
                'image_ref': image_ref, 'files': inventory(root)}
    (root / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')


def _check_databases(root: Path) -> None:
    for path in root.rglob('*'):
        if path.is_file() and path.suffix in {'.sqlite3', '.db', '.sqlite'}:
            with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as conn:
                if conn.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise ValueError('Database integrity check failed')


def backup_container(container: str, destination: Path) -> None:
    if destination.exists():
        raise ValueError('Backup destination must be new')
    details = json.loads(subprocess.check_output(['docker', 'inspect', container], text=True))[0]
    if details['State']['Running']:
        raise ValueError('Stop the container before consistent backup; no backup taken')
    destination.mkdir(parents=True, mode=0o700)
    missing = []
    for part in DATA_PARTS:
        (destination / part).mkdir()
        # Surface docker cp stderr: silently swallowed output makes backup failures undiagnosable.
        result = subprocess.run(['docker', 'cp', f'{container}:/app/demo/chat/{part}/.',
                                 str(destination / part)], capture_output=True, text=True)
        if result.returncode != 0:
            # Only optional operational history may be absent. Never certify a
            # legacy layout missing application data as a valid upgrade backup.
            if 'No such container:path' in result.stderr:
                if part not in ('logs', 'yutu_backups'):
                    raise ValueError(
                        f'Missing critical data directory {part}; upgrade aborted. '
                        'Migrate the old layout first, including root deepanalyze.db '
                        'to state/deepanalyze.db when applicable. Keep the old container.')
                missing = [*missing, part]
                continue
            raise ValueError(f'docker cp failed for {part}: {result.stderr.strip()}')
    if missing:
        print(f"Warning: parts absent from the old container and skipped: {', '.join(missing)}. "
              'Migrate their data manually if it exists elsewhere.')
    _check_databases(destination)
    snapshot = {'storage_schema': SCHEMA_VERSION, 'image_id': details['Image'],
                'image_ref': details['Config']['Image'], 'files': inventory(destination)}
    if missing:
        snapshot['missing_parts'] = missing
    (destination / 'snapshot.json').write_text(json.dumps(snapshot, indent=2), encoding='utf-8')


def restore_snapshot(source: Path, destination: Path) -> dict:
    """Restore into new data root; never overwrite live volumes or apply migrations."""
    snapshot = verify_manifest(source, filename='snapshot.json')
    _check_databases(source)
    if destination.exists():
        raise ValueError('Restore destination must be new; existing data is preserved')
    destination.mkdir(parents=True, mode=0o700)
    for part in DATA_PARTS:
        shutil.copytree(source / part, destination / part)
    return {'data_dir': str(destination.resolve()), 'image_id': snapshot['image_id'],
            'image_ref': snapshot['image_ref'], 'storage_schema': snapshot['storage_schema']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('manifest')
    create.add_argument('root', type=Path)
    create.add_argument('--platform', required=True)
    create.add_argument('--image', required=True)
    verify = commands.add_parser('verify')
    verify.add_argument('root', type=Path)
    verify.add_argument('--platform')
    backup = commands.add_parser('backup')
    backup.add_argument('container')
    backup.add_argument('destination', type=Path)
    restore = commands.add_parser('restore')
    restore.add_argument('source', type=Path)
    restore.add_argument('destination', type=Path)
    args = parser.parse_args()
    if args.command == 'manifest':
        write_manifest(args.root, platform=args.platform, image_ref=args.image)
    elif args.command == 'verify':
        verify_manifest(args.root, expected_platform=args.platform)
        print('Offline bundle verified')
    elif args.command == 'backup':
        backup_container(args.container, args.destination)
    else:
        print(json.dumps(restore_snapshot(args.source, args.destination)))


if __name__ == '__main__':
    main()
