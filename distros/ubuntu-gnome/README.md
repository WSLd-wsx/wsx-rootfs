# Ubuntu GNOME rootfs

Run **Build WSX Ubuntu from official ISO** on GitHub Actions on `main`.
Choose Ubuntu `26.04` or `26.10`. The workflow verifies Canonical's signed
checksum index and selects the latest stable AMD64 Desktop ISO for that series.
The default profile includes Firefox, App Center and their Snap runtimes.
Firefox's WebGPU preference is enabled by default for new profiles. Releases use the tag
`WSX-Ubuntu-<version>-<run ID>` and xz level 9, with split assets when the
archive reaches GitHub's per-asset limit. The WSX tag preserves the ISO's
release number, for example `WSX-Ubuntu-26.10-<run ID>` or
`WSX-Ubuntu-26.10.1-<run ID>` for a point release.

Select `desktop-iso-standard` for Ubuntu's standard desktop packages and the
full desktop Snap seed. WSX purges only allowlisted bare-metal packages whose
removal leaves the desktop package set intact.

Both seeded Ubuntu 26.10 profiles include Firefox revision 9303 and
`mesa-2604` revision 360, plus the required core26 and GNOME runtime
revisions. The build downloads the pinned Snap Store images and signed
assertions and validates the resulting seed with snapd. Firefox tracks
`latest/stable` and `mesa-2604` tracks `latest/beta`, the channel that
contains the tested Mesa 26.2.4 release. A Community Edition build with
Firefox Snap Venus integration connects the seeded runtime to the WSX GPU.

Install the resulting image with `wsx.exe --install --pre-release <tag>`
using a compatible Community Edition Host and Core.

## Local WSL base recipe

The base recipe builds a fresh amd64 WSL image from Canonical Ubuntu 26.04.1.
It checks the WSL image and Desktop manifest against pinned SHA-256 hashes,
installs the curated desktop packages from signed Ubuntu repositories, and
verifies the archive against a complete extraction. The build writes the image,
checksums and installed package inventory. This base uses Ubuntu Mesa and
registers as `WSX-Ubuntu-26.04.1`.

The image includes the WSX
Guest bootstrap and the shared WSX boot policy. The versioned Mutter Guest
adapter supplies the input receiver.
The Mutter adapter uses the Ubuntu packages through the WSX DRM device.
A direct WSL import verifies the image boots. WSX desktop launch also requires
an admitted installation record and a Host/Core pair supporting this profile.

1. Run the base recipe from the repository root in an amd64 Linux build environment.

   ```sh
   sudo bash distros/ubuntu-gnome/build.sh \
     ubuntu-26.04.1-wsl-amd64.wsl ubuntu-26.04.1-desktop-amd64.manifest out/ubuntu-validation
   (cd out/ubuntu-validation && sha256sum --check --strict SHA256SUMS)
   ```

2. Install a fresh registration with
   `wsl.exe --install --from-file .\WSX-Ubuntu-26.04.1-desktop.wsl`. After first
   boot, check `wsl.exe --list --verbose` for the registration name and WSL 2.
3. In the guest, check `cat /etc/os-release`, `dpkg --audit`,
   `gnome-shell --version`, and
   `test -s /usr/share/wayland-sessions/ubuntu.desktop`.
   Record the recipe revision and the first failure, if any.

For a WSX desktop test, package the audited build with the paired Host runtime
contract digest and a local image revision:

```sh
python3 scripts/bundle-ubuntu-system-graphics.py out/ubuntu-validation \
  out/ubuntu-local IMAGE_REVISION HOST_RUNTIME_CONTRACT_SHA256
```

The command prints the exact tag and manifest SHA-256. On Windows, use the
matching Core and Mutter Guest adapter to import the bundle and launch the desktop:

```powershell
.\wsld.exe import-local-ubuntu TAG DIRECTORY MANIFEST_SHA256
.\wsld.exe -d "WSX-Local-TAG"
```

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

