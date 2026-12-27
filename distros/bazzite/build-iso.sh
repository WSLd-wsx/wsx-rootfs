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
version=$(jq -er .version "$metadata")
digest=$(jq -er .deployment "$metadata")
[[ $version =~ ^[1-9][0-9]\.[0-9]{8}$ && $digest =~ ^[a-f0-9]{64}$ ]]
sha256sum "$iso" | cut -d ' ' -f1 > "$output/upstream-iso.sha256"
[[ $(cat "$output/upstream-iso.sha256") == "$(jq -er .sha256 "$metadata")" ]]

stage=$(mktemp -d)
root=$stage/root
mkdir "$stage/iso" "$stage/live" "$root"
mount -o loop,ro,nodev,nosuid,noexec "$iso" "$stage/iso"
mount -o loop,ro,nodev,nosuid,noexec "$stage/iso/LiveOS/squashfs.img" "$stage/live"
# The Live environment contains installer overrides. Use its offline app set
# with the official installed system, rebased to the verified stable digest.
apps=$stage/live/var/lib/flatpak
test -d "$apps/app/org.mozilla.firefox"
test -d "$apps/app/org.kde.okular"
rsync -aHAX --numeric-ids --filter='-x security.selinux' "$apps/" "$stage/flatpak/"
umount "$stage/live" "$stage/iso"

ref=ghcr.io/ublue-os/bazzite@sha256:$digest
for attempt in 1 2 3; do
    if image_id=$(podman pull --quiet "$ref"); then break; fi
    (( attempt < 3 )) || exit 1
    sleep 10
done
system=$(podman image mount "$image_id")
rsync -aHAX --numeric-ids --filter='-x security.selinux' \
    --exclude=/boot/ --exclude=/usr/lib/modules/ --exclude=/usr/lib/firmware/ \
    --exclude=/usr/src/kernels/ "$system/" "$root/"
podman image unmount "$image_id"
podman image rm "$image_id"
mkdir -p "$root"/{boot,dev,proc,sys,run,tmp,var/{lib,tmp,home,roothome}}
rm -rf "$root/var/lib/flatpak"
mv "$stage/flatpak" "$root/var/lib/flatpak"
# bootc normally supplies these writable locations via the deployment.
for dir in root home; do
    if [[ -L $root/$dir ]]; then unlink "$root/$dir"; fi
    mkdir -p "$root/$dir"
done
chmod 700 "$root/root"
guest() { LC_ALL=C chroot "$root" "$@"; }
guest sh -ec 'for dir in /opt /usr/local /srv /mnt /media; do
    if test -L "$dir"; then mkdir -p "$(readlink -m "$dir")"; fi
done'
guest cat /etc/os-release
guest sh -ec '. /etc/os-release; test "$ID" = bazzite && test "${VERSION_ID%%.*}" = "$1"' sh "${version%%.*}"
test "$(guest rpm --eval '%{_arch}')" = x86_64
guest rpm -q kwin plasma-workspace dolphin steam mesa-vulkan-drivers terra-xorg-x11-server-Xwayland python3 sudo
guest rpm -qa --qf '%{NAME}\t%{EVR}.%{ARCH}\n' | LC_ALL=C sort > "$output/installed-packages.tsv"
test -s "$root/usr/share/wayland-sessions/plasma.desktop"
compgen -G "$root/usr/share/vulkan/icd.d/virtio_icd*.json" >/dev/null
: > "$root/etc/fstab"
python3 "$scripts/sanitize-rootfs.py" "$root"
bash "$scripts/configure-native-wsl.sh" "$root"
systemctl --root="$root" mask sddm.service bootc-fetch-apply-updates.timer \
    rpm-ostreed-automatic.timer ublue-update.timer systemd-oomd.service
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root" --bazzite
image="WSX-Bazzite-$version-desktop.wsl"
tar -C "$root" --numeric-owner --acls --xattrs '--xattrs-include=*' --selinux --format=pax -I "pigz -1" -cf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
(cd "$output" && sha256sum "$image" *.json *.tsv *.sha256 > SHA256SUMS)
rm -rf "$stage"
