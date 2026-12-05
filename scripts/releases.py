#!/usr/bin/env python3
"""Stable upstream release selection; no publication side effects."""
import argparse
import json
import re
import subprocess

STABLE = re.compile(r"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z")


def version(tag):
    match = STABLE.fullmatch(tag)
    if not match:
        raise ValueError(f"Unsupported stable version: {tag!r}")
    return tuple(map(int, match.groups()))


def stable_releases(releases, requested=None):
    candidates = [r for r in releases if not r.get('draft', True)
                  and not r.get('prerelease', True)
                  and STABLE.fullmatch(r.get('tag_name', ''))]
    if requested:
        wanted = version(requested)
        candidates = [r for r in candidates if version(r['tag_name']) == wanted]
    if not candidates:
        raise ValueError('No matching official stable Release; no tag fallback')
    return sorted(candidates, key=lambda r: version(r['tag_name']), reverse=True)


def select(releases, requested=None):
    return stable_releases(releases, requested)[0]


def gh(*args):
    return json.loads(subprocess.check_output(['gh', 'api', *args], text=True))


def iso_input(tag):
    number = tag.removeprefix('v')
    suffix = '-x86' if version(tag) >= (4, 5, 0) else ''
    name = f'omarchy-{number}{suffix}.iso'
    url = f'https://iso.omarchy.org/{name}'
    response = subprocess.check_output(
        ['curl', '--silent', '--show-error', '--location', '--retry', '3',
         '--max-time', '60', '--write-out', '\n%{http_code}', url + '.sha256'], text=True)
    body, status = response.rsplit('\n', 1)
    if status == '404':
        return None
    if status != '200':
        raise ValueError(f'Official ISO checksum request returned HTTP {status}: {name}')
    checksum = body.split()
    if (len(checksum) not in (1, 2) or not re.fullmatch(r'[0-9a-f]{64}', checksum[0])
            or (len(checksum) == 2 and checksum[1].removeprefix('*') != name)):
        raise ValueError('Invalid official ISO checksum')
    return dict(iso_url=url, iso_sha256=checksum[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version')
    parser.add_argument('--official-iso', action='store_true')
    args = parser.parse_args()
    repo = 'omacom/omarchy'
    pages = gh('--paginate', '--slurp', f'repos/{repo}/releases?per_page=100')
    releases = stable_releases([r for page in pages for r in page], (args.version or '').strip())
    iso = {}
    if args.official_iso:
        for release in releases:
            iso = iso_input(release['tag_name'])
            if iso is not None:
                break
        else:
            raise ValueError('No official x86 ISO for the requested stable release')
    else:
        release = releases[0]
    tag = release['tag_name']
    # Resolve the selected Release tag, including annotated tags, to a commit.
    commit = gh(f'repos/{repo}/commits/{tag}')['sha']
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise ValueError('Invalid upstream commit')
    result = dict(repository=repo, release_id=release['id'], upstream_release=tag,
                  upstream_commit=commit, release_url=release['html_url'])
    print(json.dumps({**result, **iso}, indent=2))


if __name__ == '__main__':
    main()
