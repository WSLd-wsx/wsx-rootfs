# Ubuntu GNOME validation image

The **Build Ubuntu GNOME validation rootfs** workflow builds a fresh amd64 WSL
image from Canonical Ubuntu 26.04.1. The recipe checks the WSL image and Desktop
manifest against pinned SHA-256 hashes and installs the curated desktop
packages from signed Ubuntu repositories. The downloadable workflow artifact
contains the image, SHA-256 checksums, the installed package inventory, a build
receipt identifying the source commit and workflow run, and the archive
verification report. The build uses the shared rootfs hygiene checks and
compares file contents and metadata after a complete extraction.

This artifact verifies the Ubuntu base, package selection and WSL boot
independently. It uses Ubuntu Mesa and does not include the WSX private graphics
runtime or native desktop admission. Its WSL registration is
`WSX-Ubuntu-26.04.1-Validation`. It is not a WSX desktop release.

## Validate the remote build

1. Run the workflow and download the artifact from the successful run. Compare
   `Get-FileHash -Algorithm SHA256 .\WSX-Ubuntu-26.04.1-desktop.wsl` with
   `SHA256SUMS`.
2. Install a fresh registration with
   `wsl.exe --install --from-file .\WSX-Ubuntu-26.04.1-desktop.wsl`. After first
   boot, check `wsl.exe --list --verbose` for the validation name and WSL 2.
3. In the guest, check `cat /etc/os-release`, `dpkg --audit`,
   `gnome-shell --version`, and
   `test -s /usr/share/wayland-sessions/ubuntu.desktop`.
   Retain the workflow run URL and report the first failure, if any.

## Workflow compatibility

| Stage | Omarchy and CachyOS | Ubuntu validation |
| --- | --- | --- |
| Source identity | Resolved release inputs and commit | Canonical input hashes, workflow commit and run |
| Package build | Pinned Arch builder and signed packages | Isolated Ubuntu chroot and signed APT packages |
| Guest and graphics components | Profile-specific reuse and compatibility pins | Ubuntu Mesa until a matching GNOME closure is published |
| Archive integrity | Sanitized rootfs and archive verification | Shared hygiene and inventory checks, full gzip WSL extraction |
| Delivery | Candidate finalizer, artifact gate and Release policy | Checksummed Actions artifact |

Reuse the production component admission and candidate release gates when the
Ubuntu profile, pinned Mutter closure and Core support are available. The
validation workflow deliberately requests read-only repository permissions.

## Native desktop integration

Ubuntu owns the GNOME session lifecycle, the Mutter DisplayConfig adapter,
and the distribution-specific private library closure. The shared WSX
contract owns verified DRM and input device views, opaque-v1 negotiation,
audio and retirement. The Windows launcher should admit Ubuntu through the
same verified image and adapter records used by existing distributions.

Before a native Ubuntu release, verify a signed-off runtime closure against
Ubuntu libraries, add a pinned Guest adapter and matching Core admission, and
exercise a fresh registration on the official Host. Check native first frame,
keyboard and pointer input, resizing and fractional scale, desktop icons,
Wayland Vulkan, Xwayland DRI3 Vulkan, audio, and stop/relaunch. Repeat native
startup, display, audio and retirement smoke tests on Omarchy and CachyOS.
