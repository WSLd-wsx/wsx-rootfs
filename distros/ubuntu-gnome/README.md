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
4. For an optional nested WSLg smoke test, install `mutter-dev-bin` in
   the validation guest with `sudo apt install mutter-dev-bin`. Copy the
   artifact's `wsx-ubuntu-gnome-smoke` into the guest and run
   `bash wsx-ubuntu-gnome-smoke` in the foreground as a regular user.
   The launcher prepares user desktop directories and runs the Wayland-only
   Mutter Devkit. The Devkit package and launcher stay outside the rootfs;
   native WSX startup uses its admitted Mutter runtime and Guest adapter.

## Desktop package coverage

The WSL base comes from Canonical's
[Ubuntu 26.04.1 release](https://releases.ubuntu.com/26.04/). The package seed
uses the Desktop ISO manifest from that same point release. The build verifies
that every seed entry appears in the ISO inventory and is present in the result.
The build resolves signed updates; `desktop-comparison.tsv` records differences
between ISO package versions and installed package versions.

The recipe includes the Ubuntu GNOME session and extensions, Yaru and Resolute
wallpapers, accessibility, keyring, online accounts, desktop portals and file
integration, IBus and Simplified Chinese support, multimedia, printing, office
apps and update tools. The full ISO inventory also covers live installation,
bare-metal boot and hardware management. WSL leaves its host-managed startup
and networking in place. The WSX session will supply its own compositor and
audio routing once its native runtime is admitted.

### Install the Desktop Snap applications

After first boot, use the channels in the artifact's
`desktop-snaps-first-boot.tsv`. Copy the file into the guest and run the
following with network access and a running systemd/snapd:

```sh
sudo systemctl start snapd.socket
while IFS="$(printf '\t')" read -r package channel; do
    sudo snap install "$package" --channel="$channel" || break
done < desktop-snaps-first-boot.tsv
snap list
```

This installs Firefox, Thunderbird, App Center and Snap desktop integration.
The channel can deliver newer revisions than the ISO. Verify that the four
packages are present and launch the three apps in the intended graphical session.
The separate `desktop-snaps.tsv` records the complete ISO Snap inventory,
including the live installer and hardware/security integrations whose
behavior depends on the WSL kernel and desktop session.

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

## Native validation workflow

The manual **Build native WSX Ubuntu validation rootfs** workflow reuses the
accepted Ubuntu base and native r3 input assets. It uses this repository's
packager, shared Guest bootstrap, and archive verification. It obtains the
pinned Ubuntu session and display helpers and accepts only the reviewed
Mutter, Cogl, and Venus overlay bytes recorded in
`runtime-overlay-sha256.json`. The overlays are installed in the private
Guest runtime before the component manifests and rootfs digest are finalized. The installation candidate is stored as a draft in the private
input repository. Its output is for the prototype importer.

Configure `WSX_UBUNTU_NATIVE_INPUT_REPOSITORY` with the private input repository
and supply a token with access to read its source and input release and write
its draft release. The workflow prefers `WSX_UBUNTU_NATIVE_BUILD_TOKEN` and
otherwise uses the existing `WSLD_TOKEN`. The workflow checks the destination's
visibility before fetching source and before uploading output. The GNOME
session publishes its verified Xwayland ICD in `VK_DRIVER_FILES` and the
verified native Wayland ICD in `WSX_WAYLAND_VK_DRIVER_FILES`. Native Vulkan
clients that require the Wayland variant can select it with
`VK_DRIVER_FILES="$WSX_WAYLAND_VK_DRIVER_FILES"`. The private component and
patched libraries are scoped to Ubuntu's session.

The native Ubuntu recipe shares the WSL boot policy with Omarchy and CachyOS.
It disables WSLg for this registration with `[general] guiApplications=false`,
enables systemd and WSL-generated DNS and hosts, and keeps Windows interop
enabled without appending the Windows PATH. WSL boots to `multi-user.target`
as root for the guarded WSX account bootstrap. The Native Host starts GNOME
as the initialized desktop user. The separate Ubuntu GNOME WSLg validation
image keeps its Canonical WSL startup settings.

The private candidate uses the shared WSX asset contract: a
`-x86_64.rootfs.tar.zst` archive, `manifest.json`, `sources.json`,
`validation.json`, `SHA256SUMS`, and `completion.json`. The delivery step uses
the shared release verifier to read back the draft assets before uploading
the completion marker. The source receipt records Ubuntu package versions
and the archive verification report. This
candidate uses the local-prototype importer; public pre-release delivery
also needs Ubuntu admission in Core, a registered Ubuntu component profile,
and the shared reviewed source and license payload.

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
