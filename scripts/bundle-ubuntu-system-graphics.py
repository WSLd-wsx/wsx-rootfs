#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Package the audited Ubuntu WSL archive for the WSX installer."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

from contract import release_tag, validate
from source_delivery import ubuntu_source_links
from payload_contract import asset_names, validate_completion


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def bundle(args):
    image = args.build / 'WSX-Ubuntu-26.04.1-desktop.wsl'
    subprocess.run(['sha256sum', '--check', '--strict', 'SHA256SUMS'], cwd=args.build, check=True)
    inventory = args.build / 'installed-packages.tsv'
    packages = dict(line.split('\t') for line in inventory.read_text().splitlines())
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True,
                                     cwd=Path(__file__).resolve().parents[1]).strip()
    profile_path = './usr/lib/wsx/guest-profile.json'
    with tarfile.open(image, 'r:gz') as archive:
        profile_bytes = archive.extractfile(profile_path).read()
    profile = json.loads(profile_bytes)
    if (profile.get('graphics_stack') != 'ubuntu-system' or profile.get('implementation') != 'mutter'
            or profile.get('component_manifests') != {}):
        raise ValueError('The image requires the Ubuntu system graphics Guest integration')
    profile_digest = hashlib.sha256(profile_bytes).hexdigest()
    source = dict(build_commit=commit, wsl_archive_sha256=digest(image),
                  guest_profile_sha256=profile_digest, package_inventory_sha256=digest(inventory),
                  runtime_receipt_sha256=args.runtime_receipt_sha256)
    upstream_sha = '48d56724b5c8e60f24893e83e73bbb58c60b3ca22fba3da977075420acd54104'
    iso_digest = args.build / 'upstream-iso.sha256'
    if iso_digest.is_file():
        upstream_sha = iso_digest.read_text().strip()
        if not re.fullmatch(r'[0-9a-f]{64}', upstream_sha):
            raise ValueError('Invalid upstream ISO SHA-256')
        install_source = args.build / 'iso-install-source.txt'
        layer = install_source.read_text().strip() if install_source.is_file() else 'minimal.squashfs'
        if layer not in ('minimal.squashfs', 'minimal.standard.squashfs'):
            raise ValueError('Unknown Ubuntu ISO installation source')
        source.update(upstream_desktop_iso_sha256=upstream_sha, install_source=layer)
    compression = ['zstd', '-q', '-T2', f'-{args.compression_level}']
    if args.compression_level == 22:
        compression += ['--ultra', '--long=26']
        source['compression'] = {'level': 22, 'threads': 2, 'window_log': 26}
    identity = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
    source['build_identity'] = identity
    version = '26.04.1' if iso_digest.is_file() else f'26.04.1-r{args.revision}'
    tag = release_tag({'distribution_id': 'WSX-ubuntu', 'image_version': version})
    args.output.mkdir()
    target = args.output / f'{tag}-x86_64.rootfs.tar.zst'
    size = 0
    tar_digest = hashlib.sha256()
    with gzip.open(image, 'rb') as decoded, target.open('xb') as encoded:
        with subprocess.Popen(compression, stdin=subprocess.PIPE, stdout=encoded) as compressor:
            for chunk in iter(lambda: decoded.read(8 * 1024 * 1024), b''):
                compressor.stdin.write(chunk)
                size += len(chunk)
                if args.compression_level == 22:
                    tar_digest.update(chunk)
            compressor.stdin.close()
            if compressor.wait():
                raise RuntimeError('Could not compress the Ubuntu WSL archive')
    if args.compression_level == 22:
        with subprocess.Popen(['zstd', '-q', '-dc', '--', str(target)],
                              stdout=subprocess.PIPE) as decoder:
            decoded_digest = hashlib.file_digest(decoder.stdout, 'sha256')
            if decoder.wait() or decoded_digest.digest() != tar_digest.digest():
                raise ValueError('Compressed rootfs differs from the verified tar stream')
    validation = dict(build='passed', offline='passed', wsl_boot='not_run',
                      gpu_first_frame='not_run', desktop='not_run', stability='not_run')
    manifest = dict(
        schema_version=1, distribution_id='WSX-ubuntu', image_version=version, upstream_release='26.04.1',
        upstream_image_sha256=upstream_sha,
        wsx_revision=args.revision, architecture='x86_64', archive_format='tar.zst',
        asset_name=target.name, sha256=digest(target), compressed_size=target.stat().st_size,
        unpacked_size=size, installation_space_required=size * 3 + target.stat().st_size + 1024**3,
        build_commit=commit, build_identity=identity, guest_interface_abi=1, minimum_wsx_core_version='0.2.1',
        validation=validation,
        **({"graphics_stack": "ubuntu-system"} if args.public else {"local_ubuntu_system_graphics": True}),
        graphics_components=[
            dict(name=name, version=packages[name + ':amd64'] if name + ':amd64' in packages else packages[name],
                 inputs_sha256=source['package_inventory_sha256'])
            for name in ('gnome-shell', 'libmutter-18-0', 'mesa-vulkan-drivers', 'xwayland')
        ],
        kernel_requirements=dict(selection_owner='wsx-core', opaque_producer_abi=1, opaque_consumer_abi=2,
                                 drm_embedded_bases_at_allocation_start=True,
                                 exact_kernel_release_and_symbol_crcs_required=True, rejected_module_sha256=[]),
        desktop_compatibility=dict(
            schema_version=1, lifecycle_abi=1, display_abi=1, sharing_path='opaque-v1',
            producer_abi=1, consumer_abi=2, retirement='guest-stop-v1',
            runtime_receipt_sha256=source['runtime_receipt_sha256'], guest_profile_sha256=profile_digest,
            guest_protocol_major=1, guest_protocol_minor=0, guest_bootstrap_major=2,
            required_capabilities=['account.status', 'desktop.preflight', 'session.status', 'session.stop',
                                   'display.query', 'display.apply', 'lifecycle.cli-v1',
                                   'graphics.linear-only-v1']),
    )
    validate(manifest)
    write(args.output / 'manifest.json', manifest)
    sources = dict(build_inputs=source, rootfs_packages=packages)
    if args.public:
        sources['source_links'] = ubuntu_source_links(commit)
    write(args.output / 'sources.json', sources)
    write(args.output / 'validation.json', validation)
    assets = {}
    for name in asset_names(manifest):
        if name != 'SHA256SUMS':
            path = args.output / name
            assets[name] = dict(size=path.stat().st_size,
                                sha256=manifest['sha256'] if path == target else digest(path))
    sums = args.output / 'SHA256SUMS'
    sums.write_text(''.join(f"{entry['sha256']}  {name}\n" for name, entry in assets.items()))
    assets[sums.name] = dict(size=sums.stat().st_size, sha256=digest(sums))
    completion = dict(schema_version=1, build_identity=identity, assets=assets)
    validate_completion(manifest, completion)
    write(args.output / 'completion.json', completion)
    print(f"{tag} {digest(args.output / 'manifest.json')}")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('revision', type=int)
    parser.add_argument('runtime_receipt_sha256', help='runtime contract digest from the paired Host')
    parser.add_argument('--public', action='store_true', help='Build a public release payload')
    parser.add_argument('--compression-level', type=int, choices=(3, 19, 22), default=3)
    args = parser.parse_args()
    if args.revision < 1:
        parser.error('revision must be positive')
    if not re.fullmatch(r'[0-9a-f]{64}', args.runtime_receipt_sha256):
        parser.error('runtime receipt must be a lowercase SHA-256 digest')
    bundle(args)
