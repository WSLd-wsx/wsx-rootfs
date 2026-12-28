"""Versioned release contract and a conservative client-side resolution example."""
from datetime import date
import bazzite_iso
import hashlib
import json
import re
from popos_iso import VERSION as POPOS_VERSION
from debian_iso import VERSION as DEBIAN_VERSION
import kali_iso
from payload_contract import asset_names

DISTRIBUTIONS = ('WSX-omarchy', 'WSX-cachyos-plasma', 'WSX-ubuntu', 'WSX-debian', 'WSX-kali', 'WSX-popos', 'WSX-fedora-workstation', 'WSX-fedora-kde', 'WSX-bazzite', 'WSX-nixos')
ARCH_GRAPHICS_PACKAGES = {
    'WSX-omarchy': ('hyprland', 'aquamarine', 'mesa', 'vulkan-virtio', 'xorg-xwayland'),
    'WSX-cachyos-plasma': ('kwin', 'plasma-workspace', 'mesa', 'vulkan-virtio', 'xorg-xwayland'),
}
NUMBER = r'(0|[1-9][0-9]*)'
SEMVER = rf'{NUMBER}\.{NUMBER}\.{NUMBER}'
IMAGE_SUFFIX = rf'(?:\.{NUMBER})?(?:-r?([1-9][0-9]*))?\Z'
IMAGE = re.compile(rf'{NUMBER}\.{NUMBER}{IMAGE_SUFFIX}')
UBUNTU_IMAGE = re.compile(rf'([1-9][0-9])\.(04|10){IMAGE_SUFFIX}')
CACHYOS_ISO_IMAGE = re.compile(r'([1-9][0-9])([0-9]{2})([0-9]{2})(?:-([1-9][0-9]*))?\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')


def cachyos_iso(distro, version):
    return distro == 'WSX-cachyos-plasma' and CACHYOS_ISO_IMAGE.fullmatch(version) is not None


def image_order(value, distro=None):
    if distro == 'WSX-bazzite':
        version, separator, run = value.partition('-')
        if separator and not re.fullmatch('[1-9][0-9]*', run):
            raise ValueError('Invalid Bazzite run ID')
        return *bazzite_iso.version_order(version), 0, int(run or 0)
    if distro == 'WSX-nixos':
        match = re.fullmatch(r'([1-9][0-9])[.](05|11)(?:-([1-9][0-9]*))?', value)
        if not match:
            raise ValueError('Expected stable NixOS version with optional run ID')
        return int(match[1]), int(match[2]), 0, int(match[3] or 0)
    if distro in ('WSX-fedora-workstation', 'WSX-fedora-kde'):
        match = re.fullmatch(r'([1-9][0-9]*)(?:-([1-9][0-9]*))?', value)
        if not match:
            raise ValueError('Expected Fedora release with optional run ID')
        return int(match[1]), 0, 0, int(match[2] or 0)
    if distro == 'WSX-kali':
        return kali_iso.image_order(value)
    if cachyos_iso(distro, value):
        year, month, day, run = (int(part or 0) for part in CACHYOS_ISO_IMAGE.fullmatch(value).groups())
        day_of_release = date(year + 2000, month, day)
        return day_of_release.year, day_of_release.month, day_of_release.day, run
    if distro == 'WSX-debian' and not re.fullmatch(rf'{DEBIAN_VERSION}(?:-[1-9][0-9]*)?', value):
        raise ValueError('Expected Debian point release with optional run ID')
    if distro == 'WSX-popos' and not re.fullmatch(rf'{POPOS_VERSION}(?:-[1-9][0-9]*)?', value):
        raise ValueError('Expected Pop!_OS release with optional run ID')
    pattern = UBUNTU_IMAGE if distro in ('WSX-ubuntu', 'WSX-popos') else IMAGE
    match = pattern.fullmatch(value)
    if not match:
        raise ValueError('Unsupported image version: ' + value)
    return tuple(int(part or 0) for part in match.groups())


def omarchy_package_image(manifest):
    return (manifest['distribution_id'] == 'WSX-omarchy' and arch_system_graphics(manifest)
            and manifest.get('archive_format') == 'tar.zst' and 'upstream_image_sha256' not in manifest)


def release_tag(manifest):
    distro, version = manifest['distribution_id'], manifest['image_version']
    if distro == 'WSX-fedora-kde':
        return f'WSX-Fedora-KDE-{version}'
    if distro == 'WSX-fedora-workstation':
        return f'WSX-Fedora-Workstation-{version}'
    if distro == 'WSX-kali':
        return f'WSX-Kali-{version}'
    if cachyos_iso(distro, version):
        return f'WSX-CachyOS-{version}'
    if '-r' not in version:
        distro = {'WSX-bazzite': 'WSX-Bazzite', 'WSX-nixos': 'WSX-NixOS', 'WSX-popos': 'WSX-PopOS', 'WSX-debian': 'WSX-Debian', 'WSX-ubuntu': 'WSX-Ubuntu', 'WSX-omarchy': 'WSX-Omarchy'}.get(distro, distro)
    return f'{distro}-{version}'


