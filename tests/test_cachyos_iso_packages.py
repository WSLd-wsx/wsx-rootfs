"""Exercise the official ISO package policy with a simulated chroot."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

RECIPE = Path(__file__).resolve().parents[1] / 'distros/cachyos-plasma'


class IsoPackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.root = self.out / 'root'
        (self.root / 'var/tmp').mkdir(parents=True)
        (self.root / 'usr/bin').mkdir(parents=True)
        self.original = 'gstreamer 1.28.9-3\nplasma-desktop 6.8.3-1\n'
        self.seat = self.root / 'usr/bin/seatd'
        self.seat.touch(mode=0o755)
        self.fake('arch-chroot', """
shift
case "$*" in
    'pacman -Q') cat "$OUT/installed" ;;
    '/usr/bin/seatd -v') ;;
    *) exit 99 ;;
esac
""")
        self.fake('curl', 'echo download >> "$OUT/requests"; exit 99')

    def fake(self, name, body):
        path = self.out / name
        path.write_text('#!/bin/bash\nset -eu\n' + body)
        path.chmod(0o755)

    def check_image(self, before, after):
        (self.out / 'repository-packages.txt').write_text(before)
        (self.out / 'installed').write_text(after)
        env = dict(os.environ, OUT=str(self.out), PATH=str(self.out) + ':' + os.environ['PATH'])
        return subprocess.run(['bash', RECIPE/'iso-packages.sh', self.root, self.out],
                              env=env, capture_output=True, text=True)

    def test_existing_seatd_is_preserved_without_download(self):
        packages = self.original + 'seatd 0.9.2-1\n'
        result = self.check_image(packages, packages)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.out / 'requests').exists())
        self.seat.unlink()
        self.assertNotEqual(self.check_image(packages, packages).returncode, 0)
        self.assertFalse((self.out / 'requests').exists())

    def test_package_drift_is_rejected(self):
        before = self.original + 'seatd 0.9.3-1\n'
        for after in [before.replace('1.28.9-3', '1.28.10-2'),
                      before + 'ark 26.12.0-1\n', before.split('\n', 1)[1]]:
            with self.subTest(after=after):
                self.assertNotEqual(self.check_image(before, after).returncode, 0)

    def test_corrupt_fallback_is_rejected_before_installation(self):
        self.fake('curl', """
while [[ $1 != --output ]]; do shift; done
echo invalid > "$2"
""")
        result = self.check_image(self.original, self.original)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('FAILED', result.stdout)
        self.assertFalse(list((self.root / 'var/tmp').iterdir()))
