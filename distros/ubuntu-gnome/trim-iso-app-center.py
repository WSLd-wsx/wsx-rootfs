#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Keep the App Center and Firefox seeds and remove unowned kernel files."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml


def trim_seed(root):
    snapd = root / "var/lib/snapd"
    seed = snapd / "seed"
    manifest = seed / "seed.yaml"
    data = yaml.safe_load(manifest.read_text())
    entries = {entry["name"]: entry for entry in data["snaps"]}
    desktop = {"snap-store", "firefox"}
    if missing := desktop - entries.keys():
        raise SystemExit(f"Desktop ISO is missing required Snaps: {sorted(missing)}")
    keep = desktop | ({"snapd"} & entries.keys())
    pending = list(keep)
    while pending:
        name = pending.pop()
        image = seed / "snaps" / entries[name]["file"]
        metadata = yaml.safe_load(subprocess.check_output(
            ["unsquashfs", "-cat", str(image), "meta/snap.yaml"]
        ))
        dependencies = set()
        base = metadata.get("base")
        if base and base != "none":
            dependencies.add(base)
        elif base is None and metadata.get("type", "app") == "app":
            dependencies.add("core")
        for plug in metadata.get("plugs", {}).values():
            if isinstance(plug, dict) and plug.get("interface") == "content":
                provider = plug.get("default-provider")
                if provider:
                    dependencies.add(provider.partition(":")[0])
        missing = dependencies - entries.keys()
        if missing:
            raise SystemExit(f"{name} needs Snap providers absent from ISO: {sorted(missing)}")
        pending.extend(dependencies - keep)
        keep.update(dependencies)

    data["snaps"] = [entry for entry in data["snaps"] if entry["name"] in keep]
    manifest.write_text(yaml.safe_dump(data, sort_keys=False))
    images = {entry["file"] for entry in data["snaps"]}
    for image in (seed / "snaps").glob("*.snap"):
        if image.name not in images:
            image.unlink()
    for directory in ("snaps", "cache"):
        path = snapd / directory
        if path.is_dir():
            shutil.rmtree(path)
    for name in ("state.json", "system-key"):
        (snapd / name).unlink(missing_ok=True)
    print(f"Retained ISO Snap seed: {', '.join(sorted(keep))}")


def trim_kernel(root):
    # Package-managed files are handled by APT in build-iso.sh. Check both
    # spellings of /lib because the ISO uses merged /usr.
    owned = set()
    for package in (root / "var/lib/dpkg/info").glob("*.list"):
        owned.update(package.read_text().splitlines())

    def remove_file(path):
        relative = "/" + path.relative_to(root).as_posix()
        if relative in owned or relative.removeprefix("/usr") in owned:
            print(f"Retained package-owned file: {relative}")
        else:
            path.unlink()
            print(f"Removed unowned bare-metal file: {relative}")

    kernel_release = r"[0-9][0-9.]*-[0-9]+-generic"
    for tree in (root / "usr/lib/modules").glob("*-generic"):
        if not re.fullmatch(kernel_release, tree.name) or not tree.is_dir() or tree.is_symlink():
            continue
        for path in sorted(tree.rglob("*"), key=lambda item: len(item.parts), reverse=True):
            if path.is_symlink() or path.is_file():
                remove_file(path)
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
        if not any(tree.iterdir()):
            tree.rmdir()

    boot_file = re.compile(rf"(?:vmlinuz|initrd\.img|System\.map|config)-{kernel_release}")
    for path in (root / "boot").iterdir():
        if boot_file.fullmatch(path.name) and (path.is_symlink() or path.is_file()):
            remove_file(path)


if __name__ == "__main__":
    image_root = Path(sys.argv[1])
    trim_kernel(image_root)
    if sys.argv[2:] != ["--kernel-only"]:
        trim_seed(image_root)
