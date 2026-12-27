# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve the standard AMD64 Live image from Kali's signed current checksums."""
from datetime import date
import json
import re
import sys

GRAPHICS = ('xfce4-session', 'xfce4-panel', 'xfwm4', 'xfdesktop4', 'xserver-xorg-core', 'mesa-vulkan-drivers')
VERSION = r'20[0-9]{2}\.[1-9][0-9]*[a-z]?'


def image_order(value):
    match = re.fullmatch(r'(20[0-9]{2})-W([0-9]{2})(?:-([1-9][0-9]*))?', value)
    if not match:
        raise ValueError('Expected Kali ISO week with optional run ID')
    year, week, run = map(int, match.groups('0'))
    date.fromisocalendar(year, week, 1)
    return year, week, 0, run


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
