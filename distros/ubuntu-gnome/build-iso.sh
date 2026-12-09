#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

[[ $(id -u) == 0 && ( $# == 2 || ( $# == 3 && ( $3 == --report-only || $3 == --standard || $3 == --measure-standard || $3 == --measure-app-center || $3 == --app-center ) ) ) ]]
mode=${3:-}
app_center=false
if [[ $mode == --measure-app-center || $mode == --app-center ]]; then app_center=true; fi
full_standard=false
if [[ $mode == --standard || $mode == --measure-standard ]]; then full_standard=true; fi
layer=minimal.squashfs
if [[ $full_standard == true || $app_center == true ]]; then layer=minimal.standard.squashfs; fi
if [[ ${WSX_ISO_BUILD_NAMESPACE:-} != 1 ]]; then
    exec unshare --mount --propagation private env WSX_ISO_BUILD_NAMESPACE=1 bash "$0" "$@"
fi
recipe=$(dirname "$(realpath "$0")")
scripts=$(realpath "$recipe/../../scripts")
iso=$(realpath "$1")
output=$(realpath -m "$2")
version=26.04.1
iso_sha=601e30fbf5d97759367c632e2c33630665039b7e2158fd068403da3ccf1bda1f
if [[ -n ${WSX_UBUNTU_ISO_METADATA:-} ]]; then
    image_fields=$(python3 - "$WSX_UBUNTU_ISO_METADATA" "${iso##*/}" <<'PY'
import json
import re
import sys
from pathlib import Path

image = json.loads(Path(sys.argv[1]).read_text())
version = image['version']
filename = image['filename']
if (not re.fullmatch(r'26\.(04|10)(?:\.(0|[1-9][0-9]*))?', version)
        or filename != sys.argv[2]
        or filename not in (f'ubuntu-{version}-desktop-amd64.iso',
                            f'ubuntu-{version.removesuffix(".0")}-desktop-amd64.iso')
        or not re.fullmatch(r'[0-9a-f]{64}', image['sha256'])):
    raise ValueError('Ubuntu ISO metadata does not identify the selected image')
print(version, image['sha256'])
PY
    )
    read -r version iso_sha <<< "$image_fields"
fi
printf '%s  %s\n' "$iso_sha" "$iso" | sha256sum --check --strict

stage=$(mktemp -d)
root=$stage/root
mounts=()
cleanup() {
    local i
    for ((i=${#mounts[@]}-1; i>=0; i--)); do umount "${mounts[i]}" || return 1; done
    rm -rf -- "$stage"
}
trap cleanup EXIT
mkdir "$stage"/{iso,base,root}
mount -o loop,ro "$iso" "$stage/iso"
mounts+=("$stage/iso")
casper="$stage/iso/casper"
python3 - "$casper/install-sources.yaml" "$layer" <<'PY'
import sys
import yaml
with open(sys.argv[1]) as source:
    catalog = yaml.safe_load(source)
rows = catalog.get('sources', []) if isinstance(catalog, dict) else catalog
if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
    raise SystemExit('Invalid Ubuntu Desktop installation source catalog')
for source in rows:
    paths = [source.get('path')] + [
        variation.get('path') for variation in source.get('variations', {}).values()
    ]
    if sys.argv[2] in paths:
        print(f'Ubuntu installation source: {source["id"]} ({sys.argv[2]})')
        break
else:
    raise SystemExit(f'ISO catalog does not declare {sys.argv[2]}')
PY
mount -t squashfs -o loop,ro "$casper/minimal.squashfs" "$stage/base"
mounts+=("$stage/base")
metadata=(--numeric-owner --acls --xattrs '--xattrs-include=*' --selinux)
source_root="$stage/base"
if [[ $layer == minimal.standard.squashfs ]]; then
    mkdir "$stage/standard" "$stage/merged"
    mount -t squashfs -o loop,ro "$casper/$layer" "$stage/standard"
    mounts+=("$stage/standard")
    mount -t overlay overlay -o "ro,lowerdir=$stage/standard:$stage/base" "$stage/merged"
    mounts+=("$stage/merged")
    source_root="$stage/merged"
fi
tar -C "$source_root" "${metadata[@]}" -cf - . | tar -C "$root" "${metadata[@]}" -xf -
for ((i=${#mounts[@]}-1; i>=0; i--)); do umount "${mounts[i]}"; unset 'mounts[i]'; done
mkdir "$output"
printf '%s\n' "$iso_sha" > "$output/upstream-iso.sha256"
if [[ -n ${WSX_UBUNTU_ISO_METADATA:-} ]]; then
    cp "$WSX_UBUNTU_ISO_METADATA" "$output/upstream-iso.json"
fi
if [[ $full_standard == true ]]; then
    python3 - "$root/var/lib/snapd/seed" <<'PY'
from pathlib import Path
import sys
import yaml

seed = Path(sys.argv[1])
entries = yaml.safe_load((seed / 'seed.yaml').read_text())['snaps']
if not {'firefox', 'snap-store'}.issubset({entry['name'] for entry in entries}):
    raise ValueError('Ubuntu standard ISO seed does not include Firefox and App Center')
for entry in entries:
    filename = entry['file']
    if Path(filename).name != filename or not (seed / 'snaps' / filename).is_file():
        raise ValueError(f'Missing seeded Snap image: {filename}')
print('Retaining Ubuntu standard ISO Snaps: ' + ', '.join(entry['name'] for entry in entries))
PY
fi
seed_firefox_graphics=false
if [[ $version == 26.10* && ( $app_center == true || $full_standard == true ) ]]; then
    seed_firefox_graphics=true
    python3 "$recipe/seed-firefox-graphics.py" "$root/var/lib/snapd/seed"
fi

guest() { LC_ALL=C DEBIAN_FRONTEND=noninteractive chroot "$root" "$@"; }
series=$(cut -d . -f 1,2 <<< "$version")
test "$(guest sh -c '. /etc/os-release; printf "%s %s" "$ID" "$VERSION_ID"')" = "ubuntu $series"
# The Desktop kernel, bootloader, live installer and firmware do not serve WSL 2.
guest dpkg-query -W -f='${binary:Package}\t${db:Status-Status}\n' > "$stage/packages.tsv"
mapfile -t obsolete < <(awk -F '\t' -v app_center="$app_center" -v standard="$full_standard" '$2 == "installed" {
    name = $1
    sub(/:[^:]+$/, "", name)
    if (((app_center == "true" || standard == "true") && name ~ /^linux-main-modules-zfs-.*-generic$/) ||
        name ~ /^(casper|ubiquity(-.*)?|ubuntu-desktop-bootstrap|linux-(generic|image|modules|headers|firmware|tools)(-.*)?|grub2?(-.*)?|shim(-.*)?|efibootmgr|os-prober|mokutil|memtest86\+|amd64-microcode|intel-microcode|fwupd(-signed)?|firmware-sof-signed)$/)
        print $1
}' "$stage/packages.tsv")
if [[ $layer == minimal.standard.squashfs ]]; then
    # Keep a bare-metal package if purging it would also remove a desktop package.
    printf '%s\n' "${obsolete[@]}" > "$stage/eligible-removals"
    allowed_removal_plan() {
        local plan
        plan=$(guest apt-get -s --no-download purge "$@") || return 1
        if grep -q '^Inst ' <<< "$plan"; then return 1; fi
        awk '$1 == "Remv" || $1 == "Purg" {print $2}' <<< "$plan" | sort -u > "$stage/plan"
        comm -23 "$stage/plan" "$stage/eligible-removals" > "$stage/collateral"
        [[ ! -s "$stage/collateral" ]]
    }
    sort -u -o "$stage/eligible-removals" "$stage/eligible-removals"
    safe=()
    for package in "${obsolete[@]}"; do
        if allowed_removal_plan "${safe[@]}" "$package"; then
            safe+=("$package")
        else
            printf 'Retained %s because removal changes the desktop package set\n' "$package"
        fi
    done
    obsolete=("${safe[@]}")
fi
if ((${#obsolete[@]})) || [[ $app_center == true || ( $full_standard == true && $series == 26.04 ) ]]; then
    policy="$root/usr/sbin/policy-rc.d"
    if [[ -e "$policy" || -L "$policy" ]]; then mv "$policy" "$stage/policy-rc.d"; fi
    printf '#!/bin/sh\nexit 101\n' > "$policy"
    chmod 0755 "$policy"
    # APT maintainer scripts have private /dev and /proc available.
    mount -t tmpfs -o mode=0755 tmpfs "$root/dev"
    mounts+=("$root/dev")
    mknod -m 666 "$root/dev/null" c 1 3
    mknod -m 666 "$root/dev/zero" c 1 5
    mknod -m 666 "$root/dev/random" c 1 8
    mknod -m 666 "$root/dev/urandom" c 1 9
    mount -t proc -o nosuid,nodev,noexec proc "$root/proc"
    mounts+=("$root/proc")
    if ((${#obsolete[@]})); then
        guest apt-get -o Dpkg::Use-Pty=0 -y --no-download purge "${obsolete[@]}" | tee "$output/removed-packages.log"
    fi
    if [[ ( $app_center == true || $full_standard == true ) && $series == 26.04 ]]; then
        # Ubuntu's official snapd 2.78 handles the Linux 6.18 mount namespace ordering bug.
        snapd_version=2.78+ubuntu26.04
        if guest dpkg --compare-versions "$(guest dpkg-query -W -f='${Version}' snapd)" lt "$snapd_version"; then
            snapd_package="snapd_${snapd_version}_amd64.deb"
            snapd_sha=562b24aa18e76e4ce228ff3895c4b39452e3725cec377fbcebd134d3851e2573
            curl --fail --location --retry 3 --output "$root/tmp/$snapd_package" \
                "https://archive.ubuntu.com/ubuntu/pool/main/s/snapd/$snapd_package"
            printf '%s  %s\n' "$snapd_sha" "$root/tmp/$snapd_package" | sha256sum --check --strict
            guest dpkg --install "/tmp/$snapd_package"
            rm "$root/tmp/$snapd_package"
        fi
    fi
    umount "$root/proc" "$root/dev"
    mounts=()
    rm "$policy"
    if [[ -e "$stage/policy-rc.d" || -L "$stage/policy-rc.d" ]]; then mv "$stage/policy-rc.d" "$policy"; fi
fi
for tool in modinfo modprobe insmod rmmod runuser; do
    if [[ ! -x "$root/usr/bin/$tool" ]]; then
        test -x "$root/usr/sbin/$tool"
        ln -s "../sbin/$tool" "$root/usr/bin/$tool"
    fi
done
if [[ -d "$root/var/lib/apt/lists" ]]; then
    find "$root/var/lib/apt/lists" -maxdepth 1 -type f -delete
fi
# Keep snapd installed. Match the WSL recipe by installing desktop Snaps
# after boot instead of embedding the ISO's preseeded images and state.
if [[ -z $mode ]]; then
    if [[ -d "$root/var/lib/snapd" ]]; then
        du -sh "$root/var/lib/snapd"
        rm -rf -- "$root/var/lib/snapd/seed" "$root/var/lib/snapd/snaps" "$root/var/lib/snapd/cache"
        rm -f -- "$root/var/lib/snapd/state.json"
    fi
    test "$(guest dpkg-query -W -f='${db:Status-Status}' snapd)" = installed
fi
if [[ $app_center == true ]]; then
    python3 "$recipe/trim-iso-app-center.py" "$root"
elif [[ $full_standard == true ]]; then
    python3 "$recipe/trim-iso-app-center.py" "$root" --kernel-only
fi
if [[ $seed_firefox_graphics == true ]]; then
    snap debug validate-seed "$root/var/lib/snapd/seed/seed.yaml"
fi
if [[ $full_standard == true || $seed_firefox_graphics == true ]]; then
    (cd "$root" && find var/lib/snapd/seed -type f -print0 | LC_ALL=C sort -z |
        xargs -0 sha256sum) > "$output/snap-seed.sha256"
fi
python3 "$scripts/sanitize-rootfs.py" "$root"
bash "$scripts/configure-native-wsl.sh" "$root"
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root"
if [[ $app_center == true || $full_standard == true ]]; then
    python3 "$recipe/configure-iso-firefox.py" "$root"
fi
test -s "$root/usr/share/wayland-sessions/ubuntu.desktop"
test -s "$root/usr/share/vulkan/icd.d/virtio_icd.json"
test -z "$(find "$root/usr/lib/wsx/runtime" -mindepth 1 -print -quit)"
mapfile -t mutter < <(awk -F '\t' '$2 == "installed" && $1 ~ /^libmutter-[0-9]+-0(:amd64)?$/ {print $1}' "$stage/packages.tsv")
(( ${#mutter[@]} == 1 ))
graphics=(gnome-shell "${mutter[0]}" libegl-mesa0 libgbm1 libgl1-mesa-dri mesa-vulkan-drivers xwayland)
guest dpkg --verify "${graphics[@]}" > "$output/graphics-verification.txt"
test ! -s "$output/graphics-verification.txt"
guest dpkg --audit > "$output/dpkg-audit.txt"
test ! -s "$output/dpkg-audit.txt"
guest dpkg-query -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' |
    awk -F '\t' '$3 == "installed" {print $1 "\t" $2}' |
    LC_ALL=C sort > "$output/installed-packages.tsv"
(cd "$root" && du -ax -B1 --max-depth=4 .) |
    sort -nr | sed -n '1,80p' > "$output/rootfs-sizes.txt"
guest dpkg-query -W -f='${Installed-Size}\t${binary:Package}\t${db:Status-Status}\n' |
    awk -F '\t' '$3 == "installed"' | sort -nr | sed -n '1,60p' > "$output/package-sizes.tsv"
cat "$output/rootfs-sizes.txt"
cat "$output/package-sizes.tsv"
if [[ -f $output/snap-seed.sha256 ]]; then
    (cd "$root" && sha256sum --check --strict "$output/snap-seed.sha256")
fi
if [[ $full_standard == true || $mode == --measure-app-center || $seed_firefox_graphics == true ]]; then
    (cd "$root" && find var/lib/snapd -type f -name '*.snap' -printf '%s\t%p\n' | sort -nr) > "$output/snap-images.tsv"
fi
if [[ $mode == --measure-standard || $mode == --measure-app-center ]]; then
    bytes=$(tar -C "$root" "${metadata[@]}" --format=pax -cf - . | xz -9 -T4 --stdout | wc -c)
    printf '%s\n' "$bytes" > "$output/standard-rootfs-xz9.bytes"
    printf '%s: %s bytes; difference from 2 GiB: %+d bytes\n' "$mode" "$bytes" "$((bytes - 2147483648))"
fi
if [[ $mode == --report-only || $mode == --measure-standard || $mode == --measure-app-center ]]; then
    chown --reference="$(dirname "$output")" "$output" "$output"/*
    exit 0
fi
image="WSX-Ubuntu-$version-desktop.wsl"
tar -C "$root" "${metadata[@]}" --format=pax -czf "$output/$image" .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$image" > "$output/archive-verification.json"
inputs=("$image" installed-packages.tsv upstream-iso.sha256 graphics-verification.txt dpkg-audit.txt archive-verification.json)
if [[ -f "$output/upstream-iso.json" ]]; then inputs+=(upstream-iso.json); fi
if [[ $app_center == true || $full_standard == true ]]; then
    printf '%s\n' "$layer" > "$output/iso-install-source.txt"
    inputs+=(iso-install-source.txt)
fi
if [[ -f $output/snap-seed.sha256 ]]; then inputs+=(snap-seed.sha256 snap-images.tsv); fi
(cd "$output" && sha256sum "${inputs[@]}" > SHA256SUMS)
chown --reference="$(dirname "$output")" "$output" "$output"/*
