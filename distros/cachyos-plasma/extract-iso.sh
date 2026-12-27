#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

work=$(realpath "$1")
url=$(jq -er .inputs.upstream_iso_url "$work/build.json")
digest=$(jq -er .inputs.upstream_image_sha256 "$work/build.json")
member=$(jq -er .inputs.install_source "$work/build.json")
fingerprint=882DCFE48E2051D48E2562ABF3B607488DB35A47
scratch=$(mktemp -d "$work/iso.XXXXXX")
trap 'gpgconf --homedir "$scratch/gnupg" --kill all || true; rm -rf -- "$scratch"' EXIT
mkdir -m 0700 "$scratch/gnupg"
# A mirror can reset HTTP/2 streams mid-ISO. Retry interrupted transfers
# into a regular file so curl discards partial bytes before each attempt.
download=(curl --fail --silent --show-error --location --http1.1
          --retry 4 --retry-all-errors --connect-timeout 30 --speed-limit 1024 --speed-time 120
          --proto '=https' --proto-redir '=https')

"${download[@]}" --output "$scratch/desktop.iso" "$url"
printf '%s  %s\n' "$digest" "$scratch/desktop.iso" | sha256sum --check --strict
"${download[@]}" --output "$scratch/desktop.iso.sig" "$url.sig"
"${download[@]}" --output "$scratch/key" "https://keys.openpgp.org/vks/v1/by-fingerprint/$fingerprint"
gpg --homedir "$scratch/gnupg" --batch --import "$scratch/key"
gpg --homedir "$scratch/gnupg" --batch --status-fd 1 \
    --verify "$scratch/desktop.iso.sig" "$scratch/desktop.iso" |
    awk -v key="$fingerprint" '$2 == "VALIDSIG" && ($3 == key || $NF == key) {valid=1} END {exit !valid}'

xorriso -osirrox on -indev "$scratch/desktop.iso" -extract "/$member" "$scratch/airootfs.sfs"
rm "$scratch/desktop.iso"
test ! -e "$work/rootfs"
unsquashfs -no-progress -d "$work/rootfs" "$scratch/airootfs.sfs"
test -d "$work/rootfs/var/lib/pacman/local"