| Stage | Omarchy and CachyOS | Ubuntu system graphics |
| --- | --- | --- |
| Source identity | Resolved release inputs and commit | Canonical input hashes and local recipe revision |
| Package build | Pinned Arch builder and signed packages | Isolated Ubuntu chroot and signed APT packages |
| Guest and graphics components | Profile-specific reuse and compatibility pins | Ubuntu graphics packages and a separate Mutter adapter |
| Archive integrity | Sanitized rootfs and archive verification | Shared hygiene and inventory checks, full gzip WSL extraction |
| Delivery | Candidate finalizer, artifact gate and Release policy | Installer-ready pre-release plus checksummed WSL image and package inventory |

The native candidate workflow consumes an accepted base snapshot from its pinned
input release. Rebuilding the base is independent of assembling that candidate.

## Legacy patched image workflow

The archived recipe behind **Build legacy patched Ubuntu 26.04.1 rootfs** reuses the
accepted Ubuntu 26.04.1 base and native r3 seed assets. It uses this repository's
packager, shared Guest bootstrap, and archive verification. It obtains the
pinned Ubuntu session and display helpers and compiles Mutter, Cogl and
the selected Mesa and Venus variants using their pinned source inputs.
It verifies the checksummed component outputs and installs them before
finalizing the Guest profile and rootfs digest. The default mode stores
the candidate in the private input repository.

Configure `WSX_UBUNTU_NATIVE_INPUT_REPOSITORY` with the private input repository
and supply a token with access to read its source and input release and write
its draft release. The workflow prefers `WSX_UBUNTU_NATIVE_BUILD_TOKEN` and
otherwise uses the existing `WSLD_TOKEN`. The workflow checks the destination's
visibility before fetching source and before uploading output. The GNOME
session publishes the verified Vulkan ICD with Wayland and Xwayland support
in `VK_DRIVER_FILES` and the Wayland-only ICD in
`WSX_WAYLAND_VK_DRIVER_FILES`. GNOME, the user service manager, and D-Bus
activation receive the WSX graphics environment and the Wayland session type.
The service manager and D-Bus receive the Mesa client libraries without adding
the private Mutter libraries to their search path. The Mesa DRI configuration
selects Zink for the Virtio GPU at the device level. On the WSX opaque consumer
path, Mutter advertises explicit layouts for standard Wayland DMA-BUF clients
and negotiates opaque buffers separately. When the Community Host provides an
audio relay, GNOME and activated apps receive its session-specific PulseAudio
settings.

The native Ubuntu recipe shares the WSL boot policy with Omarchy and CachyOS.
It disables WSLg for this registration with `[general] guiApplications=false`,
enables systemd and WSL-generated DNS and hosts, and keeps Windows interop
enabled without appending the Windows PATH. WSL boots to `multi-user.target`
as root for the guarded WSX account bootstrap. The Native Host starts GNOME
as the initialized desktop user. The stock graphics recipe uses the same
boot policy and the Ubuntu distribution's graphics packages.

The private candidate uses the shared WSX asset contract: a
`-x86_64.rootfs.tar.zst` archive, `manifest.json`, `sources.json`,
`validation.json`, `SHA256SUMS`, and `completion.json`. The delivery step uses
the shared release verifier to read back the draft assets before uploading
the completion marker. The source receipt records Ubuntu package versions
and the archive verification report. This
candidate can be used by the prototype importer. The Community installer
requires an exact public Ubuntu pre-release with the reviewed component profile,
shared graphics sources, image recipe and corresponding license materials.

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

## Ubuntu image revisions

The workflow keeps the upstream version at Ubuntu 26.04.1. Before building,
it selects the next WSX revision after the original r3 seed and all recorded
26.04.1 Git tags and releases in the public and configured private repositories.
The revision appears in the manifest, archive filename and release tag. For
example, the next build is `26.04.1-r4` when no revision above r3 exists.

