# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve Fedora desktop x86_64 from the official release catalog."""
import argparse
import json
import re
import sys

BASE = 'https://download.fedoraproject.org/pub/fedora/linux/releases'
GRAPHICS = ('gnome-shell', 'mutter', 'mesa-vulkan-drivers', 'xorg-x11-server-Xwayland')
KDE_GRAPHICS = ('kwin', 'plasma-workspace', *GRAPHICS[2:])
VERSION = r'[1-9][0-9]*'
BUILD = r'[0-9]+[.][0-9]+'


def metadata(version, build, digest, *, kde=False):
    if (not re.fullmatch(VERSION, version) or not re.fullmatch(BUILD, build)
            or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise ValueError('Invalid Fedora ISO metadata')
    variant = 'KDE' if kde else 'Workstation'
    edition = 'KDE-Desktop' if kde else variant
    filename = f'Fedora-{edition}-Live-{version}-{build}.x86_64.iso'
    return dict(version=version, build=build, filename=filename, sha256=digest,
                url=f'{BASE}/{version}/{variant}/x86_64/iso/{filename}')


def select(rows, *, kde=False):
    variant = 'KDE' if kde else 'Workstation'
    candidates = [row for row in rows if row.get('variant') == variant
                  and row.get('arch') == 'x86_64' and re.fullmatch(VERSION, row['version'])
                  and row['link'].endswith('.iso')]
    if not candidates:
        raise ValueError('No stable Fedora desktop ISO')
    version = max((row['version'] for row in candidates), key=int)
    latest = [row for row in candidates if row['version'] == version]
    if len(latest) != 1:
        raise ValueError('Ambiguous Fedora desktop release')
    row = latest[0]
    match = re.search(rf'-({BUILD})[.]x86_64[.]iso$', row['link'])
    if not match:
        raise ValueError('Invalid Fedora ISO filename')
    image = metadata(version, match[1], row['sha256'], kde=kde)
    if row['link'] != image['url']:
        raise ValueError('Unexpected Fedora ISO URL')
    return image


def source_links(commit, *, kde=False):
    return dict(wsx=f'https://github.com/WSLd-wsx/wsx-rootfs/tree/{commit}',
                fedora=f'https://fedoraproject.org/{"kde" if kde else "workstation"}/download/',
                sources='https://src.fedoraproject.org/rpms/',
                builds='https://koji.fedoraproject.org/koji/')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--kde', action='store_true')
    print(json.dumps(select(json.load(sys.stdin), kde=parser.parse_args().kde)))
