# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from contract import parse_install, release_tag, validate
from kali_iso import image_order, metadata, select
from payload_contract import archive_assets, split_archive, verify_archive
from test_promote_release import promotion
from source_delivery import check_public_source_delivery


class KaliLive(unittest.TestCase):
    def test_current_pair(self):
        iso = '  kali-linux-2026.4-live-amd64.iso'
        pair = ['a' * 64 + iso, 'b' * 64 + iso + '.torrent']
        other = ['c' * 64 + iso.replace('2026.4', version) for version in ('weekly', '2026-W52', '2027.1-rc1')]
        self.assertEqual(select(pair + other), dict(metadata('2026.4', 'a' * 64), torrent_sha256='b' * 64))
        for invalid in (pair[:1], pair[1:], pair + pair, other):
            with self.assertRaises(ValueError):
                select(invalid)

    def test_point_release_and_legacy_week(self):
        versions = ['2026-W52', '2026.4', '2026.4-123', '2026.4a', '2026.10', '2027.1']
        self.assertEqual(sorted(reversed(versions), key=image_order), versions)
        self.assertEqual(parse_install('WSX-Kali-2026.4-123'), ('WSX-kali', '2026.4-123'))
        self.assertEqual(parse_install('WSX-Kali-2026-W52-123'), ('WSX-kali', '2026-W52-123'))
        for version in ('2026.4-0', '2026.4-rc1', '2026.04', '2025-W53-123', '2026-W00-123', '2026-W01-0'):
            with self.assertRaises(ValueError):
                parse_install('WSX-Kali-' + version)

    def test_public_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, '--kali'], check=True)
            profile = json.loads((root / 'usr/lib/wsx/guest-profile.json').read_text())
            self.assertEqual(profile['implementation'], 'xfce')
            self.assertEqual(profile['consumer'], 'xfce')
            with tarfile.open(build / 'WSX-Kali-2026.4-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(dict(metadata('2026.4', 'b' * 64), torrent_sha256='c' * 64)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'installed-packages.tsv').write_text(
                'xfce4-session\t4\nxfce4-panel\t4\nxfwm4\t4\nxfdesktop4\t4\nxserver-xorg-core\t21\nmesa-vulkan-drivers:amd64\t26\n')
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, '--kali', '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), 'WSX-Kali-2026.4-123')
            with self.assertRaises(ValueError):
                validate(dict(manifest, upstream_release='2026.3'))
            self.assertEqual(parse_install(release_tag(manifest)), ('WSX-kali', manifest['image_version']))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            archive = output / manifest['asset_name']
            manifest['archive_parts'] = split_archive(archive, limit=manifest['compressed_size'] // 2)
            verify_archive(output, validate(manifest))
            with self.assertRaises(ValueError):
                validate(dict(manifest, wsx_revision=124))
            marker = json.loads((output / 'completion.json').read_text())
            del marker['assets'][manifest['asset_name']]
            marker['assets'].update(archive_assets(manifest))
            target = promotion.stable_tag(release_tag(manifest))
            self.assertEqual(target, 'WSX-Kali-2026.4')
            stable, files = promotion.retag_payload(manifest, marker, target)
            self.assertEqual(stable['wsx_revision'], 123)
            self.assertEqual(stable['image_version'], manifest['image_version'].removesuffix('-123'))
            self.assertEqual(stable['sha256'], manifest['sha256'])
            self.assertEqual(stable['archive_parts'], manifest['archive_parts'])
            self.assertNotIn(b'-123-x86_64', files['SHA256SUMS'])
            restored, _ = promotion.retag_payload(stable, json.loads(files['completion.json']), release_tag(manifest))
            self.assertEqual(restored, manifest)
            (output / 'manifest.json').write_bytes(files['manifest.json'])
            with self.assertRaises(ValueError):
                verify_archive(output, dict(manifest, image_version='2026-W99-123'))
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            sources['build_inputs']['upstream_desktop_iso_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                check_public_source_delivery(output, sources)
