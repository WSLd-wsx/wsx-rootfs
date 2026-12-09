#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve a CachyOS Desktop ISO and pin its official SHA-256."""
import argparse
from datetime import date
from html.parser import HTMLParser
import json
import os
import re
import subprocess
from pathlib import Path

from contract import identity, release_tag
from release_access import completed_candidate

MIRROR = 'https://build.cachyos.org/ISO/desktop/'


def fetch(url):
    return subprocess.check_output([
        'curl', '--fail', '--silent', '--show-error', '--location', '--retry', '4',
        '--proto', '=https', '--proto-redir', '=https', url,
    ], text=True)


class Links(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.targets = set()
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.targets.add(dict(attrs).get('href', '') or '')


def iso_date(version):
    if not re.fullmatch(r'[1-9][0-9]{5}', version):
        raise ValueError('Expected a CachyOS Desktop ISO version in YYMMDD format')
    return date(int(version[:2]) + 2000, int(version[2:4]), int(version[4:]))


def select(version):
    if not version:
        directories = Links(fetch(MIRROR)).targets
        versions = (link[:-1] for link in directories if re.fullmatch(r'[1-9][0-9]{5}/', link))
        version = max(versions, key=iso_date, default='')
        if not version:
            raise ValueError('No release directories in the official CachyOS Desktop ISO index')
    iso_date(version)
    filename = f'cachyos-desktop-linux-{version}.iso'
    url = f'{MIRROR}{version}/{filename}'
    checksum = fetch(url + '.sha256').strip()
    match = re.fullmatch(r'([0-9a-fA-F]{64}) [ *]' + re.escape(filename), checksum)
    if not match:
        raise ValueError(f'Invalid official checksum for {filename}')
    return version, url, match[1].lower()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', nargs='?', default='')
    parser.add_argument('--repo', help='Check for an already-published candidate')
    args = parser.parse_args()
    run_id = os.environ['GITHUB_RUN_ID']
    if not re.fullmatch(r'[1-9][0-9]*', run_id):
        parser.error('Expected a positive GitHub Actions run ID')
    version, url, digest = select(args.version.strip())
    inputs = dict(distribution_id='WSX-cachyos-plasma', architecture='x86_64',
                  graphics_stack='arch-system', wsx_revision=1, run_id=run_id,
                  upstream_iso_url=url, upstream_image_sha256=digest,
                  install_source='arch/x86_64/airootfs.sfs')
    commit, tree = subprocess.check_output(
        ['git', 'rev-parse', 'HEAD', 'HEAD^{tree}'], text=True,
        cwd=Path(__file__).resolve().parents[1],
    ).splitlines()
    inputs['recipe_files'] = {'git_tree': tree}
    tag = release_tag(dict(distribution_id=inputs['distribution_id'], image_version=f'{version}-{run_id}'))
    build_id = identity(inputs)
    completed = bool(args.repo and completed_candidate(
        args.repo, tag, inputs['distribution_id'], build_id, published=True,
    ))
    print(json.dumps(dict(inputs=inputs, build_identity=build_id, tag=tag, build_commit=commit,
                          completed=completed), indent=2))


if __name__ == '__main__':
    main()
