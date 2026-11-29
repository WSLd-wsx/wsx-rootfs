#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify an importable gzip WSL archive against its sanitized build tree."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from archive import check_hygiene, inventory


def verify(root, archive):
    check_hygiene(root)
    expected = inventory(root)
    logical_size = sum(entry.get('size', 0) for entry in expected.values())
    if shutil.disk_usage(archive.parent).free < logical_size + 1024**3:
        raise ValueError('Insufficient disk for WSL archive extraction')
    with tempfile.TemporaryDirectory(prefix='wsx-wsl-extract-', dir=archive.parent) as work:
        extracted = Path(work)
        subprocess.run([
            'tar', '--extract', '--gzip', '--file', archive, '--directory', extracted,
            '--numeric-owner', '--same-owner', '--same-permissions', '--acls',
            '--xattrs', '--xattrs-include=*', '--selinux',
        ], check=True)
        check_hygiene(extracted)
        actual = inventory(extracted)
        changed = sorted(name for name in expected.keys() | actual.keys()
                         if expected.get(name) != actual.get(name))
        if changed:
            raise ValueError('WSL archive extraction mismatch: ' + ', '.join(changed[:20]))
    return {'passed': True, 'entries': len(expected), 'logical_size': logical_size,
            'verified': ['file_hash', 'uid', 'gid', 'mode', 'mtime', 'symlink',
                         'hardlink', 'xattr', 'acl', 'capability']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('archive', type=Path)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    archive = args.archive.resolve(strict=True)
    if root in archive.parents:
        parser.error('Archive must be outside the build tree')
    print(json.dumps(verify(root, archive), indent=2))


if __name__ == '__main__':
    main()
