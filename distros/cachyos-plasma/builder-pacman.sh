#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Shared by the package builder and ISO adapter. Run only inside the builder.

retry_package_operation() {
    local delay
    for delay in 5 10 20 40; do
        if "$@"; then
            return 0
        fi
        printf 'Package operation failed, retrying in %s seconds using the existing cache\n' "$delay" >&2
        sleep "$delay"
    done
    "$@"
}

# The pinned builder already has curl. Time out individual transfers so pacman
# can release its database lock normally.
download_config=/tmp/wsx-pacman-download.conf
cp /etc/pacman.conf "$download_config"
sed -i '/^\[options\]$/a DisableDownloadTimeout\nXferCommand = /usr/bin/curl --fail --location --connect-timeout 20 --max-time 120 --continue-at - --output %o %u' "$download_config"
