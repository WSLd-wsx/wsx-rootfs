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
[[ $version =~ ^[1-9][0-9]*\.[0-9]+\.[0-9]+$ ]]
sha256sum "$iso" | cut -d ' ' -f1 > "$output/upstream-iso.sha256"
[[ $(cat "$output/upstream-iso.sha256") == "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$metadata")" ]]

stage=$(mktemp -d)
root=$stage/root
mkdir "$stage/iso"
mount -o loop,ro,nodev,nosuid,noexec "$iso" "$stage/iso"
unsquashfs -no-progress -d "$root" "$stage/iso/live/filesystem.squashfs"
umount "$stage/iso"
guest() { LC_ALL=C DEBIAN_FRONTEND=noninteractive chroot "$root" "$@"; }
test "$(guest sh -c '. /etc/os-release; echo "$ID $VERSION_ID"')" = "debian ${version%%.*}"
test "$(guest dpkg --print-architecture)" = amd64

inventory() {
    guest dpkg-query -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' |
        awk -F '\t' '$3 == "installed" {print $1 "\t" $2}' |
        LC_ALL=C sort
}
inventory > "$stage/live.tsv"

# Only remove installed Live, installer and physical boot packages.
guest dpkg-query -W -f='${Package}\t${db:Status-Status}\n' |
    awk '$2 == "installed" && $1 ~ /^(live-(boot|config|task|tools)(-.*)?|calamares(-.*)?|user-setup|linux-(image|headers)-.*|firmware-.*|atmel-firmware|bluez-firmware|dahdi-firmware-nonfree|grub2?(-.*)?|os-prober|amd64-microcode|intel-microcode|iucode-tool|plymouth|plymouth-label|dracut-install|initramfs-tools(-.*)?)$/ {print $1}' |
    sort -u > "$stage/removable"
mapfile -t obsolete < "$stage/removable"
(( ${#obsolete[@]} ))
guest apt-get -s --no-install-recommends purge "${obsolete[@]}" | tee "$stage/plan"
awk '/^Inst / {exit 1} /^(Remv|Purg) / {sub(/:amd64$/, "", $2); print $2}' "$stage/plan" |
    sort -u > "$stage/planned"
diff -u "$stage/removable" "$stage/planned"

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
guest apt-get -y --no-download --no-install-recommends purge "${obsolete[@]}"
guest apt-get check
umount "$root/proc" "$root/dev"
rm "$policy"
if [[ -e $stage/policy || -L $stage/policy ]]; then mv "$stage/policy" "$policy"; fi

# WSX Guest control invokes these tools by absolute path, including before login.
for tool in modinfo modprobe insmod rmmod runuser; do
    if [[ ! -x "$root/usr/bin/$tool" ]]; then
        test -x "$root/usr/sbin/$tool"
        ln -s "../sbin/$tool" "$root/usr/bin/$tool"
    fi
    guest "/usr/bin/$tool" --version
done

: > "$root/etc/fstab"
rm -rf "$root"/var/lib/apt/lists/*
python3 "$scripts/sanitize-rootfs.py" "$root"
bash "$scripts/configure-native-wsl.sh" "$root"
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root" --debian
test -s "$root/usr/share/wayland-sessions/gnome.desktop"
compgen -G "$root/usr/share/vulkan/icd.d/virtio_icd*.json" >/dev/null
inventory > "$output/installed-packages.tsv"
# The remaining package names and versions must match the original Live desktop.
awk -F '\t' 'NR == FNR {drop[$1] = 1; next}
    {name = $1; sub(/:[^:]+$/, "", name); if (!(name in drop)) print}' \
    "$stage/removable" "$stage/live.tsv" > "$stage/expected.tsv"
diff -u "$stage/expected.tsv" "$output/installed-packages.tsv"
mapfile -t mutter < <(awk '$1 ~ /^libmutter-[0-9]+-0(:amd64)?$/ {print $1}' "$output/installed-packages.tsv")
(( ${#mutter[@]} == 1 ))
guest dpkg --verify gnome-shell "${mutter[0]}" libegl-mesa0 libgbm1 libgl1-mesa-dri mesa-vulkan-drivers xwayland > "$output/graphics-verification.txt"
guest dpkg --audit > "$output/dpkg-audit.txt"
for report in graphics-verification dpkg-audit; do
    cat "$output/$report.txt"
    test ! -s "$output/$report.txt"
done
image="WSX-Debian-$version-desktop.wsl"
tar -C "$root" --numeric-owner --acls --xattrs '--xattrs-include=*' --selinux --format=pax -czf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
(cd "$output" && sha256sum "$image" *.json *.txt *.tsv *.sha256 > SHA256SUMS)
rm -rf "$stage"
