<p align="center">
  <img src="docs/images/banner.png" alt="SAKO OS Theme. Build • Automate • Solve. A consistent dark look for CachyOS and KDE Plasma 6." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Sako404/sako-os-theme/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Sako404/sako-os-theme?label=release&color=00A6C8"></a>
  <a href="https://github.com/Sako404/sako-os-theme/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Sako404/sako-os-theme/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="Code licence: AGPL-3.0-or-later" src="https://img.shields.io/badge/code-AGPL--3.0--or--later-0D567A"></a>
  <a href="docs/COMPATIBILITY.md"><img alt="Made for CachyOS and KDE Plasma 6" src="https://img.shields.io/badge/for-CachyOS%20%C2%B7%20KDE%20Plasma%206-0D567A"></a>
</p>

<p align="center">
  <b>SAKO OS Theme</b> gives CachyOS and KDE Plasma 6 one consistent dark
  look, from the boot screen to the terminal.<br>
  Every change is a plan you review first, backed up, checked, and
  reversible.
</p>

<p align="center">
  <a href="https://github.com/Sako404/sako-os-theme/releases/latest"><b>Download the latest release</b></a> ·
  <a href="#install">Install</a> ·
  <a href="docs/USER_GUIDE.md">User guide</a> ·
  <a href="https://github.com/Sako404/sako-terminal-theme">SAKO Terminal Theme</a>
</p>

![KDE Plasma desktop with the SAKO colours and circuit wallpaper: SAKO Theme Manager reports that everything is installed and verified, and Konsole shows the SAKO prompt and the output of sako-theme status](docs/images/desktop.png)

## Showcase

All screenshots are taken with release 1.0.0 in a test virtual machine
(CachyOS, KDE Plasma 6.8, Wayland).

<table>
  <tr>
    <td width="50%"><img src="docs/images/manager-desktop.png" alt="SAKO Theme Manager, Desktop Theme page: colour scheme, cursors, font, lock screen, logout screen, splash and wallpapers, each with its status and a Preview button"></td>
    <td width="50%"><img src="docs/images/logout.png" alt="KDE logout screen with the SAKO logo and background; KDE's own Sleep, Restart, Shut Down, Log Out and Cancel buttons"></td>
  </tr>
  <tr>
    <td align="center"><b>SAKO Theme Manager</b><br>pick components, preview, review the plan</td>
    <td align="center"><b>Logout and shutdown screen</b><br>SAKO look, KDE's own controls</td>
  </tr>
  <tr>
    <td><img src="docs/images/lock-screen.png" alt="Lock screen showing the time and date over the SAKO circuit wallpaper"></td>
    <td><img src="docs/images/login.png" alt="Plasma Login Manager greeter with the SAKO wallpaper, clock and two test accounts"></td>
  </tr>
  <tr>
    <td align="center"><b>Lock screen</b></td>
    <td align="center"><b>Login screen</b> (Plasma Login Manager, optional)</td>
  </tr>
  <tr>
    <td><img src="docs/images/boot-splash.png" alt="Boot screen: the SAKO logo centred on the dark background"></td>
    <td><img src="docs/images/manager-terminal.png" alt="SAKO Theme Manager, Terminal Theme page: SAKO Terminal Theme 1.1.0 installed, terminal choice, its backups and the palette"></td>
  </tr>
  <tr>
    <td align="center"><b>Boot and shutdown screen</b> (Plymouth, optional)</td>
    <td align="center"><b>SAKO Terminal Theme integration</b></td>
  </tr>
</table>

## Features

- **One SAKO look.** Colour scheme (plus a high-contrast variant),
  circuit wallpaper up to 5K, lock screen, KDE splash, Breeze cursors and
  JetBrains Mono. Breeze stays the Plasma style and follows the SAKO
  colours.
- **Plan before anything changes.** `sako-theme plan` and the app show
  exactly which files and settings would change; nothing is applied until
  you confirm.
- **Transactions.** Backup → apply → verify, and an automatic undo if the
  check fails. One lock prevents two changes at the same time.
- **Backup and restore.** Every change gets its own backup; restore any of
  them from the app or with `sako-theme restore`.
- **App and command line.** SAKO Theme Manager (Qt/Kirigami) and the
  `sako-theme` CLI use the same engine; every command also speaks JSON.
- **Optional system components.** The boot screen (Plymouth) and the login
  screen are separate `sudo` steps with their own checks and recovery
  guides.
