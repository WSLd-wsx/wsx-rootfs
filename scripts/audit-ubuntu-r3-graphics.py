#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Inventory the Ubuntu 26.04.1 Guest graphics archive and check local source evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import tarfile
import tempfile

from payload_contract import validate_completion


IMAGE_VERSION = re.compile(r'26\.04\.1-r[1-9][0-9]*\Z')
PROFILE = 'usr/lib/wsx/guest-profile.json'
RUNTIME = 'usr/lib/wsx/runtime'
COMPONENTS = ('mesa', 'venus', 'mutter-opaque')
METADATA_LIMIT = 16 * 1024 * 1024


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def sha256(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def relative(value):
    path = PurePosixPath(value)
    if path.is_absolute() or '..' in path.parts or not path.parts:
        raise ValueError(f'Unsafe relative path: {value}')
    return path.as_posix()


def read_runtime(stream):
    # Keep only runtime metadata and digests. Never extract the rootfs or follow host paths.
    roots = {'usr/lib/wsx', 'opt/wsx-ubuntu-proto/closure-03/runtime'}
    files = {}
    links = {}
    with tarfile.open(fileobj=stream, mode='r|') as archive:
        for member in archive:
            if member.isdir():
                continue
            name = relative(member.name)
            if not any(name == root or name.startswith(root + '/') for root in roots):
                continue
            if name in files or name in links:
                raise ValueError(f'Duplicate runtime member: {name}')
            if member.issym() or member.islnk():
                parent = posixpath.dirname(name) if member.issym() else ''
                target = member.linkname
                links[name] = posixpath.normpath(posixpath.join('/' + parent, target)).lstrip('/')
            elif member.isfile():
                with archive.extractfile(member) as data:
                    raw = None
                    if name == PROFILE or name.endswith('/manifest.json'):
                        if member.size > METADATA_LIMIT:
                            raise ValueError(f'Oversized metadata: {name}')
                        raw = data.read()
                    checksum = (hashlib.sha256(raw) if raw is not None
                                else hashlib.file_digest(data, 'sha256')).hexdigest()
                files[name] = (checksum, raw)
            else:
                raise ValueError(f'Unexpected member type in WSX runtime: {name}')
    return files, links


def resolve(name, links):
    for _ in range(40):
        parts = name.split('/')
        for length in range(1, len(parts) + 1):
            prefix = '/'.join(parts[:length])
            if prefix in links:
                name = '/'.join([links[prefix], *parts[length:]])
                break
        else:
            return name
    raise ValueError(f'Too many links in runtime path: {name}')


def inventory(candidate):
    manifest_path = candidate / 'manifest.json'
    manifest = json.loads(manifest_path.read_bytes())
    version = manifest.get('image_version', '')
    archive_name = f'WSX-ubuntu-{version}-x86_64.rootfs.tar.zst'
    if (manifest.get('distribution_id') != 'WSX-ubuntu' or not IMAGE_VERSION.fullmatch(version)
            or manifest.get('wsx_revision') != int(version.rsplit('r', 1)[1])
            or manifest.get('asset_name') != archive_name):
        raise ValueError('Expected a versioned native WSX Ubuntu 26.04.1 candidate')
    marker = json.loads((candidate / 'completion.json').read_bytes())
    validate_completion(manifest, marker)
    for name, entry in marker['assets'].items():
        path = candidate / relative(name)
        if (not path.is_file() or path.is_symlink() or path.stat().st_size != entry['size']
                or digest(path) != entry['sha256']):
            raise ValueError(f'Candidate asset differs from completion marker: {name}')
    with subprocess.Popen(['zstd', '-dc', '--', str(candidate / archive_name)], stdout=subprocess.PIPE) as proc:
        try:
            files, links = read_runtime(proc.stdout)
            # The tar reader stops at the archive terminator. Consume any padding
            # and check the decompressor status, including its end-of-frame check.
            while proc.stdout.read(1024 * 1024):
                pass
        except (OSError, ValueError, tarfile.TarError):
            proc.terminate()
            raise
        if proc.wait() != 0:
            raise ValueError('Cannot decompress the rootfs archive')
    profile_hash, profile_raw = files[PROFILE]
    if profile_hash != manifest['desktop_compatibility']['guest_profile_sha256']:
        raise ValueError('Guest profile differs from release manifest')
    profile = json.loads(profile_raw)
    if (profile['schema_version'] != 1 or profile['implementation'] != 'mutter'
            or profile['consumer'] != 'mutter-opaque'
            or set(profile['component_manifests']) != set(COMPONENTS)):
        raise ValueError('Unexpected Ubuntu Guest profile')

    items = []
    runtime = resolve(RUNTIME, links)
    for name in COMPONENTS:
        folder = runtime + '/' + name
        manifest_hash, raw = files[folder + '/manifest.json']
        if manifest_hash != profile['component_manifests'][name]:
            raise ValueError(f'Component manifest differs from Guest profile: {name}')
        component = json.loads(raw)
        if not component['files']:
            raise ValueError(f'Empty component manifest: {name}')
        for path, expected in sorted(component['files'].items()):
            resolved = resolve(folder + '/' + relative(path), links)
            if (not sha256(expected) or not resolved.startswith(folder + '/')
                    or files.get(resolved, (None,))[0] != expected):
                raise ValueError(f'Component file differs from its manifest: {name}/{path}')
            group = name
            if name == 'mutter-opaque':
                if path.startswith(('venus/wayland/', 'venus/xwayland/')):
                    group = '/'.join(path.split('/')[:2])
                else:
                    group = 'mutter-runtime'
            items.append(dict(component=name, group=group, path=path, resolved_path=resolved,
                              sha256=expected, component_manifest_sha256=manifest_hash))
    return dict(schema_version=1, archive=archive_name, archive_sha256=manifest['sha256'],
                manifest_sha256=digest(manifest_path), guest_profile_sha256=profile_hash, files=items)


def index_template(report):
    groups = {}
    for item in report.get('missing', report['files']):
        groups.setdefault(item['group'], set()).add(item['sha256'])
    return dict(schema_version=1, archive_sha256=report['archive_sha256'], mappings=[
        dict(label=group, artifacts=sorted(hashes), build_receipt=dict(path='', sha256=''),
             sources=[dict(path='', sha256='')], licenses=[dict(path='', sha256='')])
        for group, hashes in groups.items()
    ])


def evidence_file(base, reference):
    path = (base / relative(reference['path'])).resolve(strict=True)
    if not path.is_relative_to(base) or not path.is_file():
        raise ValueError('Evidence must be a regular file inside the evidence directory')
    if not sha256(reference['sha256']) or digest(path) != reference['sha256']:
        raise ValueError(f'Evidence file SHA-256 mismatch: {reference["path"]}')
    return path


def audit(report, evidence):
    base = evidence.parent.resolve()
    declaration = json.loads(evidence.read_bytes())
    if declaration.get('schema_version') != 1 or declaration.get('archive_sha256') != report['archive_sha256']:
        raise ValueError('Evidence does not target this exact candidate archive')
    expected = {item['sha256'] for item in report['files']}
    mappings = list(report.get('mappings', []))
    covered = {value for mapping in mappings for value in mapping['artifacts']}
    errors = []
    if not isinstance(declaration['mappings'], list):
        raise ValueError('Evidence mappings must be an array')
    for mapping in declaration['mappings']:
        if not isinstance(mapping, dict):
            errors.append(dict(label='', error='Evidence mapping must be an object'))
            continue
        try:
            artifacts = set(mapping['artifacts'])
            if not artifacts or not artifacts <= expected:
                raise ValueError('Mapping contains missing or unknown artifact digests')
            receipt = evidence_file(base, mapping['build_receipt'])
            recorded = json.loads(receipt.read_bytes())['outputs']
            if not isinstance(recorded, dict) or not artifacts <= set(recorded.values()):
                raise ValueError('Build receipt must list the exact artifact digests in its outputs map')
            for key in ('sources', 'licenses'):
                if not mapping[key]:
                    raise ValueError(f'Missing {key}')
                for reference in mapping[key]:
                    evidence_file(base, reference)
            covered.update(artifacts)
            mappings.append(mapping)
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append(dict(label=mapping.get('label', ''), error=str(error)))
    report.update(mappings=mappings, evidence_errors=errors,
                  missing=[item for item in report['files'] if item['sha256'] not in covered],
                  evidence_complete=not errors and covered == expected)


def recorded_outputs(path, document):
    """Read digest declarations from output receipts, manifests and checksum lists."""
    if path.suffix == '.json':
        hashes = set()
        for key in ('outputs', 'files'):
            values = document.get(key)
            if not isinstance(values, dict):
                continue
            for checksum in values.values():
                if isinstance(checksum, dict):
                    checksum = checksum.get('sha256')
                if sha256(checksum):
                    hashes.add(checksum)
        return hashes
    hashes = set()
    for line in path.read_text().splitlines():
        fields = line.split(maxsplit=1)
        if len(fields) == 2 and sha256(fields[0]):
            hashes.add(fields[0])
    return hashes


def discover(report, roots, output):
    expected = {item['sha256'] for item in report['files']}
    covered = set()
    candidates = {}
    errors = []
    mappings = []
    seen = set()
    for root in roots:
        for directory, folders, filenames in os.walk(root):
            base = Path(directory)
            if base == output:
                folders.clear()
                continue
            folders[:] = sorted(name for name in folders if not (
                name.startswith(('.', 'core-target')) or name in ('target', '__pycache__', 'node_modules')))
            for name in sorted(filenames):
                path = base / name
                if not (path.suffix in ('.json', '.sha256') or name == 'SHA256SUMS'):
                    continue
                if path in seen or path.is_symlink():
                    continue
                seen.add(path)
                try:
                    if not path.is_file() or path.stat().st_size > METADATA_LIMIT:
                        continue
                    document = json.loads(path.read_bytes()) if path.suffix == '.json' else {}
                    hashes = recorded_outputs(path, document) & expected
                except (AttributeError, ValueError, TypeError, OSError):
                    continue
                if not hashes:
                    continue
                for checksum in hashes:
                    candidates.setdefault(checksum, []).append(str(path))
                if (not {'sources', 'licenses'} <= document.keys()
                        or not isinstance(document.get('outputs'), dict)):
                    continue
                artifacts = hashes & {value for value in document['outputs'].values() if sha256(value)}
                if not artifacts:
                    continue
                try:
                    for field in ('sources', 'licenses'):
                        references = document[field]
                        if not isinstance(references, list) or not references:
                            raise ValueError(f'Missing {field}')
                        for reference in references:
                            evidence_file(base, reference)
                except (ValueError, KeyError, TypeError, OSError) as error:
                    errors.append(dict(receipt=str(path), error=str(error)))
                    continue
                covered.update(artifacts)
                mappings.append(dict(build_receipt=str(path), build_receipt_sha256=digest(path),
                                     artifacts=sorted(artifacts), sources=document['sources'],
                                     licenses=document['licenses']))
    report.update(search_roots=[str(root) for root in roots], digest_matches=candidates,
                  mappings=mappings, discovery_errors=errors, evidence_errors=[],
                  missing=[item for item in report['files'] if item['sha256'] not in covered],
                  evidence_complete=covered == expected)


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as temporary:
        temp_path = Path(temporary.name)
        try:
            json.dump(value, temporary, indent=2)
            temporary.write('\n')
            temporary.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path, help='Directory containing the private candidate release assets')
    parser.add_argument('--output', type=Path, help='Report directory (default: graphics-audit inside the candidate directory)')
    parser.add_argument('--search-root', type=Path, action='append', default=[],
                        help='Also scan this directory for existing build records; may be repeated')
    parser.add_argument('--evidence', type=Path, help='Completed evidence JSON with paths relative to its directory')
    args = parser.parse_args()
    args.candidate = args.candidate.resolve()
    args.output = (args.output or args.candidate / 'graphics-audit').resolve()
    if args.output == args.candidate:
        parser.error('Use a separate report directory')
    roots = [args.candidate]
    prototype = Path(__file__).resolve().parents[2] / 'wsx-proto/artifacts/ubuntu-26.04.1'
    if prototype.is_dir():
        roots.append(prototype)
    for path in args.search_root:
        if not path.is_dir():
            parser.error(f'Evidence search path is not a directory: {path}')
        roots.append(path.resolve())
    try:
        report = inventory(args.candidate)
        args.output.mkdir(parents=True, exist_ok=True)
        discover(report, list(dict.fromkeys(roots)), args.output)
        if args.evidence:
            audit(report, args.evidence)
        elif report['missing']:
            template = args.output / 'evidence-template.json'
            if not template.exists():
                write_json(template, index_template(report))
        write_json(args.output / 'graphics-audit.json', report)
    except (ValueError, KeyError, TypeError, OSError, tarfile.TarError) as error:
        parser.exit(2, f'Graphics audit failed: {error}\n')
    print(f'{len(report["files"])} component paths verified. Report: {args.output / "graphics-audit.json"}')
    print(f'{len(report["missing"])} paths without verified evidence; {len(report["evidence_errors"])} invalid mappings.')
    print(f'{len(report["digest_matches"])} unique digests located in existing local records; '
          f'{len(report["discovery_errors"])} discovered receipts have invalid materials.')
    return 0 if report['evidence_complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
