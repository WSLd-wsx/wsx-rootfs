# SPDX-License-Identifier: GPL-2.0-or-later
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from contract import parse_install, release_tag, validate
from bazzite_iso import FILENAME, GRAPHICS, metadata, select
from source_delivery import check_public_source_delivery


class Bazzite(unittest.TestCase):
    def test_stable_pair(self):
        release = dict(draft=False, prerelease=False, tag_name='45.20261221')
        media = dict(iso=FILENAME, build_date='2026-12-17T20:59:36Z')
        checksum = 'a' * 64 + '  ' + FILENAME
        args = [release, media, checksum, 'b' * 64, 'b' * 64]
        self.assertEqual(select(*args)['version'], '45.20261221')
        for index, value in enumerate([dict(release, prerelease=True), dict(media, iso='deck.iso'),
                                       checksum + '.bad', 'c' * 64]):
            with self.assertRaises(ValueError):
                select(*args[:index], value, *args[index + 1:])

    def test_install_tags(self):
        self.assertEqual(parse_install('WSX-Bazzite-45.20261221'), ('WSX-bazzite', '45.20261221'))
        for suffix in ('45.20260229-1', '45.20260229', '45.20261221-', '45.20261221-01',
                       '45.20261221-0', '45.20261221-beta-1'):
            with self.assertRaises(ValueError):
                parse_install('WSX-Bazzite-' + suffix)

    def test_public_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, '--bazzite'], check=True)
            with tarfile.open(build / 'WSX-Bazzite-45.20261221-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(metadata('45.20261221', '2026-12-17T20:59:36Z', 'b' * 64, 'c' * 64)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'installed-packages.tsv').write_text(
                ''.join(f'{name}\t1.0-1.fc45\n' for name in GRAPHICS))
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, '--bazzite', '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), 'WSX-Bazzite-45.20261221-123')
            self.assertEqual(parse_install(release_tag(manifest)), ('WSX-bazzite', '45.20261221-123'))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            promotion = runpy.run_path(str(SCRIPTS / 'promote-release.py'))
            marker = json.loads((output / 'completion.json').read_text())
            target = promotion['stable_tag'](release_tag(manifest))
            self.assertEqual(target, 'WSX-Bazzite-45.20261221')
            stable, files = promotion['retag_payload'](manifest, marker, target)
            self.assertEqual(stable['wsx_revision'], 123)
            self.assertEqual(stable['sha256'], manifest['sha256'])
            (output / 'manifest.json').write_bytes(files['manifest.json'])
            check_public_source_delivery(output, sources)
            stable_marker = json.loads(files['completion.json'])
            with self.assertRaises(ValueError):
                promotion['retag_payload'](stable, stable_marker, target + '-124')
            restored, _ = promotion['retag_payload'](stable, stable_marker, release_tag(manifest))
            self.assertEqual(restored, manifest)
            sources['build_inputs']['upstream_desktop_iso_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                check_public_source_delivery(output, sources)
