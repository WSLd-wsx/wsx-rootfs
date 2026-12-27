#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later OR Apache-2.0
"""Stage the WSX bootstrap and graphics profile alongside distribution graphics packages."""
from pathlib import Path
import runpy
import sys


root = Path(sys.argv[1]).resolve(strict=True)
stage_protocol = Path(__file__).with_name('stage-protocol.py')
stack = {(): 'ubuntu-system', ('--debian',): 'debian-system',
         ('--kali',): 'kali-system'}[tuple(sys.argv[2:])]
runpy.run_path(stage_protocol)['stage'](root, 'mutter', system_graphics=True, gnome_stack=stack)
