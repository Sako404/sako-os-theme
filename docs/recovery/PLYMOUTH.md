# SAKO boot screen (Plymouth): risks and recovery

Component `plymouth` (system scope). Helper: `sako-theme system plymouth …`.
It is never part of `sako-theme install --all` or of the GUI's "select
all"; the GUI only shows its status and the commands. **Read this page
before the first apply** and keep a bootable live USB of your distribution
ready.

## What it changes, and what it never touches

| Changed | How |
|---|---|
| `/usr/share/plymouth/themes/sako/` | the SAKO two-step theme, copied from your build |
| `/etc/plymouth/plymouthd.conf` | `Theme=sako` (`plymouth-set-default-theme sako`, without `-R`) |
| the initramfs of **one** kernel (the running one) | rebuilt with `mkinitcpio -p <kernel>` (GRUB) or `limine-mkinitcpio <kernel>` (Limine) |

Never touched: GRUB, Limine or any boot loader configuration, EFI entries
and BootOrder, Windows Boot Manager, the kernel command line, the
mkinitcpio `HOOKS`. The helper refuses `plymouth-set-default-theme -R`,
`mkinitcpio -P` and `--allpresets` even if asked: they rebuild every image
at once and remove the independent fallback.

## Supported configurations

Only configurations tested in a virtual machine are accepted (see
[COMPATIBILITY.md](../COMPATIBILITY.md)); `preflight` blocks everything
else **before any change**:

| Distribution | Boot loader | Initramfs |
|---|---|---|
| CachyOS | GRUB | mkinitcpio |
| CachyOS | Limine | limine-mkinitcpio |

Plymouth must already be enabled by you: the `plymouth` (or
`sd-plymouth`) hook in the mkinitcpio `HOOKS` and `splash` on the kernel
command line, without `nosplash` or `plymouth.enable=0`. SAKO does not
enable it for you. dracut, booster and unified kernel images (UKI) are not
supported and are blocked.

## Commands

```sh
sako-theme build plymouth                     # as your user: renders the theme into your cache
sako-theme system plymouth preflight          # read-only; full checks need sudo
sudo sako-theme system plymouth preflight
sudo sako-theme system plymouth apply         # preflight, confirm, back up, install, rebuild one image, verify
sako-theme system plymouth status             # configured theme, theme of every image (sudo for image contents)
sudo sako-theme system plymouth restore       # undo the latest transaction (or: restore plymouth-<id>)
```

Root runs only the root-owned code of the installed package. A copy in a
home directory is refused (see [SECURITY.md](../../SECURITY.md)).

### Preflight (apply is blocked if any check fails)

