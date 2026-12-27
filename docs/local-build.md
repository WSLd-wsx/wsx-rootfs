# Rootfs builds

Build rootfs images through the hosted GitHub Actions workflows. Choose the
workflow for the target distribution and provide the desired upstream version
when dispatching the build.

- [CachyOS Plasma](../.github/workflows/cachyos-plasma.yml)
- [Omarchy](../.github/workflows/omarchy.yml)
- [Debian stable GNOME Live](../.github/workflows/wsx-debian-rootfs.yml) resolves the latest official amd64 point release on each dispatch and publishes a verified xz prerelease.
- [Ubuntu stock desktop](../.github/workflows/wsx-ubuntu-stock-rootfs.yml)
- [Ubuntu native desktop](../.github/workflows/wsx-ubuntu-native-rootfs.yml)

The workflows use the tracked distribution recipes and validation scripts.
Run repository tests and provenance checks locally before pushing recipe changes.