- **Terminal integration.** Installs, restores and removes
  [SAKO Terminal Theme](https://github.com/Sako404/sako-terminal-theme)
  through its own installer (contract v1).

<details>
<summary><b>All components</b></summary>

| Level | Component | What it changes | Root |
|---|---|---|---|
| A – desktop | `colors` | SAKO colour scheme (and a high-contrast variant) | no |
| | `wallpapers` | SAKO circuit wallpaper on all desktops | no |
| | `lockscreen` | the wallpaper on the lock screen | no |
| | `splash` | SAKO KDE splash screen | no |
| | `cursor` *(optional)* | Breeze cursors | no |
| | `fonts` *(optional)* | JetBrains Mono as the fixed-width font | no |
| B – integrations | `logout` *(only by name)* | SAKO logout / restart / shutdown confirmation | no |
| | SAKO Terminal Theme | a separate project, driven through its own installer | no |
| C – system | `plymouth` | SAKO boot and shutdown screen | `sudo`, separate step |
| | `login` | SAKO Plasma Login Manager greeter | `sudo`, separate step |

Details: [docs/COMPONENTS.md](docs/COMPONENTS.md).

</details>

## Install

Download both packages and `SHA256SUMS` from the
[latest release](https://github.com/Sako404/sako-os-theme/releases/latest),
then in that folder:

```sh
sha256sum -c --ignore-missing SHA256SUMS
sudo pacman -U sako-os-theme-*.pkg.tar.zst sako-theme-manager-*.pkg.tar.zst
```

Open **SAKO Theme Manager** from the application menu, or use the CLI:

```sh
sako-theme plan --all       # what would change; changes nothing
sako-theme install --all    # the desktop components, after confirmation
```

Update, removal and the system components:
[docs/INSTALL.md](docs/INSTALL.md).

## Compatibility and safety

| | |
|---|---|
| **Desktop components** | CachyOS with KDE Plasma 6 (Wayland), tested in virtual machines. Other Arch-based systems may work but are not tested. |
| **Boot screen (Plymouth)** | Only the tested configurations: CachyOS with GRUB + mkinitcpio, or Limine + limine-mkinitcpio, with Plymouth already enabled. Anything else is blocked before a change. |
| **Login screen** | Only when Plasma Login Manager is the active display manager. |
| **Default installation** | Never changes how your computer boots. The boot and login screens need a separate, explicit `sudo` step. |
| **Never** | Replaces the boot loader, touches EFI boot entries or kernel parameters, or installs packages for you. |

Known limitations: [docs/USER_GUIDE.md](docs/USER_GUIDE.md#known-limitations) ·
full matrix: [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Documentation

| Document | For |
|---|---|
| [Installation](docs/INSTALL.md) | install, update, removal |
| [User guide](docs/USER_GUIDE.md) | SAKO Theme Manager and the CLI, known limitations |
| [Components](docs/COMPONENTS.md) | what each component changes |
| [Recovery](docs/recovery/README.md) | backups, restore; [boot screen](docs/recovery/PLYMOUTH.md), [login screen](docs/recovery/LOGIN.md), [logout screen](docs/recovery/LOGOUT.md) |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | common problems |
| [Compatibility](docs/COMPATIBILITY.md) | tested systems and support policy |
| [Architecture](docs/architecture/) | JSON contract, packaging, terminal integration |
| [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) | development, workflow, reporting problems |
| [Changelog](CHANGELOG.md) · [Roadmap](docs/ROADMAP.md) | releases and future work |

Bugs and ideas: [GitHub Issues](https://github.com/Sako404/sako-os-theme/issues).
Security problems: privately, see [SECURITY.md](SECURITY.md).

## Related project

**[SAKO Terminal Theme](https://github.com/Sako404/sako-terminal-theme)**:
a three-line Fish + Starship prompt with the SAKO colours for Konsole,
Kitty, Alacritty and WezTerm, on CachyOS, Arch, Debian, Ubuntu and Fedora.
It owns the terminal palette; SAKO OS Theme reads it and drives its
installer, and never copies it.

## Licence and credits

Copyright © 2026 Marcin Sakowski ([Sako404](https://github.com/Sako404)).

- Code: GNU Affero General Public License v3.0 or later ([LICENSE](LICENSE)).
- Wallpapers and other artwork: CC BY-SA 4.0.
- The SAKO logo, symbol, wordmark and app icon, and images that show
  them (the banner and most screenshots): [LicenseRef-SAKO-Brand](LICENSES/LicenseRef-SAKO-Brand.txt),
  free to redistribute with the software; forks replace them. Screenshots
  also show KDE Plasma and CachyOS interface elements, which keep their
  own licences and marks.
- Per file: [assets/LICENSES.toml](assets/LICENSES.toml),
  [docs/LICENSING.md](docs/LICENSING.md). The wordmark uses Noto Sans
  outlines (SIL OFL 1.1).

The names are not registered trade marks; how to use them and the
non-affiliation notice: [TRADEMARKS.md](TRADEMARKS.md).

This repository starts at version 1.0.0; the earlier development history
is kept privately.
