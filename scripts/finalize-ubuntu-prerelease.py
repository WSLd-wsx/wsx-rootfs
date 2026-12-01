#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Verify Ubuntu source evidence and prepare a schema-2 rootfs pre-release."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import runpy
import shutil
import subprocess
import tarfile
import tempfile

import contract
import shared_sources as shared
from payload_contract import SHARED_SOURCE_ASSETS, asset_names
from source_delivery import check_public_source_delivery, required_shared_assets

ROOT = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(ROOT / 'scripts/audit-ubuntu-r3-graphics.py'))


def write(path, value):
    path.write_bytes(shared.canonical(value) + b'\n')


def recorded_digest(archive):
    checksums = archive.parent / 'BUILD-INPUTS.sha256'
    pattern = re.compile(r'([0-9a-f]{64}) [ *]' + re.escape(archive.name))
    matches = [match[1] for line in checksums.read_text().splitlines()
               if (match := pattern.fullmatch(line))]
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one checksum for {archive.name} in {checksums.name}')
    return matches[0]


def extract_evidence(archive, expected, destination):
    if not AUDIT['sha256'](expected) or shared.sha(archive) != expected:
        raise ValueError('Ubuntu source evidence archive does not match the approved SHA-256')
    with tarfile.open(archive, 'r:*') as source:
        seen = set()
        for member in source:
            if member.isdir() and member.name.rstrip('/') == '.':
                continue
            name = AUDIT['relative'](member.name)
            if name in seen or not (member.isfile() or member.isdir()):
                raise ValueError('Unexpected or duplicate source evidence entry: ' + name)
            seen.add(name)
            source.extract(member, destination, filter='data')


def prepare_sources(audit, evidence_dir, bundle):
    """Collect only the files referenced by build records matching the image."""
    bundle.mkdir()
    receipt = dict(schema_version=1, profile='ubuntu-gnome',
                   guest_profile_sha256=audit['guest_profile_sha256'],
                   artifacts={f'{item["component"]}/{item["path"]}': item['sha256']
                              for item in audit['files']})
    receipt['build_records'] = sorted({item['build_receipt_sha256'] for item in audit['mappings']})
    archive_records = {name: {} for name in shared.ARCHIVES}

    def add(archive_name, path):
        files = archive_records[archive_name]
        name = ('upstream/' + path.name if archive_name == shared.RETAINED
                else path.relative_to(evidence_dir).as_posix())
        previous = files.setdefault(name, path)
        if previous != path and shared.sha(previous) != shared.sha(path):
            raise ValueError('Conflicting upstream graphics source: ' + name)

    for mapping in audit['mappings']:
        build = Path(mapping['build_receipt'])
        add('graphics-changes.tar.gz', build)
        for reference in mapping['licenses']:
            add('graphics-notices.tar.gz', AUDIT['evidence_file'](build.parent, reference))
        for reference in mapping['sources']:
            path = AUDIT['evidence_file'](build.parent, reference)
            upstream = (path.name in ('mesa.archive', 'venus.archive')
                        or re.fullmatch(r'mutter_[\w.+~-]+(?:\.dsc|\.(?:orig|debian)\.tar\.xz)', path.name))
            add(shared.RETAINED if upstream else 'graphics-changes.tar.gz', path)

    records = []
    for archive_name, files in archive_records.items():
        target = bundle / archive_name
        with shared.deterministic_tar(target) as archive:
            entries = []
            for name, path in sorted(files.items()):
                with path.open('rb') as stream:
                    entries.append(shared.add_stream(archive, name, stream,
                                                       path.stat().st_size, shared.sha(path)))
        records.append(dict(name=archive_name, sha256=shared.sha(target),
                            size=target.stat().st_size, entries=entries))
        if archive_name == shared.RETAINED:
            if not entries:
                raise ValueError('Ubuntu upstream graphics sources are missing')
            records[-1]['release_tag'] = shared.retained_tag(records[-1]['sha256'])
        else:
            records[-1]['recipe_member'] = shared.inline_recipe_member(archive_name)
    index = dict(schema_version=1, projection_version=shared.PROJECTION_VERSION,
                 profile=receipt['profile'], component_receipt=receipt,
                 source_receipt_sha256=hashlib.sha256(shared.canonical(receipt) + b'\n').hexdigest(),
                 files=records, corresponding_source_complete=False,
                 scope='Matched Ubuntu Guest graphics evidence; excludes whole-image package source claims')
    index['bundle_id'] = hashlib.sha256(shared.canonical(index)).hexdigest()
    index['tag'] = 'graphics-sources-ubuntu-gnome-' + index['bundle_id'][:20]
    write(bundle / shared.INDEX, index)
    shared.verify_bundle(bundle)
    return receipt


