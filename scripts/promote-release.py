#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify a public rootfs prerelease before optional stable promotion."""
import argparse
import base64
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from uuid import uuid4
from contract import cachyos_iso, release_tag, system_graphics, parse_install, validate
from payload_contract import archive_assets, asset_names, source_asset_names, validate_completion, verify_archive
from source_delivery import required_assets, check_public_source_delivery

REPO = 'WSLd-wsx/wsx-rootfs'
API_ROOT = f'repos/{REPO}'
RUN_ID = re.compile(r'[1-9][0-9]*\Z')
RENAMED_METADATA = ('manifest.json', 'SHA256SUMS', 'completion.json')


def stable_tag(tag):
    distro, version = parse_install(tag)
    if version and cachyos_iso(distro, version):
        return tag
    _, _, suffix = (version or '').partition('-')
    return tag.rsplit('-', 1)[0] if RUN_ID.fullmatch(suffix) else tag

def api(path):
    return json.loads(subprocess.check_output(['gh','api',path],text=True))

def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def release_snapshot(tag, *, prerelease=True):
    _, version = parse_install(tag)
    if not version:
        raise ValueError('An exact versioned tag is required')
    repo = api('repos/'+REPO)
    if repo.get('full_name') != REPO or repo.get('private') is not False:
        raise ValueError('Stable promotion requires the approved public repository')
    release = api(f'repos/{REPO}/releases/tags/{tag}')
    if release.get('tag_name') != tag or release.get('draft') is not False or release.get('prerelease') is not prerelease:
        raise ValueError('Expected the exact published release with the requested stability')
    assets = api(f'repos/{REPO}/releases/{release["id"]}/assets?per_page=100')
    names = [a.get('name') for a in assets]
    if any(not isinstance(name, str) or not name or name in ('.', '..')
           or '/' in name or '\\' in name for name in names) or len(names) != len(set(names)):
        raise ValueError('Unsafe or duplicate release assets')
    fields = ('id', 'name', 'size', 'digest', 'state')
    rows = sorted(
        [{field: asset.get(field) for field in fields} for asset in assets],
        key=lambda row: row['name'],
    )
    if any(type(row['id']) is not int or type(row['size']) is not int or row['size'] <= 0
           or row['state'] != 'uploaded'
           or not re.fullmatch(r'sha256:[0-9a-f]{64}', row['digest'] or '') for row in rows):
        raise ValueError('Release assets lack valid IDs, sizes or SHA-256 digests')
    if len(rows) >= 100:
        raise ValueError('Release asset list exceeds the supported single page')
    ref = api(f'repos/{REPO}/git/ref/tags/{tag}')['object']
    while ref['type'] == 'tag':
        ref = api(f'repos/{REPO}/git/tags/{ref["sha"]}')['object']
    if ref['type'] != 'commit' or not re.fullmatch(r'[0-9a-f]{40}', ref['sha']):
        raise ValueError('Release tag must resolve to an exact commit')
    snapshot = {'release_id': release['id'], 'tag': tag, 'source_commit': ref['sha'], 'assets': rows}
    encoded = json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()
    return snapshot, hashlib.sha256(encoded).hexdigest()

def stable_contract(tag,manifest,source_commit):
    validate(manifest)
    if tag != release_tag(manifest) or manifest['build_commit'] != source_commit:
        raise ValueError('Tag or source commit differs from the candidate manifest')
    if manifest['guest_interface_abi'] != 1 or manifest['minimum_wsx_core_version'] is None:
        raise ValueError('Stable release requires a supported Guest ABI and explicit minimum Core')
    if not isinstance(manifest.get('desktop_compatibility'),dict):
        raise ValueError('Stable release requires the declared Guest desktop protocol')
    if manifest.get('source_delivery_schema') != 2 and not system_graphics(manifest):
        raise ValueError('Stable release requires public shared source delivery')

