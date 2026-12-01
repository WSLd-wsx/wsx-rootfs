#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a private Ubuntu candidate for the pinned WSX validation importer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[1]
sys.path.insert(0, str(SHARED / 'scripts'))
from payload_contract import asset_names, validate_completion
OVERLAY_HASHES = json.loads((HERE / "runtime-overlay-sha256.json").read_text())


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + '\n')


def extract(archive, root, compression, *members):
    subprocess.run(['tar', compression, '--extract', '--file', archive, '-C', root,
                    '--numeric-owner', '--same-owner', '--same-permissions',
                    '--acls', '--xattrs', '--xattrs-include=*', *members], check=True)


def select_overlay(overlay, built_mutter, built_graphics=False):
    paths = {name: overlay / name for name in OVERLAY_HASHES}
    checksums = dict(OVERLAY_HASHES)
    if built_graphics:
        for name in ('venus-wayland.so', 'venus-xwayland.so', 'virtio_icd.json'):
            del paths[name]
            del checksums[name]
    if built_mutter:
        names = ('libmutter-xwayland.so', 'libmutter-cogl-alpha.so', 'wsx-input-guest',
                 'libmutter-clutter-18.so.0.0.0', 'libmutter-mtk-18.so.0.0.0',
                 'mutter-display.py', 'native-session.py', 'build-packages.tsv')
        recorded = {}
        for line in (built_mutter / 'SHA256SUMS').read_text().splitlines():
            checksum, name = line.split('  ', 1)
            if name not in names:
                continue
            if name in recorded:
                raise ValueError('Invalid source-built Mutter checksum manifest')
            path = built_mutter / name
            if path.is_symlink() or not path.is_file() or digest(path) != checksum:
                raise ValueError('Source-built Mutter artifact differs: ' + name)
            recorded[name] = checksum
        if set(recorded) != set(names):
            raise ValueError('Incomplete source-built Mutter pair')
        for name in names[:-1]:
            paths[name] = built_mutter / name
            checksums[name] = recorded[name]
    for name, path in paths.items():
        if path.is_symlink() or not path.is_file() or digest(path) != checksums[name]:
            raise ValueError('Missing or changed runtime file: ' + name)
    return paths, checksums


