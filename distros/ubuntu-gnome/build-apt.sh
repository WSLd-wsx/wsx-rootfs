#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later

build_apt() {
    guest apt-get -o Acquire::Retries=2 -o Acquire::https::Timeout=20 "$@"
}

update_build_apt() {
    local sources="$root/etc/apt/sources.list.d/ubuntu.sources"
    local mirror
    for mirror in https://archive.ubuntu.com/ubuntu https://mirrors.kernel.org/ubuntu https://mirrors.ustc.edu.cn/ubuntu; do
        printf 'Refreshing Ubuntu build indexes from %s\n' "$mirror"
        sed -i "s|^URIs: .*|URIs: $mirror|" "$sources"
        if build_apt -o Acquire::Languages=none -o APT::Update::Error-Mode=any update; then
            return 0
        fi
    done
    echo "Failed to refresh signed Ubuntu build indexes from all configured mirrors" >&2
    return 1
}
