# SPDX-License-Identifier: GPL-2.0-or-later
# Sourced inside the private build mount namespace.
compiler_path=/usr/sbin:/usr/bin:/sbin:/bin
compiler_cache_packages=()
if [[ -n ${WSX_UBUNTU_CCACHE_DIR:-} ]]; then
    cache=$(realpath -e -- "$WSX_UBUNTU_CCACHE_DIR")
    [[ -d "$cache" ]]
    mkdir "$root/var/cache/wsx-ccache"
    mount --bind "$cache" "$root/var/cache/wsx-ccache"
    compiler_path="/usr/lib/ccache:$compiler_path"
    compiler_cache_packages=(ccache)
fi

guest() {
    env PATH="$compiler_path" HOME=/root LC_ALL=C DEBIAN_FRONTEND=noninteractive \
        CCACHE_DIR=/var/cache/wsx-ccache CCACHE_MAXSIZE=1G CCACHE_COMPILERCHECK=content \
        chroot "$root" "$@"
}
