# Rootfs builds

Build rootfs images through the hosted GitHub Actions workflows. Choose the
workflow for the target distribution and provide the desired upstream version
when dispatching the build.

- [CachyOS Plasma](../.github/workflows/cachyos-plasma.yml)
- [Omarchy](../.github/workflows/omarchy.yml)
- [Debian stable GNOME Live](../.github/workflows/wsx-debian-rootfs.yml) resolves the latest official amd64 point release on each dispatch and publishes a verified xz prerelease.
- [Pop!_OS COSMIC](../.github/workflows/wsx-popos-rootfs.yml) discovers the latest stable generic amd64 ISO from System76 on each dispatch, verifies its SHA-256 and publishes an xz prerelease tagged `WSX-PopOS-<version>-<run-id>`. Desktop startup requires a native COSMIC adapter in the client.
- [Ubuntu stock desktop](../.github/workflows/wsx-ubuntu-stock-rootfs.yml)
- [Ubuntu native desktop](../.github/workflows/wsx-ubuntu-native-rootfs.yml)

The workflows use the tracked distribution recipes and validation scripts.
Run repository tests and provenance checks locally before pushing recipe changes.

[Build Kali GNOME](../.github/workflows/wsx-kali-rootfs.yml) takes no inputs.
Each dispatch verifies the current stable Kali AMD64 Live torrent and ISO
against the signed checksums. The recipe installs GNOME from kali-last-snapshot
for the WSX Mutter adapter and removes live boot, physical boot and Xfce packages.
Prereleases use the UTC ISO week and Actions run ID, e.g. `WSX-Kali-2026-W52-123`.
The upstream point release is recorded independently in the manifest.
