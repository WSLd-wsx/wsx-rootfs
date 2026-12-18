#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd /workspace
root=/output/rootfs
test -f "$root/etc/os-release"

# Keep the desktop and its package database from the installation image.
pacman -Syu --noconfirm --needed archlinux-keyring arch-install-scripts python curl gcc patch
pacman -Q > /output/build-packages.txt

# The ISO builds a keyring for each installation. Prepare a fresh target
# keyring before adding the WSX Vulkan driver; the sanitizer strips its secrets.
arch-chroot "$root" env OMARCHY_PATH=/usr/share/omarchy omarchy-apply-pacman stable
arch-chroot "$root" pacman-key --init
arch-chroot "$root" pacman-key --populate archlinux omarchy
arch-chroot "$root" pacman-conf > /output/rootfs-repositories.conf
arch-chroot "$root" pacman -Sl > /output/repository-packages.txt || :
# Remove disk boot artifacts before configuring the WSL-owned boot.
find "$root/boot" -mindepth 1 -delete
rm -f "$root/etc/crypttab" "$root/etc/fstab"
# The ISO may ship a custom unit under /etc, where systemctl writes its mask.
for unit in greetd.service kmsconvt@.service omarchy-shutdown-ramfs.timer; do
  path="$root/etc/systemd/system/$unit"
  if [[ -e "$path" || -L "$path" ]] && [[ $(readlink "$path" || :) != /dev/null ]]; then
    install -d "$root/usr/share/wsx/upstream/systemd"
    mv "$path" "$root/usr/share/wsx/upstream/systemd/$unit"
  fi
  systemctl --root="$root" mask "$unit"
done
touch "$root/etc/wsx-omarchy-iso"
bash distros/omarchy/build-rootfs.sh --system-graphics --official-iso
