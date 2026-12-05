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
xorriso -osirrox on -indev "$scratch/omarchy.iso" \
  -extract "$medium/omarchy-root.sfs" "$scratch/omarchy-root.sfs" \
  -extract "$medium/omarchy-root.sfs.sha256" "$scratch/omarchy-root.sfs.sha256"
(cd "$scratch" && sha256sum --check --strict omarchy-root.sfs.sha256)
rm "$scratch/omarchy.iso"
unsquashfs -no-progress -d "$scratch/image" "$scratch/omarchy-root.sfs" omarchy-root.img
rm "$scratch/omarchy-root.sfs"
mount -t btrfs -o loop,ro,nologreplay,subvol=omarchy-root "$scratch/image/omarchy-root.img" "$scratch/mount"
test -d "$scratch/mount/var/lib/pacman/local"
test -d "$scratch/mount/usr/share/omarchy"
mkdir "$work/rootfs"
cp -a --reflink=auto "$scratch/mount/." "$work/rootfs/"
