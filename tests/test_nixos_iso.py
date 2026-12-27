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
from nixos_iso import channel, GRAPHICS, metadata, select
from source_delivery import check_public_source_delivery


class NixOS(unittest.TestCase):
    def test_numeric_stable_selection(self):
        html = ''.join(f'href="https://channels.nixos.org/nixos-{v}/latest-nixos-graphical-x86_64-linux.iso"'
                       for v in ('26.11', '26.05', '27.05-beta', 'unstable'))
        self.assertEqual(channel(html), '26.11')
        iso = metadata('26.11', '3468.a70507a5bf7d', 'a' * 64)
        checksum = iso['sha256'] + '  ' + iso['filename']
        self.assertEqual(select('26.11', checksum), iso)
        for invalid in ('26.05', 'unstable', '26.12'):
            with self.assertRaises(ValueError):
                select(invalid, checksum)
        for invalid in ('minimal', 'aarch64', 'bad'):
            with self.assertRaises(ValueError):
                select('26.11', checksum.replace('graphical', invalid))

    def test_public_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, '--nixos'], check=True)
            with tarfile.open(build / 'WSX-NixOS-26.11-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(metadata('26.11', '3468.a70507a5bf7d', 'b' * 64)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'installed-packages.tsv').write_text(
                ''.join(f'{name}\t1.0\n' for name in GRAPHICS))
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, '--nixos', '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), 'WSX-NixOS-26.11-123')
            self.assertEqual(parse_install(release_tag(manifest)), ('WSX-nixos', '26.11-123'))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            sources['build_inputs']['upstream_desktop_iso_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                check_public_source_delivery(output, sources)
