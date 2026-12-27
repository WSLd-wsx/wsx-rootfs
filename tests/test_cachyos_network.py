"""Check the WSL network presentation used by the native Plasma applet."""
from pathlib import Path
import runpy
import unittest

RECIPE = Path(__file__).resolve().parents[1] / 'distros/cachyos-plasma'
NETWORK = RECIPE / 'network'
default_link = runpy.run_path(str(NETWORK / 'network-primary.py'))['default_link']


class CachyNetworkTests(unittest.TestCase):
    def test_lowest_metric_live_wsl_interface(self):
        routes = [dict(dst='default', dev='eth0', metric=35),
                  dict(dst='default', dev='eth1', metric=1),
                  dict(dst='default', dev='eth2', flags=['linkdown']),
                  dict(dst='default', dev='lo'),
                  dict(dst='192.0.2.0/24', dev='eth0')]
        self.assertEqual(default_link(routes), routes[1])
        self.assertEqual(default_link(routes[:1]), routes[0])
        self.assertIsNone(default_link(routes[2:]))
        self.assertIsNone(default_link([]))

    def test_native_service_cannot_manage_wsl_routes_or_dns(self):
        unit = (NETWORK / '90-wsx-wsl.conf').read_text().splitlines()
        for item in ('CapabilityBoundingSet=', 'NoNewPrivileges=yes',
                     'ProtectKernelTunables=yes', 'ProtectSystem=strict'):
            self.assertIn(item, unit)
        config = (NETWORK / '90-wsx.conf').read_text().splitlines()
        for item in ('dns=none', 'rc-manager=unmanaged', 'keep-configuration=yes',
                     'no-auto-default=*', 'auth-polkit=root-only'):
            self.assertIn(item, config)
        recipe = (RECIPE / 'configure-rootfs.sh').read_text()
        self.assertLess(recipe.index('configure-native-wsl.sh'),
                        recipe.index('unmask NetworkManager.service'))
        self.assertIn('mask NetworkManager-wait-online.service', recipe)
