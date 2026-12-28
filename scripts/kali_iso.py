# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve the standard AMD64 Live image from Kali's signed current checksums."""
from datetime import date
import json
import re
import sys

GRAPHICS = ('xfce4-session', 'xfce4-panel', 'xfwm4', 'xfdesktop4', 'xserver-xorg-core', 'mesa-vulkan-drivers')
VERSION = r'20[0-9]{2}\.[1-9][0-9]*[a-z]?'


def image_order(value):
    version, separator, run = value.partition('-')
    if re.fullmatch(VERSION, version):
        if separator and not re.fullmatch('[1-9][0-9]*', run):
            raise ValueError('Invalid Kali run ID')
        year, point = version.split('.')
        revision = ord(point[-1]) - ord('a') + 1 if point[-1].isalpha() else 0
        return int(year), int(point[:-1] if revision else point), revision, int(run or 0)

    # Keep historical week tags readable, below point releases of the same year.
    match = re.fullmatch(r'(20[0-9]{2})-W([0-9]{2})(?:-([1-9][0-9]*))?', value)
    if not match:
        raise ValueError('Expected Kali release with optional run ID')
    year, week, run = map(int, match.groups('0'))
    date.fromisocalendar(year, week, 1)
    return year, 0, week, run


def metadata(version, digest):
    if not re.fullmatch(VERSION, version) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('Invalid Kali release or digest')
    filename = f'kali-linux-{version}-live-amd64.iso'
    return dict(version=version, filename=filename, sha256=digest,
                url=f'https://cdimage.kali.org/kali-{version}/{filename}.torrent')


def select(lines):
    images = {}
    for line in lines:
        match = re.fullmatch(rf'([0-9a-f]{{64}}) +\*?kali-linux-({VERSION})-live-amd64\.iso(\.torrent)?',
                             line.strip())
        if match:
            digest, version, suffix = match.groups()
            key = 'torrent_sha256' if suffix else 'sha256'
            if key in images.setdefault(version, {}):
                raise ValueError('Duplicate Kali checksum')
            images[version][key] = digest
    if len(images) != 1 or len(next(iter(images.values()))) != 2:
        raise ValueError('Expected one current stable Kali Live ISO and matching torrent')
    version, checksums = images.popitem()
    return dict(metadata(version, checksums['sha256']), torrent_sha256=checksums['torrent_sha256'])


if __name__ == '__main__':
    print(json.dumps(select(sys.stdin)))
