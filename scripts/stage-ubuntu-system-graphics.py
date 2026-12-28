#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later OR Apache-2.0
"""Stage the WSX bootstrap and graphics profile alongside distribution graphics packages."""
from pathlib import Path
import runpy
import sys


root = Path(sys.argv[1]).resolve(strict=True)
stage_protocol = Path(__file__).with_name('stage-protocol.py')
stack = {('--fedora-kde',): 'fedora-system', ('--bazzite',): 'bazzite-system',
         ('--nixos',): 'nixos-system', ('--fedora',): 'fedora-system', (): 'ubuntu-system', ('--debian',): 'debian-system',
         ('--popos',): 'popos-system', ('--kali',): 'kali-system'}[tuple(sys.argv[2:])]
implementation = {'bazzite-system': 'plasma', 'popos-system': 'cosmic', 'kali-system': 'xfce'}.get(stack, 'mutter')
if sys.argv[2:] == ['--fedora-kde']:
    implementation = 'plasma'
runpy.run_path(stage_protocol)['stage'](root, implementation, system_graphics=True, desktop_stack=stack)