def stable_manifest(directory,tag,source_commit,snapshot):
    manifest=validate(json.loads((directory/'manifest.json').read_text()))
    stable_contract(tag,manifest,source_commit)
    marker=json.loads((directory/'completion.json').read_text())
    validate_completion(manifest,marker)
    if 'archive_parts' in manifest:
        verify_archive(directory, manifest)
    required=asset_names(manifest)
    if set(a['name'] for a in snapshot['assets']) != set(required)|{'completion.json'}:
        raise ValueError('Release asset set differs from completion')
    for row in snapshot['assets']:
        file=directory/row['name']
        if not file.is_file() or file.is_symlink() or file.stat().st_size != row['size'] or 'sha256:'+digest(file) != row['digest']:
            raise ValueError('Downloaded release asset mismatch: '+row['name'])
        if row['name'] != 'completion.json' and marker['assets'][row['name']] != {'size':row['size'],'sha256':row['digest'][7:]}:
            raise ValueError('Completion entry does not match actual release asset')
    expected=''.join(f'{digest(directory/name)}  {name}\n' for name in required if name != 'SHA256SUMS')
    if (directory/'SHA256SUMS').read_text() != expected or json.loads((directory/'validation.json').read_text()) != manifest['validation']:
        raise ValueError('SHA256SUMS or validation report mismatch')
    sources=json.loads((directory/'sources.json').read_text())
    if (not system_graphics(manifest)
            and sources.get('component_source_delivery', {}).get('schema_version') != 2):
        raise ValueError('Expected public shared source delivery metadata')
    if required_assets(directory,sources) != list(source_asset_names(manifest)):
        raise ValueError('Source delivery payload does not match manifest')
    check_public_source_delivery(directory,sources)
    return manifest

def review(tag, archive_sha, manifest_sha, actor, *, hardware_accepted=False):
    if (archive_sha is None) != (manifest_sha is None):
        raise ValueError('Supply both acceptance hashes or omit both')
    snapshot, fingerprint = release_snapshot(tag)
    source_commit = snapshot['source_commit']
    with tempfile.TemporaryDirectory(prefix='wsx-promotion-') as temporary:
        directory = Path(temporary)
        subprocess.run(
            ['gh', 'release', 'download', tag, '--repo', REPO, '--dir', temporary],
            check=True,
        )
        manifest = stable_manifest(directory, tag, source_commit, snapshot)
        hashes = {
            'archive_sha256': manifest['sha256'],
            'manifest_sha256': digest(directory / 'manifest.json'),
        }
        if archive_sha is not None and (archive_sha, manifest_sha) != (
            hashes['archive_sha256'], hashes['manifest_sha256'],
        ):
            raise ValueError('Acceptance hashes do not match the candidate archive and manifest')
        if release_snapshot(tag)[1] != fingerprint:
            raise ValueError('Release changed while verifying')

    report = {
        'tag': tag,
        'stable_tag': stable_tag(tag),
        'source_commit': source_commit,
        'snapshot_sha256': fingerprint,
        'minimum_wsx_core_version': manifest['minimum_wsx_core_version'],
        'graphics_stack': manifest.get('graphics_stack'),
        'verified_asset_hashes': hashes,
    }
    if hardware_accepted or archive_sha is not None:
        report['manual_attestation'] = {
            'attested_by': actor,
            'attested_at_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            **hashes,
            'stages': {stage: 'passed' for stage in (
                'wsl_boot', 'account_initialization', 'gpu_first_frame', 'desktop_input', 'normal_stop',
            )},
        }
    return report


def stable_release_notes(report):
    tag = report['tag']
    target = stable_tag(tag)
    notes = ['Stable WSX desktop image for Windows x64 and WSL 2.']
    if report['graphics_stack'] in ('ubuntu-system', 'arch-system'):
        notes.append('This image uses the distribution’s original graphics packages.')
    notes.extend([
        '',
        '## Install on Windows',
        '',
        'Use the current [WSX Community Edition](https://github.com/WSLd-wsx/wsld/releases/latest).',
        '',
        '```powershell',
        f'.\\wsx.exe --install {target}',
        '```',
        '',
        '## Verification',
        '',
        'The promotion record covers WSL boot, account initialization, the GPU first frame, desktop input, and normal shutdown.',
        '',
        f'Rootfs SHA-256: `{report["verified_asset_hashes"]["archive_sha256"]}`',
        '',
        f'[WSX source and build recipe](https://github.com/{REPO}/tree/{report["source_commit"]})',
    ])
    distro, version = parse_install(tag)
    if target != tag or (version and cachyos_iso(distro, version)):
        notes.append(f'[Build and offline audit](https://github.com/{REPO}/actions/runs/{tag.rsplit("-", 1)[1]})')
    return '\n'.join(notes) + '\n'


