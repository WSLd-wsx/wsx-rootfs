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
from fedora_iso import GRAPHICS, metadata, select
from source_delivery import check_public_source_delivery


class FedoraWorkstation(unittest.TestCase):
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

    def test_public_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, '--fedora'], check=True)
            with tarfile.open(build / 'WSX-Fedora-Workstation-45-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(metadata('45', '1.4', 'b' * 64)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'installed-packages.tsv').write_text(
                ''.join(f'{name}\t1.0-1.fc45\n' for name in GRAPHICS))
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, '--fedora', '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), 'WSX-Fedora-Workstation-45-123')
            self.assertEqual(parse_install(release_tag(manifest)), ('WSX-fedora-workstation', '45-123'))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            sources['build_inputs']['upstream_desktop_iso_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                check_public_source_delivery(output, sources)
