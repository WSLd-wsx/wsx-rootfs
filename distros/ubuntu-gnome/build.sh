#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail

if [[ $# != 3 || $(id -u) != 0 ]]; then
    echo "Usage: run as root: $0 OFFICIAL_WSL DESKTOP_MANIFEST NEW_OUTPUT_DIR" >&2
    exit 2
fi

# Keep all temporary mounts and package-install subprocesses private.
if [[ ${WSX_UBUNTU_BUILD_NAMESPACE:-} != 1 ]]; then
    exec unshare --mount --pid --fork --kill-child --propagation private \
        env WSX_UBUNTU_BUILD_NAMESPACE=1 bash "$0" "$@"
fi

export LC_ALL=C
recipe=$(dirname -- "$(realpath -- "$0")")
scripts=$(realpath -- "$recipe/../../scripts")
base=$(realpath -- "$1")
manifest=$(realpath -- "$2")
output=$(realpath -m -- "$3")
archive=WSX-Ubuntu-26.04.1-desktop.wsl

printf '%s  %s\n' \
    48d56724b5c8e60f24893e83e73bbb58c60b3ca22fba3da977075420acd54104 "$base" \
    b887fd582f5cf1b78a1282c81223f2f9d8aec89a64c8898ef19afe4af6def10a "$manifest" \
    | sha256sum --check --strict
[[ $(uname -m) == x86_64 ]]

mapfile -t packages < "$recipe/packages.txt"
for package in "${packages[@]}"; do
    awk -v package="$package" '
        $1 == package || $1 == package ":amd64" { found = 1 }
        END { exit !found }
    ' "$manifest" || { echo "Missing from Desktop manifest: $package" >&2; exit 1; }
done

mkdir -- "$output"
chown --reference="$(dirname -- "$output")" "$output"
stage=$(mktemp -d -- "${TMPDIR:-/tmp}/wsx-ubuntu.XXXXXXXX")
root="$stage/rootfs"
cleanup() {
    for path in "$root/proc" "$root/dev"; do
        if mountpoint -q "$path"; then
            umount "$path" || return
        fi
    done
    rm -rf -- "$stage"
}
trap cleanup EXIT
mkdir -- "$root"
tar --extract --file="$base" --directory="$root" --numeric-owner \
    --acls --xattrs --xattrs-include='*' --selinux

mount -t tmpfs -o mode=0755 tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/zero" c 1 5
mknod -m 666 "$root/dev/random" c 1 8
mknod -m 666 "$root/dev/urandom" c 1 9
ln -s /proc/self/fd "$root/dev/fd"
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"

for file in etc/resolv.conf usr/sbin/policy-rc.d; do
    if [[ -e "$root/$file" || -L "$root/$file" ]]; then
        mv -- "$root/$file" "$stage/${file##*/}"
    fi
done
cp -L -- /etc/resolv.conf "$root/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 0755 "$root/usr/sbin/policy-rc.d"
guest() {
    env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/root \
        DEBIAN_FRONTEND=noninteractive chroot "$root" "$@"
}
sources="$root/etc/apt/sources.list.d/ubuntu.sources"
if [[ -n ${WSX_UBUNTU_APT_MIRROR:-} ]]; then
    if [[ ! $WSX_UBUNTU_APT_MIRROR =~ ^https://[a-zA-Z0-9./-]+$ ]]; then
        echo "Expected an HTTPS Ubuntu archive mirror URL" >&2
        exit 2
    fi
    cp --preserve=all -- "$sources" "$stage/ubuntu.sources"
    sed -i -E 's@^URIs: https?://(archive|security)\.ubuntu\.com/ubuntu/?$@URIs: '"${WSX_UBUNTU_APT_MIRROR%/}@" "$sources"
    grep -Fx "URIs: ${WSX_UBUNTU_APT_MIRROR%/}" "$sources"
fi
guest apt-get -o APT::Update::Error-Mode=any -o Acquire::Languages=none update
# Keep the curated desktop scope and resolve current signed Ubuntu updates.
guest apt-get -y --no-install-recommends install "${packages[@]}"
graphics_packages=(gnome-shell libmutter-18-0 libegl-mesa0 libgbm1 libgl1-mesa-dri
    mesa-vulkan-drivers xwayland)
guest apt-get -y --no-install-recommends install "${graphics_packages[@]}"
guest apt-get -y --no-install-recommends install acl
guest dpkg --verify "${graphics_packages[@]}" > "$stage/graphics-verification"
if [[ -s "$stage/graphics-verification" ]]; then
    cat "$stage/graphics-verification" >&2
    exit 1
fi
test -s "$root/usr/share/vulkan/icd.d/virtio_icd.json"
test ! -e "$root/opt/wsx-ubuntu-proto"
test ! -e "$root/usr/lib/wsx"
guest apt-cache policy "${graphics_packages[@]}" > "$output/graphics-packages.txt"
bash -n "$recipe/wsx-ubuntu-gnome-smoke"
install -m0644 "$recipe/wsx-ubuntu-gnome-smoke" "$output/wsx-ubuntu-gnome-smoke"
# Match the paths used by the common WSX module and DRM access helpers.
for tool in modinfo modprobe insmod rmmod runuser; do
    if ! guest /usr/bin/test -x "/usr/bin/$tool"; then
        guest /usr/bin/test -x "/usr/sbin/$tool"
        ln -s "../sbin/$tool" "$root/usr/bin/$tool"
    fi
done
guest dpkg --audit > "$stage/dpkg-audit"
if [[ -s "$stage/dpkg-audit" ]]; then
    cat "$stage/dpkg-audit" >&2
    exit 1
fi
guest apt-get check
guest apt-get clean
if [[ -f "$stage/ubuntu.sources" ]]; then
    mv -- "$stage/ubuntu.sources" "$sources"
fi
guest dpkg-query -W -f='${binary:Package}\t${Version}\t${db:Status-Status}\n' |
    awk -F '\t' '$3 == "installed" { print $1 "\t" $2 }' |
    sort > "$output/installed-packages.tsv"
awk -F '\t' '
    NR == FNR { split($1, name, ":"); installed[name[1]] = 1; next }
    !installed[$1] { print "Missing installed desktop package: " $1 > "/dev/stderr"; failed = 1 }
    END { exit failed }
' "$output/installed-packages.tsv" "$recipe/packages.txt"
test -s "$root/usr/share/wayland-sessions/ubuntu.desktop"
test -s "$root/usr/share/gnome-session/sessions/ubuntu.session"
test -d "$root/usr/share/themes/Yaru"
test -d "$root/usr/share/icons/Yaru"

for file in etc/resolv.conf usr/sbin/policy-rc.d; do
    rm -- "$root/$file"
    if [[ -e "$stage/${file##*/}" || -L "$stage/${file##*/}" ]]; then
        mv -- "$stage/${file##*/}" "$root/$file"
    fi
done
umount "$root/proc" "$root/dev"
find "$root/var/lib/apt/lists" -maxdepth 1 -type f -delete
python3 "$scripts/sanitize-rootfs.py" "$root"
bash "$scripts/configure-native-wsl.sh" "$root"
python3 "$scripts/stage-ubuntu-system-graphics.py" "$root"
guest dpkg --verify "${graphics_packages[@]}" > "$stage/graphics-verification"
test ! -s "$stage/graphics-verification"
test ! -e "$root/usr/lib/wsx/runtime/mesa"
test ! -e "$root/usr/lib/wsx/runtime/venus"
test ! -e "$root/usr/lib/wsx/runtime/mutter-opaque"
sed -i "s/^defaultName = Ubuntu-26\.04$/defaultName = WSX-Ubuntu-26.04.1-Validation/" "$root/etc/wsl-distribution.conf"
grep -Fx "defaultName = WSX-Ubuntu-26.04.1-Validation" "$root/etc/wsl-distribution.conf"

awk -F '\t' '
    NR == FNR { upstream[$1] = $2; next }
    { installed[$1] = $2 }
    END {
        print "package\tdesktop_iso_version\trootfs_version"
        for (name in upstream)
            if (name !~ /^snap:/)
                print name "\t" upstream[name] "\t" (name in installed ? installed[name] : "-")
    }
' "$manifest" "$output/installed-packages.tsv" > "$stage/comparison"
{ head -n 1 "$stage/comparison"; tail -n +2 "$stage/comparison" | sort; } \
    > "$output/desktop-comparison.tsv"
awk '/^snap:/' "$manifest" > "$output/desktop-snaps.tsv"
# Seed these interactive applications after WSL boots and snapd is live.
awk -F '\t' '
    $1 == "snap:firefox" || $1 == "snap:thunderbird" ||
    $1 == "snap:snap-store" || $1 == "snap:snapd-desktop-integration" {
        sub(/^snap:/, "", $1)
        print $1 "\t" $2
        count++
    }
    END { if (count != 4) exit 1 }
' "$manifest" > "$output/desktop-snaps-first-boot.tsv"


tar --create --gzip --format=pax --file="$output/$archive.partial" --directory="$root" \
    --numeric-owner --acls --xattrs --xattrs-include='*' --selinux .
python3 "$scripts/verify-wsl-archive.py" "$root" "$output/$archive.partial" \
    > "$output/archive-verification.json"
mv -- "$output/$archive.partial" "$output/$archive"
(cd "$output" && sha256sum "$archive" *.tsv archive-verification.json graphics-packages.txt wsx-ubuntu-gnome-smoke > SHA256SUMS)
chown --reference="$output" "$output"/*
