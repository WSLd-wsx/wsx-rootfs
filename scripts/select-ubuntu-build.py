#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Select the next WSX revision of the fixed Ubuntu 26.04.1 image."""
import json
import os
from pathlib import Path
import re
import subprocess

REPOSITORY = 'WSLd-wsx/wsx-rootfs'
PREFIX = 'WSX-ubuntu-26.04.1-r'
LEGACY_REVISION = 3  # The original r3 candidate predates versioned draft tags.
VERSIONED_TAG = re.compile(
    rf'(?:ubuntu-native-validation-[0-9]+-[0-9]+-)?{re.escape(PREFIX)}([1-9][0-9]*)\Z')


def choose_revision(tags):
    revisions = (int(match[1]) for tag in tags if (match := VERSIONED_TAG.fullmatch(tag)))
    return max(LEGACY_REVISION, max(revisions, default=0)) + 1


def github_items(endpoint):
    pages = json.loads(subprocess.check_output(
        ['gh', 'api', '--paginate', '--slurp', endpoint], text=True))
    if not isinstance(pages, list) or any(not isinstance(page, list) for page in pages):
        raise ValueError('Expected paginated GitHub results')
    return [item for page in pages for item in page]


def used_tags(repo, prefixes):
    yield from (item['tag_name'] for item in github_items(f'repos/{repo}/releases?per_page=100'))
    for prefix in prefixes:
        refs = github_items(f'repos/{repo}/git/matching-refs/tags/{prefix}?per_page=100')
        yield from (item['ref'].removeprefix('refs/tags/') for item in refs)


def main():
    public = used_tags(REPOSITORY, (PREFIX,))
    private_repo = os.environ.get('PRIVATE_REPOSITORY')
    private = used_tags(private_repo, (PREFIX, 'ubuntu-native-validation-')) if private_repo else ()
    revision = choose_revision((*public, *private))
    with Path(os.environ['GITHUB_OUTPUT']).open('a') as output:
        print(f'revision={revision}', file=output)
    print(f'Ubuntu image version: 26.04.1-r{revision}')


if __name__ == '__main__':
    main()
