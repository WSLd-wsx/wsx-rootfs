#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later OR Apache-2.0
"""Stage the WSX launcher and input receiver alongside Ubuntu graphics packages."""
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys


root = Path(sys.argv[1]).resolve(strict=True)
source = Path(__file__).resolve().parents[1]
component = root / 'usr/lib/wsx/runtime/session-tools'
receiver = component / 'bin/wsx-input-guest'
receiver.parent.mkdir(parents=True)
subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                '-I' + str(source / 'vendor/rvgpu/include'),
                str(source / 'guest/input.c'), '-o', str(receiver)], check=True)
receiver.chmod(0o755)
manifest = {'files': {'bin/wsx-input-guest': hashlib.sha256(receiver.read_bytes()).hexdigest()}}
(component / 'manifest.json').write_text(json.dumps(manifest, sort_keys=True) + '\n')
runpy.run_path(source / 'scripts/stage-protocol.py')['stage'](root, 'mutter', system_graphics=True)
