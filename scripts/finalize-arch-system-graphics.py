#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Package an offline-validated Omarchy or CachyOS system graphics rootfs."""
import argparse
import json
from pathlib import Path
import shutil

import jsonschema

from archive import pack
from archive_policy import fingerprint
from component_materials import sha
from contract import ARCH_GRAPHICS_PACKAGES, identity, parse_install, validate
from desktop_contract import declaration, runtime_pin
from payload_contract import RELEASE_ASSET_LIMIT, asset_names, verify_archive
from source_delivery import arch_source_links, check_public_source_delivery

ROOT = Path(__file__).resolve().parents[1]


def split_archive(archive, limit=RELEASE_ASSET_LIMIT - 1):
    parts = []
    with archive.open('rb') as source:
        remaining = archive.stat().st_size
        while remaining:
            size = min(remaining, limit)
            part = archive.with_name(f'{archive.name}.part{len(parts) + 1:02}')
            with part.open('xb') as target:
                left = size
                while left:
                    block = source.read(min(left, 1024**2))
                    if not block:
                        raise ValueError('Archive ended while splitting')
                    target.write(block)
                    left -= len(block)
            parts.append({'size': size, 'sha256': sha(part)})
            remaining -= size
    archive.unlink()
    return parts


def finalize(work):
    build = json.loads((work/'build.json').read_text())
    inputs = build['inputs']
    distro, version = parse_install(build['tag'])
    if (distro not in ARCH_GRAPHICS_PACKAGES or version is None or inputs['distribution_id'] != distro
            or inputs.get('graphics_stack') != 'arch-system' or identity(inputs) != build['build_identity']):
        raise ValueError('Invalid Arch system graphics build inputs')
    validation = json.loads((work/'validation.json').read_text())
    if validation['build'] != 'passed' or validation['offline'] != 'passed':
        raise ValueError('Offline checks did not pass')
    package_check = (work/'stock-graphics-package-check.txt').read_text()
    rootfs = work/'rootfs'
    desktop = declaration(rootfs, system_graphics=True)
    offline = json.loads((work/'offline-details.json').read_text())
    profile = json.loads((rootfs/'usr/lib/wsx/guest-profile.json').read_text())
    implementation = 'hyprland' if distro == 'WSX-omarchy' else 'plasma'
    if profile['implementation'] != implementation:
        raise ValueError('Guest implementation differs from the distribution')
    packages = dict(line.split(' ', 1) for line in (work/'rootfs-packages.txt').read_text().splitlines())
    package_identity = identity(packages)
    graphics = [dict(name=name, version=packages[name], inputs_sha256=package_identity)
                for name in ARCH_GRAPHICS_PACKAGES[distro]]
    upstream = inputs.get('upstream_commit', inputs.get('installer_commit'))
    payload = work/'payload'
    payload.mkdir()
    iso_digest = inputs.get('upstream_image_sha256')
    codec = 'xz' if inputs.get('run_id') else 'zstd'
    name = build['tag'] + '-x86_64.rootfs.tar.' + codec
    compression = pack(rootfs, payload/name, level=6 if codec == 'xz' else 15, threads=4 if codec == 'xz' else 2, codec=codec, policy={'mode': 'full', 'recipe_fingerprint': fingerprint(build)})
    size = compression['compressed_size']
    unpacked = compression['logical_size']
    manifest = dict(
        schema_version=1, distribution_id=distro, image_version=version,
        upstream_release=version.split('-', 1)[0], upstream_commit=upstream,
        wsx_revision=inputs['wsx_revision'], architecture='x86_64', archive_format=f'tar.{codec}',
        asset_name=name, sha256=sha(payload/name), compressed_size=size, unpacked_size=unpacked,
        installation_space_required=unpacked*3+size+1024**3,
        build_commit=build['build_commit'], build_identity=build['build_identity'], guest_interface_abi=1,
        minimum_wsx_core_version=runtime_pin()[0]['minimum_wsx_core_version'],
        graphics_stack='arch-system', graphics_components=graphics, desktop_compatibility=desktop,
        kernel_requirements=dict(selection_owner='wsx-core', opaque_producer_abi=1, opaque_consumer_abi=2,
                                 drm_embedded_bases_at_allocation_start=True,
                                 exact_kernel_release_and_symbol_crcs_required=True,
                                 rejected_module_sha256=[]),
        validation=validation,
    )
    if iso_digest:
        manifest['upstream_image_sha256'] = iso_digest
    if size >= RELEASE_ASSET_LIMIT:
        if not iso_digest:
            raise ValueError('Archive exceeds GitHub asset limit')
        manifest['archive_parts'] = split_archive(payload/name)
        verify_archive(payload, manifest)
    if distro == 'WSX-cachyos-plasma':
        manifest['cpu_requirements'] = {'architecture_level': 'x86-64-v3'}
    validate(manifest)
    jsonschema.validate(manifest, json.loads((ROOT/'schema/manifest-v1.schema.json').read_text()))
    sources = dict(
        build_inputs=build, rootfs_packages=packages, desktop_compatibility=desktop,
        builder=json.loads((ROOT/'components/builder.json').read_text()),
        build_packages=(work/'build-packages.txt').read_text().splitlines(),
        rootfs_repositories=(work/'rootfs-repositories.conf').read_text(),
        repository_package_versions=(work/'repository-packages.txt').read_text().splitlines(),
        stock_graphics_package_check=package_check, offline_checks=offline, compression=compression,
        source_links=arch_source_links(distro, build['build_commit'], upstream),
    )
    (payload/'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n')
    (payload/'sources.json').write_text(json.dumps(sources, indent=2)+'\n')
    check_public_source_delivery(payload, sources)
    shutil.copyfile(work/'validation.json', payload/'validation.json')
    (payload/'SHA256SUMS').write_text(''.join(
        f'{sha(payload/asset)}  {asset}\n' for asset in asset_names(manifest) if asset != 'SHA256SUMS'))
    print(json.dumps({'asset': name, 'sha256': manifest['sha256']}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path)
    finalize(parser.parse_args().work.resolve(strict=True))
