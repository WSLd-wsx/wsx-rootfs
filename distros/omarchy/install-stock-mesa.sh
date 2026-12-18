#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

root=$1
version=1:26.3.1-3
stage=$(mktemp -d "$root/var/tmp/wsx-mesa.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
guest_stage="${stage#"$root"}"

# Keep installed split packages in lockstep, including multilib if present.
name_list=$(
  {
    printf '%s\n' mesa vulkan-virtio vulkan-mesa-implicit-layers
    awk '
      $0 == "%NAME%" { getline name }
      $0 == "%BASE%" { getline base; if (base == "mesa" || base == "lib32-mesa") print name }
    ' "$root"/var/lib/pacman/local/*/desc
  } | sort -u
)
mapfile -t names <<< "$name_list"

packages=()
for name in "${names[@]}"; do
  if [[ $(arch-chroot "$root" pacman -Q "$name" 2>/dev/null || :) == "$name $version" ]]; then
    continue
  fi
  package="$name-$version-x86_64.pkg.tar.zst"
  for asset in "$package" "$package.sig"; do
    printf 'Fetching %s\n' "$asset"
    fetch=(curl --fail --silent --show-error --location --connect-timeout 12 --max-time 180
           --retry-all-errors --retry-delay 3 --output "$stage/$asset")
    "${fetch[@]}" --retry 1 "https://geo.mirror.pkgbuild.com/extra/os/x86_64/${asset//:/%3A}" ||
      "${fetch[@]}" --retry 6 "https://archive.archlinux.org/packages/${name:0:1}/$name/${asset//:/%3A}"
  done
  packages+=("$guest_stage/$package")
done

if (( ${#packages[@]} )); then
  printf '[options]\nArchitecture = auto\nSigLevel = Required\nLocalFileSigLevel = Required\n' > "$stage/pacman.conf"
  arch-chroot "$root" pacman -U --noconfirm --config "$guest_stage/pacman.conf" "${packages[@]}"
fi

for name in "${names[@]}"; do
  installed=$(arch-chroot "$root" pacman -Q "$name")
  if [[ "$installed" != "$name $version" ]]; then
    printf 'Expected %s %s, found %s\n' "$name" "$version" "$installed" >&2
    exit 1
  fi
  printf '%s\n' "$installed"
done

# Pacman dependency names alone cannot catch missing library SONAMEs.
for library in libEGL_mesa.so.0 dri/zink_dri.so libvulkan_virtio.so; do
  dependencies=$(arch-chroot "$root" ldd "/usr/lib/$library")
  if [[ "$dependencies" == *'not found'* ]]; then
    printf 'Unresolved Mesa dependencies for %s:\n%s\n' "$library" "$dependencies" >&2
    exit 1
  fi
done
