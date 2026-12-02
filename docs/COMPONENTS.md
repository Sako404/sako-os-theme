# Component reference

Each component is described by one manifest, `components/<id>/component.toml`
(installed: `/usr/share/sako-os-theme/components/`). The manifest lists
every file it installs, every KDE setting it writes and every command it
runs; `sako-theme plan <id>` shows them for your system. `~` is your home
folder; KDE settings are written with KDE's own tools (`kwriteconfig6`,
`plasma-apply-*`).

## Level A – desktop (no root, part of `--all`)

| Id | What you see | What it changes | Restore |
|---|---|---|---|
| `colors` | SAKO colour scheme: dark slate surfaces, cyan focus, deep-blue selection; *SAKO High Contrast* installed alongside | `~/.local/share/color-schemes/SAKO.colors` and `SAKO-HighContrast.colors`; `kdeglobals [General] ColorScheme`; removes a custom `AccentColor` first (Plasma would tint the scheme); applied with `plasma-apply-colorscheme` | previous scheme and accent colour |
| `wallpapers` | SAKO circuit wallpaper on every desktop, sizes 16:10 and 16:9 up to 5K | `~/.local/share/wallpapers/SAKO-OS/`; set on all desktops with `plasma-apply-wallpaperimage` | each desktop's previous wallpaper, only if SAKO's is still set |
| `lockscreen` | the SAKO wallpaper on the Breeze lock screen (needs `wallpapers`) | `kscreenlockerrc [Greeter]` wallpaper plugin and image | previous values |
| `splash` | SAKO KDE splash screen after login | `~/.local/share/plasma/look-and-feel/org.sako.os.desktop/` (no layout script, so choosing it never rearranges panels); `ksplashrc [KSplash] Theme` and `Engine` | previous splash |
| `cursor` *(optional)* | KDE's Breeze cursors (SVG, sharp at fractional scaling) | `plasma-apply-cursortheme breeze_cursors` (also GTK cursor settings) | re-applies the previous cursor theme |
| `fonts` *(optional)* | JetBrains Mono as the fixed-width font (matches SAKO Terminal Theme); the UI font is unchanged | `kdeglobals [General] fixed`; blocked if no listed monospace family is installed (nothing is installed for you) | previous font |

Plasma style, window decoration and icons stay Breeze and follow the SAKO
colours.

## Level B – integrations (no root, only when named)

| Id | What you see | What it changes | Restore |
|---|---|---|---|
| `logout` | SAKO background, logo and slogan behind KDE's logout / restart / shutdown confirmation on every monitor; KDE's buttons, keys, countdown and actions are unchanged | `~/.local/share/plasma/shells/org.sako.os.logout/` (used only by the logout greeter) and a per-user `~/.local/share/dbus-1/services/org.kde.LogoutPrompt.service`; one `ReloadConfig` call to the session bus. No KDE setting | KDE's own service file again, effective at the next prompt |
| SAKO Terminal Theme | Fish + Starship prompt and terminal colours (separate project) | only through its own installer, see [USER_GUIDE.md](USER_GUIDE.md#sako-terminal-theme) | its own backups |

Details and failure modes of the logout screen: [recovery/LOGOUT.md](recovery/LOGOUT.md).

## Level C – system (`sudo`, separate step, never part of `--all`)

| Id | What you see | What it changes | Recovery |
|---|---|---|---|
| `plymouth` | SAKO logo and a thin progress line while booting and shutting down | `/usr/share/plymouth/themes/sako/`, `/etc/plymouth/plymouthd.conf`, the initramfs of the running kernel | [recovery/PLYMOUTH.md](recovery/PLYMOUTH.md) |
| `login` | SAKO wallpaper and your colours, fonts, cursor, keyboard layout and display layout on the Plasma Login Manager greeter | `/etc/plasmalogin.conf` wallpaper keys; a copy of your wallpaper and settings in the greeter's home, as KDE's Login Screen settings do | [recovery/LOGIN.md](recovery/LOGIN.md) |

## Private edition logo

`~/.config/sako-os-theme/local.toml` can point the build at your own logo
(`[logo] svg = "/path/logo.svg"`). It is then used by the splash and
logout screen in your build only; it is never copied into the project.
The boot screen always uses the public SAKO logo.

## Versions

`sako-theme list` shows each component's version; `sako-theme status`
shows which installed component the current package ships in a newer
version. Re-installing a component replaces it after a new plan and backup.
