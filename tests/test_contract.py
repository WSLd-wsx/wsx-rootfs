import copy
import runpy
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from contract import identity, parse_install, resolve, validate


def manifest(version='4.0.6-r1', distro='WSX-omarchy'):
    return dict(schema_version=1, distribution_id=distro, image_version=version,
                upstream_release='v' + version.split('-r')[0], upstream_commit='a'*40,
                wsx_revision=int(version.split('-r')[1]), architecture='x86_64',
                archive_format='tar.zst', asset_name=f'{distro}-{version}-x86_64.rootfs.tar.zst',
                sha256='b'*64, build_identity='c'*64, build_commit='d'*40,
                compressed_size=100, unpacked_size=200, installation_space_required=400,
                guest_interface_abi=1, minimum_wsx_core_version='1.0.0',
                graphics_components=[dict(name='fixture', version='1', inputs_sha256='e'*64)],
                kernel_requirements={'fixture': True},
                validation=dict(build='passed', offline='passed', wsl_boot='passed',
                                gpu_first_frame='passed', desktop='passed', stability='not_run'))


def release(m=None, **changes):
    m = m or manifest()
    return dict(draft=False, prerelease=False, assets_verified=True, manifest=m,
                tag_name=m['distribution_id']+'-'+m['image_version']) | changes


