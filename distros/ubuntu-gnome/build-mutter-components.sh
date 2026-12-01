#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Compile the Ubuntu Mutter/Cogl pair against an Ubuntu 26.04.1 build root.
set -euo pipefail

if [[ $# != 4 || $EUID != 0 ]]; then
    echo "Usage (root): $0 UBUNTU_BASE_WSL MUTTER_SOURCE_FILES PATCH_CHECKOUT NEW_OUTPUT_DIR" >&2
    exit 2
fi
if [[ ${WSX_MUTTER_BUILD_NAMESPACE:-} != 1 ]]; then
    exec unshare --mount --pid --fork --kill-child --propagation private \
        env WSX_MUTTER_BUILD_NAMESPACE=1 bash "$0" "$@"
fi

base=$(realpath -- "$1")
inputs=$(realpath -- "$2")
patch_checkout=$(realpath -- "$3")
output=$(realpath -m -- "$4")
repository=$(realpath -- "$(dirname -- "$0")/../..")
recipe="$patch_checkout/images/ubuntu-26.04.1/mutter"
expected_commit=4036e043ddd5a1ceea07bcdaa64123d64bdd022c
[[ $(git -c safe.directory="$patch_checkout" -C "$patch_checkout" rev-parse HEAD) == "$expected_commit" ]]
git -c safe.directory="$patch_checkout" -C "$patch_checkout" diff --quiet HEAD -- images/ubuntu-26.04.1/mutter prototypes/venus-rutabaga/guest-opaque

printf '%s  %s\n' c6d4dbf1e71776c73cf26d75fee5b40ed99495d88ba723f738cb64e321ad216b "$base" \
    | sha256sum --check --strict
(
    cd "$inputs"
    sha256sum --check --strict <<'SUMS'
34db0d1aa96e0ee6c3c5bd906b14fb9ed243e0ed3ff3c01f16c0952f5907dad7  mutter_50.1-0ubuntu2.5.dsc
9344502ce473f788795f26b45f8b8ff53c0a36b867470d705a11a3ee0911021e  mutter_50.1.orig.tar.xz
50d2d9f011972576ddc4467528c49601918e5a477aa6b3e8268b9d2bf86e7d06  mutter_50.1-0ubuntu2.5.debian.tar.xz
SUMS
)

work=$(mktemp -d)
root="$work/root"
cleanup() {
    for path in "$root/var/cache/wsx-ccache" "$root/proc" "$root/dev"; do
        if mountpoint -q "$path"; then umount "$path" || return; fi
    done
    rm -rf -- "$work"
}
trap cleanup EXIT

mkdir "$root"
tar --extract --file "$base" --directory "$root" --numeric-owner --acls --xattrs --xattrs-include='*'
mount -t tmpfs -o mode=0755 tmpfs "$root/dev"
mknod -m 666 "$root/dev/null" c 1 3
mknod -m 666 "$root/dev/zero" c 1 5
mknod -m 666 "$root/dev/random" c 1 8
mknod -m 666 "$root/dev/urandom" c 1 9
ln -s /proc/self/fd "$root/dev/fd"
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"

dpkg-source --no-check -x "$inputs/mutter_50.1-0ubuntu2.5.dsc" "$work/upstream"
bash "$recipe/prepare-source.sh" "$work/upstream" "$root/tmp/wsx-mutter"
patch --batch --forward --fuzz=0 -d "$root/tmp/wsx-mutter" -p1 \
    < "$repository/distros/ubuntu-gnome/mutter-dmabuf-feedback.patch"
rm -f -- "$root/etc/resolv.conf"
cp -L /etc/resolv.conf "$root/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 755 "$root/usr/sbin/policy-rc.d"
sed -i -E 's@http://(archive|security)\.ubuntu\.com/ubuntu/?@https://archive.ubuntu.com/ubuntu@g' \
    "$root/etc/apt/sources.list.d/ubuntu.sources"

source "$repository/distros/ubuntu-gnome/compiler-cache.sh"

guest apt-get -o Acquire::Languages=none -o APT::Update::Error-Mode=any update
guest apt-get -y --no-install-recommends install build-essential "${compiler_cache_packages[@]}"
mkdir "$root/tmp/wsx-input"
install -m 0644 "$repository/guest/input.c" "$root/tmp/wsx-input/input.c"
cp -a "$repository/vendor/rvgpu/include" "$root/tmp/wsx-input/include"
guest cc -std=c11 -O2 -Wall -Wextra -Werror -I/tmp/wsx-input/include \
    /tmp/wsx-input/input.c -o /tmp/wsx-input-guest
guest apt-get -y --no-install-recommends --build-profiles=nocheck build-dep /tmp/wsx-mutter
guest bash -eu -c '
    cd /tmp/wsx-mutter
    export DEB_BUILD_OPTIONS="nocheck parallel=6" DEB_BUILD_PROFILES=nocheck
    debian/rules override_dh_auto_configure
    build="obj-$(dpkg-architecture -qDEB_HOST_GNU_TYPE)"
    ninja -C "$build" -j6 src/libmutter-18.so.0.0.0 cogl/cogl/libmutter-cogl-18.so.0.0.0 \
        clutter/clutter/libmutter-clutter-18.so.0.0.0 mtk/mtk/libmutter-mtk-18.so.0.0.0
    objcopy --strip-unneeded "$build/clutter/clutter/libmutter-clutter-18.so.0.0.0" /tmp/libmutter-clutter-18.so.0.0.0
    objcopy --strip-unneeded "$build/mtk/mtk/libmutter-mtk-18.so.0.0.0" /tmp/libmutter-mtk-18.so.0.0.0
    objcopy --strip-unneeded "$build/src/libmutter-18.so.0.0.0" /tmp/libmutter-xwayland.so
    objcopy --strip-unneeded "$build/cogl/cogl/libmutter-cogl-18.so.0.0.0" /tmp/libmutter-cogl-alpha.so
'
if (( ${#compiler_cache_packages[@]} )); then guest ccache --show-stats; fi

grep -aq wsx_opaque_buffer_manager_v1 "$root/tmp/libmutter-xwayland.so"
mkdir -- "$output"
install -m 0644 "$root"/tmp/libmutter-{mtk,clutter}-18.so.0.0.0 "$output/"
install -m 0644 "$recipe"/{mutter-display,native-session}.py "$output/"
patch --batch --fuzz=0 --directory "$output" native-session.py \
    "$repository/distros/ubuntu-gnome/native-session.patch"
install -m 0644 "$root"/tmp/libmutter-{xwayland,cogl-alpha}.so "$output/"
install -m 0755 "$root/tmp/wsx-input-guest" "$output/wsx-input-guest"
guest dpkg-query -W -f='${binary:Package}\t${Version}\n' > "$output/build-packages.tsv"
mkdir "$output/sources" "$output/licenses"
cp "$inputs/mutter_50.1-0ubuntu2.5.dsc" "$inputs/mutter_50.1.orig.tar.xz" \
    "$inputs/mutter_50.1-0ubuntu2.5.debian.tar.xz" "$output/build-packages.tsv" \
    "$repository/distros/ubuntu-gnome/"{build-mutter-components,compiler-cache}.sh \
    "$repository/distros/ubuntu-gnome/"{native-session,mutter-dmabuf-feedback}.patch "$recipe"/{mutter-display,native-session}.py \
    "$output/sources/"
tar -C "$recipe" -czf "$output/sources/mutter-patches.tar.gz" \
    prepare-source.sh opaque-framebuffer.patch opaque-wayland.patch opaque-alpha.patch xwayland-display.patch
tar -C "$patch_checkout/prototypes/venus-rutabaga/guest-opaque" -czf "$output/sources/mutter-helpers.tar.gz" \
    gbm-descriptor.c gbm-descriptor.h kwin-framebuffer.c kwin-framebuffer.h \
    wsx-opaque-uapi.h wayland/wsx-opaque-buffer-v1.xml
tar -C "$repository" -czf "$output/sources/input-source.tar.gz" \
    guest/input.c vendor/rvgpu/include
install -m 0644 "$work/upstream/COPYING" "$output/licenses/mutter-COPYING"
install -m 0644 "$work/upstream/debian/copyright" "$output/licenses/mutter-debian-copyright"
cp "$repository/LICENSE" "$repository/LICENSE-MAP.md" "$output/licenses/"
python3 "$repository/scripts/record-ubuntu-component-source.py" "$output" \
    --output libmutter-xwayland.so --output libmutter-cogl-alpha.so --output wsx-input-guest \
    --output libmutter-clutter-18.so.0.0.0 --output libmutter-mtk-18.so.0.0.0 \
    --output mutter-display.py --output native-session.py
(cd "$output"
 find sources licenses -type f -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum > SHA256SUMS
 sha256sum component-evidence.json libmutter-xwayland.so libmutter-cogl-alpha.so wsx-input-guest \
    libmutter-clutter-18.so.0.0.0 libmutter-mtk-18.so.0.0.0 mutter-display.py native-session.py \
    build-packages.tsv >> SHA256SUMS)
