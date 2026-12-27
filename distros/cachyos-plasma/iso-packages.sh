#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Preserve installed ISO packages and supply only a missing WSX seat daemon.
set -euo pipefail
export LC_ALL=C
root=$1
out=$2
original=$out/repository-packages.txt
expected=$out/expected-packages.txt
test -s "$original"
cp "$original" "$expected"

if ! grep -q '^seatd ' "$original"; then
    version=0.9.3-1
    package=seatd-$version-x86_64.pkg.tar.zst
    digest=b4b52430149e66aaeb4cb474f4b756b5c862adecf6e8ecbf358d67470d2b35de
    stage=$(mktemp -d "$root/var/tmp/wsx-seatd.XXXXXXXX")
    trap 'rm -rf -- "$stage"' EXIT
    guest_stage=${stage#"$root"}
    for asset in "$package" "$package.sig"; do
        download=(curl --fail --silent --show-error --location --http1.1
                  --proto '=https' --proto-redir '=https' --retry-all-errors
                  --connect-timeout 15 --max-time 120 --output "$stage/$asset")
        "${download[@]}" --retry 2 "https://archive.archlinux.org/packages/s/seatd/$asset" ||
            "${download[@]}" --retry 2 "https://geo.mirror.pkgbuild.com/extra/os/x86_64/$asset"
    done
    printf '%s  %s\n' "$digest" "$stage/$package" | sha256sum --check --strict

    # No sync repositories: missing dependencies must fail the transaction.
    printf '[options]\nArchitecture = auto\nSigLevel = Required TrustedOnly\nLocalFileSigLevel = Required TrustedOnly\n' > "$stage/pacman.conf"
    arch-chroot "$root" pacman-key --init
    arch-chroot "$root" pacman-key --populate archlinux
    arch-chroot "$root" pacman -U --noconfirm --config "$guest_stage/pacman.conf" "$guest_stage/$package"
    printf 'seatd %s\n' "$version" >> "$expected"
fi

test -x "$root/usr/bin/seatd" || { echo 'Missing executable /usr/bin/seatd' >&2; exit 1; }
arch-chroot "$root" /usr/bin/seatd -v
arch-chroot "$root" pacman -Q | sort > "$out/rootfs-packages.txt"
sort "$expected" | diff -u - "$out/rootfs-packages.txt"
