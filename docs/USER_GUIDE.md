# User guide

How to use SAKO Theme Manager and the `sako-theme` command line. For
installing the packages see [INSTALL.md](INSTALL.md); for what each
component changes see [COMPONENTS.md](COMPONENTS.md).

## How changes are made

Both the app and the CLI follow the same order for every change:

1. **Plan** – lists every file, setting and command that would change.
   Nothing is changed yet.
2. **Confirm** – you approve exactly that plan. The plan has a fingerprint;
   if anything on the system changes between the plan and the apply, the
   change is refused and a new plan is shown.
3. **Backup** – the current values and files are recorded in a
   transaction before the first change.
4. **Apply and verify** – the engine applies the plan and checks the
   effective KDE values afterwards.
5. **Automatic restore** – if the check fails, the previous state is put
   back before the error is reported.

Only one change runs at a time (also across the app and the CLI).

## SAKO Theme Manager

Start it from the application menu (Settings → SAKO Theme Manager) or with
`sako-theme-manager`. Opening it changes nothing.

| Page | What it does |
|---|---|
| Overview | state of the desktop theme and the terminal theme; the next sensible step; installation modes: *Complete SAKO experience*, *Desktop theme only*, *Terminal theme only*, *Custom* |
| Desktop Theme | the components with their state; select, **Review** (the plan), **Apply**; preview of each component; uninstall of selected components |
| Terminal Theme | SAKO Terminal Theme: state, preview, its check; with version 1.1.0 or newer also install, restore and uninstall (see below) |
| Backups | every desktop transaction; **Restore** shows what would be put back first |
| Diagnostics | the same checks as `sako-theme doctor`; copy a report without your home folder path |
| About | versions, licences, where the program, its cache and this documentation are |

The system components (boot screen, login screen) are listed with their
state and the exact commands; the app never runs `sudo`.

## Command line

```sh
sako-theme list                      # components and their level
sako-theme preview <id>              # what it looks like (renders into the cache only)
sako-theme plan <ids> | --all        # the plan; changes nothing
sako-theme install <ids> | --all     # plan, confirm, backup, apply, verify
sako-theme status                    # installed components, changes since, updates available
sako-theme validate                  # verify installed components
sako-theme backups                   # transactions
sako-theme restore <tx> [--dry-run] [--component <id>]
sako-theme uninstall <ids> [--dry-run]
sako-theme recover                   # finish an interrupted transaction
sako-theme doctor                    # diagnostics
sako-theme audit                     # current KDE appearance and what SAKO set
sako-theme detect                    # platform report
sako-theme about                     # versions, licence, paths
sako-theme terminal …                # SAKO Terminal Theme (below)
sako-theme system plymouth|login …   # system components (sudo; read their recovery guides)
```

Every command accepts `--json` (one JSON document on standard output; see
[architecture/JSON_CONTRACT.md](architecture/JSON_CONTRACT.md)). Exit
codes: 0 done, 1 error, 2 failed and restored, 3 nothing to do, 4 blocked,
5 plan changed since it was shown.

`--all` means the level A desktop components. The logout screen is
installed only when named (`sako-theme install logout`).

## SAKO Terminal Theme

A separate project with its own installer, backups and restore
(<https://github.com/Sako404/sako-terminal-theme>). SAKO OS Theme never
copies or re-implements it.

**Where it is found** (no network, no source code needed): the folder its
own install record names (the release folder you installed it from), a
package in `/usr/share/sako-terminal-theme`, or a path you set in
`~/.config/sako-os-theme/local.toml`:

```toml
[terminal_theme]
path = "/home/you/Downloads/sako-terminal-theme-1.1.0"
```

**Not installed:** the Terminal Theme page explains how to get it safely:
download a release archive and `SHA256SUMS` from its release page, check
it with `sha256sum -c`, unpack it and run its `./install.sh` in a
terminal. The app never downloads or runs it for you.

**Version 1.1.0 and newer** (its contract v1): choose the terminals
(Konsole, Kitty, Alacritty, WezTerm, or the prompt only), **Show what it
would change**, then **Install…**. Its installer backs up every file,
checks the result and restores on failure itself; it never installs
programs from here, so Fish and Starship must be installed first. Restore
and uninstall show what they would change before you confirm. From the
command line:

```sh
sako-theme terminal                          # status
sako-theme terminal plan --terminal konsole  # its plan; changes nothing
sako-theme terminal install --terminal konsole   # shows the plan, asks, installs
sako-theme terminal backups
sako-theme terminal restore <id> [--dry-run]
sako-theme terminal uninstall [--dry-run]
sako-theme terminal verify                   # its own read-only check
```

**Version 1.0.0:** status, preview and its check only; install, restore
and uninstall with its own scripts in a terminal (the page shows the
commands).

## System components

The boot screen (`plymouth`) and the login screen (`login`) change system
files. They are separate privileged steps with a preflight, their own
transaction under `/var/backups/sako-os-theme` and their own recovery
guide. Read the guide before the first apply:

- [recovery/PLYMOUTH.md](recovery/PLYMOUTH.md) — boot and shutdown screen
- [recovery/LOGIN.md](recovery/LOGIN.md) — Plasma Login Manager greeter

```sh
sako-theme build plymouth && sudo sako-theme system plymouth preflight
sudo sako-theme system plymouth apply
sudo sako-theme system login plan && sudo sako-theme system login apply
```

## Known limitations

- **Logout screen and the keyboard:** KDE's logout screen puts the focus
  on *Shut Down* and takes the keyboard. If it opens while you type,
  Enter or Space really shuts down. This is KDE's behaviour with or
  without SAKO.
- **Logout screen does not appear** in rare cases when KDE's
  `plasma-shutdown` service is already running (a session end in progress
  or an idle instance); see [recovery/LOGOUT.md](recovery/LOGOUT.md). Not
  specific to SAKO.
- **Logout screen after a KDE update:** if KDE changed its logout screen,
  SAKO falls back to KDE's look until a release has tested the new version.
- **Boot screen after kernel updates:** every rebuilt image, including the
  fallback kernel's, shows SAKO. `restore` covers all of them. Do not rely
  on the fallback kernel showing the previous theme.
- **Boot screen support:** only CachyOS with GRUB + mkinitcpio or Limine +
  limine-mkinitcpio, with Plymouth already enabled; everything else is
  blocked before any change.
- **Login screen:** Plasma Login Manager only; it receives a copy of your
  settings at the time of apply, so later changes reach it only on the
  next apply.
- **SAKO Terminal Theme after its uninstall:** its backups can be restored
  from here as long as the release folder you installed it from still
  exists; if you deleted it, unpack the release again and point
  `local.toml` at it.
- **Not a full Plasma style or icon set:** Breeze with the SAKO colours.
- **Translations:** English only.
