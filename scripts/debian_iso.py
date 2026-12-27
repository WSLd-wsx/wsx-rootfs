# SPDX-License-Identifier: GPL-2.0-or-later
"""Select a stable GNOME Live ISO from Debian's verified checksums."""
import json
import re
import sys

BASE = 'https://cdimage.debian.org/debian-cd/current-live/amd64/iso-hybrid'
VERSION = r'[1-9][0-9]*(?:\.(?:0|[1-9][0-9]*)){2}'


def metadata(version, digest):
    if not re.fullmatch(VERSION, version) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('Invalid Debian ISO version or SHA-256')
    filename = f'debian-live-{version}-amd64-gnome.iso'
    return dict(version=version, filename=filename, sha256=digest, url=f'{BASE}/{filename}')


def select(lines):
    images = {}
    for line in lines:
        match = re.fullmatch(rf'([0-9a-f]{{64}}) +\*?debian-live-({VERSION})-amd64-gnome\.iso', line.strip())
        if match:
            digest, version = match.groups()
            if version in images:
                raise ValueError('Duplicate Debian GNOME ISO')
            images[version] = metadata(version, digest)
    if not images:
        raise ValueError('No stable Debian GNOME ISO')
    return images[max(images, key=lambda v: tuple(map(int, v.split('.'))))]


if __name__ == '__main__':
    print(json.dumps(select(sys.stdin)))
