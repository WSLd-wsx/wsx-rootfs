#!/usr/bin/env python3
"""Identify one explicit CachyOS snapshot candidate and check completed Drafts."""
import argparse
from datetime import date
import json
from pathlib import Path
import re
import subprocess
from contract import identity
from operations_provenance import attach as attach_operations
from source_support import require_source_recipe
from release_access import completed_candidate

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--snapshot', required=True, help='Explicit internal WSX snapshot date YYYY.M.D')
p.add_argument('--revision', type=int, required=True)
p.add_argument('--system-graphics', action='store_true')
p.add_argument('--repo', required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
if not re.fullmatch(r'[0-9]{4}\.(?:[1-9]|1[0-2])\.(?:[1-9]|[12][0-9]|3[01])', a.snapshot):
    raise ValueError('Snapshot must be an explicit date YYYY.M.D without zero padding')
date(*map(int, a.snapshot.split('.')))
if a.revision < 1:
    raise ValueError('Revision must be positive')
if not a.system_graphics:
    require_source_recipe('WSX-cachyos-plasma')
lock = json.loads((ROOT/'distros/cachyos-plasma/upstream/source.json').read_text())
names = subprocess.check_output(['git', 'ls-files', '-z', '--cached', '--others', '--exclude-standard', 'scripts', 'distros/cachyos-plasma',
    'LICENSE', 'LICENSE-MAP.md', 'components', 'vendor', 'schema', 'guest', 'docs/licensing/OUTPUT-LICENSES.md','docs/licensing/PRIVATE-ARTIFACTS.md','docs/licensing/modules.json', 'docs/licensing/rules.json', 'docs/licensing/license-text-sources.json', 'docs/licensing/licenses'], cwd=ROOT).decode().split('\0')
hashes = {name: identity({'bytes': (ROOT/name).read_bytes().hex()}) for name in sorted(set(names)) if name and (ROOT/name).is_file()}
inputs = dict(distribution_id='WSX-cachyos-plasma', architecture='x86_64',
              wsx_revision=a.revision, snapshot=a.snapshot, installer_commit=lock['commit'],
              snapshot_kind='explicit-wsx-build-date-not-upstream-release', recipe_files=hashes)
if a.system_graphics:
    inputs['graphics_stack'] = 'arch-system'
inputs = attach_operations(inputs)
build_id = identity(inputs)
tag = 'WSX-cachyos-plasma-'+a.snapshot+'-r'+str(a.revision)
completed = completed_candidate(a.repo, tag, inputs['distribution_id'], build_id)
output = dict(inputs=inputs, build_identity=build_id, tag=tag, completed=completed,
              build_commit=subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip())
a.output.parent.mkdir(parents=True, exist_ok=True)
a.output.write_text(json.dumps(output, indent=2)+'\n')
print(json.dumps({'tag':tag, 'build_identity':build_id, 'completed':completed}))
