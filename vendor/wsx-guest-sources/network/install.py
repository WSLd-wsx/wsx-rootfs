#!/usr/bin/env python3
"""Apply the reviewed Omarchy WSL presentation adapter without changing networking."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Omarchy v4.5.0, commit ac2690cd7be4f47e4a255f5e2e78d904d436b068.
PROFILE_450 = {
    'shell/plugins/panels/network/Panel.qml': {
        'before': '8beba301a1d87db144543ad888226099c3dd1c2999f2a52106964b5851959adb',
        'after': '347f32a92a471ec7aab73130c99dfd6ed0143638f93f3bf7620bc76caa6505bc',
    },
    'install/user/first-run/wifi.sh': {
        'before': 'af88e353b3ff5d347a2399c9bcbe1be134540329362125aa29e5b2084d9eaa25',
        'after': 'e43b77b52028c4625c008eb548f18f36de1088e6483b5f03245a38a40f09485f',
    },
}


# These panels use the 4.0.6 patch and the same first-run script.
EARLY_40_PANELS = (
    # 4.0.1
    {
        'before': 'b6fe8c8b75460074c8bf4942ed541e650f72102cdb4b6f772b6da9ace9bb15b9',
        'after': '5a76fa57b79f742da9608adc23a2eff75df502e0f6aadf6eb7452e461c2504a9',
    },
    # 4.0.2 through 4.0.4
    {
        'before': '84d81680cfd2e06b4f07d40129c7e40e6e173e9d4794471c003e14a8f1b1e693',
        'after': '532c578dd3c676bee0eb8653f5d1dd95cc3ec096e4e87bb055095829d3ed6cbc',
    },
)


def reviewed_profiles(here):
    for profile in (here, here / 'omarchy-4.0.6', here / 'omarchy-4.6.0',
                    here / 'omarchy-4.6.3'):
        manifest = profile / 'manifest.json'
        if not manifest.is_file():
            continue
        files = json.loads(manifest.read_text())['files']
        yield profile, files
        if profile.name == 'omarchy-4.0.6':
            for panel in EARLY_40_PANELS:
                yield profile, {**files, 'shell/plugins/panels/network/Panel.qml': panel}
    yield here / 'omarchy-4.5.0', PROFILE_450


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('omarchy', type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    for profile, files in reviewed_profiles(here):
        if all((args.omarchy / relative).is_file() and
               sha(args.omarchy / relative) in (hashes['before'], hashes['after'])
               for relative, hashes in files.items()):
            break
    else:
        raise RuntimeError('Omarchy source differs from all reviewed network adapters')
    # Select only a complete exact-match profile before changing any file.
    suffix = '.before-wsx-network' + ('' if profile == here else '-' + profile.name)
    for relative, hashes in files.items():
        target = args.omarchy / relative
        if sha(target) == hashes['after']:
            continue
        backup = target.with_name(target.name + suffix)
        if backup.exists():
            if sha(backup) != hashes['before']:
                raise RuntimeError('Existing backup differs: ' + str(backup))
        else:
            shutil.copy2(target, backup)
        subprocess.run(['patch', '--batch', '--fuzz=0', '-p1', '-d', str(args.omarchy),
                        '-i', str(profile / (target.name + '.patch'))], check=True)
        if sha(target) != hashes['after']:
            raise RuntimeError('Patched source hash mismatch: ' + relative)
    print('WSL shell adapter installed; IP addresses, routes and DNS unchanged.')


if __name__ == '__main__':
    main()
