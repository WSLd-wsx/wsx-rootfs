"""Network profiles must select complete exact matches and remain idempotent."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('network_installer', ROOT / 'vendor/wsx-guest-sources/network/install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


class NetworkProfiles(unittest.TestCase):
    def test_reviewed_network_sources(self):
        profiles = list(installer.reviewed_profiles(Path(installer.__file__).parent))
        panel = 'shell/plugins/panels/network/Panel.qml'
        wifi = 'install/user/first-run/wifi.sh'
        expected = {
            # Upstream panel and first-run SHA-256 prefixes, grouped by identical inputs.
            '0f34423d4879': '22a63b336590',  # 4.0.0
            'b6fe8c8b7546': '4cc2621157be',  # 4.0.1
            '84d81680cfd2': '4cc2621157be',  # 4.0.2 to 4.0.4
            '1e551a8d1095': '4cc2621157be',  # 4.0.5 and 4.0.6
            '8beba301a1d8': 'af88e353b3ff',  # 4.5.0
            '1956d6c14a2c': '4c66d0751bfd',  # 4.6.0 and 4.6.1
            '3bad4af1c82b': '4c66d0751bfd',  # 4.6.3
        }
        for profile, files in profiles:
            for name in (panel, wifi):
                self.assertTrue((profile / (Path(name).name + '.patch')).is_file())
                for key in ('before', 'after'):
                    self.assertRegex(files[name][key], '^[0-9a-f]{64}$')
        actual = {files[panel]['before'][:12]: files[wifi]['before'][:12]
                  for _, files in profiles}
        self.assertLessEqual(expected.items(), actual.items())

    def test_reuse_allows_only_exact_recorded_provenance_update(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        self.addCleanup(sys.path.remove, str(ROOT / 'scripts'))
        spec = importlib.util.spec_from_file_location('reuse_network_test', ROOT / 'scripts/reuse-components.py')
        reuse = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reuse)
        original = 'b3278806dd5622b36944dadf49031d540fccdc2ad87f6643e7d06b3e7b1d1b7e'
        legacy_current = 'def155a5b243d32e41be9d17e32d969b73533ad89a80c4be17f98ebf6377caa4'
        with patch.object(reuse, 'sha', return_value=legacy_current):
            self.assertTrue(reuse.collection_only_change(ROOT, 'docs/provenance.json', original))
        self.assertFalse(reuse.collection_only_change(ROOT, 'docs/provenance.json', original))
        self.assertFalse(reuse.collection_only_change(ROOT, 'docs/provenance.json', '0' * 64))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'docs').mkdir()
            (root / 'docs/provenance.json').write_text('{}')
            self.assertFalse(reuse.collection_only_change(root, 'docs/provenance.json', original))

    def test_new_profile_requires_all_hashes_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            adapter = root / 'adapter'
            profile = adapter / 'omarchy-4.5.0'
            profile.mkdir(parents=True)
            source = root / 'source'
            source.mkdir()
            target = source / 'panel'
            target.write_text('before\n')
            other = source / 'wifi'
            other.write_text('unchanged\n')
            (profile / 'panel.patch').write_text('--- a/panel\n+++ b/panel\n@@ -1 +1 @@\n-before\n+after\n')
            sha = lambda text: hashlib.sha256(text.encode()).hexdigest()
            files = {'panel': {'before': sha('before\n'), 'after': sha('after\n')},
                     'wifi': {'before': sha('unchanged\n'), 'after': sha('unchanged\n')}}
            with patch.object(installer, '__file__', str(adapter / 'install.py')), \
                 patch.object(installer, 'PROFILE_450', files), \
                 patch.object(sys, 'argv', ['install.py', str(source)]):
                other.write_text('unexpected\n')
                with self.assertRaisesRegex(RuntimeError, 'differs from all reviewed'):
                    installer.main()
                self.assertEqual(target.read_text(), 'before\n')
                other.write_text('unchanged\n')
                installer.main()
                installer.main()
                self.assertEqual(target.read_text(), 'after\n')
                self.assertEqual((source / 'panel.before-wsx-network-omarchy-4.5.0').read_text(), 'before\n')


if __name__ == '__main__':
    unittest.main()
