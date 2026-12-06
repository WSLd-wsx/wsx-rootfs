# SPDX-License-Identifier: GPL-2.0-or-later
from pathlib import Path
import runpy
import unittest


select = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'scripts/select-ubuntu-iso.py'))['select']


class UbuntuISOSelectionTests(unittest.TestCase):
    def test_latest_numeric_point_release_ignores_betas_and_other_images(self):
        filenames = ('ubuntu-26.04.9-desktop-amd64.iso', 'ubuntu-26.04.10-desktop-amd64.iso',
                     'ubuntu-26.04.11-beta-desktop-amd64.iso', 'ubuntu-26.04.12-desktop-arm64.iso',
                     'ubuntu-26.04.13-live-server-amd64.iso', 'ubuntu-26.10.14-desktop-amd64.iso')
        checksums = ''.join(f'{"a" * 64} *{name}\n' for name in filenames)
        self.assertEqual(select('26.04', checksums)['version'], '26.04.10')

    def test_first_stable_iso_uses_point_zero_in_tag_only(self):
        filename = 'ubuntu-26.10-desktop-amd64.iso'
        selected = select('26.10', f'{"b" * 64} *{filename}')
        self.assertEqual(selected['version'], '26.10.0')
        self.assertEqual(selected['url'], f'https://releases.ubuntu.com/26.10/{filename}')

    def test_missing_stable_iso_is_an_error(self):
        with self.assertRaisesRegex(ValueError, 'No stable AMD64'):
            select('26.10', f'{"c" * 64} *ubuntu-26.10-beta-desktop-amd64.iso')
