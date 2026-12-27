# SPDX-License-Identifier: GPL-2.0-or-later
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from contract import parse_install, release_tag, validate
from popos_iso import metadata, select, resolve
from source_delivery import check_public_source_delivery


class PopOS(unittest.TestCase):
    def test_stable_selection(self):
        html = """<h3>Pop!_OS 26.04 LTS</h3>fetchRelease('26.04', 'generic', 'amd64')
                  <h3>Pop!_OS 28.04 LTS Beta</h3>fetchRelease('28.04', 'generic', 'amd64')
                  <h3>Pop!_OS 24.04 LTS</h3>fetchRelease('24.04', 'generic', 'amd64')"""
        self.assertEqual(select(html), '26.04')
        with self.assertRaises(ValueError):
            select(html.replace('amd64', 'arm64'))
        image = metadata('26.04', '9', 'a' * 64)
        data = dict(version='26.04', build='9', channel='generic', sha_sum=image['sha256'], url=image['url'])
        self.assertEqual(resolve('26.04', data), image)
        for key, value in [('url', 'https://example.org'), ('sha_sum', 'bad'), ('channel', 'nvidia')]:
            with self.assertRaises(ValueError):
                resolve('26.04', dict(data, **{key: value}))

    def test_public_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            build = Path(tmp)
            output = build / 'release'
            root = build / 'root'
            root.mkdir()
            subprocess.run([sys.executable, SCRIPTS / 'stage-ubuntu-system-graphics.py', root, '--popos'], check=True)
            with tarfile.open(build / 'WSX-PopOS-26.04-desktop.wsl', 'w:gz') as tar:
                tar.add(root, arcname='.')
            (build / 'upstream-iso.json').write_text(json.dumps(metadata('26.04', '9', 'b' * 64)))
            (build / 'upstream-iso.sha256').write_text('b' * 64)
            (build / 'iso-install-source.txt').write_text('casper_pop-os_26.04_amd64_generic/filesystem.squashfs')
            (build / 'installed-packages.tsv').write_text(
                'cosmic-comp\t48\ncosmic-session\t48\nmesa-vulkan-drivers:amd64\t25\nxwayland\t24\n')
            with (build / 'SHA256SUMS').open('w') as sums:
                subprocess.run(['sha256sum', *[p.name for p in build.glob('WSX-*')]], cwd=build,
                               stdout=sums, check=True)
            subprocess.run([sys.executable, SCRIPTS / 'bundle-ubuntu-system-graphics.py', build, output,
                            '123', 'a' * 64, '--popos', '--public', '--run-id', '123'], check=True)
            manifest = validate(json.loads((output / 'manifest.json').read_text()))
            self.assertEqual(release_tag(manifest), 'WSX-PopOS-26.04-123')
            self.assertEqual(parse_install(release_tag(manifest)), ('WSX-popos', '26.04-123'))
            self.assertEqual(manifest['archive_format'], 'tar.xz')
            sources = json.loads((output / 'sources.json').read_text())
            check_public_source_delivery(output, sources)
            promotion = runpy.run_path(str(SCRIPTS / 'promote-release.py'))
            marker = json.loads((output / 'completion.json').read_text())
            tag = promotion['stable_tag'](release_tag(manifest))
            self.assertEqual(tag, 'WSX-PopOS-26.04')
            stable, files = promotion['retag_payload'](manifest, marker, tag)
            self.assertEqual(stable['wsx_revision'], 123)
            self.assertEqual(stable['sha256'], manifest['sha256'])
            (output / 'manifest.json').write_bytes(files['manifest.json'])
            check_public_source_delivery(output, sources)
            archived, _ = promotion['retag_payload'](stable, json.loads(files['completion.json']),
                                                      release_tag(manifest))
            self.assertEqual(archived, manifest)
            with self.assertRaises(ValueError):
                validate(dict(manifest, wsx_revision=124))
            for suffix in ('-0', '-r123', '-0123', '.1'):
                with self.assertRaises(ValueError):
                    parse_install(tag + suffix)
            sources['build_inputs']['upstream_desktop_iso_sha256'] = '0' * 64
            with self.assertRaises(ValueError):
                check_public_source_delivery(output, sources)
