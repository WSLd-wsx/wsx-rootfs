# CachyOS Plasma rootfs

The hosted workflow builds from the official CachyOS Desktop ISO. Set
`upstream_version` to the ISO's YYMMDD release number, or leave it empty to
select the newest Desktop release from the official mirror. The workflow
checks the ISO's SHA-256 and publisher signature before extracting the
ArchISO SquashFS root filesystem.

The recipe keeps the ISO's Plasma desktop, package database, repository
configuration and graphics packages. It stages the WSX Guest bootstrap and
configures account setup, service startup and boot for WSL. Image sanitization
removes the live user's data and build-time pacman keyring. The Guest initializes
its own pacman keyring using the installed Arch and CachyOS keys.

The signed ISO determines the installed package versions. The build never
synchronizes the Guest with a rolling repository or adds optional desktop
applications. The WSX Plasma adapter starts `/usr/bin/seatd`. If the ISO
omits it, the recipe installs only the pinned Arch package after SHA-256
and pacman signature verification. Missing dependencies or a broken ISO
copy stop the build. The builder container has its own package database.

The build compares the final package list against the ISO plus that single
permitted addition. In `sources.json`, `repository_package_versions` records
the original ISO inventory and `rootfs_packages` records the delivered set.
Use the same ISO version, ISO digest and recipe revision to reproduce the
Guest package selection. Archive metadata and build identifiers can vary.

The workflow audits the staged rootfs, verifies the xz archive and splits it
when required by GitHub's asset limit. Main-branch runs publish a prerelease
with the tag `WSX-CachyOS-<YYMMDD>-<run-id>`. Other branches upload the verified
artefacts to the workflow run. WSL boot and GPU validation are performed
separately before promotion.

The signed-package recipe remains available for historical snapshots and
component builds. Its snapshot date identifies a WSX build date.

## Plasma networking under WSL

The CachyOS recipe starts the stock NetworkManager service with no Linux
capabilities and read-only kernel settings. Plasma reads its normal D-Bus
connection data. WSL supplies addresses, routes and DNS. The service uses
temporary storage for its state and cannot edit persistent connection profiles.
At startup the helper selects the lowest-metric WSL Ethernet default route
and updates the corresponding in-memory profile so Plasma sees a primary
connection. NetworkManager may log denied attempts to reapply routes and
IPv6 settings. Keep the capability restriction in place.

If the Windows VPN changes the default interface during a session, restarting
NetworkManager refreshes the primary connection. Manage Wi-Fi and VPN settings
on Windows.
