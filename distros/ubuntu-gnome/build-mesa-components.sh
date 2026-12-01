#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
if [[ $# != 4 || $EUID != 0 ]]; then
    echo "Usage (root): $0 UBUNTU_BASE SOURCE_ARCHIVE COMPONENT NEW_OUTPUT_DIR" >&2
    exit 2
fi
if [[ ${WSX_MESA_BUILD_NAMESPACE:-} != 1 ]]; then
    exec unshare --mount --pid --fork --kill-child --propagation private \
        env WSX_MESA_BUILD_NAMESPACE=1 bash "$0" "$@"
fi

base=$(realpath -- "$1")
source_archive=$(realpath -- "$2")
component=$3
output=$(realpath -m -- "$4")
case "$component" in
    mesa|venus|venus-wayland|venus-xwayland) ;;
    *) echo "Unknown Ubuntu Mesa component: $component" >&2; exit 2 ;;
esac
repository=$(realpath -- "$(dirname -- "$0")/../..")
printf '%s  %s\n' c6d4dbf1e71776c73cf26d75fee5b40ed99495d88ba723f738cb64e321ad216b "$base" \
    | sha256sum --check --strict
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
rm -f -- "$root/etc/resolv.conf"
cp -L /etc/resolv.conf "$root/etc/resolv.conf"
printf '#!/bin/sh\nexit 101\n' > "$root/usr/sbin/policy-rc.d"
chmod 755 "$root/usr/sbin/policy-rc.d"
sed -i -E 's@http://(archive|security)\.ubuntu\.com/ubuntu/?@https://archive.ubuntu.com/ubuntu@g; s/^Types: deb$/Types: deb deb-src/' \
    "$root/etc/apt/sources.list.d/ubuntu.sources"
mkdir "$root/tmp/wsx"
cp -a "$repository/vendor/wsx-guest-sources" "$root/tmp/wsx/recipes"
install -m 0644 "$repository/components/sources.json" "$root/tmp/wsx/sources.json"
install -m 0644 "$source_archive" "$root/tmp/wsx/source.archive"
source "$repository/distros/ubuntu-gnome/compiler-cache.sh"
guest apt-get -o Acquire::Languages=none -o APT::Update::Error-Mode=any update
guest apt-get -y --no-install-recommends install build-essential meson ninja-build python3-mako \
    python3-yaml python3-packaging glslang-tools libglvnd-dev "${compiler_cache_packages[@]}"
guest apt-get -y --no-install-recommends build-dep mesa

recipe=/tmp/wsx/recipes/guest-compat
if [[ "$component" == mesa ]]; then
    guest python3 "$recipe/build.py" /tmp/wsx/build --source-lock /tmp/wsx/sources.json \
        --archive /tmp/wsx/source.archive --import-diagnostics --negotiated-export \
        --modifier-features2 --linear-feedback-compat --linear-shared-compat \
        --linear-modifier-feedback --linear-depth-segregation --opaque-gbm-export \
        --opaque-consumer --stage-device-local-buffer-writes
else
    flags=()
    if [[ "$component" != venus ]]; then
        flags=(--application-wsi)
        python3 - "$root$recipe" "$component" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1])
variant = sys.argv[2]
# The Xwayland variant keeps both backends because the opaque descriptor
# helper used by Venus is compiled in the Wayland WSI source block.
if variant == 'venus-wayland':
    builder = root / 'build-venus.py'
    text = builder.read_text()
    platforms = "'-Dplatforms=x11,wayland'"
    if text.count(platforms) != 1:
        raise ValueError('Unexpected Venus platform selection')
    builder.write_text(text.replace(platforms, "'-Dplatforms=wayland'"))
# The desktop ICD supports both backends. Its Wayland opaque images need the
# same color-attachment usage as those in the Wayland-only build.
patch = root / 'venus-opaque-swapchain-images.patch'
text = patch.read_text()
usage = 'VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;'
if text.count(usage) != 1:
    raise ValueError('Unexpected Wayland opaque-image usage')
patch.write_text(text.replace(usage, usage[:-1] + ' | VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT;'))
PY
    fi
    guest python3 "$recipe/build-venus.py" /tmp/wsx/build --archive /tmp/wsx/source.archive \
        --nv-linear-color --opaque-import --direct-wsi --opaque-wsi --jobs 4 "${flags[@]}"
fi
if (( ${#compiler_cache_packages[@]} )); then guest ccache --show-stats; fi
mkdir -- "$output"
cp -a "$root/tmp/wsx/build/prefix" "$output/"
install -m 0644 "$root/tmp/wsx/build/result.json" "$output/result.json"
guest dpkg-query -W -f='${binary:Package}\t${Version}\n' > "$output/build-packages.tsv"
mkdir "$output/sources" "$output/licenses"
install -m 0644 "$source_archive" "$output/sources/${component%%-*}.archive"
cp "$output/result.json" "$output/build-packages.tsv" "$repository/components/sources.json" \
    "$repository/distros/ubuntu-gnome/"{build-mesa-components,compiler-cache}.sh "$output/sources/"
tar -C "$root/tmp/wsx/recipes" -czf "$output/sources/applied-recipes.tar.gz" guest-compat guest-opaque
source_dir=$(find "$root/tmp/wsx/build" -maxdepth 1 -type d -name 'mesa-*' -print -quit)
test -n "$source_dir"
install -m 0644 "$source_dir/docs/license.rst" "$output/licenses/mesa-license.rst"
cp "$repository/LICENSE" "$repository/LICENSE-MAP.md" "$output/licenses/"
python3 "$repository/scripts/record-ubuntu-component-source.py" "$output" --prefix
(cd "$output"
 find prefix sources licenses \( -type f -o -type l \) -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum > SHA256SUMS
 sha256sum component-evidence.json result.json build-packages.tsv >> SHA256SUMS)
