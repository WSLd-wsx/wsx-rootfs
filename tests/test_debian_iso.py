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
from debian_iso import metadata, select
from source_delivery import check_public_source_delivery


class DebianLive(unittest.TestCase):
    def test_numeric_stable_selection(self):
        names = ['13.10.0-amd64-gnome.iso', '13.9.0-amd64-gnome.iso', '14.0.0-rc1-amd64-gnome.iso',
                 '14.0.0-amd64-kde.iso', '14.0.0-arm64-gnome.iso', '14.0.0-amd64-gnome.iso.log']
        lines = ['a' * 64 + '  debian-live-' + name for name in names]
        self.assertEqual(select(lines), metadata('13.10.0', 'a' * 64))
        for invalid in (lines[2:], lines + lines, ['bad  debian-live-' + names[0]]):
            with self.assertRaises(ValueError):
                select(invalid)

    def test_public_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, '--debian'], check=True)
            with tarfile.open(build / 'WSX-Debian-13.8.0-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(metadata('13.8.0', 'b' * 64)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'installed-packages.tsv').write_text(
                'gnome-shell\t48\nlibmutter-16-0:amd64\t48\nmesa-vulkan-drivers:amd64\t25\nxwayland\t24\n')
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, '--debian', '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), 'WSX-Debian-13.8.0-123')
            self.assertEqual(parse_install(release_tag(manifest)), ('WSX-debian', '13.8.0-123'))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            sources['build_inputs']['upstream_desktop_iso_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                check_public_source_delivery(output, sources)
