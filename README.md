# SAKO OS Theme

**Build • Automate • Solve**

A consistent dark appearance for CachyOS and KDE Plasma 6: colours,
wallpaper, lock screen, splash, cursor and font, an optional logout screen,
boot screen and login screen, managed by one engine behind a command line
(`sako-theme`) and a graphical app (SAKO Theme Manager).

Nothing is installed automatically. Every change is a plan you review
first, backed up before it is applied, checked afterwards and undone by
itself if the check fails. The default installation never changes how your
computer boots.

## Components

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

Plasma style and icons stay Breeze, following the SAKO colours. Details:
[docs/COMPONENTS.md](docs/COMPONENTS.md).

## Install

Download the packages and `SHA256SUMS` from the release page, then:

```sh
sha256sum -c --ignore-missing SHA256SUMS
sudo pacman -U sako-os-theme-*.pkg.tar.zst sako-theme-manager-*.pkg.tar.zst
```

Open **SAKO Theme Manager** from the application menu, or use the CLI:

```sh
sako-theme plan --all       # what would change; changes nothing
sako-theme install --all    # the desktop components, after confirmation
```

Full guide, update and removal: [docs/INSTALL.md](docs/INSTALL.md).

## Documentation

| Document | For |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | installation, update, removal |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | using SAKO Theme Manager and the CLI, known limitations |
| [docs/COMPONENTS.md](docs/COMPONENTS.md) | what each component changes |
| [docs/recovery/README.md](docs/recovery/README.md) | backups, restore, recovery |
| [docs/recovery/PLYMOUTH.md](docs/recovery/PLYMOUTH.md), [LOGIN.md](docs/recovery/LOGIN.md), [LOGOUT.md](docs/recovery/LOGOUT.md) | risks and recovery of the system components and the logout screen |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | common problems |
| [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) | tested systems and support policy |
| [docs/architecture/](docs/architecture/) | engine, JSON contract, packaging, terminal integration |
| [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md) | development and reporting |
| [CHANGELOG.md](CHANGELOG.md) | releases |

## Supported systems

CachyOS with KDE Plasma 6 on Wayland. Other Arch-based systems may work
for the desktop components but are not tested; the boot screen is blocked
on anything not listed in [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Related project

[SAKO Terminal Theme](https://github.com/Sako404/sako-terminal-theme) —
Fish + Starship prompt and terminal colours. It owns the terminal palette;
SAKO OS Theme reads it and drives its installer, never copies it.

## Licence

Copyright © 2026 Marcin Sakowski ([Sako404](https://github.com/Sako404)).

Code: GNU Affero General Public License v3.0 or later ([LICENSE](LICENSE)).
Artwork: wallpapers and other artwork CC BY-SA 4.0; the SAKO logo,
symbol, wordmark and app icon under
[LicenseRef-SAKO-Brand](LICENSES/LicenseRef-SAKO-Brand.txt) (free to
redistribute with the software, forks replace them). Per file:
[assets/LICENSES.toml](assets/LICENSES.toml), [docs/LICENSING.md](docs/LICENSING.md).
The names are not registered trade marks; how to use them and the
non-affiliation notice: [TRADEMARKS.md](TRADEMARKS.md).

## History

Developed privately in November and December 2026. This repository starts
at version 1.0.0; the earlier history is kept privately.
