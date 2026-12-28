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
[[ $version =~ ^20[0-9]{2}\.[1-9][0-9]*[a-z]?$ ]]
sha256sum "$iso" | cut -d ' ' -f1 > "$output/upstream-iso.sha256"
[[ $(cat "$output/upstream-iso.sha256") == "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$metadata")" ]]

stage=$(mktemp -d)
root=$stage/root
mkdir "$stage/iso"
mount -o loop,ro,nodev,nosuid,noexec "$iso" "$stage/iso"
unsquashfs -no-progress -d "$root" "$stage/iso/live/filesystem.squashfs"
umount "$stage/iso"
guest() { LC_ALL=C DEBIAN_FRONTEND=noninteractive chroot "$root" "$@"; }
test "$(guest sh -c '. /etc/os-release; echo "$ID"')" = kali
test "$(guest dpkg --print-architecture)" = amd64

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
# Keep the original Xfce session, themes, panel, application set and skeleton.
desktop=(kali-desktop-xfce kali-themes kali-defaults-desktop xfce4-session xfce4-panel xfdesktop4 xfwm4 xserver-xorg-core mesa-vulkan-drivers)
inventory() {
    guest dpkg-query -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' |
        awk -F '\t' '$3 == "installed" {print $1 "\t" $2}' | LC_ALL=C sort
}
defaults() {
    (cd "$root" && find etc/skel etc/xdg/xfce4 -type f -print0 |
        LC_ALL=C sort -z | xargs -0r sha256sum)
}
defaults > "$stage/defaults"
test -s "$stage/defaults"
inventory > "$stage/before"
guest dpkg --verify "${desktop[@]}" > "$stage/desktop-before"
# WSL supplies the kernel and virtual devices. Never autoremove dependencies.
guest dpkg-query -W -f='${Package}\t${db:Status-Status}\n' |
    awk '$2 == "installed" && $1 ~ /^(live-.*|kali-linux-firmware(-graphics)?|kali-desktop-live|virtualbox-guest-.*|open-vm-tools(-.*)?|calamares(-.*)?|user-setup|linux-(image|headers)-.*|firmware-.*|atmel-firmware|bluez-firmware|dahdi-firmware-nonfree|grub2?(-.*)?|os-prober|amd64-microcode|intel-microcode|iucode-tool)$/ {print $1}' |
    sort -u > "$stage/removable"
mapfile -t obsolete < "$stage/removable"
(( ${#obsolete[@]} ))
guest apt-get -s --no-download --no-install-recommends purge "${obsolete[@]}" > "$stage/plan"
awk '/^Inst / {exit 1} /^(Remv|Purg) / {sub(/:amd64$/, "", $2); print $2}' "$stage/plan" |
    sort -u > "$stage/planned"
diff -u "$stage/removable" "$stage/planned"

# Kali pins the Live kernel. Leave every other package hold intact.
guest apt-mark showhold > "$stage/held"
while read -r package; do
    if [[ $package == linux-image-* || $package == linux-headers-* ]] &&
        grep -Fxq "${package%:amd64}" "$stage/planned"; then
        guest apt-mark unhold "$package"
    fi
done < "$stage/held"
guest apt-get -y --no-download --no-install-recommends purge "${obsolete[@]}"
guest apt-get check
guest passwd -l root
if guest getent passwd kali >/dev/null; then guest userdel kali; fi
rm -f "$root/etc/sudoers.d/live" "$root/etc/sudoers.d/kali-live"
guest gcc -x c -O2 -Wall -Werror -shared -fPIC -o /xorg-probe.so - \
    -ldl -Wl,--no-as-needed -l:libdrm.so.2 -l:libgbm.so.1 < "$scripts/../guest/xorg-probe.c"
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
systemctl --root="$root" mask getty@tty1.service
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root" --kali
mv "$root/xorg-probe.so" "$root/usr/lib/wsx/xorg-probe.so"
test -s "$root/usr/share/xsessions/xfce.desktop"
test -x "$root/usr/bin/startxfce4"
compgen -G "$root/usr/share/vulkan/icd.d/virtio_icd*.json" >/dev/null
defaults > "$stage/final-defaults"
diff -u "$stage/defaults" "$stage/final-defaults"
inventory > "$output/installed-packages.tsv"
awk -F '\t' 'NR == FNR {drop[$1]=1; next} {name=$1; sub(/:amd64$/, "", name)} !(name in drop)' \
    "$stage/removable" "$stage/before" > "$stage/expected"
diff -u "$stage/expected" "$output/installed-packages.tsv"
guest dpkg --verify "${desktop[@]}" > "$stage/desktop-after"
diff -u "$stage/desktop-before" "$stage/desktop-after" | tee "$output/graphics-verification.txt"
guest dpkg --audit > "$output/dpkg-audit.txt"
for report in graphics-verification dpkg-audit; do
    cat "$output/$report.txt"
    test ! -s "$output/$report.txt"
done
image="WSX-Kali-$version-desktop.wsl"
tar -C "$root" --numeric-owner --acls --xattrs '--xattrs-include=*' --selinux --format=pax -czf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
(cd "$output" && sha256sum "$image" *.json *.txt *.tsv *.sha256 > SHA256SUMS)
rm -rf "$stage"
