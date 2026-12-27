# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve Fedora Workstation x86_64 from the official release catalog."""
import json
import re
import sys

BASE = 'https://download.fedoraproject.org/pub/fedora/linux/releases'
GRAPHICS = ('gnome-shell', 'mutter', 'mesa-vulkan-drivers', 'xorg-x11-server-Xwayland')
VERSION = r'[1-9][0-9]*'
BUILD = r'[0-9]+[.][0-9]+'


def metadata(version, build, digest):
    if (not re.fullmatch(VERSION, version) or not re.fullmatch(BUILD, build)
            or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise ValueError('Invalid Fedora Workstation ISO metadata')
    filename = f'Fedora-Workstation-Live-{version}-{build}.x86_64.iso'
    return dict(version=version, build=build, filename=filename, sha256=digest,
                url=f'{BASE}/{version}/Workstation/x86_64/iso/{filename}')


def select(rows):
    candidates = [row for row in rows if row.get('variant') == 'Workstation'
                  and row.get('arch') == 'x86_64' and re.fullmatch(VERSION, row['version'])
                  and row['link'].endswith('.iso')]
    if not candidates:
        raise ValueError('No stable Fedora Workstation ISO')
    version = max((row['version'] for row in candidates), key=int)
    latest = [row for row in candidates if row['version'] == version]
    if len(latest) != 1:
        raise ValueError('Ambiguous Fedora Workstation release')
    row = latest[0]
    match = re.search(rf'-({BUILD})[.]x86_64[.]iso$', row['link'])
    if not match:
        raise ValueError('Invalid Workstation ISO filename')
    image = metadata(version, match[1], row['sha256'])
    if row['link'] != image['url']:
        raise ValueError('Unexpected Fedora ISO URL')
    return image


def source_links(commit):
    return dict(wsx=f'https://github.com/WSLd-wsx/wsx-rootfs/tree/{commit}',
                fedora='https://fedoraproject.org/workstation/download/',
                sources='https://src.fedoraproject.org/rpms/',
                builds='https://koji.fedoraproject.org/koji/')


if __name__ == '__main__':
    print(json.dumps(select(json.load(sys.stdin))))