def finalize(candidate, audit, evidence_dir, output, bundle, publish_sources):
    receipt = prepare_sources(audit, evidence_dir, bundle)
    output.mkdir()
    manifest = json.loads((candidate / 'manifest.json').read_bytes())
    manifest.pop('local_prototype', None)
    manifest['source_delivery_schema'] = 2
    contract.validate(manifest)
    for name in (manifest['asset_name'], 'validation.json'):
        shutil.copyfile(candidate / name, output / name)
    write(output / 'component-source.json', receipt)
    shutil.copyfile(bundle / shared.INDEX, output / shared.INDEX)
    manifest['graphics_source_receipt_sha256'] = shared.sha(output / 'component-source.json')

    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', 'LICENSE', 'LICENSE-MAP.md',
        'distros/ubuntu-gnome', 'guest/adapter-store.py', 'guest/bootstrap-v2.py',
        'scripts/archive.py', 'scripts/configure-native-wsl.sh', 'scripts/sanitize-rootfs.py',
        'scripts/audit-ubuntu-r3-graphics.py', 'scripts/finalize-ubuntu-prerelease.py',
        'scripts/select-ubuntu-build.py', 'scripts/record-ubuntu-component-source.py',
        'guest/input.c', 'vendor/rvgpu/include', 'vendor/wsx-guest-sources/guest-compat',
        'vendor/wsx-guest-sources/guest-opaque', 'components/sources.json'], cwd=ROOT)
    entries = []
    with shared.deterministic_tar(output / 'image-recipe.tar.gz') as recipe:
        for name in sorted(set(tracked.decode().rstrip('\0').split('\0'))):
            path = ROOT / name
            entries.append(shared.add_bytes(recipe, 'rootfs-recipe/' + name, path.read_bytes()))
        for row in json.loads((bundle / shared.INDEX).read_bytes())['files']:
            if 'recipe_member' in row:
                with (bundle / row['name']).open('rb') as stream:
                    entries.append(shared.add_stream(recipe, row['recipe_member'], stream, row['size'], row['sha256']))
    source_index = bundle / shared.INDEX
    pin = dict(tag=json.loads(source_index.read_bytes())['tag'], manifest_sha256=shared.sha(source_index))
    delivery = dict(schema_version=2, shared_source=pin, recipe_entries=entries,
                    files=[dict(name=name, sha256=shared.sha(output / name),
                                size=(output / name).stat().st_size)
                           for name in SHARED_SOURCE_ASSETS])
    sources = json.loads((candidate / 'sources.json').read_bytes())
    sources.update(component_source=receipt, component_source_delivery=delivery)
    write(output / 'manifest.json', manifest)
    write(output / 'sources.json', sources)
    (output / 'SHA256SUMS').write_text(''.join(
        f'{shared.sha(output / name)}  {name}\n' for name in asset_names(manifest) if name != 'SHA256SUMS'))
    required_shared_assets(output, sources)
    if publish_sources(bundle) != pin:
        raise ValueError('Published Ubuntu shared-source identity differs from the verified payload')
    check_public_source_delivery(output, sources)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('source_evidence', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='wsx-ubuntu-source-') as temporary:
        work = Path(temporary)
        if args.source_evidence.is_dir():
            evidence = args.source_evidence.resolve()
            roots = [evidence / 'mutter-components', evidence / 'rendering-components']
        else:
            evidence = work / 'evidence'
            evidence.mkdir()
            extract_evidence(args.source_evidence, recorded_digest(args.source_evidence), evidence)
            roots = [evidence]
        audit = AUDIT['inventory'](args.candidate)
        AUDIT['discover'](audit, roots, work / 'unused')
        if not audit['evidence_complete'] or audit['discovery_errors']:
            missing = {item['group'] for item in audit['missing']}
            for item in audit['missing'][:12]:
                print(f'Unmatched component file: {item["component"]}/{item["path"]} {item["sha256"]}',
                      flush=True)
            raise ValueError('Incomplete Ubuntu source evidence for: ' + ', '.join(sorted(missing))
                             + f'; invalid matched receipts: {len(audit["discovery_errors"])}')
        publisher = runpy.run_path(str(ROOT / 'scripts/prepare-shared-sources.py'))['publish_public']
        finalize(args.candidate, audit, evidence, args.output, work / 'shared-sources', publisher)


if __name__ == '__main__':
    main()