A private candidate occupies its selected revision as soon as its versioned
draft is created. A distinct public build takes the next revision. A failed
run that created no draft, release or Git tag leaves its revision available.
The pinned input filenames retain r3 because they identify the seed and its
original build evidence.

## Source-built Mutter and Cogl

Private candidates build Mutter, Cogl and the WSX Guest input receiver against
the pinned Ubuntu 26.04.1 base. The workflow restores only an exact cache key derived from the
build recipe and patch commit. A cache hit still verifies the output hashes
and the installed build-package record. Mesa/Zink and each Venus target have independent cache entries. Each target
is verified and saved immediately after its build, before later targets or
image assembly can fail. Keys include the Ubuntu graphics recipe, source pins
and shared graphics patches. Compiler chroots are removed after each build.
The workflow removes downloaded source archives before image assembly and the
base and seed archives after assembly. The rootfs verifies the generated output manifests, installs
the compiled components, and rewrites the Guest profile with the new hashes.

These private candidates still use the accepted base and r3 seed layout. Public publication requires source evidence for the exact newly built closure.

## Automatic audit and release sequence

Ubuntu follows the [shared rootfs release procedure](../../components/SOURCE-DELIVERY.md#hosted-rootfs-release-procedure).
Both modes build or restore the same source-built graphics components, audit
the image and save the private candidate. With `pre_release` enabled the
workflow then verifies the source evidence archive against the installed
component bytes and publishes or reuses a SHA-256-addressed upstream archive.
The rootfs release carries its own graphics index, patches, build evidence
and notices in its existing source assets. If the evidence is missing or does
not match, the private candidate remains available. No local audit invocation
is required.

Component builders now capture their actual inputs and build records next to
their outputs. The cache retains these materials and the generated
`component-evidence.json`. The pre-release step reads those receipts from the
same run, matches the installed hashes, and publishes the shared source bundle
only after the full closure is covered. The legacy input release supplies the
base and seed. Files still inherited from the seed require their own matching
evidence; an unresolved file blocks public publication and is named in the log.

## Audit the reused r3 graphics locally

On Linux, install Python 3.11 or newer and `zstd`. Download all attachments
from an Ubuntu 26.04.1 candidate into one directory, then run:

```sh
./scripts/audit-ubuntu-r3-graphics.py ~/r3-release
```

The scanner verifies the completion marker and walks the archive without
unpacking it. It automatically checks the release directory and a sibling
prototype checkout's Ubuntu artifact directory when present. To include
additional build records, pass `--search-root /path/to/builds` one or more
times. Use `--output` to override the default `graphics-audit` subdirectory.

The JSON report lists the exact component paths and hashes. `digest_matches`
records SHA-256 matches from local manifests, receipts, and checksum lists.
`missing` lists paths that still lack verified source and license evidence.
`discovery_errors` identifies automatically found receipts with missing or
incorrect materials. A checksum list can help find a build, but does not on
its own establish which sources were used.

A JSON receipt is accepted automatically when it contains an `outputs`
object mapping output names to SHA-256 values, and nonempty `sources` and
`licenses` lists. Each list entry has `path` relative to the receipt and
`sha256`. The script verifies these files and matches the receipt by output
hash. Keep actual output hashes from the original build records.

For any remaining gaps, the script creates `evidence-template.json` once.
Copy it to `evidence.json` only if you need to supply mappings manually.
The template contains uncovered hashes grouped by component. Split a mapping
where its files came from multiple builds. Supply a `build_receipt` with an
`outputs` map and the `sources` and `licenses` references above. In a manual
mapping, all reference paths are relative to `evidence.json`.

```sh
./scripts/audit-ubuntu-r3-graphics.py ~/r3-release \
  --evidence ~/r3-release/graphics-audit/evidence.json
```

A successful audit has `evidence_complete: true`. Exit 1 means coverage is
incomplete or explicitly provided mappings failed. Exit 2 means the candidate
or evidence index could not be verified. The report verifies byte-level local
evidence; license review and authorization for public delivery remain separate.
