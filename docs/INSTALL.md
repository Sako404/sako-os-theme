# Installation, update and removal

SAKO OS Theme is distributed on GitHub Releases as Arch Linux packages and
a source archive, each listed in `SHA256SUMS`. There is no AUR package and
no package repository for 1.0.0, and the program never downloads or updates
itself.

Installing the packages changes nothing in your desktop, your boot or your
home folder. Components are installed only when you choose them, after you
have seen the plan.

## Requirements

- CachyOS with KDE Plasma 6 on Wayland (see [COMPATIBILITY.md](COMPATIBILITY.md)).
- `sako-os-theme` (CLI and engine): `python`, `plasma-workspace`, `kconfig`,
  `breeze`, `librsvg`, `dbus`.
- `sako-theme-manager` (GUI): additionally `pyside6`, `kirigami`,
  `qqc2-desktop-style`.
- Optional: `ttf-jetbrains-mono` for the `fonts` component; `plymouth` for
  the boot screen; SAKO Terminal Theme 1.1.0 or newer for its integration.

## 1. Download and verify

From the release page download the two `.pkg.tar.zst` files and
`SHA256SUMS` into one empty folder, then:

```sh
sha256sum -c --ignore-missing SHA256SUMS
```

Every line must say `OK`. A checksum file downloaded from the same place
only proves that the download is complete, not who made it; compare the
release tag's signature when one is published (see [SECURITY.md](../SECURITY.md)).

## 2. Install the packages

```sh
sudo pacman -U sako-os-theme-1.0.0-1-any.pkg.tar.zst sako-theme-manager-1.0.0-1-any.pkg.tar.zst
```

The CLI works without the GUI package. Files go to
`/usr/share/sako-os-theme`, `/usr/bin/sako-theme`,
`/usr/bin/sako-theme-manager`, the application menu, the icon theme and
`/usr/share/doc/sako-os-theme` (this documentation).

## 3. Choose components

### With SAKO Theme Manager

Open **SAKO Theme Manager** from the application menu (Settings). Starting
it changes nothing. On *Overview* choose a mode, or pick components on
*Desktop Theme*, then **Review**: the plan lists every file and setting
that would change. Only **Apply** changes anything, after a backup.

### With the command line

```sh
sako-theme list                    # components and their level
sako-theme plan --all              # every desktop component; changes nothing
sako-theme install --all           # plan, confirm, back up, apply, verify
sako-theme install colors wallpapers lockscreen   # or by name
sako-theme install logout          # explicit-only: never part of --all
```

`--all` covers the level A desktop components. The logout screen is
installed only by name. The system components are separate privileged
steps with their own recovery guides, never part of `--all`:

```sh
sudo sako-theme system plymouth preflight   # read docs/recovery/PLYMOUTH.md first
sudo sako-theme system login plan           # read docs/recovery/LOGIN.md first
```

SAKO Terminal Theme is a separate project; see [USER_GUIDE.md](USER_GUIDE.md#sako-terminal-theme).

## Updating

1. Download and verify the newer release as in step 1.
2. `sudo pacman -U` the newer packages. Your applied theme stays as it is:
   the engine copied its files into your home folder, and the transaction
   records are kept.
3. `sako-theme status` (or *Overview*) shows each component and whether a
   newer version of it is available. Re-install the ones you want:
   `sako-theme plan <ids>` shows exactly what would change, then
   `sako-theme install <ids>`.
4. System components are re-applied only when you run their `apply`
   again; restore the old transaction first if the release notes say so.

Downgrading works the same way with the older packages; restore with the
transaction records if a newer version's change should be undone.

## Removing

Restore first, then remove the packages; see
[recovery/README.md](recovery/README.md#before-removing-the-package):

```sh
sako-theme status
sako-theme uninstall <installed ids>
sudo sako-theme system plymouth restore     # only if applied
sudo sako-theme system login restore        # only if applied
sudo pacman -R sako-theme-manager sako-os-theme
```

## Installing from the source archive

The source archive is for packagers and reviewers. To build the same
packages yourself:

```sh
sha256sum -c --ignore-missing SHA256SUMS
tar xf sako-os-theme-1.0.0.tar.gz
cd sako-os-theme-1.0.0 && tools/make-dist.sh && cd dist && makepkg
```

Building needs `librsvg` and `imagemagick` (raster images are rendered
once at build time). Running `bin/sako-theme` from the unpacked folder also
works for the desktop components; the system components refuse to run as
root from a folder you can write to.
