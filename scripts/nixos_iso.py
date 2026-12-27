# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve a stable graphical ISO to an immutable NixOS release directory."""
import json
import re
import sys

VERSION = r'[1-9][0-9][.](?:05|11)'
BUILD = r'[0-9]+[.][a-f0-9]{12}'
GRAPHICS = ('gnome-shell', 'mutter', 'mesa', 'xwayland')
WSL = 'b0fdca8b1dd85a060ac50b562b50bfc14257b12a'


def channel(html):
    links = re.findall(rf'href="https://channels[.]nixos[.]org/nixos-({VERSION})/'
                       r'latest-nixos-graphical-x86_64-linux[.]iso"', html)
    if not links:
        raise ValueError('No stable graphical x86_64 ISO')
    return max(links)


def metadata(version, build, digest):
    if (not re.fullmatch(VERSION, version) or not re.fullmatch(BUILD, build)
            or not re.fullmatch('[0-9a-f]{64}', digest)):
        raise ValueError('Invalid NixOS ISO metadata')
    release = f'{version}.{build}'
    filename = f'nixos-graphical-{release}-x86_64-linux.iso'
    base = f'https://releases.nixos.org/nixos/{version}/nixos-{release}'
    return dict(version=version, build=build, filename=filename, sha256=digest,
                url=f'{base}/{filename}', expressions=f'{base}/nixexprs.tar.xz', wsl=WSL)


def select(version, checksum):
    digest, filename = checksum.split()
    match = re.fullmatch(rf'nixos-graphical-{re.escape(version)}[.]({BUILD})-x86_64-linux[.]iso', filename)
    if not match:
        raise ValueError('Checksum does not identify the selected graphical ISO')
    return metadata(version, match[1], digest)


def source_links(commit, iso):
    return dict(wsx=f'https://github.com/WSLd-wsx/wsx-rootfs/tree/{commit}',
                nixpkgs=iso['expressions'], wsl=f'https://github.com/nix-community/NixOS-WSL/tree/{WSL}')


if __name__ == '__main__':
    print(channel(sys.stdin.read()) if len(sys.argv) == 1 else json.dumps(select(sys.argv[1], sys.stdin.read())))
