"""Only approved rootfs workflows live in the source repository."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class WorkflowHistory(unittest.TestCase):
    def test_approved_rootfs_workflows_are_present(self):
        self.assertEqual(
            {p.name for p in (ROOT / '.github/workflows').glob('*.yml')},
            {'cachyos-plasma.yml', 'components.yml', 'omarchy.yml', 'promote-rootfs.yml',
             'wsx-bazzite-rootfs.yml', 'wsx-debian-rootfs.yml', 'wsx-fedora-rootfs.yml', 'wsx-fedora-kde-rootfs.yml', 'wsx-nixos-rootfs.yml', 'wsx-kali-rootfs.yml', 'wsx-popos-rootfs.yml', 'wsx-ubuntu-native-rootfs.yml', 'wsx-ubuntu-stock-rootfs.yml'},
        )
        self.assertEqual(list((ROOT/'.github/workflows').glob('*.yaml')),[])

if __name__=='__main__': unittest.main()
