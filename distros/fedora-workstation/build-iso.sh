#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
[[ $EUID == 0 && ( $# == 3 || $# == 4 ) ]]
iso=$(realpath -e "$1")
metadata=$(realpath -e "$2")
scripts=$(realpath "$(dirname "$0")/../../scripts")
mkdir "$3"
output=$(realpath "$3")
cp "$metadata" "$output/upstream-iso.json"
version=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$metadata")
[[ $version =~ ^[1-9][0-9]*$ ]]
variant=${4:-workstation}
case "$variant" in
    workstation)
        edition=Workstation session=gnome flag=--fedora
        managers=(gdm.service)
        desktop=(gnome-shell mutter) files=nautilus ;;
    kde)
        # Preserve Fedora’s Plasma defaults, artwork, applications and /etc/skel for new users.
        edition=KDE session=plasma flag=--fedora-kde
        managers=(sddm.service plasma-login-manager.service)
        desktop=(kwin plasma-workspace) files=dolphin ;;
    *) exit 1 ;;
esac
sha256sum "$iso" | cut -d ' ' -f1 > "$output/upstream-iso.sha256"
[[ $(cat "$output/upstream-iso.sha256") == "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' "$metadata")" ]]

stage=$(mktemp -d)
root=$stage/root
mkdir "$stage/iso"
mount -o loop,ro,nodev,nosuid,noexec "$iso" "$stage/iso"
# Fedora ships an EROFS root under the historical squashfs.img name.
mkdir "$stage/live" "$root"
mount -o loop,ro,nodev,nosuid,noexec "$stage/iso/LiveOS/squashfs.img" "$stage/live"
rsync -aHAX --numeric-ids --filter='-x security.selinux' "$stage/live/" "$root/"
umount "$stage/live" "$stage/iso"
guest() { LC_ALL=C chroot "$root" "$@"; }
test "$(guest sh -c '. /etc/os-release; echo "$ID $VERSION_ID $VARIANT_ID"')" = "fedora $version $variant"
test "$(guest rpm --eval '%{_arch}')" = x86_64
inventory() {
    guest rpm -qa --qf '%{NAME}\t%{EVR}.%{ARCH}\n' | LC_ALL=C sort
}


# Keep any boot or hardware package required by a retained desktop RPM.
remove_group() {
    local pattern=$1
    local -a packages
    mapfile -t packages < <(awk -v pattern="$pattern" '$1 ~ pattern {print $1}' "$stage/live.tsv")
    (( ${#packages[@]} )) || return 0
    if guest rpm -e --test "${packages[@]}"; then
        guest rpm -e --noscripts --notriggers "${packages[@]}"
        printf '%s\n' "${packages[@]}" >> "$stage/removed"
    else
        echo "Keeping required group: $pattern"
    fi
}
touch "$stage/removed"
mount -t tmpfs tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/urandom" c 1 9
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"
inventory > "$stage/live.tsv"
# Keep general-purpose launchers unless the ISO binds them to the installer.
installer='anaconda(-.*)?|kdump-anaconda-addon|libreport-anaconda|livecd-tools|livesys-scripts|dracut-live'
if guest rpm -q slitherer >/dev/null && guest rpm -qR slitherer | grep -E '^anaconda-webui([[:space:]]|$)' >/dev/null; then
    installer+='|slitherer'
fi
if [[ $variant == workstation ]]; then
    installer+='|fedora-welcome'
fi
remove_group "^($installer)$"
remove_group '^(virtualbox-guest-additions|kernel(-core|-modules(-core|-extra)?)?)$'
remove_group '^(linux-firmware|.*-firmware|microcode_ctl)$'
# systemd-udev requires grubby, the GRUB tools and os-prober.
remove_group '^(grub2(-pc.*|-efi-.*|-tools-extra|-tools-efi)?|shim-(ia32|x64)|efibootmgr)$'
guest ldconfig
guest glib-compile-schemas /usr/share/glib-2.0/schemas
guest update-desktop-database /usr/share/applications
umount "$root/proc" "$root/dev"

: > "$root/etc/fstab"
rm -rf "$root/.profile" "$root"/boot/* "$root/etc/xdg/autostart/liveinst-setup.desktop"
if guest id liveuser >/dev/null 2>&1; then guest userdel liveuser; fi
python3 "$scripts/sanitize-rootfs.py" "$root"
bash "$scripts/configure-native-wsl.sh" "$root"
# Fedora's tty1 console opens the WSX virtual input devices before the desktop.
systemctl --root="$root" mask livesys.service livesys-late.service "${managers[@]}" kmsconvt@tty1.service
test "$(readlink "$root/etc/systemd/system/kmsconvt@tty1.service")" = /dev/null
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root" "$flag"
for tool in modinfo modprobe insmod rmmod runuser; do
    guest test -x "/usr/bin/$tool"
done
test -s "$root/usr/share/wayland-sessions/$session.desktop"
compgen -G "$root/usr/share/vulkan/icd.d/virtio_icd*.json" >/dev/null
inventory > "$output/installed-packages.tsv"
awk 'FILENAME == ARGV[1] {drop[$1] = 1; next} !($1 in drop)' \
    "$stage/removed" "$stage/live.tsv" > "$stage/expected.tsv"
diff -u "$stage/expected.tsv" "$output/installed-packages.tsv"
if grep -E '^(anaconda(-.*)?|livesys-scripts|dracut-live|kernel(-core|-modules.*)?|virtualbox-guest-additions)[[:space:]]' "$output/installed-packages.tsv"; then
    echo 'Unexpected Live or physical boot packages remain' >&2
    exit 1
fi
# VARIANT_ID is checked above. RPM names need not match the variant ID.
guest rpm -qf /usr/lib/os-release
guest rpm -q "${desktop[@]}" "$files" firefox python3 sudo
guest rpm -V --noscripts "${desktop[@]}" mesa-vulkan-drivers xorg-x11-server-Xwayland \
    > "$output/graphics-verification.txt" || { cat "$output/graphics-verification.txt"; exit 1; }
image="WSX-Fedora-$edition-$version-desktop.wsl"
tar -C "$root" --numeric-owner --acls --xattrs '--xattrs-include=*' --selinux --format=pax -czf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
(cd "$output" && sha256sum "$image" *.json *.txt *.tsv *.sha256 > SHA256SUMS)
rm -rf "$stage"
