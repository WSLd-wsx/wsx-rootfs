#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Package the audited desktop WSL archive for the WSX installer."""
import argparse
import bazzite_iso
import fedora_iso
import nixos_iso
import popos_iso
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

from contract import release_tag, validate
from debian_iso import metadata
from kali_iso import metadata as kali_metadata
from source_delivery import debian_source_links, desktop_graphics_packages, kali_source_links, ubuntu_source_links
from payload_contract import RELEASE_ASSET_LIMIT, archive_assets, asset_names, split_archive, validate_completion


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def bundle(args):
    iso_metadata = args.build / 'upstream-iso.json'
    iso = json.loads(iso_metadata.read_text()) if iso_metadata.is_file() else None
    upstream = iso['version'] if iso is not None else '26.04.1'
    live = args.bazzite or args.nixos or args.fedora or args.debian or args.kali or args.popos
    distro, stack, label = (('WSX-debian', 'debian-system', 'Debian') if args.debian
                            else ('WSX-ubuntu', 'ubuntu-system', 'Ubuntu'))
    if args.nixos:
        distro, stack, label = 'WSX-nixos', 'nixos-system', 'NixOS'
        if (not args.public or not args.run_id or not iso
                or iso != nixos_iso.metadata(upstream, iso['build'], iso['sha256'])):
            raise ValueError('Expected verified NixOS ISO metadata and public run ID')
    elif args.bazzite:
        distro, stack, label = 'WSX-bazzite', 'bazzite-system', 'Bazzite'
        if (not args.public or not args.run_id or not iso
                or iso != bazzite_iso.metadata(upstream, iso['build'], iso['sha256'], iso['deployment'])):
            raise ValueError('Expected verified Bazzite inputs and public run ID')
    elif args.fedora:
        distro, stack, label = 'WSX-fedora-workstation', 'fedora-system', 'Fedora-Workstation'
        if (not args.public or not args.run_id or not iso
                or iso != fedora_iso.metadata(upstream, iso['build'], iso['sha256'])):
            raise ValueError('Expected verified Fedora ISO metadata and public run ID')
    elif args.popos:
        distro, stack, label = 'WSX-popos', 'popos-system', 'PopOS'
        if (not args.public or not args.run_id or not iso
                or iso != popos_iso.metadata(upstream, iso['build'], iso['sha256'])):
            raise ValueError('Expected verified Pop!_OS ISO metadata and public run ID')
    elif args.kali:
        distro, stack, label = 'WSX-kali', 'kali-system', 'Kali'
        if (not args.public or not args.run_id or not iso
                or not re.fullmatch('[0-9a-f]{64}', iso.get('torrent_sha256', ''))
                or iso != dict(kali_metadata(upstream, iso['sha256']), torrent_sha256=iso['torrent_sha256'])):
            raise ValueError('Expected verified Kali Live metadata and public run ID')
    elif args.debian:
        if not args.public or not args.run_id or not iso or iso != metadata(upstream, iso['sha256']):
            raise ValueError('Expected verified Debian Live metadata and public run ID')
    elif not re.fullmatch(r'26\.(04|10)(?:\.(0|[1-9][0-9]*))?', upstream):
        raise ValueError('Invalid Ubuntu ISO image version')
    image = args.build / f'WSX-{label}-{upstream}-desktop.wsl'
    subprocess.run(['sha256sum', '--check', '--strict', 'SHA256SUMS'], cwd=args.build, check=True)
    inventory = args.build / 'installed-packages.tsv'
    packages = dict(line.split('\t') for line in inventory.read_text().splitlines())
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True,
                                     cwd=Path(__file__).resolve().parents[1]).strip()
    profile_path = './usr/lib/wsx/guest-profile.json'
    with tarfile.open(image, 'r:gz') as archive:
        profile_bytes = archive.extractfile(profile_path).read()
    profile = json.loads(profile_bytes)
    implementation = {'bazzite-system': 'plasma', 'popos-system': 'cosmic', 'kali-system': 'xfce'}.get(stack, 'mutter')
    if (profile.get('graphics_stack') != stack or profile.get('implementation') != implementation
            or profile.get('component_manifests') != {}):
        raise ValueError('The image requires the matching system graphics Guest integration')
    profile_digest = hashlib.sha256(profile_bytes).hexdigest()
    source = dict(build_commit=commit, wsl_archive_sha256=digest(image),
                  guest_profile_sha256=profile_digest, package_inventory_sha256=digest(inventory),
                  runtime_receipt_sha256=args.runtime_receipt_sha256)
    upstream_sha = '48d56724b5c8e60f24893e83e73bbb58c60b3ca22fba3da977075420acd54104'
    iso_digest = args.build / 'upstream-iso.sha256'
    if live:
        upstream_sha = iso_digest.read_text().strip()
        if upstream_sha != iso['sha256']:
            raise ValueError('Live ISO digest mismatch')
        source.update(upstream_desktop_iso_sha256=upstream_sha, install_source='live/filesystem.squashfs',
                      upstream_desktop_iso=iso['url'])
    elif iso_digest.is_file():
        upstream_sha = iso_digest.read_text().strip()
        if not re.fullmatch(r'[0-9a-f]{64}', upstream_sha):
            raise ValueError('Invalid upstream ISO SHA-256')
        install_source = args.build / 'iso-install-source.txt'
        layer = install_source.read_text().strip() if install_source.is_file() else 'minimal.squashfs'
        if layer not in ('minimal.squashfs', 'minimal.standard.squashfs'):
            raise ValueError('Unknown Ubuntu ISO installation source')
        source.update(upstream_desktop_iso_sha256=upstream_sha, install_source=layer)
    if args.popos:
        source.update(iso_build=iso['build'], install_source=(args.build / 'iso-install-source.txt').read_text().strip())
    if args.nixos:
        source.update(iso_build=iso['build'], install_source='nix-store.squashfs', wsl_revision=iso['wsl'])
    if args.bazzite:
        source.update(iso_build=iso['build'], install_source=bazzite_iso.SOURCE,
                      deployment_sha256=iso['deployment'])
    if args.fedora:
        source.update(iso_build=iso['build'], install_source='LiveOS/squashfs.img')
    if args.kali:
        source.update(torrent_sha256=iso['torrent_sha256'])
    if not live and iso is not None:
        series = '.'.join(upstream.split('.')[:2])
        filenames = {f'ubuntu-{upstream}-desktop-amd64.iso', f'ubuntu-{upstream.removesuffix(".0")}-desktop-amd64.iso'}
        if (not iso_digest.is_file() or iso['sha256'] != upstream_sha or iso['filename'] not in filenames
                or iso['url'] != f'https://releases.ubuntu.com/{series}/{iso["filename"]}'):
            raise ValueError('Ubuntu ISO metadata differs from the verified image')
        source['upstream_desktop_iso'] = iso['url']
    snap_seed = args.build / 'snap-seed.sha256'
    if snap_seed.is_file():
        source['iso_snap_seed_inventory_sha256'] = digest(snap_seed)
    if args.run_id:
        archive_format = 'tar.xz'
        prefix = (args.kali_week or datetime.now(timezone.utc).strftime('%G-W%V')) if args.kali else upstream
        version = f'{prefix}-{args.run_id}'
        compression = ['xz', '-9', '-T4', '--stdout']
        decompression = ['xz', '-dc']
        source.update(run_id=args.run_id, compression={'codec': 'xz', 'level': 9, 'threads': 4})
    else:
        archive_format = 'tar.zst'
        version = upstream if iso_digest.is_file() else f'{upstream}-r{args.revision}'
        compression = ['zstd', '-q', '-T2', f'-{args.compression_level}']
        decompression = ['zstd', '-q', '-dc']
    if not args.run_id and args.compression_level == 22:
        compression += ['--ultra', '--long=26']
        source['compression'] = {'level': 22, 'threads': 2, 'window_log': 26}
    identity = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
    source['build_identity'] = identity
    tag = release_tag({'distribution_id': distro, 'image_version': version})
    args.output.mkdir()
    target = args.output / f'{tag}-x86_64.rootfs.{archive_format}'
    size = 0
    tar_digest = hashlib.sha256()
    verify_stream = args.run_id or args.compression_level == 22
    with gzip.open(image, 'rb') as decoded, target.open('xb') as encoded:
        with subprocess.Popen(compression, stdin=subprocess.PIPE, stdout=encoded) as compressor:
            for chunk in iter(lambda: decoded.read(8 * 1024 * 1024), b''):
                compressor.stdin.write(chunk)
                size += len(chunk)
                if verify_stream:
                    tar_digest.update(chunk)
            compressor.stdin.close()
            if compressor.wait():
                raise RuntimeError('Could not compress the desktop WSL archive')
    if verify_stream:
        with subprocess.Popen([*decompression, '--', str(target)],
                              stdout=subprocess.PIPE) as decoder:
            decoded_digest = hashlib.file_digest(decoder.stdout, 'sha256')
            if decoder.wait() or decoded_digest.digest() != tar_digest.digest():
                raise ValueError('Compressed rootfs differs from the verified tar stream')
    validation = dict(build='passed', offline='passed', wsl_boot='not_run',
                      gpu_first_frame='not_run', desktop='not_run', stability='not_run')
    manifest = dict(
        schema_version=1, distribution_id=distro, image_version=version, upstream_release=upstream,
        upstream_image_sha256=upstream_sha,
        wsx_revision=args.revision, architecture='x86_64', archive_format=archive_format,
        asset_name=target.name, sha256=digest(target), compressed_size=target.stat().st_size,
        unpacked_size=size, installation_space_required=size * 3 + target.stat().st_size + 1024**3,
        build_commit=commit, build_identity=identity, guest_interface_abi=1, minimum_wsx_core_version='0.2.1',
        validation=validation,
        **({"graphics_stack": stack} if args.public else {"local_ubuntu_system_graphics": True}),
        graphics_components=[
            dict(name=name, version=packages[name + ':amd64'] if name + ':amd64' in packages else packages[name],
                 inputs_sha256=source['package_inventory_sha256'])
            for name in desktop_graphics_packages(distro, packages)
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
    if args.run_id and manifest['compressed_size'] >= RELEASE_ASSET_LIMIT:
        manifest['archive_parts'] = split_archive(target)
    validate(manifest)
    write(args.output / 'manifest.json', manifest)
    sources = dict(build_inputs=source, rootfs_packages=packages)
    if args.public:
        if args.nixos:
            sources['source_links'] = nixos_iso.source_links(commit, iso)
        elif args.bazzite:
            sources['source_links'] = bazzite_iso.source_links(commit, iso)
        elif args.fedora:
            sources['source_links'] = fedora_iso.source_links(commit)
        elif args.popos:
            sources['source_links'] = popos_iso.source_links(commit)
        elif args.kali:
            sources['source_links'] = kali_source_links(commit)
        elif args.debian:
            sources['source_links'] = debian_source_links(commit)
        else:
            sources['source_links'] = ubuntu_source_links(commit, upstream)
    write(args.output / 'sources.json', sources)
    write(args.output / 'validation.json', validation)
    assets = archive_assets(manifest)
    for name in asset_names(manifest):
        if name not in assets and name != 'SHA256SUMS':
            path = args.output / name
            assets[name] = dict(size=path.stat().st_size, sha256=digest(path))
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
    live = parser.add_mutually_exclusive_group()
    live.add_argument('--nixos', action='store_true', help='Bundle a NixOS graphical image')
    live.add_argument('--bazzite', action='store_true', help='Bundle a Bazzite KDE deployment')
    live.add_argument('--fedora', action='store_true', help='Bundle a Fedora Workstation Live build')
    live.add_argument('--popos', action='store_true', help='Bundle a Pop!_OS COSMIC build')
    parser.add_argument('--kali-week', help='UTC ISO week pinned at workflow start')
    live.add_argument('--kali', action='store_true', help='Bundle a Kali Live build')
    live.add_argument('--debian', action='store_true', help='Bundle a Debian GNOME Live build')
    parser.add_argument('--public', action='store_true', help='Build a public release payload')
    parser.add_argument('--run-id', type=int, help='Publish an xz build under this GitHub Actions run ID')
    parser.add_argument('--compression-level', type=int, choices=(3, 19, 22), default=3)
    args = parser.parse_args()
    if args.kali_week is not None and (not args.kali or not re.fullmatch(r'20[0-9]{2}-W[0-9]{2}', args.kali_week)):
        parser.error('Expected a Kali ISO week')
    if args.revision < 1:
        parser.error('revision must be positive')
    if args.run_id is not None and args.run_id < 1:
        parser.error('run ID must be positive')
    if not re.fullmatch(r'[0-9a-f]{64}', args.runtime_receipt_sha256):
        parser.error('runtime receipt must be a lowercase SHA-256 digest')
    bundle(args)
