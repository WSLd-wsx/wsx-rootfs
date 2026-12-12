#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

work=$(realpath "$1")
mapfile -t input < <(python3 - "$work/build.json" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    inputs = json.load(stream)['inputs']
print(inputs['upstream_iso_url'])
print(inputs['upstream_image_sha256'])
PY
)
url=${input[0]}
digest=${input[1]}
fingerprint=40DFB630FF42BCFFB047046CF0134EE680CAC571
scratch=$(mktemp -d "$work/iso.XXXXXX")
cleanup() {
  if mountpoint -q "$scratch/mount"; then
    umount "$scratch/mount" || return
  fi
  gpgconf --homedir "$scratch/gnupg" --kill all || true
  rm -rf -- "$scratch"
}
trap cleanup EXIT
mkdir -m 0700 "$scratch/gnupg"
mkdir "$scratch/mount"
curl --fail --location --retry 4 --output "$scratch/omarchy.iso" "$url"
curl --fail --location --retry 4 --output "$scratch/omarchy.iso.sig" "$url.sig"
printf '%s  %s\n' "$digest" "$scratch/omarchy.iso" | sha256sum --check --strict
curl --fail --location --retry 4 --output "$scratch/signing-key" "https://keys.openpgp.org/vks/v1/by-fingerprint/$fingerprint"
gpg --homedir "$scratch/gnupg" --batch --import "$scratch/signing-key"
gpg --homedir "$scratch/gnupg" --batch --status-fd 1 \
  --verify "$scratch/omarchy.iso.sig" "$scratch/omarchy.iso" |\
  awk -v key="$fingerprint" '$2 == "VALIDSIG" && ($3 == key || $NF == key) {valid=1} END {exit !valid}'

medium=/arch/x86_64
listing=$(xorriso -indev "$scratch/omarchy.iso" -find "$medium" -type f -exec echo)
if grep -Fxq "'$medium/omarchy-root.sfs'" <<< "$listing"; then
  member=omarchy-root.sfs
elif grep -Fxq "'$medium/omarchy-root.img.zst'" <<< "$listing"; then
  member=omarchy-root.img.zst
else
  printf 'Unsupported Omarchy installation image layout:\n%s\n' "$listing" >&2
  exit 1
fi
xorriso -osirrox on -indev "$scratch/omarchy.iso" \
  -extract "$medium/$member" "$scratch/$member" \
  -extract "$medium/$member.sha256" "$scratch/$member.sha256"
(
  cd "$scratch"
  # Newer installer manifests also list optional physical-hardware layers.
  checksum=$(awk -v name="$member" '
    NF == 2 && ($2 == name || $2 == "*" name) {print $1; matches++}
    END {if (matches != 1) exit 1}
  ' "$member.sha256")
  [[ $checksum =~ ^[0-9a-f]{64}$ ]]
  printf '%s  %s\n' "$checksum" "$member" | sha256sum --check --strict
)
rm "$scratch/omarchy.iso"
if [[ $member == *.sfs ]]; then
  unsquashfs -no-progress -d "$scratch/image" "$scratch/$member" omarchy-root.img
else
  mkdir "$scratch/image"
  zstd --sparse --decompress "$scratch/$member" --output-dir-flat "$scratch/image"
fi
rm "$scratch/$member"
image="$scratch/image/omarchy-root.img"
mkdir "$work/rootfs"
if mount -t btrfs -o loop,ro,norecovery,subvolid=5 "$image" "$scratch/mount"; then
  cp -a --reflink=auto "$scratch/mount/omarchy-root/." "$work/rootfs/"
else
  # An older hosted kernel can reject a filesystem from a newer Arch installer.
  # Read the same authenticated image using the Btrfs userspace reader.
  dmesg | tail -30 >&2
  btrfs inspect-internal dump-super "$image" >&2
  roots=$(btrfs restore -l "$image")
  mapfile -t subvolumes < <(awk '$1 == "tree" && $2 == "key" && $4 == "ROOT_ITEM" {
      id = substr($3, 2)
      if (id ~ /^[0-9]+$/ && id >= 256 && id < 281474976710656) print id
    }' <<< "$roots" | sort -u)
  if [[ ${#subvolumes[@]} != 1 ]]; then
    printf 'Expected one Omarchy data subvolume:\n%s\n' "$roots" >&2
    exit 1
  fi
  btrfs restore -x -m -S -r "${subvolumes[0]}" "$image" "$work/rootfs"
fi
test -d "$work/rootfs/var/lib/pacman/local"
test -d "$work/rootfs/usr/share/omarchy"
