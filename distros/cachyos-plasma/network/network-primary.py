# SPDX-License-Identifier: GPL-2.0-or-later
"""Expose the WSL default link to Plasma without changing the kernel network."""
import json
import os
from pathlib import Path
import re
import subprocess
import time


def default_link(routes):
    candidates = [r for r in routes if re.fullmatch(r'eth[0-9]+', r.get('dev', ''))
                  and 'linkdown' not in r.get('flags', []) and r.get('dst') == 'default']
    return min(candidates, key=lambda r: r.get('metric', 0), default=None)


def main():
    # Only operate inside the restricted NetworkManager unit.
    status = dict(line.split(':', 1) for line in Path('/proc/self/status').read_text().splitlines())
    if int(status['CapBnd'], 16) or int(status['CapEff'], 16):
        raise SystemExit('Refusing to run with network administration capabilities')
    os.environ['LC_ALL'] = 'C'
    for _ in range(20):
        link = default_link(json.loads(subprocess.check_output(
            ['/usr/bin/ip', '-j', '-4', 'route', 'show', 'default'])))
        if link:
            result = subprocess.run(
                ['/usr/bin/nmcli', '-g', 'GENERAL.STATE,GENERAL.CON-UUID', 'device', 'show', link['dev']],
                capture_output=True, text=True, timeout=4)
            fields = result.stdout.splitlines()
            if result.returncode == 0 and len(fields) == 2 and fields[0].startswith('100 '):
                # External connections alone do not participate in NM's primary
                # connection selection. Update only the generated runtime profile.
                if 'externally' in fields[0] and re.fullmatch(r'[0-9a-f-]{36}', fields[1]):
                    subprocess.run(['/usr/bin/nmcli', 'connection', 'modify', '--temporary',
                                    'uuid', fields[1], 'connection.autoconnect', 'no',
                                    'ipv4.route-metric', str(link.get('metric', 0)),
                                    'ipv6.method', 'ignore'], check=True, timeout=5)
                return
        time.sleep(0.25)


if __name__ == '__main__':
    main()
