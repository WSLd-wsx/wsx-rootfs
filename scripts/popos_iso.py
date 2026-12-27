#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve the generic amd64 release advertised by System76."""
import json
import re
import subprocess

PAGE = 'https://system76.com/download-pop/'
VERSION = r'[1-9][0-9][.](?:04|10)'
GRAPHICS = ('cosmic-comp', 'cosmic-session', 'mesa-vulkan-drivers', 'xwayland')


def select(html):
    stable = set(re.findall(rf'<h3\b[^>]*>\s*Pop!_OS\s+({VERSION})(?:\s+LTS)?\s*</h3>', html))
    generic = set(re.findall(rf"""fetchRelease\(\s*['"]({VERSION})['"],\s*['"]generic['"],\s*['"]amd64['"]\s*\)""", html))
    if not stable or max(stable) not in generic:
        raise ValueError('No generic amd64 image for the latest stable Pop!_OS')
    return max(stable)


def metadata(version, build, sha256):
    if (not re.fullmatch(VERSION, version) or not re.fullmatch('[1-9][0-9]*', build)
            or not re.fullmatch('[a-f0-9]{64}', sha256)):
        raise ValueError('Invalid Pop!_OS ISO metadata')
    filename = f'pop-os_{version}_amd64_generic_{build}.iso'
    return dict(version=version, build=build, sha256=sha256, filename=filename,
                url=f'https://iso.pop-os.org/{version}/amd64/generic/{build}/{filename}')


def resolve(version, response):
    image = metadata(version, response['build'], response['sha_sum'])
    if (response['version'] != version or response['channel'] != 'generic'
            or response['url'] != image['url']):
        raise ValueError('Unexpected Pop!_OS ISO source')
    return image


def source_links(commit):
    return dict(wsx_recipe=f'https://github.com/WSLd-wsx/wsx-rootfs/tree/{commit}',
                system76=PAGE, pop_os='https://github.com/pop-os',
                mesa='https://github.com/pop-os/mesa', xwayland='https://launchpad.net/ubuntu/+source/xwayland')


def fetch(url):
    return subprocess.check_output(['curl', '-fsSL', '--retry', '4', '--proto', '=https',
                                    '--proto-redir', '=https', url], text=True)


if __name__ == '__main__':
    version = select(fetch(PAGE))
    print(json.dumps(resolve(version, json.loads(fetch(
        f'https://api.pop-os.org/builds/{version}/generic?arch=amd64')))))
