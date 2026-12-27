#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
[[ $EUID == 0 && $# == 3 ]]
iso=$(realpath -e "$1")
metadata=$(realpath -e "$2")
scripts=$(realpath "$(dirname "$0")/../../scripts")
mkdir "$3"
output=$(realpath "$3")
cp "$metadata" "$output/upstream-iso.json"
version=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$metadata")
[[ $version =~ ^[1-9][0-9]\.(04|10)$ ]]
sha256sum "$iso" | cut -d ' ' -f1 > "$output/upstream-iso.sha256"
[[ $(cat "$output/upstream-iso.sha256") == "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$metadata")" ]]

stage=$(mktemp -d)
root=$stage/root
mkdir "$stage/iso"
mount -o loop,ro,nodev,nosuid,noexec "$iso" "$stage/iso"
mapfile -t layers < <(find "$stage/iso" -mindepth 2 -maxdepth 2 -type f -path '*/casper*/filesystem.squashfs' -printf '%P\n')
(( ${#layers[@]} == 1 ))
printf '%s\n' "${layers[0]}" > "$output/iso-install-source.txt"
unsquashfs -no-progress -d "$root" "$stage/iso/${layers[0]}"
umount "$stage/iso"
guest() { LC_ALL=C DEBIAN_FRONTEND=noninteractive chroot "$root" "$@"; }
test "$(guest sh -c '. /etc/os-release; echo "$ID $VERSION_ID"')" = "pop $version"
test "$(guest dpkg --print-architecture)" = amd64

# These two protected metapackages require a physical kernel. Keep the
# COSMIC metapackage and its desktop dependencies across future autoremoves.
guest apt-mark manual pop-de-cosmic cosmic-session cosmic-comp mesa-vulkan-drivers xwayland
guest dpkg --force-remove-protected --purge pop-desktop pop-server

# Only remove installed Live, installer and physical boot packages.
guest dpkg-query -W -f='${Package}\t${db:Status-Status}\n' |
    awk '$2 == "installed" && $1 ~ /^(pop-installer(-dracut)?|distinst(-v2)?|libdistinst|linux-(generic|system76|firmware|(image|headers|modules)-.*)|firmware-sof-signed|system76-.*dkms|grub2?(-.*)?|os-prober|amd64-microcode|intel-microcode|iucode-tool|shim-signed|kernelstub|systemd-boot(-efi)?)$/ {print $1}' |
    sort -u > "$stage/removable"
mapfile -t obsolete < "$stage/removable"
(( ${#obsolete[@]} ))
guest apt-get -s --no-download purge "${obsolete[@]}" | tee "$stage/plan"
awk '/^Inst / {exit 1} /^(Remv|Purg) / {sub(/:amd64$/, "", $2); print $2}' "$stage/plan" |
    sort -u > "$stage/planned"
# Permit dependent physical-machine metapackages, never a desktop removal.
comm -13 "$stage/removable" "$stage/planned" | tee "$stage/extra"
if grep -Ev '^(pop-upgrade|pop-default-settings-ntsync|system76-power|dkms|efibootmgr|fwupd-signed)$' "$stage/extra"; then
    exit 1
fi

policy="$root/usr/sbin/policy-rc.d"
if [[ -e $policy || -L $policy ]]; then mv "$policy" "$stage/policy"; fi
printf '#!/bin/sh\nexit 101\n' > "$policy"
chmod 755 "$policy"
mount -t tmpfs tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/zero" c 1 5
mknod -m 666 "$root/dev/random" c 1 8
mknod -m 666 "$root/dev/urandom" c 1 9
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"
guest apt-get -y --no-download purge "${obsolete[@]}"
guest apt-get check
guest passwd -l root
if guest getent passwd pop-os >/dev/null; then guest userdel pop-os; fi
rm -f "$root/etc/sudoers.d/live" "$root/etc/sudoers.d/casper"
umount "$root/proc" "$root/dev"
rm "$policy"
if [[ -e $stage/policy || -L $stage/policy ]]; then mv "$stage/policy" "$policy"; fi

: > "$root/etc/fstab"
rm -rf "$root"/var/lib/apt/lists/*
python3 "$scripts/sanitize-rootfs.py" "$root"
bash "$scripts/configure-native-wsl.sh" "$root"
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root" --popos
grep -il cosmic "$root"/usr/share/wayland-sessions/*.desktop
guest sh -ec 'command -v cosmic-comp; command -v cosmic-session; command -v python3; command -v sudo'
compgen -G "$root/usr/share/vulkan/icd.d/virtio_icd*.json" >/dev/null
guest dpkg-query -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' |
    awk -F '\t' '$3 == "installed" {print $1 "\t" $2}' |
    LC_ALL=C sort > "$output/installed-packages.tsv"
guest dpkg --verify cosmic-comp cosmic-session libegl-mesa0 libgbm1 libgl1-mesa-dri mesa-vulkan-drivers xwayland > "$output/graphics-verification.txt"
guest dpkg --audit > "$output/dpkg-audit.txt"
for report in graphics-verification dpkg-audit; do
    cat "$output/$report.txt"
    test ! -s "$output/$report.txt"
done
image="WSX-PopOS-$version-desktop.wsl"
tar -C "$root" --numeric-owner --acls --xattrs '--xattrs-include=*' --selinux --format=pax -czf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
(cd "$output" && sha256sum "$image" *.json *.txt *.tsv *.sha256 > SHA256SUMS)
rm -rf "$stage"
