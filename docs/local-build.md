# Rootfs builds

Build rootfs images through the hosted GitHub Actions workflows. Choose the
workflow for the target distribution and provide the desired upstream version
when dispatching the build.

- [CachyOS Plasma](../.github/workflows/cachyos-plasma.yml)
- [Omarchy](../.github/workflows/omarchy.yml)
- [NixOS GNOME](../.github/workflows/wsx-nixos-rootfs.yml) resolves the latest stable graphical x86_64 ISO at dispatch. The build checks its SHA-256, reuses the ISO store and installs the matching GNOME system with pinned NixOS-WSL modules. It publishes an xz prerelease tagged `WSX-NixOS-<YY.MM>-<run-id>`. Desktop launch requires a client supporting `WSX-nixos` and `nixos-system`.
- [Bazzite KDE](../.github/workflows/wsx-bazzite-rootfs.yml) pairs the SHA-256 checked stable x86_64 Live ISO's offline Flatpaks with the official installed desktop from GHCR. The latest release tag and stable tag must resolve to the same digest. ISO builds can lag system releases, so both inputs are recorded separately. Each dispatch publishes an xz prerelease named `WSX-Bazzite-<release>-<run-id>`. WSL supplies boot and kernel services. The flattened filesystem omits installer overrides, boot files, kernel modules and firmware. Replace the rootfs to upgrade the base system. Desktop startup requires a WSX client supporting `WSX-bazzite` and `bazzite-system`. Before promotion compare a fresh Plasma session, panel, wallpaper, Discover, Firefox, Steam and Vulkan rendering with the official desktop.
- [Fedora KDE](../.github/workflows/wsx-fedora-kde-rootfs.yml) selects the highest numeric stable KDE x86_64 release from Fedora’s releases.json on each dispatch. Before promotion, verify account creation, Plasma Wayland startup, accelerated graphics, input and normal shutdown with a client supporting `WSX-fedora-kde`, `fedora-system` and the `plasma` adapter.
- [Fedora Workstation](../.github/workflows/wsx-fedora-rootfs.yml) resolves the highest numeric stable x86_64 Workstation release from Fedora’s releases.json on each dispatch. The workflow checks the ISO SHA-256 before mounting it.
- [Debian stable GNOME Live](../.github/workflows/wsx-debian-rootfs.yml) resolves the latest official amd64 point release on each dispatch and publishes a verified xz prerelease.
- [Pop!_OS COSMIC](../.github/workflows/wsx-popos-rootfs.yml) discovers the latest stable generic amd64 ISO from System76 on each dispatch, verifies its SHA-256 and publishes an xz prerelease tagged `WSX-PopOS-<version>-<run-id>`. Desktop startup requires a native COSMIC adapter in the client.
- [Ubuntu stock desktop](../.github/workflows/wsx-ubuntu-stock-rootfs.yml)
- [Ubuntu native desktop](../.github/workflows/wsx-ubuntu-native-rootfs.yml)

The workflows use the tracked distribution recipes and validation scripts.
Run repository tests and provenance checks locally before pushing recipe changes.

[Build Kali Xfce](../.github/workflows/wsx-kali-rootfs.yml) takes no inputs.
Each dispatch verifies the current stable Kali AMD64 Live torrent and ISO
against the signed checksums. The recipe keeps the official Xfce session, themes and
applications. It removes Live boot and physical hardware packages offline and
checks the remaining package versions against the ISO. Desktop launch requires
a WSX client with a native Xfce adapter.
Prereleases use the verified Live ISO version and Actions run ID, e.g. `WSX-Kali-2026.4-123`.
Promotion removes only the run ID from the tag and filenames, e.g. `WSX-Kali-2026.4`.
The manifest retains the upstream point release and the original build run ID.

## Debian GNOME desktop parity

Each dispatch uses the stock amd64 GNOME Live desktop from Debian stable.
Keep Debian's session, applications, artwork, fonts, localization and graphics
packages at their ISO versions. The build compares the final package inventory
against the extracted Live filesystem, allowing only the explicit removals for
Live media, installation, physical boot and hardware firmware. Do not run
autoremove or replace GNOME defaults.

WSL supplies the kernel and networking. WSX starts the desktop through its
Guest bootstrap instead of booting a display manager. Before promotion compare
the session, overview, default applications, wallpaper and input behavior with
the same Debian Live version on a fresh account.

## Fedora Workstation desktop parity

The recipe copies the Live filesystem, preserving file capabilities and ACLs.
WSL provides the kernel and networking. The Guest bootstrap starts the stock
GNOME session without GDM. Offline RPM removal skips groups required by the
remaining packages. The build checks the retained inventory against the ISO
and verifies GNOME Shell, Mutter, Mesa Vulkan and Xwayland files.

Prereleases use `WSX-Fedora-Workstation-<release>-<run-id>` and require a
client supporting `WSX-fedora-workstation` and `fedora-system`. Before promotion,
compare the first login, overview, wallpaper, applications, keyboard and
accelerated graphics with the same Fedora release on a fresh account.
