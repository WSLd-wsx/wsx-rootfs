#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
cd /workspace
root=/output/rootfs

# Install build tools in the container, leaving the ISO's packages intact.
source distros/cachyos-plasma/builder-pacman.sh
retry_package_operation pacman --config "$download_config" -Syu --noconfirm --needed archlinux-keyring arch-install-scripts gcc python
pacman -Q > /output/build-packages.txt
pacman-conf > /output/build-repositories.conf

# WSX supplies the kernel, mounts, networking and desktop session.
mkdir -p "$root/boot" "$root/usr/lib/modules"
find "$root/boot" "$root/usr/lib/modules" -mindepth 1 -delete
rm -f "$root/etc/fstab" "$root/etc/crypttab" "$root/etc/sudoers.d/g_wheel" \
    "$root/etc/polkit-1/rules.d/49-nopasswd_global.rules" \
    "$root/etc/plasmalogin.conf.d/autologin.conf"
# The ISO uses a permissive CachyOS repository policy for installation media.
# An installed Guest uses the normal package signature policy and its own keyring.
sed -i '/^[[:space:]]*SigLevel[[:space:]]*=[[:space:]]*Optional TrustAll[[:space:]]*$/d' "$root/etc/pacman.conf"
# Fill in the desktop tools omitted by the live ISO and the WSX seat daemon.
desktop_packages=(seatd shelly cachyos-packageinstaller ark unzip unrar plasma-systemmonitor)
if ! test -x "$root/usr/bin/seatd" ||
    ! arch-chroot "$root" pacman -Q "${desktop_packages[@]}" >/dev/null 2>&1; then
    arch-chroot "$root" pacman-key --init
    arch-chroot "$root" pacman-key --populate archlinux cachyos
    # GStreamer plugins pin their sibling libraries to the exact package
    # release. Include the ISO's installed split packages in one transaction.
    gst_targets=$(awk '
        FNR == 1 { name = "" }
        $0 == "%NAME%" { getline name }
        $0 == "%BASE%" { getline base; if (base == "gstreamer" && name != "") print name }
    ' "$root"/var/lib/pacman/local/*/desc)
    if [[ -n $gst_targets ]]; then
        mapfile -t gst_packages <<< "$gst_targets"
        desktop_packages+=("${gst_packages[@]}")
    fi
    retry_package_operation arch-chroot "$root" pacman -Sy --noconfirm --needed "${desktop_packages[@]}"
fi
rm -rf "$root/etc/systemd/system/getty@tty1.service.d"
if arch-chroot "$root" getent passwd liveuser >/dev/null; then
    arch-chroot "$root" userdel liveuser
fi
# The live keyring mount is specific to the ISO, and the Guest initializes
# its own pacman identity on first launch. Disable live hardware services.
for unit in display-manager.service sddm.service plasmalogin.service \
    etc-pacman.d-gnupg.mount pacman-init.service livecd-alsa-unmuter.service \
    livecd-talk.service sshd.service ModemManager.service wpa_supplicant.service \
    NetworkManager-wait-online.service systemd-time-wait-sync.service \
    hv_fcopy_daemon.service hv_kvp_daemon.service hv_vss_daemon.service \
    vboxservice.service vmtoolsd.service vmware-vmblock-fuse.service; do
    # ISO units and aliases under /etc occupy the mask paths.
    rm -f "$root/etc/systemd/system/$unit"
    systemctl --root="$root" mask "$unit"
done
arch-chroot "$root" pacman -Q > /output/rootfs-packages.txt
arch-chroot "$root" pacman-conf > /output/rootfs-repositories.conf
# Record the ISO packages and signed WSX additions in the package source snapshot.
cp /output/rootfs-packages.txt /output/repository-packages.txt
bash distros/cachyos-plasma/configure-rootfs.sh --official-iso
