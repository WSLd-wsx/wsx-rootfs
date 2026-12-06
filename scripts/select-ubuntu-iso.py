#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Select the latest stable AMD64 desktop ISO from Canonical's signed index."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

SERIES = ('26.04', '26.10')
SIGNER = '843938DF228D22F7B3742BC0D94AA3F0EFE21092'


def select(series, checksums):
    if series not in SERIES:
        raise ValueError('Unsupported Ubuntu series')
    base = f'https://releases.ubuntu.com/{series}/'
    pattern = rf'([0-9a-f]{{64}})\s+\*?(ubuntu-{re.escape(series)}(?:\.(0|[1-9][0-9]*))?-desktop-amd64\.iso)'
    releases = {}
    for line in checksums.splitlines():
        if match := re.fullmatch(pattern, line):
            sha256, filename, point = match.groups()
            version = filename.removeprefix('ubuntu-').removesuffix('-desktop-amd64.iso')
            entry = dict(version=version, filename=filename, url=base + filename, sha256=sha256)
            if releases.setdefault(int(point or 0), entry) != entry:
                raise ValueError(f'Conflicting Ubuntu {version} images')
    if not releases:
        raise ValueError(f'No stable AMD64 desktop ISO is listed for Ubuntu {series}')
    return releases[max(releases)]


def download(url, path):
    subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location', '--retry', '3',
                    '--proto', '=https', '--proto-redir', '=https', '--max-time', '40',
                    '--output', str(path), url], check=True)


def verified_checksums(series):
    base = f'https://releases.ubuntu.com/{series}/'
    with TemporaryDirectory(prefix='wsx-ubuntu-iso-') as directory:
        work = Path(directory)
        download(base + 'SHA256SUMS', work / 'SHA256SUMS')
        download(base + 'SHA256SUMS.gpg', work / 'SHA256SUMS.gpg')
        download(f'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x{SIGNER}', work / 'signer.asc')
        gpg = ['gpg', '--batch', '--no-options', '--homedir', directory]
        subprocess.run([*gpg, '--import', str(work / 'signer.asc')], check=True)
        result = subprocess.check_output([*gpg, '--status-fd', '1', '--verify',
                                          str(work / 'SHA256SUMS.gpg'), str(work / 'SHA256SUMS')], text=True)
        if not any(line.startswith(f'[GNUPG:] VALIDSIG {SIGNER} ') for line in result.splitlines()):
            raise ValueError('Ubuntu checksums were not signed by the pinned image signing key')
        return (work / 'SHA256SUMS').read_text()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('series', choices=SERIES)
    args = parser.parse_args()
    print(json.dumps(select(args.series, verified_checksums(args.series))))
