#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Enable WebGPU by default and expose the seeded Firefox Snap on first login."""
import json
from pathlib import Path
import sys


def configure(root):
    policy = root / 'etc/firefox/policies/policies.json'
    policy.parent.mkdir(parents=True, exist_ok=True)
    document = json.loads(policy.read_text()) if policy.exists() else {}
    preferences = document.setdefault('policies', {}).setdefault('Preferences', {})
    preferences.setdefault('dom.webgpu.enabled', {'Value': True, 'Status': 'default'})
    policy.write_text(json.dumps(document, indent=2) + '\n')

    # GNOME can discover this entry before snapd exports the desktop files.
    entry = root / 'usr/share/applications/firefox_firefox.desktop'
    if not entry.exists():
        entry.write_text(
            '[Desktop Entry]\n'
            'Type=Application\n'
            'Name=Firefox\n'
            'Icon=/snap/firefox/current/usr/lib/firefox/browser/chrome/icons/default/default128.png\n'
            'Exec=/usr/lib/wsx/launch-seeded-firefox %U\n'
            'Terminal=false\n'
            'Categories=Network;WebBrowser;\n'
            'MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;\n'
            'StartupNotify=true\n'
            'StartupWMClass=firefox\n'
        )
    launcher = root / 'usr/lib/wsx/launch-seeded-firefox'
    launcher.write_text(
        '#!/bin/sh\n'
        'set -eu\n'
        'remaining=120\n'
        'while [ ! -x /snap/firefox/current/usr/lib/firefox/firefox ] && [ "$remaining" -gt 0 ]; do\n'
        '    /usr/bin/sleep 1\n'
        '    remaining=$((remaining - 1))\n'
        'done\n'
        'exec /usr/bin/snap run firefox "$@"\n'
    )
    launcher.chmod(0o755)


if __name__ == '__main__':
    configure(Path(sys.argv[1]).resolve(strict=True))
