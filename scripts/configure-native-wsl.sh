#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Configure a fresh WSX Native Host guest rootfs before it is archived.
set -euo pipefail

[[ $# == 1 ]]
root=$(realpath -- "$1")
[[ $root != / && -f "$root/etc/os-release" ]]
cat > "$root/etc/wsl.conf" <<'CONFIG'
[general]
guiApplications=false
[boot]
systemd=true
[network]
generateResolvConf=true
generateHosts=true
[interop]
enabled=true
appendWindowsPath=false
[user]
default=root
CONFIG

systemctl --root="$root" mask systemd-firstboot.service systemd-resolved.service \
    systemd-networkd.service systemd-networkd.socket NetworkManager.service tmp.mount
systemctl --root="$root" set-default multi-user.target