def optional_api(path):
    result = subprocess.run(['gh', 'api', path], text=True, capture_output=True)
    if result.returncode and 'HTTP 404' in result.stderr:
        return None
    result.check_returncode()
    return json.loads(result.stdout)


def mutate(method, path, fields=None):
    command = ['gh', 'api', '--method', method, path]
    if fields is not None:
        command.extend(['--input', '-'])
    result = subprocess.check_output(command, input=json.dumps(fields) if fields is not None else None,
                                     text=True)
    return json.loads(result) if result.strip() else None


def metadata_for_retag(snapshot, directory):
    directory.mkdir()
    names = ('manifest.json', 'sources.json', 'completion.json')
    subprocess.run(['gh', 'release', 'download', snapshot['tag'], '--repo', REPO,
                    '--dir', str(directory), *(arg for name in names for arg in ('--pattern', name))],
                   check=True)
    rows = {row['name']: row for row in snapshot['assets']}
    for name in names:
        path = directory / name
        if 'sha256:' + digest(path) != rows[name]['digest'] or path.stat().st_size != rows[name]['size']:
            raise ValueError('Retag metadata changed: ' + name)
    manifest = json.loads((directory / 'manifest.json').read_text())
    marker = json.loads((directory / 'completion.json').read_text())
    stable_contract(snapshot['tag'], manifest, snapshot['source_commit'])
    validate_completion(manifest, marker)
    if {name: {'sha256': row['digest'][7:], 'size': row['size']}
        for name, row in rows.items() if name != 'completion.json'} != marker['assets']:
        raise ValueError('Completion differs from the uploaded assets')
    sources = json.loads((directory / 'sources.json').read_text())
    check_public_source_delivery(directory, sources)
    return manifest, marker, sources


def retag_payload(manifest, marker, tag):
    distribution, version = parse_install(tag)
    if distribution != manifest['distribution_id'] or version is None:
        raise ValueError('Retag must preserve the distribution')
    manifest = dict(manifest, image_version=version,
                    asset_name=f'{tag}-x86_64.rootfs.{manifest["archive_format"]}')
    validate(manifest)
    if release_tag(manifest) != tag:
        raise ValueError('Retag requires the canonical release tag')
    records = dict(marker['assets'])
    records.update(archive_assets(manifest))
    files = {'manifest.json': (json.dumps(manifest, indent=2) + '\n').encode()}
    records['manifest.json'] = {'size': len(files['manifest.json']),
                                'sha256': hashlib.sha256(files['manifest.json']).hexdigest()}
    names = asset_names(manifest)
    files['SHA256SUMS'] = ''.join(f'{records[name]["sha256"]}  {name}\n' for name in names
                                 if name != 'SHA256SUMS').encode()
    records['SHA256SUMS'] = {'size': len(files['SHA256SUMS']),
                             'sha256': hashlib.sha256(files['SHA256SUMS']).hexdigest()}
    completion = dict(marker, assets={name: records[name] for name in names})
    validate_completion(manifest, completion)
    files['completion.json'] = (json.dumps(completion, sort_keys=True, indent=2) + '\n').encode()
    return manifest, files


def tag_ref(tag):
    data = optional_api(f'{API_ROOT}/git/ref/tags/{tag}')
    return data['object'] if data else None


def set_tag(tag, sha, undo, *, replace=False):
    previous = tag_ref(tag)
    path = f'{API_ROOT}/git/refs/tags/{tag}'
    if previous and previous['sha'] == sha:
        return
    if previous:
        if not replace or previous['type'] != 'commit':
            raise ValueError('Conflicting tag ref: ' + tag)
        mutate('PATCH', path, {'sha': sha, 'force': True})
        undo.callback(mutate, 'PATCH', path, {'sha': previous['sha'], 'force': True})
    else:
        mutate('POST', f'{API_ROOT}/git/refs', {'ref': 'refs/tags/' + tag, 'sha': sha})
        undo.callback(mutate, 'DELETE', path)
    if tag_ref(tag)['sha'] != sha:
        raise ValueError('Tag ref update verification failed: ' + tag)


