#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later OR Apache-2.0
"""Package the Guest protocol; internal layout never becomes a Host API."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def stage(root, implementation, system_graphics=False, desktop_stack="ubuntu-system"):
    target = root/'usr/lib/wsx'
    target.mkdir(parents=True, exist_ok=True)
    files = [('bootstrap-v2.py','bootstrap-v2.py'), ('adapter-store.py','adapter-store.py')]
    for source, name in files:
        shutil.copy2(ROOT/'guest'/source, target/name)
        (target/name).chmod(0o644)
    state = root/'var/lib/wsx'
    state.mkdir(parents=True, exist_ok=True)
    state.chmod(0o700)
    consumer = implementation if system_graphics else {'hyprland':'opaque-consumer', 'plasma':'kwin-opaque', 'mutter':'mutter-opaque'}[implementation]
    names = () if system_graphics else ('mesa', 'venus', consumer)
    components = {name:hashlib.sha256((target/'runtime'/name/'manifest.json').read_bytes()).hexdigest()
                  for name in names}
    profile = dict(schema_version=1, implementation=implementation, consumer=consumer,
                   component_manifests=components)
    if system_graphics:
        (target/'runtime').mkdir(exist_ok=True)
        profile.update(graphics_stack=desktop_stack if implementation in ('mutter', 'cosmic', 'xfce') or desktop_stack in ('bazzite-system', 'fedora-system') else 'arch-system',
                       consumer=implementation)
    (target/'guest-profile.json').write_text(json.dumps(profile,sort_keys=True,indent=2)+'\n')
    (target/'guest-profile.json').chmod(0o644)
