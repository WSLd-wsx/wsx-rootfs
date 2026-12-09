#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Update the Ubuntu 26.10 ISO seed with the tested Firefox graphics stack."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml


# Keep the signed revisions reproducible and track their tested refresh channels.
SNAPS = (
    ("core26", "848", "latest/stable"),
    ("gnome-core26", "40", "latest/stable"),
    ("mesa-2604", "360", "latest/beta"),
    ("firefox", "9303", "latest/stable"),
)


def update_seed(seed):
    manifest = seed / "seed.yaml"
    data = yaml.safe_load(manifest.read_text())
    entries = data["snaps"]
    if not {"snapd", "firefox", "gtk-common-themes"}.issubset(
        {entry["name"] for entry in entries}
    ):
        raise ValueError("The ISO seed is missing Firefox or its shared prerequisites")

    replaced = {name for name, _, _ in SNAPS}
    with TemporaryDirectory(dir=seed.parent) as work:
        downloads = Path(work)
        staged = []
        for name, revision, channel in SNAPS:
            stem = f"{name}_{revision}"
            subprocess.run(
                ["snap", "download", name, f"--revision={revision}", f"--basename={stem}"],
                cwd=downloads, check=True,
            )
            staged.append({"name": name, "channel": channel, "file": f"{stem}.snap"})
        for entry in staged:
            image = entry["file"]
            assertion = f"{Path(image).stem}.assert"
            (downloads / image).replace(seed / "snaps" / image)
            (downloads / assertion).replace(seed / "assertions" / assertion)

    data["snaps"] = [entry for entry in entries if entry["name"] not in replaced] + staged
    manifest.write_text(yaml.safe_dump(data, sort_keys=False))
    retained = {entry["file"] for entry in data["snaps"]}
    for entry in entries:
        image = entry["file"]
        if entry["name"] in replaced and image not in retained:
            (seed / "snaps" / image).unlink()
            (seed / "assertions" / f"{Path(image).stem}.assert").unlink(missing_ok=True)


if __name__ == "__main__":
    update_seed(Path(sys.argv[1]))
