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
if ! arch-chroot "$root" pacman -Q vulkan-virtio; then
  # The split Vulkan driver must match the exact Mesa build shipped by the ISO.
  version=$(arch-chroot "$root" pacman -Q mesa)
  version=${version#mesa }
  package="vulkan-virtio-$version-x86_64.pkg.tar.zst"
  printf 'Adding the signed Vulkan Virtio driver for Mesa %s\n' "$version"
  mkdir -p "$root/var/tmp/wsx-iso"
  for asset in "$package" "$package.sig"; do
    curl --fail --location --retry 3 \
      --output "$root/var/tmp/wsx-iso/$asset" \
      "https://archive.archlinux.org/packages/v/vulkan-virtio/${asset//:/%3A}"
  done
  printf '[options]\nArchitecture = auto\nSigLevel = Required\nLocalFileSigLevel = Required\n' > "$root/var/tmp/wsx-iso/pacman.conf"
  arch-chroot "$root" pacman -U --noconfirm --config /var/tmp/wsx-iso/pacman.conf "/var/tmp/wsx-iso/$package"
fi
arch-chroot "$root" pacman-conf > /output/rootfs-repositories.conf
arch-chroot "$root" pacman -Sl > /output/repository-packages.txt || :
# Remove disk boot artifacts before configuring the WSL-owned boot.
find "$root/boot" -mindepth 1 -delete
rm -f "$root/etc/crypttab" "$root/etc/fstab"
systemctl --root="$root" mask greetd.service kmsconvt@.service omarchy-shutdown-ramfs.timer
touch "$root/etc/wsx-omarchy-iso"
bash distros/omarchy/build-rootfs.sh --system-graphics --official-iso
