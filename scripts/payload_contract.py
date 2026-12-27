"""Versioned asset names shared by build preflight, finalizers and publication."""
import hashlib
import re

RELEASE_ASSET_LIMIT = 2**31
MAX_ARCHIVE_PARTS = 16

SOURCE_ASSETS = ('component-sources.tar', 'component-materials.json', 'component-source.json')
SHARED_SOURCE_ASSETS = ('image-recipe.tar.gz', 'graphics-sources.json', 'component-source.json')


def split_archive(path, limit=RELEASE_ASSET_LIMIT - 1):
    size = path.stat().st_size
    count = (size + limit - 1) // limit
    if not 2 <= count <= MAX_ARCHIVE_PARTS:
        raise ValueError('Unsupported split archive size')
    parts = []
    with path.open('rb') as source:
        for index in range(1, count + 1):
            remaining = length = min(size, limit)
            digest = hashlib.sha256()
            with path.with_name(f'{path.name}.part{index:02}').open('xb') as target:
                while remaining:
                    block = source.read(min(remaining, 1024**2))
                    if not block:
                        raise ValueError('Archive ended while splitting')
                    target.write(block)
                    digest.update(block)
                    remaining -= len(block)
            parts.append({'size': length, 'sha256': digest.hexdigest()})
            size -= length
    path.unlink()
    return parts


def source_asset_names(manifest):
    if 'source_delivery_schema' not in manifest:
        return ()
    version = manifest['source_delivery_schema']
    if type(version) is not int or version not in (1, 2):
        raise ValueError('Unsupported source delivery schema')
    return SOURCE_ASSETS if version == 1 else SHARED_SOURCE_ASSETS


def archive_assets(manifest):
    name = manifest['asset_name']
    full = {'size': manifest['compressed_size'], 'sha256': manifest['sha256']}
    if 'archive_parts' not in manifest:
        return {name: full}
    parts = manifest['archive_parts']
    if manifest.get('distribution_id') == 'WSX-kali':
        from kali_iso import image_order
        image_order(manifest['image_version'])
    else:
        _, _, suffix = manifest['image_version'].partition('-')
        if suffix and not suffix.isdecimal():
            raise ValueError('Invalid split archive version')
    if (manifest.get('archive_format') != 'tar.xz'
            or not isinstance(parts, list) or not 2 <= len(parts) <= MAX_ARCHIVE_PARTS):
        raise ValueError('Invalid split archive')
    for part in parts:
        if (not isinstance(part, dict) or set(part) != {'size', 'sha256'}
                or type(part['size']) is not int or not 0 < part['size'] < RELEASE_ASSET_LIMIT
                or not isinstance(part['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', part['sha256'])):
            raise ValueError('Invalid archive part')
    if sum(part['size'] for part in parts) != full['size']:
        raise ValueError('Archive parts differ from the compressed size')
    return {f'{name}.part{index:02}': part for index, part in enumerate(parts, 1)}


def asset_names(manifest):
    archive = archive_assets(manifest) if 'archive_parts' in manifest else (manifest['asset_name'],)
    names = [*archive, 'manifest.json', 'SHA256SUMS', 'sources.json', 'validation.json']
    names.extend(source_asset_names(manifest))
    return names


def verify_archive(directory, manifest):
    combined = hashlib.sha256()
    for name, expected in archive_assets(manifest).items():
        path = directory/name
        if not path.is_file() or path.is_symlink() or path.stat().st_size != expected['size']:
            raise ValueError('Invalid archive asset: ' + name)
        part = hashlib.sha256()
        with path.open('rb') as stream:
            while block := stream.read(1024**2):
                combined.update(block)
                part.update(block)
        if part.hexdigest() != expected['sha256']:
            raise ValueError('Archive asset SHA-256 mismatch: ' + name)
    if combined.hexdigest() != manifest['sha256']:
        raise ValueError('Combined archive SHA-256 mismatch')


def validate_completion(manifest, marker):
    if (marker.get('schema_version') != 1
            or marker.get('build_identity') != manifest['build_identity']
            or set(marker.get('assets', {})) != set(asset_names(manifest))):
        raise ValueError('Incomplete completion marker or identity mismatch')
    if any(marker['assets'][name] != record for name, record in archive_assets(manifest).items()):
        raise ValueError('Completion archive contract mismatch')