class ContractTests(unittest.TestCase):
    def test_omarchy_package_candidate_and_stable_names(self):
        from contract import ARCH_GRAPHICS_PACKAGES
        m = manifest()
        m.update(graphics_stack='arch-system', desktop_compatibility={'guest_bootstrap_major': 2},
                 graphics_components=[dict(m['graphics_components'][0], name=name)
                                      for name in ARCH_GRAPHICS_PACKAGES['WSX-omarchy']])
        for version in ('4.0.6-48990050190', '4.0.6'):
            m.update(image_version=version, asset_name=f'WSX-Omarchy-{version}-x86_64.rootfs.tar.zst')
            self.assertEqual(validate(m), m)
            for prefix in ('WSX-Omarchy', 'WSX-omarchy'):
                self.assertEqual(parse_install(f'{prefix}-{version}'), ('WSX-omarchy', version))
        m.update(archive_format='tar.xz', asset_name='WSX-Omarchy-4.0.6-x86_64.rootfs.tar.xz')
        with self.assertRaisesRegex(ValueError, 'upstream image digest'):
            validate(m)

    def test_build_only_report_and_legacy_report(self):
        m = manifest()
        m['validation'] = {'build': 'passed', 'offline': 'passed'}
        self.assertEqual(validate(m), m)
        self.assertEqual(resolve('WSX-omarchy', [release(m)], lambda _: True), m)
        m['validation']['offline'] = 'failed'
        with self.assertRaises(ValueError):
            validate(m)
        m = manifest()
        m['validation']['gpu_first_frame'] = 'unknown'
        with self.assertRaises(ValueError):
            validate(m)

    def test_ubuntu_build_revision_includes_private_drafts_and_public_tags(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/select-ubuntu-build.py'
        choose = runpy.run_path(str(script))['choose_revision']
        self.assertEqual(choose([]), 4)
        self.assertEqual(choose([
            'ubuntu-native-validation-10-1',
            'WSX-ubuntu-26.04.1-r9',
            'WSX-ubuntu-26.10.1-r100',
            'ubuntu-native-validation-12-1-WSX-ubuntu-26.04.1-r10',
        ]), 11)

    def test_ubuntu_release_uses_calendar_month_and_image_digest(self):
        first = manifest('26.04.1-r3', 'WSX-ubuntu')
        first.pop('upstream_commit')
        first['upstream_image_sha256'] = 'f' * 64
        self.assertEqual(parse_install('WSX-ubuntu-26.04.1-r3'), ('WSX-ubuntu', '26.04.1-r3'))
        self.assertEqual(validate(first), first)
        with self.assertRaises(ValueError):
            parse_install('WSX-ubuntu-26.4.1-r3')
        with self.assertRaises(ValueError):
            parse_install('WSX-omarchy-26.04.1-r3')
        second = manifest('26.10.0-r1', 'WSX-ubuntu')
        second['upstream_image_sha256'] = 'e' * 64
        self.assertEqual(resolve('WSX-ubuntu', [release(first), release(second)], lambda _: True),
                         second)
        first.pop('upstream_image_sha256')
        with self.assertRaises(ValueError):
            validate(first)

    def test_ubuntu_accepts_the_official_two_part_version_and_point_releases(self):
        first = manifest('26.10.0-r1', 'WSX-ubuntu')
        first.update(image_version='26.10-47627074523', upstream_release='26.10',
                     upstream_image_sha256='f' * 64, archive_format='tar.xz',
                     asset_name='WSX-Ubuntu-26.10-47627074523-x86_64.rootfs.tar.xz')
        self.assertEqual(parse_install('WSX-Ubuntu-26.10-47627074523'), ('WSX-ubuntu', '26.10-47627074523'))
        self.assertEqual(validate(first), first)
        self.assertEqual(parse_install('WSX-Ubuntu-26.10.1'), ('WSX-ubuntu', '26.10.1'))

    def test_hyphenated_distro(self):
        self.assertEqual(parse_install('WSX-cachyos-plasma-4.0.6-r1'), ('WSX-cachyos-plasma', '4.0.6-r1'))
        with self.assertRaises(ValueError):
            parse_install('wsx-unknown-4.0.6-r1')

    def test_revision_order_and_distro_isolation(self):
        rows = [release(manifest('4.0.6-r2')), release(manifest('4.0.6-r10')),
                release(manifest('99.0.0-r1', 'WSX-cachyos-plasma'))]
        self.assertEqual(resolve('WSX-omarchy', rows, lambda m: True)['wsx_revision'], 10)

    def test_draft_prerelease_partial_never_install(self):
        for flags in ({'draft': True}, {'prerelease': True}, {'assets_verified': False}):
            with self.subTest(flags=flags), self.assertRaises(ValueError):
                resolve('WSX-omarchy-4.0.6-r1', [release(**flags)], lambda m: True)

    def test_explicit_version_never_falls_back(self):
        with self.assertRaises(ValueError):
            resolve('WSX-omarchy-4.0.6-r2', [release()], lambda m: True)

    def test_unknown_compatibility_and_failed_hardware_reject(self):
        for key in ('guest_interface_abi', 'minimum_wsx_core_version'):
            m = manifest(); m[key] = None
            validate(m)
            with self.assertRaises(ValueError):
                resolve('WSX-omarchy', [release(m)], lambda m: True)
        m = manifest(); m['validation']['gpu_first_frame'] = 'not_run'
        self.assertEqual(resolve('WSX-omarchy', [release(m)], lambda m: True), m)

    def test_corrupt_manifest_rejects(self):
        for key, value in [('schema_version', True), ('wsx_revision', True), ('wsx_revision', 2), ('asset_name', '../escape'), ('sha256', 'bad'),
                           ('compressed_size', True), ('build_commit', 'main')]:
            m = manifest(); m[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(m)

    def test_cachyos_requires_explicit_supported_cpu_contract(self):
        m = manifest('2026.11.1-r1', 'WSX-cachyos-plasma')
        with self.assertRaisesRegex(ValueError, 'CPU requirements'):
            validate(m)
        m['cpu_requirements'] = {'architecture_level': 'x86-64-v3'}
        validate(m)
        m['cpu_requirements'] = {'architecture_level': 'unknown'}
        with self.assertRaisesRegex(ValueError, 'CPU requirements'):
            validate(m)

    def test_identity_canonical_and_input_sensitive(self):
        self.assertEqual(identity({'a':1,'b':2}), identity({'b':2,'a':1}))
        self.assertNotEqual(identity({'a':1}), identity({'a':2}))


if __name__ == '__main__':
    unittest.main()
