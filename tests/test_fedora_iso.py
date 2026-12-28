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
from fedora_iso import GRAPHICS, KDE_GRAPHICS, metadata, select
from source_delivery import check_public_source_delivery


class FedoraDesktop(unittest.TestCase):
    def test_numeric_stable_selection(self):
        def row(version):
            image = metadata(version, '1.4', 'a' * 64)
            return dict(version=version, variant='Workstation', arch='x86_64',
                        link=image['url'], sha256=image['sha256'])

        latest = row('45')
        others = [row('9'), dict(latest, version='46 Beta'), dict(latest, arch='aarch64'),
                  dict(latest, variant='KDE'), dict(latest, version='Rawhide')]
        self.assertEqual(select([latest, *others]), metadata('45', '1.4', 'a' * 64))
        for invalid in (others[1:], [latest, latest], [dict(latest, sha256='bad')],
                        [dict(latest, link=latest['link'].replace('/45/', '/test/45/'))]):
            with self.assertRaises(ValueError):
                select(invalid)

    def test_install_tags(self):
        self.assertEqual(parse_install('WSX-Fedora-Workstation-45'), ('WSX-fedora-workstation', '45'))
        for version in ('0', '045', '45.0', '45-', '45-0', '45-012', '45-r1', '45-Beta'):
            with self.subTest(version=version), self.assertRaises(ValueError):
                parse_install('WSX-Fedora-Workstation-' + version)

    def test_latest_kde(self):
        image = metadata('46', '1.2', 'a' * 64, kde=True)
        row = dict(version='46', variant='KDE', arch='x86_64', link=image['url'], sha256=image['sha256'])
        others = [dict(row, version='9'), dict(row, version='47 Beta'), dict(row, version='Rawhide'),
                  dict(row, version='48', variant='Workstation'), dict(row, version='49', arch='aarch64')]
        self.assertEqual(select([*others, row], kde=True), image)
        for invalid in (others[1:], [row, row], [dict(row, link=row['link'].replace('/KDE/', '/Workstation/'))]):
            with self.assertRaises(ValueError):
                select(invalid, kde=True)

    def test_public_bundle(self):
        self.check_bundle('Workstation', '--fedora', GRAPHICS)

    def test_kde_bundle(self):
        self.check_bundle('KDE', '--fedora-kde', KDE_GRAPHICS)

    def check_bundle(self, edition, flag, graphics):
        kde = edition == 'KDE'
        tag = f'WSX-Fedora-{edition}-45'
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, flag], check=True)
            profile = json.loads((root / 'usr/lib/wsx/guest-profile.json').read_text())
            self.assertEqual(profile['implementation'], 'plasma' if kde else 'mutter')
            self.assertEqual(profile['graphics_stack'], 'fedora-system')
            with tarfile.open(build / f'{tag}-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(metadata('45', '1.4', 'b' * 64, kde=kde)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'installed-packages.tsv').write_text(
                ''.join(f'{name}\t1.0-1.fc45\n' for name in graphics))
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, flag, '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), tag + '-123')
            self.assertEqual(parse_install(release_tag(manifest)), (f'WSX-fedora-{edition.lower()}', '45-123'))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            promotion = runpy.run_path(str(SCRIPTS / 'promote-release.py'))
            marker = json.loads((output / 'completion.json').read_text())
            target = promotion['stable_tag'](release_tag(manifest))
            self.assertEqual(target, tag)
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
