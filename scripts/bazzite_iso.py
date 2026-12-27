# SPDX-License-Identifier: GPL-2.0-or-later
"""Pair the official KDE Live media with Bazzite's stable bootc deployment."""
from datetime import date, datetime
import json
from pathlib import Path
import re
import sys

FILENAME = 'bazzite-stable-live-amd64.iso'
URL = 'https://download.bazzite.gg/' + FILENAME
IMAGE = 'ghcr.io/ublue-os/bazzite'
SOURCE = 'LiveOS/squashfs.img/var/lib/flatpak'
GRAPHICS = ('kwin', 'plasma-workspace', 'mesa-vulkan-drivers', 'terra-xorg-x11-server-Xwayland')


def version_order(version):
    if not re.fullmatch(r'[1-9][0-9][.]20[0-9]{6}', version):
        raise ValueError('Expected a stable Bazzite release')
    major, day = version.split('.')
    date.fromisoformat(day)
    return int(major), int(day)


def metadata(version, build, digest, deployment):
    version_order(version)
    datetime.strptime(build, '%Y-%m-%dT%H:%M:%SZ')
    if not all(re.fullmatch('[0-9a-f]{64}', value) for value in (digest, deployment)):
        raise ValueError('Invalid Bazzite digest')
    return dict(version=version, build=build, filename=FILENAME, sha256=digest,
                url=URL, deployment=deployment)


def select(release, media, checksum, stable, tagged):
    if (release['draft'] is not False or release['prerelease'] is not False
            or media['iso'] != FILENAME or stable != tagged):
        raise ValueError('Expected matching Bazzite stable release, deployment and KDE ISO')
    digest, filename = checksum.split()
    if filename != FILENAME:
        raise ValueError('Unexpected Bazzite checksum filename')
    return metadata(release['tag_name'], media['build_date'], digest, stable)


def source_links(commit, image):
    return dict(wsx=f'https://github.com/WSLd-wsx/wsx-rootfs/tree/{commit}',
                bazzite='https://github.com/ublue-os/bazzite/releases/tag/' + image['version'],
                deployment=IMAGE + '@sha256:' + image['deployment'],
                iso=URL, sources='https://src.fedoraproject.org/rpms/')


if __name__ == '__main__':
    release, media, checksum = (Path(name).read_text() for name in sys.argv[1:4])
    print(json.dumps(select(json.loads(release), json.loads(media), checksum, *sys.argv[4:])))
