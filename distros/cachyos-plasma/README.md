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

The workflow audits the staged rootfs, verifies the xz archive and splits it
when required by GitHub's asset limit. Main-branch runs publish a prerelease
with the tag `WSX-CachyOS-<YYMMDD>-<run-id>`. Other branches upload the verified
artefacts to the workflow run. WSL boot and GPU validation are performed
separately before promotion.

The signed-package recipe remains available for historical snapshots and
component builds. Its snapshot date identifies a WSX build date.
