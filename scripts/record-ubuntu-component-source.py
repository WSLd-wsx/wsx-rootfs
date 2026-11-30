#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Bind a completed Ubuntu component build to the source and notices used."""
import argparse
import hashlib
import json
from pathlib import Path


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write_receipt(directory, outputs):
    def refs(folder):
        paths = sorted(path for path in (directory / folder).rglob('*') if path.is_file())
        if not paths:
            raise ValueError(f'No {folder} captured from the build')
        return [dict(path=path.relative_to(directory).as_posix(), sha256=digest(path)) for path in paths]

    receipt = dict(schema_version=1, outputs={name: digest(directory / name) for name in outputs},
                   sources=refs('sources'), licenses=refs('licenses'))
    (directory / 'component-evidence.json').write_text(json.dumps(receipt, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--prefix', action='store_true')
    parser.add_argument('--output', action='append')
    args = parser.parse_args()
    if args.prefix == bool(args.output):
        parser.error('Specify --prefix or one or more --output paths')
    outputs = args.output or sorted(
        p.relative_to(args.directory).as_posix()
        for p in (args.directory / 'prefix').rglob('*')
        if p.is_file() and p.name != 'manifest.json')
    if not outputs:
        parser.error('No compiled outputs found')
    write_receipt(args.directory, outputs)


if __name__ == '__main__':
    main()