def relocate_release(snapshot, manifest, marker, new_tag, notes, *, prerelease, temporary, undo):
    path = f'{API_ROOT}/releases/{snapshot["release_id"]}'
    previous = api(path)
    if previous.get('immutable'):
        raise ValueError('Cannot retag an immutable release')
    if release_snapshot(snapshot['tag'], prerelease=previous['prerelease'])[0] != snapshot:
        raise ValueError('Release changed before retagging')
    updated, files = retag_payload(manifest, marker, new_tag)
    prefix = 'wsx-promotion-' + uuid4().hex + '-'
    replacements = temporary / prefix
    replacements.mkdir()
    expected = {row['name']: (row['size'], row['digest']) for row in snapshot['assets']}
    old_assets = {row['name']: row for row in snapshot['assets']}
    obsolete = []

    def asset_path(asset):
        return f'{API_ROOT}/releases/assets/{asset["id"]}'

    def rename(asset, name):
        remote_path = asset_path(asset)
        mutate('PATCH', remote_path, {'name': name})
        undo.callback(mutate, 'PATCH', remote_path, {'name': asset['name']})

    for name, data in files.items():
        replacement = replacements / (prefix + name)
        replacement.write_bytes(data)
        subprocess.run(['gh', 'release', 'upload', snapshot['tag'], str(replacement),
                        '--repo', REPO], check=True)
        assets = api(path + '/assets?per_page=100')
        uploaded = next(row for row in assets if row['name'] == replacement.name)
        undo.callback(mutate, 'DELETE', asset_path(uploaded))
        expected[name] = (len(data), 'sha256:' + hashlib.sha256(data).hexdigest())
        if (uploaded['size'], uploaded['digest']) != expected[name]:
            raise ValueError('Uploaded metadata checksum mismatch: ' + name)
        original = old_assets[name]
        rename(original, prefix + 'old-' + name)
        obsolete.append(asset_path(original))
        rename(uploaded, name)
    for old, new in zip(archive_assets(manifest), archive_assets(updated), strict=True):
        rename(old_assets[old], new)
        expected[new] = expected.pop(old)
    fields = dict(tag_name=new_tag, name=new_tag, body=notes, prerelease=prerelease,
                  make_latest='false')
    mutate('PATCH', path, fields)
    restore = {key: previous[key] for key in ('tag_name', 'name', 'body', 'prerelease')}
    undo.callback(mutate, 'PATCH', path, restore)
    final = api(path)
    assets = api(path + '/assets?per_page=100')
    actual = {row['name']: (row['size'], row['digest']) for row in assets
              if asset_path(row) not in obsolete}
    if (final['tag_name'] != new_tag or final['prerelease'] != prerelease
            or final['draft'] or actual != expected):
        raise ValueError('Retagged release read-back failed: ' + new_tag)
    return obsolete


def source_run_id(snapshot, sources, body=''):
    inputs = sources.get('build_inputs', {})
    run = inputs.get('run_id') or inputs.get('inputs', {}).get('run_id')
    if run is None:
        tag = snapshot.get('tag')
        if tag and stable_tag(tag) != tag:
            run = tag.rsplit('-', 1)[1]
        else:
            # Older releases recorded the build run in the release notes.
            pattern = rf'https://github\.com/{re.escape(REPO)}/actions/runs/([1-9][0-9]*)\b'
            matches = set(re.findall(pattern, body))
            if len(matches) != 1:
                raise ValueError('Original build run ID is missing or ambiguous')
            run = matches.pop()
        observed = api(f'{API_ROOT}/actions/runs/{run}')
        if (str(observed.get('id')) != run or observed.get('head_sha') != snapshot['source_commit']
                or observed.get('conclusion') != 'success'):
            raise ValueError('Source build run differs from the release commit')
    run = str(run)
    if not RUN_ID.fullmatch(run):
        raise ValueError('Invalid source build run ID')
    return run