def parse_install(value):
    if value.startswith('WSX-Bazzite-'):
        value = 'WSX-bazzite-' + value.removeprefix('WSX-Bazzite-')
    if value.startswith('WSX-CachyOS-'):
        version = value.removeprefix('WSX-CachyOS-')
        if cachyos_iso('WSX-cachyos-plasma', version):
            image_order(version, 'WSX-cachyos-plasma')
            return 'WSX-cachyos-plasma', version
        raise ValueError('Unsupported CachyOS ISO release tag')
    if value.startswith('WSX-NixOS-'):
        value = 'WSX-nixos-' + value.removeprefix('WSX-NixOS-')
    if value.startswith('WSX-Fedora-KDE-'):
        value = 'WSX-fedora-kde-' + value.removeprefix('WSX-Fedora-KDE-')
    if value.startswith('WSX-Fedora-Workstation-'):
        value = 'WSX-fedora-workstation-' + value.removeprefix('WSX-Fedora-Workstation-')
    if value.startswith('WSX-Kali-'):
        value = 'WSX-kali-' + value.removeprefix('WSX-Kali-')
    if value.startswith('WSX-PopOS-'):
        value = 'WSX-popos-' + value.removeprefix('WSX-PopOS-')
    if value.startswith('WSX-Debian-'):
        value = 'WSX-debian-' + value.removeprefix('WSX-Debian-')
    if value.startswith('WSX-Ubuntu-'):
        value = 'WSX-ubuntu-' + value.removeprefix('WSX-Ubuntu-')
    if value.startswith('WSX-Omarchy-'):
        value = 'WSX-omarchy-' + value.removeprefix('WSX-Omarchy-')
    for distro in sorted(DISTRIBUTIONS, key=len, reverse=True):
        if value == distro:
            return distro, None
        if value.startswith(distro + '-'):
            suffix = value[len(distro) + 1:]
            image_order(suffix, distro)
            return distro, suffix
    raise ValueError('Unknown distribution ID')


def identity(inputs):
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, separators=(',', ':'),
                                     ensure_ascii=True).encode()).hexdigest()


def desktop_system_graphics(manifest):
    return ((manifest.get('distribution_id'), manifest.get('graphics_stack')) in
            (('WSX-bazzite', 'bazzite-system'), ('WSX-nixos', 'nixos-system'), ('WSX-fedora-workstation', 'fedora-system'),
             ('WSX-fedora-kde', 'fedora-system'),
             ('WSX-ubuntu', 'ubuntu-system'), ('WSX-debian', 'debian-system'),
             ('WSX-kali', 'kali-system'), ('WSX-popos', 'popos-system'))
            and 'source_delivery_schema' not in manifest
            and manifest.get('desktop_compatibility', {}).get('guest_bootstrap_major') == 2
            and 'graphics.linear-only-v1' in manifest['desktop_compatibility'].get('required_capabilities', []))


def arch_system_graphics(manifest):
    desktop = manifest.get('desktop_compatibility', {})
    return (manifest.get('distribution_id') in ARCH_GRAPHICS_PACKAGES
            and manifest.get('graphics_stack') == 'arch-system'
            and 'source_delivery_schema' not in manifest
            and desktop.get('guest_bootstrap_major') == 2)


def system_graphics(manifest):
    return desktop_system_graphics(manifest) or arch_system_graphics(manifest)