| Check | Why |
|---|---|
| supported configuration (distribution, boot loader, initramfs backend) | only proven combinations |
| no dracut, booster or UKI preset | unsupported backends |
| Plymouth hook and `splash` present | SAKO never enables Plymouth itself |
| main kernel found (the running kernel's package) | only that image is rebuilt |
| a second kernel with its own image that does not contain `sako`, and a recorded successful boot of it | your fallback; boot it once from the boot menu before the first apply |
| current theme set and installed | restore needs a target |
| your build is complete (required files, real PNG images) | |
| `/usr/share/plymouth/themes/sako` free or installed by SAKO | never overwrites foreign files |
| no interrupted SAKO transaction, no pacman lock | |
| free space for the backup and the new image | |

Shown as warnings: snapper snapshots and whether they are offered in the
boot menu. They help, but recovery does not depend on them.

## What a transaction keeps

`/var/backups/sako-os-theme/plymouth-<id>/` (root only): `plymouthd.conf`,
a copy of the main initramfs, and `state.json` with checksums of the
configuration, the image, the kernel and every other image, plus the
steps reached. When snapper is configured, apply also creates a snapshot
`SAKO Plymouth: before <id>`.

## After kernel updates

Any later package update that rebuilds initramfs images (kernel, graphics
driver, mkinitcpio, systemd, plymouth) rebuilds **all** of them with the
theme named in `plymouthd.conf`. After such an update every kernel,
including the fallback, shows SAKO. This is intended: the theme stays.

`restore` therefore puts `plymouthd.conf` back first and then rebuilds
**every** image that contains `sako`, one preset at a time (never `-P`).
`status` lists which images contain the theme.

## How restore decides (also after an interrupted run)

1. `plymouthd.conf` is written back if it differs (a damaged backup is
   detected by its checksum and refused).
2. The main image: left alone if it already equals the original. With
   GRUB and the same kernel as at backup time, the saved copy is put back;
   otherwise (kernel updated since, or Limine, whose configuration pins a
   hash of every image) the kernel is rebuilt with the original theme.
3. Every other image that contains `sako` is rebuilt, one at a time, but
   only once `plymouthd.conf` is the original again.
4. The theme directory is removed last, only if it is unchanged since
   install.

It is safe to run `restore` again after a power loss or a kill in the
middle; it continues from where it stopped.

## Recovery ladder

Work from the top. Do not start with a hard power-off: a black screen is
often a running system behind a splash.

| # | Situation | Action |
|---|---|---|
| 1 | The system boots, the boot screen looks wrong | `sudo sako-theme system plymouth restore`, reboot. |
| 2 | Black screen while booting | Wait up to a minute once. Press `Esc` (Plymouth switches to the text log). Try `Ctrl+Alt+F3` for a text console, log in and run step 1. |
| 3 | Still black, no console | If the disk LED or Num Lock reacts, the system is alive. Reboot safely with Magic SysRq if your kernel allows it: hold `Alt+PrintScreen` and type `R E I S U B` slowly. Only if that does nothing, hold the power button. |
| 4 | The main kernel fails again | In the boot menu, choose your fallback kernel (GRUB: *Advanced options*). After a kernel update it also shows SAKO, but its image was built by your own system. Log in and run step 1. |
| 5 | Boot once without the splash | GRUB: press `e` on the entry, delete the word `splash` from the `linux` line, press `Ctrl+X`. Limine: edit the entry the same way if your configuration allows editing. Nothing is saved. Log in and run step 1. |
| 6 | Both kernels fail | If your boot menu offers snapshots, boot the snapshot `SAKO Plymouth: before <id>` and repair with step 1. Otherwise step 8. |
| 7 | The boot menu itself does not appear | Not caused by this component (it never touches the boot loader or EFI). Use step 8. |
| 8 | Repair from a live USB | Boot the live system, mount your root file system at `/mnt` (btrfs: `mount -o subvol=/@ <root partition> /mnt`) and, if `/boot` is a separate partition (Limine: the ESP), mount it at `/mnt/boot`. Then **`arch-chroot /mnt sako-theme system plymouth restore`** – the installed package restores the theme and every image, as from a running system. See "By hand" below if the package is gone. `umount -R /mnt`, reboot. |

Your previous theme is recorded in the transaction
(`/var/backups/sako-os-theme/plymouth-<id>/plymouthd.conf`) and shown by
`status`.

### By hand (inside `arch-chroot /mnt`, or on the running system)

1. `plymouth-set-default-theme <your previous theme>` (never `-R`).
2. Find the images that contain `sako` and rebuild each one, never with `-P`:

   | Boot loader | Image | List its themes | Rebuild |
   |---|---|---|---|
   | GRUB (mkinitcpio) | `/boot/initramfs-<kernel>.img` | `lsinitcpio -l /boot/initramfs-<kernel>.img \| grep plymouth/themes` | `mkinitcpio -p <kernel>` |
   | Limine (limine-mkinitcpio) | `/boot/<machine-id>/<kernel>/initramfs` | `lsinitcpio -l /boot/*/<kernel>/initramfs \| grep plymouth/themes` | `limine-mkinitcpio <kernel>` (it also updates the image hash in `limine.conf`; CachyOS's `mkinitcpio -p` refuses on Limine and offers it) |

3. `rm -r /usr/share/plymouth/themes/sako` (optional; unused once no image
   and no configuration names it).

Verified from the CachyOS live ISO in a test VM (Limine) on 2026-12-02:
both the package's `restore` in the chroot and the manual Limine steps.

### Limits

- Removing `splash` does not repair a broken initramfs; it only stops
  Plymouth from drawing. Use the fallback kernel or a live USB.
- A snapshot in the boot menu is a way to get a working system to repair
  from, not the repair. It only contains the kernel and images if `/boot`
  is inside the snapshotted file system.
- Restore copies the saved image only when it is known to be correct;
  otherwise it rebuilds, which needs a working mkinitcpio.
- With Limine, an apply killed after the new image is written but before
  `limine-mkinitcpio` updated its hash leaves that entry unbootable until
  `restore` runs (from the fallback kernel or a console).
- A live USB is the only path that does not depend on this disk booting.

## If you removed SAKO OS Theme without restoring

The package keeps no hook in your boot. The theme directory and
`plymouthd.conf` stay as they are until you change them: install the
package again and run `sudo sako-theme system plymouth restore`, or follow
step 8 above on the running system (without the chroot).