def graphics_prefixes(directory):
    pins = json.loads((SHARED / 'components/sources.json').read_text())
    result = {}
    for name in ('mesa', 'venus', 'venus-wayland', 'venus-xwayland'):
        build = directory / name
        prefix = build / 'prefix'
        recipe = 'mesa' if name == 'mesa' else 'venus'
        manifest = json.loads((prefix / 'manifest.json').read_text())
        report = json.loads((build / 'result.json').read_text())
        if (manifest['source_sha256'] != pins[recipe]['sha256']
                or not (report.get('pass') is True or report.get('passed') is True)):
            raise ValueError('Unverified source-built rendering component: ' + name)
        actual = {}
        for path in prefix.rglob('*'):
            if not path.resolve(strict=True).is_relative_to(prefix.resolve()):
                raise ValueError('Source-built component link escapes prefix: ' + str(path))
            if path.is_symlink() and path.is_dir():
                raise ValueError('Unsupported directory link: ' + str(path))
            if path.is_file() and path != prefix / 'manifest.json':
                actual[path.relative_to(prefix).as_posix()] = digest(path)
        if not actual or actual != manifest['files']:
            raise ValueError('Source-built component differs from its manifest: ' + name)
        result[name] = prefix
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('seed', type=Path)
    parser.add_argument('overlay', type=Path)
    parser.add_argument('prototype', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--revision', type=int, required=True)
    parser.add_argument('--built-mutter', type=Path)
    parser.add_argument('--built-graphics', type=Path)
    args = parser.parse_args()
    if args.revision <= 3:
        parser.error('New Ubuntu 26.04.1 builds require a revision greater than the r3 seed')
    shared = SHARED
    overlay, overlay_hashes = select_overlay(args.overlay, args.built_mutter, bool(args.built_graphics))
    graphics = graphics_prefixes(args.built_graphics) if args.built_graphics else {}
    manifest_path = args.seed / 'manifest.json'
    if digest(manifest_path) != 'bc8c6bbc31a7631573d739f6620b61975bd62dc124515086d434bc586459fa88':
        raise ValueError('Unexpected r3 seed manifest')
    manifest = json.loads(manifest_path.read_text())
    archive = args.seed / manifest['asset_name']
    if digest(archive) != manifest['sha256']:
        raise ValueError('Unexpected r3 seed archive')
    version = f'26.04.1-r{args.revision}'
    manifest.update(image_version=version, wsx_revision=args.revision,
                    asset_name=f'WSX-ubuntu-{version}-x86_64.rootfs.tar.zst')
    image = args.base / 'WSX-Ubuntu-26.04.1-desktop.wsl'
    if digest(image) != 'c6d4dbf1e71776c73cf26d75fee5b40ed99495d88ba723f738cb64e321ad216b':
        raise ValueError('Unexpected verified Ubuntu base image')
    subprocess.run(['sha256sum', '--check', '--strict', 'SHA256SUMS'], cwd=args.base, check=True)
    base_receipt = json.loads((args.base / 'build-receipt.json').read_text())
    if base_receipt['source_commit'] != 'e547e7af494e4a722951577cf9eb84592e3c99f9':
        raise ValueError('Unexpected base build commit')
    args.output.mkdir()
    with tempfile.TemporaryDirectory(prefix='ubuntu-wsx-') as work:
        root = Path(work) / 'rootfs'
        root.mkdir()
        extract(image, root, '--gzip')
        extract(archive, root, '--zstd', './usr/lib/wsx', './opt/wsx-ubuntu-proto/closure-03', './etc/wsl-distribution.conf')
        wsx = root / 'usr/lib/wsx'
        runtime = root / 'opt/wsx-ubuntu-proto/closure-03/runtime'
        for name in ('bootstrap-v2.py', 'adapter-store.py'):
            shutil.copyfile(shared / 'guest' / name, wsx / name)
            (wsx / name).chmod(0o644)
        if digest(wsx / 'guest-profile.json') != manifest['desktop_compatibility']['guest_profile_sha256']:
            raise ValueError('Guest profile differs from the validated seed')
        for name in ('mesa', 'venus', 'mutter-opaque'):
            if not (runtime / name / 'manifest.json').is_file():
                raise ValueError('Incomplete r3 runtime: ' + name)
        for name in ('mesa', 'venus'):
            if graphics:
                shutil.rmtree(runtime / name)
                shutil.copytree(graphics[name], runtime / name, symlinks=True)
        system_drirc = root / 'usr/share/drirc.d'
        system_drirc.mkdir(parents=True, exist_ok=True)
        device_policy = system_drirc / '98-wsx-virtio-zink.conf'
        shutil.copyfile(HERE / 'virtio-zink.drirc', device_policy)
        device_policy.chmod(0o644)
        # The shipped Mesa accepts one DRIRC_CONFIGDIR directory.
        drirc_dir = root / 'etc/wsx/drirc.d'
        drirc_dir.mkdir(parents=True, exist_ok=True)
        for directory in (system_drirc, runtime / 'mesa/share/drirc.d'):
            for config in sorted(directory.glob('*.conf')):
                shutil.copyfile(config, drirc_dir / config.name)
        drirc = drirc_dir / '99-wsx-legacy-glsl.conf'
        shutil.copyfile(HERE / 'legacy-glsl.drirc', drirc)
        drirc.chmod(0o644)
        consumer_root = runtime / 'mutter-opaque'
        patched_files = {
            'libmutter-xwayland.so': 'lib/libmutter-18.so.0.0.0',
            'libmutter-cogl-alpha.so': 'lib/mutter-18/libmutter-cogl-18.so.0.0.0',
            'venus-wayland.so': 'venus/wayland/libvulkan_virtio.so',
            'venus-xwayland.so': 'venus/xwayland/libvulkan_virtio.so',
            'virtio_icd.json': 'venus/wayland/virtio_icd.json',
        }
        for source, name in patched_files.items():
            if source not in overlay:
                continue
            target = consumer_root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(overlay[source], target)
        if not graphics:
            shutil.copyfile(overlay['virtio_icd.json'],
                            consumer_root / 'venus/xwayland/virtio_icd.json')
        if graphics:
            for platform in ('wayland', 'xwayland'):
                for name in ('libvulkan_virtio.so', 'virtio_icd.json'):
                    target = consumer_root / 'venus' / platform / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(graphics[f'venus-{platform}'] / name, target)
        if args.built_mutter:
            receiver = consumer_root / 'bin/wsx-input-guest'
            shutil.copyfile(overlay['wsx-input-guest'], receiver)
            receiver.chmod(0o755)
        if not (root / 'usr/bin/Xwayland').is_file():
            raise ValueError('The accepted Ubuntu base must include Xwayland')
        if not (root / 'usr/bin/dbus-update-activation-environment').is_file():
            raise ValueError('The Ubuntu base must include D-Bus activation environment support')

        helpers = args.built_mutter or args.prototype / 'images/ubuntu-26.04.1/mutter'
        for name in ('mutter-display.py', 'native-session.py'):
            target = consumer_root / 'bin' / name
            shutil.copyfile(helpers / name, target)
            target.chmod(0o644)
        if args.built_mutter:
            for name in ('libmutter-clutter-18.so.0.0.0', 'libmutter-mtk-18.so.0.0.0'):
                shutil.copyfile(overlay[name], consumer_root / 'lib/mutter-18' / name)
        else:
            subprocess.run(['patch', '--batch', '--fuzz=0', 'native-session.py',
                            HERE / 'native-session.patch'], cwd=consumer_root / 'bin', check=True)

        # Scope writable X11 sockets to the native Mutter service. The input
        # units also match the dash prefix, so cancel that mount for them.
        units = root / 'etc/systemd/system'
        for prefix, options in (
            ('wsx-ubuntu-', 'TemporaryFileSystem=/tmp/.X11-unix:mode=1777\n'
                            'CapabilityBoundingSet=~CAP_WAKE_ALARM\n'),
            ('wsx-ubuntu-input-', 'TemporaryFileSystem=\n'),
        ):
            dropin = units / (prefix + '.service.d') / '80-native-xwayland.conf'
            dropin.parent.mkdir(parents=True, exist_ok=True)
            dropin.write_text('[Service]\n' + options)

        consumer_manifest = consumer_root / 'manifest.json'
        consumer = json.loads(consumer_manifest.read_text())
        replaced = set(patched_files.values()) | {
            'venus/xwayland/virtio_icd.json', 'bin/mutter-display.py', 'bin/native-session.py',
        }
        if args.built_mutter:
            replaced.update(('bin/wsx-input-guest', 'lib/mutter-18/libmutter-clutter-18.so.0.0.0',
                             'lib/mutter-18/libmutter-mtk-18.so.0.0.0'))
        if graphics:
            for name in ('lib/libSPIRV-Tools.so', 'lib/libxcb-keysyms.so.1'):
                (consumer_root / name).unlink(missing_ok=True)
                consumer['files'].pop(name, None)
        targets = {(consumer_root / name).resolve(strict=True) for name in replaced}
        for name in set(consumer['files']) | replaced:
            path = consumer_root / name
            if path.resolve(strict=True) in targets:
                consumer['files'][name] = digest(path)
        write(consumer_manifest, consumer)
        profile_path = wsx / 'guest-profile.json'
        profile = json.loads(profile_path.read_text())
        for name in ('mesa', 'venus', 'mutter-opaque'):
            profile['component_manifests'][name] = digest(runtime / name / 'manifest.json')
        write(profile_path, profile)
        matching_profile = runtime.parent / 'guest-profile.json'
        if matching_profile.is_file():
            shutil.copyfile(profile_path, matching_profile)
        manifest['desktop_compatibility']['guest_profile_sha256'] = digest(profile_path)
        for component in manifest['graphics_components']:
            name = 'mutter-opaque' if component['name'] == 'mutter' else component['name']
            if name in profile['component_manifests']:
                component['inputs_sha256'] = profile['component_manifests'][name]
        state = root / 'var/lib/wsx'
        state.mkdir(mode=0o700, exist_ok=True)
        if any(state.iterdir()):
            raise ValueError('The candidate contains installed-user state')
        subprocess.run(['bash', shared / 'scripts/configure-native-wsl.sh', root], check=True)
        subprocess.run(['chroot', root, '/usr/bin/passwd', '-l', 'root'], check=True)
        audit = subprocess.check_output(['chroot', root, '/usr/bin/dpkg', '--audit'], text=True)
        if audit.strip():
            raise ValueError('Ubuntu package audit failed: ' + audit.strip())
        runtime_path = '/' + runtime.relative_to(root).as_posix()
        subprocess.run([
            'chroot', root, '/usr/bin/python3', '-I', '-c',
            'import runpy, sys; from pathlib import Path; '
            'runtime = Path(sys.argv[1]); '
            'session = runpy.run_path(str(runtime / "mutter-opaque/bin/native-session.py")); '
            'session["graphics_environment"](runtime, Path("/dev/dri/card0"), '
            '"00000000-0000-0000-0000-000000000001")',
            runtime_path,
        ], check=True)
        mutter_lib = runtime_path + '/mutter-opaque/lib'
        loader = ['chroot', root, '/usr/bin/env', '-i', 'PATH=/usr/bin:/bin', 'LD_BIND_NOW=1',
                  'LD_LIBRARY_PATH=' + ':'.join((mutter_lib, mutter_lib + '/mutter-18',
                                                runtime_path + '/mesa/lib'))]
        if graphics:
            variants = ('venus', 'mutter-opaque/venus/wayland', 'mutter-opaque/venus/xwayland')
            for library in [mutter_lib + '/libmutter-18.so.0',
                            runtime_path + '/mesa/lib/libEGL_mesa.so.0',
                            runtime_path + '/mesa/lib/dri/zink_dri.so',
                            *(f'{runtime_path}/{variant}/libvulkan_virtio.so' for variant in variants)]:
                linkage = subprocess.check_output([*loader, '/usr/bin/ldd', library], text=True)
                if 'not found' in linkage:
                    raise ValueError(f'Ubuntu runtime dependency missing for {library}:\n{linkage}')
        subprocess.run([
            *loader,
            '/usr/bin/gnome-shell', '--version',
        ], check=True)
        subprocess.run(['python3', shared / 'scripts/sanitize-rootfs.py', root], check=True)
        output_archive = args.output / manifest['asset_name']
        subprocess.run(['python3', shared / 'scripts/archive.py', root,
                        output_archive, '--level', '5'], check=True)
        report_path = output_archive.with_suffix('.report.json')
        compression = json.loads(report_path.read_text())
        report_path.unlink()
    validation = dict(build='passed', offline='passed', wsl_boot='not_run',
                      gpu_first_frame='not_run', desktop='not_run', stability='not_run')
    build_inputs = dict(image_version=version, base_receipt=base_receipt, base_sha256=digest(image),
                        seed_archive_sha256=digest(archive), seed_manifest_sha256=digest(manifest_path),
                        runtime_overlay_sha256=overlay_hashes,
                        graphics_source_build={name: {'manifest_sha256': digest(prefix / 'manifest.json'),
                                                      'build_packages_sha256': digest(prefix.parent / 'build-packages.tsv')}
                                               for name, prefix in graphics.items()},
                        mutter_build_packages_sha256=(digest(args.built_mutter / 'build-packages.tsv')
                                                      if args.built_mutter else None),
                        shared_commit=subprocess.check_output(['git', '-C', shared, 'rev-parse', 'HEAD'],
                                                              text=True).strip(),
                        build_commit=os.environ['GITHUB_SHA'])
    identity = hashlib.sha256(json.dumps(build_inputs, sort_keys=True).encode()).hexdigest()
    build_inputs['build_identity'] = identity
    manifest.update(build_commit=os.environ['GITHUB_SHA'], build_identity=identity,
                    compressed_size=output_archive.stat().st_size, sha256=digest(output_archive),
                    unpacked_size=compression['logical_size'],
                    installation_space_required=compression['logical_size'] * 3 + output_archive.stat().st_size + 1024**3,
                    validation=validation)
    write(args.output / 'manifest.json', manifest)
    write(args.output / 'sources.json', dict(
        build_inputs=build_inputs, archive_verification=compression,
        rootfs_packages=(args.base / 'installed-packages.tsv').read_text().splitlines(),
    ))
    write(args.output / 'validation.json', validation)
    files = [args.output / name for name in asset_names(manifest)]
    checksums = args.output / 'SHA256SUMS'
    checksums.write_text(''.join(f'{digest(path)}  {path.name}\n'
                                 for path in files if path != checksums))
    completion = dict(schema_version=1, build_identity=identity,
                      assets={path.name: dict(sha256=digest(path), size=path.stat().st_size)
                              for path in files})
    validate_completion(manifest, completion)
    write(args.output / 'completion.json', completion)
    print(digest(args.output / 'manifest.json'), flush=True)


if __name__ == '__main__':
    main()