def promote_run(snapshot, notes):
    target = stable_tag(snapshot['tag'])
    with tempfile.TemporaryDirectory(prefix='wsx-rootfs-retag-') as tmp, ExitStack() as undo:
        root = Path(tmp)
        manifest, marker, sources = metadata_for_retag(snapshot, root / 'candidate')
        original = source_run_id(snapshot, sources)
        if snapshot['tag'] != f'{target}-{original}':
            raise ValueError('Source run ID differs from the candidate tag')
        old = optional_api(f'{API_ROOT}/releases/tags/{target}')
        obsolete = []
        if old:
            old_snapshot, _ = release_snapshot(target, prerelease=old['prerelease'])
            old_manifest, old_marker, old_sources = metadata_for_retag(old_snapshot, root / 'previous')
            old_notes = old.get('body') or ''
            old_run = source_run_id(old_snapshot, old_sources, old_notes)
            if old_run == original:
                raise ValueError('Conflicting original release run ID')
            archive = f'{target}-{old_run}'
            if optional_api(f'{API_ROOT}/releases/tags/{archive}'):
                raise ValueError('Existing release occupies the archive tag: ' + archive)
            set_tag(archive, old_snapshot['source_commit'], undo)
            archived_notes = re.sub(
                rf'--install (?:--pre-release )?{re.escape(target)}(?=\s|$)',
                f'--install --pre-release {archive}', old_notes)
            obsolete.extend(relocate_release(old_snapshot, old_manifest, old_marker, archive,
                                               archived_notes, prerelease=True,
                                               temporary=root, undo=undo))
        set_tag(target, snapshot['source_commit'], undo, replace=old is not None)
        obsolete.extend(relocate_release(snapshot, manifest, marker, target, notes,
                                           prerelease=False, temporary=root, undo=undo))
        undo.pop_all()
        for path in obsolete:
            mutate('DELETE', path)
        saved, _ = release_snapshot(target, prerelease=False)
        if saved['source_commit'] != snapshot['source_commit']:
            raise ValueError('Stable release references another commit')
        print(f'Stable release promoted: {target}')


def promote(tag, expected_snapshot, notes):
    snapshot, fingerprint = release_snapshot(tag)
    if fingerprint != expected_snapshot:
        raise ValueError('Release differs from the verified snapshot')
    if stable_tag(tag) != tag:
        promote_run(snapshot, notes)
        return
    path = f'repos/{REPO}/releases/{snapshot["release_id"]}'
    subprocess.run(
        ['gh', 'api', '--method', 'PATCH', path, '--input', '-'],
        input=json.dumps({'prerelease': False, 'body': notes}),
        text=True, check=True, stdout=subprocess.DEVNULL,
    )
    result = api(path)
    if (result.get('tag_name') != tag or result.get('draft') is not False
            or result.get('prerelease') is not False or result.get('body') != notes):
        raise ValueError('Promotion read-back failed; inspect the release before retrying')
    print(f'Stable release promoted: {tag}')


def sha256_arg(value):
    if not re.fullmatch(r'[0-9a-f]{64}', value):
        raise argparse.ArgumentTypeError('Expected a lowercase SHA-256 digest')
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    review_parser = commands.add_parser('review')
    review_parser.add_argument('--tag', required=True)
    review_parser.add_argument('--archive-sha', type=sha256_arg)
    review_parser.add_argument('--manifest-sha', type=sha256_arg)
    review_parser.add_argument('--hardware-accepted', action='store_true',
                               help='Record hardware acceptance for the verified assets')
    promote_parser = commands.add_parser('promote')
    promote_parser.add_argument('--tag', required=True)
    promote_parser.add_argument('--expected-snapshot', required=True, type=sha256_arg)
    promote_parser.add_argument('--notes-base64', required=True)
    args = parser.parse_args()

    if args.command == 'promote':
        notes = base64.b64decode(args.notes_base64, validate=True).decode()
        if not notes.strip():
            raise ValueError('Reviewed stable release notes are required')
        promote(args.tag, args.expected_snapshot, notes)
        return
    actor = os.environ['GITHUB_ACTOR']
    if not actor.strip():
        raise ValueError('An authenticated workflow actor is required')
    report = review(args.tag, args.archive_sha, args.manifest_sha, actor,
                    hardware_accepted=args.hardware_accepted)
    with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
        for key in ('source_commit', 'snapshot_sha256'):
            print(f'{key}={report[key]}', file=output)
        if 'manual_attestation' in report:
            notes = stable_release_notes(report)
            report['stable_release_notes'] = notes
            print('notes_base64=' + base64.b64encode(notes.encode()).decode(), file=output)
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
