# CachyOS Plasma candidate

The user requests the official default KDE Plasma Wayland desktop and official
package manager, preserving the distribution's normal configuration except where
it conflicts with WSL. The official 26.04 installer changelog identifies Shelly
as the default GUI package manager, replacing Octopi:
https://wiki.cachyos.org/cachyos_basic/changelogs/gui_installer/

The official ISO source was inspected at commit
`3215497d2e8c5fea90e185affcf973dfa2cf790b`:
https://github.com/CachyOS/CachyOS-Live-ISO/tree/3215497d2e8c5fea90e185affcf973dfa2cf790b
Its live desktop package list is a reference, not proof of installed-system
configuration; compare it with the official installer before selecting packages.
CachyOS rolling snapshot version naming and trigger cadence remain undecided.

The hosted workflow uses the installer configuration pinned under `upstream/`,
the signed Arch repository snapshot in `arch-snapshot` and CachyOS-only packages
from its signed repository. Arch packages take priority during assembly. The
installed image restores rolling mirrors and CachyOS repository priority. The
candidate records the exact installed package versions and checks package files
for KWin, Plasma Workspace, Mesa, Vulkan Virtio and Xwayland.

The Guest v2 bootstrap delegates desktop operations to the Plasma adapter
bundled with WSX. The adapter requests Plasma logout before retiring owned input
and seat processes. The WSX snapshot label identifies a build date. Live WSL
boot and GPU validation are performed separately from the Actions build.

Image sanitization removes the entire build-time local pacman keyring, including
the builder's signing identity and private key. During first-user
initialization the Guest creates its own key and populates the installed Arch
and CachyOS keyrings, preserving signature verification for pacman and Shelly.
No reusable builder secret or generic password is placed in the image.
