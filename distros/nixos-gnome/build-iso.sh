#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
trap 'echo "NixOS build failed at line $LINENO: $BASH_COMMAND" >&2' ERR
[[ $EUID == 0 && $# == 2 && ! -e /nix/store ]]
inputs=$(realpath -e "$1")
mkdir "$2"
output=$(realpath "$2")
recipe=$(realpath "$(dirname "$0")")
scripts=$(realpath "$recipe/../../scripts")
cp "$inputs/iso.json" "$output/upstream-iso.json"
version=$(jq -er .version "$inputs/iso.json")
[[ $version =~ ^[0-9]{2}\.(05|11)$ ]]
sha256sum "$inputs/desktop.iso" | cut -d ' ' -f1 > "$output/upstream-iso.sha256"
[[ $(cat "$output/upstream-iso.sha256") == "$(jq -er .sha256 "$inputs/iso.json")" ]]

# Use the ISO's read-only store as the lower layer of a disposable build store.
stage=$(mktemp -d)
chmod 755 "$stage"
root=$stage/root
mkdir -p "$stage"/{iso,live,upper,work,nixpkgs,config/NixOS-WSL,root} /nix/store
mount -o loop,ro,nodev,nosuid,noexec "$inputs/desktop.iso" "$stage/iso"
mount -o loop,ro,nodev,nosuid "$stage/iso/nix-store.squashfs" "$stage/live"
mount -t overlay overlay -o "lowerdir=$stage/live,upperdir=$stage/upper,workdir=$stage/work" /nix/store
tar -xf "$inputs/nixexprs.tar.xz" --strip-components=1 -C "$stage/nixpkgs"
tar -xf "$inputs/wsl.tar.gz" --strip-components=1 -C "$stage/config/NixOS-WSL"
sed "s/@version@/$version/" "$recipe/configuration.nix" > "$stage/config/configuration.nix"
test "$(cat "$stage/nixpkgs/.version")" = "$version"
grep -q "^$(jq -r '.build | split(".")[1]' "$inputs/iso.json")" "$stage/nixpkgs/.git-revision"

# The ISO ships Nix and the registration database needed to reuse its closures.
nixbin=$(find /nix/store -mindepth 3 -maxdepth 3 -path '*/bin/nix-store' -print -quit)
export PATH="${nixbin%/*}:$PATH" NIX_PATH="nixpkgs=$stage/nixpkgs:nixos-config=$stage/config/configuration.nix"
export NIX_CONFIG='build-users-group =
max-jobs = 2
cores = 2'
nix-store --load-db < /nix/store/nix-path-registration
system=$(nix-build '<nixpkgs/nixos>' -A system --no-out-link)
tools=$(nix-build '<nixpkgs>' -A nixos-install-tools --no-out-link)
"$tools/bin/nixos-install" --root "$root" --no-root-passwd --system "$system" --substituters ""
mkdir -p "$root/etc/nixos"
cp -a "$stage/config/." "$root/etc/nixos/"

mkdir -p "$root/tmp" "$root/var/tmp"
# Resolve NixOS absolute /etc/static links inside the guest. Expose the
# validated file to the generic host-side sanitizer, then restore the link.
chroot "$root" /usr/bin/python3 -IB -c '
import platform
assert platform.freedesktop_os_release()["ID"] == "nixos"
print(open("/etc/os-release").read())
' > "$stage/os-release"
mv "$root/etc/os-release" "$stage/original-os-release"
install -m644 "$stage/os-release" "$root/etc/os-release"
python3 "$scripts/sanitize-rootfs.py" "$root"
mv -Tf "$stage/original-os-release" "$root/etc/os-release"
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root" --nixos
chroot "$root" /usr/bin/python3 -IB - <<'PY'
import configparser
import json
import os
with open("/etc/firefox/policies/policies.json") as policy:
    prefs = json.load(policy)["policies"]["Preferences"]
    assert prefs["dom.webgpu.enabled"] == {"Value": True, "Status": "default"}
conf = configparser.ConfigParser()
conf.read('/etc/wsl.conf')
assert conf.getboolean('boot', 'systemd') and conf['user']['default'] == 'root'
assert not conf.getboolean('general', 'guiApplications')
assert not conf.getboolean('interop', 'appendWindowsPath')
assert os.access('/sbin/init', os.X_OK)
# PAM needs unix_chkpwd from the NixOS wrapper mount at first WSL login.
with open('/etc/systemd/system/run-wrappers.mount') as unit:
    assert 'Where=/run/wrappers' in unit.read().splitlines()
assert os.readlink('/usr/bin/wslpath') == '/init'
for directory, tools in {
    '/usr/bin': 'head python3 nsenter mount umount modinfo modprobe insmod rmmod runuser '
                'systemctl systemd-run loginctl udevadm setfacl pw-cat dbus-update-activation-environment gnome-shell',
    '/usr/sbin': 'useradd chpasswd runuser modinfo',
}.items():
    for tool in tools.split():
        path = os.path.join(directory, tool)
        assert os.access(path, os.X_OK), path
PY
# Keep only the installed system. Check the store identities of the desktop
# against the ISO, including outputs such as Mesa's separate driver package.
nix-store -qR "$system" | sort > "$stage/closure"
awk -F/ '{print $4 "\t" substr($4,34)}' "$stage/closure" > "$output/installed-packages.tsv"
for name in gnome-shell mutter mesa xwayland nautilus; do
    path=$(grep -m1 -E "^/nix/store/[a-z0-9]{32}-$name-[0-9]+(\\.[0-9]+)+$" "$stage/closure")
    test -d "$stage/live/${path##*/}"
    test -d "$root$path"
    printf '%s\t%s\n' "$name" "${path##*-$name-}" >> "$output/installed-packages.tsv"
done
test -n "$(find "$root/nix/store" -name 'virtio_icd*.json' -print -quit)"
test -n "$(find "$root/nix/store" -path '*/wayland-sessions/gnome.desktop' -print -quit)"
if grep -E '/[a-z0-9]{32}-(calamares|linux-firmware|grub|linux)-[0-9]' "$stage/closure"; then exit 1; fi
image="WSX-NixOS-$version-desktop.wsl"
tar -C "$root" --numeric-owner --acls --xattrs '--xattrs-include=*' --format=pax -czf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
(cd "$output" && sha256sum "$image" *.json *.tsv *.sha256 > SHA256SUMS)