def validate(manifest):
    asset_names(manifest)  # Reject unknown source-delivery versions.
    if type(manifest['schema_version']) is not int or manifest['schema_version'] != 1:
        raise ValueError('Unsupported schema')
    distro = manifest['distribution_id']
    if distro not in DISTRIBUTIONS:
        raise ValueError('Unknown distribution')
    image = manifest['image_version']
    order = image_order(image, distro)
    if (type(manifest['wsx_revision']) is not int or manifest['wsx_revision'] < 1
            or ('-r' in image and manifest['wsx_revision'] != order[3])):
        raise ValueError('Revision mismatch')
    upstream, _, suffix = image.partition('-')
    if distro == 'WSX-kali':
        if (not re.fullmatch(kali_iso.VERSION, manifest['upstream_release'])
                or ('.' in upstream and upstream != manifest['upstream_release'])):
            raise ValueError('Invalid Kali upstream release')
    elif manifest['upstream_release'].removeprefix('v') != upstream:
        raise ValueError('Upstream version mismatch')
    archive_format = manifest['archive_format']
    formats = ('tar.zst',) if suffix.startswith('r') else ('tar.zst', 'tar.xz')
    if manifest['architecture'] != 'x86_64' or archive_format not in formats:
        raise ValueError('Unsupported architecture/archive')
    if manifest['asset_name'] != release_tag(manifest) + '-x86_64.rootfs.' + manifest['archive_format']:
        raise ValueError('Asset name mismatch')
    for key in ('sha256', 'build_identity'):
        if not HEX.fullmatch(manifest[key]):
            raise ValueError('Invalid digest: ' + key)
    # Promotion strips the run suffix for supported distributions but preserves the original
    # revision, which source delivery checks against the build inputs.
    if distro in ('WSX-debian', 'WSX-kali', 'WSX-popos', 'WSX-fedora-workstation', 'WSX-fedora-kde', 'WSX-bazzite', 'WSX-nixos'):
        if archive_format != 'tar.xz' or not desktop_system_graphics(manifest):
            raise ValueError('Invalid desktop Live image contract')
        if order[3] and manifest['wsx_revision'] != order[3]:
            raise ValueError('Revision mismatch')
    iso = distro in ('WSX-debian', 'WSX-kali', 'WSX-popos', 'WSX-fedora-workstation', 'WSX-fedora-kde', 'WSX-bazzite', 'WSX-nixos') or cachyos_iso(distro, image)
    if distro == 'WSX-ubuntu' or iso or (distro == 'WSX-omarchy' and '-r' not in image and not omarchy_package_image(manifest)):
        if not HEX.fullmatch(manifest.get('upstream_image_sha256', '')):
            raise ValueError('Missing or invalid upstream image digest')
    for key in (('build_commit',) if distro == 'WSX-ubuntu' or iso else ('build_commit', 'upstream_commit')):
        if not re.fullmatch(r'[0-9a-f]{40}', manifest[key]):
            raise ValueError('Invalid commit: ' + key)
    for key in ('compressed_size', 'unpacked_size', 'installation_space_required'):
        if type(manifest[key]) is not int or manifest[key] <= 0:
            raise ValueError('Invalid size: ' + key)
    if manifest['installation_space_required'] < manifest['unpacked_size']:
        raise ValueError('Insufficient installation estimate')
    if not isinstance(manifest['graphics_components'], list) or not manifest['graphics_components']:
        raise ValueError('Missing graphics closure')
    for component in manifest['graphics_components']:
        if not component['name'] or not component['version'] or not HEX.fullmatch(component['inputs_sha256']):
            raise ValueError('Incomplete graphics component')
    if manifest.get('graphics_stack') == 'arch-system':
        if (not arch_system_graphics(manifest)
                or tuple(row['name'] for row in manifest['graphics_components']) != ARCH_GRAPHICS_PACKAGES[distro]
                or manifest['minimum_wsx_core_version'] is None):
            raise ValueError('Invalid Arch system graphics contract')
    cpu = manifest.get('cpu_requirements')
    if distro == 'WSX-cachyos-plasma' and cpu != {'architecture_level': 'x86-64-v3'}:
        raise ValueError('Missing or unsupported CPU requirements')
    if cpu is not None and cpu != {'architecture_level': 'x86-64-v3'}:
        raise ValueError('Unsupported CPU requirements')
    if not isinstance(manifest['kernel_requirements'], dict) or not manifest['kernel_requirements']:
        raise ValueError('Missing kernel contract')
    if manifest['guest_interface_abi'] is not None and (type(manifest['guest_interface_abi']) is not int or manifest['guest_interface_abi'] < 1):
        raise ValueError('Invalid Guest ABI')
    minimum = manifest['minimum_wsx_core_version']
    if minimum is not None and not re.fullmatch(SEMVER, minimum):
        raise ValueError('Invalid minimum core version')
    statuses = manifest['validation']
    for stage in ('build', 'offline'):
        if statuses[stage] not in ('passed', 'failed', 'not_run'):
            raise ValueError('Invalid validation status')
    # Older immutable candidates may include build-time placeholders.
    for stage in ('wsl_boot', 'gpu_first_frame', 'desktop', 'stability'):
        if stage in statuses and statuses[stage] not in ('passed', 'failed', 'not_run'):
            raise ValueError('Invalid validation status')
    if statuses['build'] != 'passed' or statuses['offline'] != 'passed':
        raise ValueError('Candidate has not passed basic validation')
    return manifest


def resolve(request, releases, compatible):
    """Caller supplies fetched and asset-verified manifests, never anonymous Drafts."""
    distro, requested = parse_install(request)
    candidates = []
    for release in releases:
        if release.get('draft', True) or release.get('prerelease', True):
            continue
        manifest = release.get('manifest', {})
        if manifest.get('distribution_id') != distro:
            continue
        if requested and manifest.get('image_version') != requested:
            continue
        try:
            validate(manifest)
        except (KeyError, TypeError, ValueError):
            continue
        if release.get('tag_name') != release_tag(manifest):
            continue
        if release.get('assets_verified') is not True:
            continue
        if manifest['guest_interface_abi'] is None or manifest['minimum_wsx_core_version'] is None:
            continue
        if compatible(manifest):
            candidates.append(manifest)
    if not candidates:
        raise ValueError('Requested image is missing, incomplete, unverified or incompatible')
    return max(candidates, key=lambda m: image_order(m['image_version'], distro))
