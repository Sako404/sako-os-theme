# Compatibility

**Policy.** A configuration is supported only after it has passed the test
matrix in a clean virtual machine. Untested means unsupported. For the
system components this is enforced: `preflight` blocks every configuration
that is not in the supported list **before any change**, and the safety
checks are never relaxed to support more systems.

Passing on one real machine is not evidence of compatibility with others.

## Desktop and integrations (levels A and B)

| System | Status |
|---|---|
| CachyOS, KDE Plasma 6.8 (Wayland) | tested in VMs (install, verify, restore, uninstall, GUI) and in daily use |
| CachyOS, KDE Plasma 6.8 (X11 session) | not tested |
| Other Arch-based distributions with Plasma 6 | not tested; the engine uses only KDE's own tools, so it may work |
| Plasma 5, other desktops | not supported |

`logout`: KDE's logout screen as shipped with plasma-desktop 6.8.2 and
6.8.3 (each tested version is listed by fingerprint in the component's
launcher). Any other version falls back to KDE's look and `install` is
blocked until a release has tested it.

SAKO Terminal Theme: status for every 1.x release; install, restore and
uninstall from here for 1.1.0 and newer (contract v1).

## Boot screen (`plymouth`)

| Distribution | Boot loader / initramfs | Status |
|---|---|---|
| CachyOS | GRUB + mkinitcpio | **supported** (VM, incl. interrupted apply and restore) |
| CachyOS | Limine + limine-mkinitcpio | **supported** (VM, incl. interrupted apply and restore) |
| CachyOS | systemd-boot, rEFInd | blocked by preflight |
| Arch Linux and others | any | blocked by preflight |
| any | dracut, booster, unified kernel images | blocked by preflight |
| any | Plymouth not enabled (no hook or no `splash`) | blocked by preflight; enable it yourself first |
| any | two boot loaders detected | blocked by preflight |

On Limine, a kernel update removes the mkinitcpio presets; kernels are then
found by their image on the ESP (tested). A system with files of two boot
loaders (for example `/etc/default/limine` left after switching to GRUB) is
blocked as ambiguous: remove the old loader's files first.

Kernel: the running kernel's package (`linux-cachyos`, `linux-cachyos-lts`,
`linux`, …); a second kernel with its own image and a recorded boot is
required as the fallback.

## Login screen (`login`)

| Display manager | Status |
|---|---|
| Plasma Login Manager 6.8.3 | **supported** (VM) |
| SDDM, GDM, LightDM, others, none | blocked (nothing is written) |

## Release validation

Before a release, the release candidate packages are installed in clean
VMs and the matrix above is run again, including: every desktop component
from plan to uninstall, the GUI, an upgrade from the previous release
candidate, the supported boot screen rows with a kernel update and restore
of all images, the blocked rows, the login screen, and SAKO Terminal Theme
installed from its release archive. Results are recorded in the release
notes.
