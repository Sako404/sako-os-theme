# Login screen (Plasma Login Manager): risks and recovery

Component `login` (system scope). Helper: `sako-theme system login …`
(`engine/sako_theme/login.py`). Checked against plasma-login-manager 6.8.3.
It is never part of `sako-theme install --all` or of the GUI's "select
all". Apply is blocked unless Plasma Login Manager (`plasmalogin.service`)
is the active display manager; SDDM, GDM and others are not supported.

## What it changes

Exactly what KDE's *System Settings → Login Screen* does through its own
privileged helper (file list checked against `kcm_plasmalogin.so` and
`kcmplasmalogin_authhelper` of 6.8.3, 2026-11-17):

| Where | What |
|---|---|
| `/etc/plasmalogin.conf` | `[Greeter][Wallpaper][org.kde.image][General] Image` = the SAKO wallpaper copy; `PreviewImage` removed |
| `<greeter home>/wallpapers/SAKO-OS` | copy of the user's SAKO wallpaper package (owner `plasmalogin`) |
| `<greeter home>/.config/` | `kdeglobals`, `plasmarc`, `plasma-localerc`, `kcminputrc`, `kwinoutputconfig.json`, `kxkbrc`, `fontconfig/fonts.conf` copied from the user ("Apply Plasma Settings": colours, fonts, cursor, locale, keyboard, displays) |
| `<greeter home>/.cache` | cleared (KDE does the same) |

`<greeter home>` is the home of the `plasmalogin` account (`/var/lib/plasmalogin`).
Not changed: the greeter's QML, PAM, the display-manager service, autologin,
the bootloader, the initramfs.

## Commands

```sh
sako-theme system login plan            # read-only; as a normal user the greeter files are not readable
sudo sako-theme system login plan       # full plan
sudo sako-theme system login apply      # asks once; backs up first
sudo sako-theme system login verify
sudo sako-theme system login restore    # interrupted first, else the latest applied
sudo sako-theme system login status     # transactions
```

Prerequisite: the user-level `wallpapers` component (and usually `colors`)
is installed; the greeter receives a copy of the user's current settings,
so whatever colour scheme the user has is what the greeter shows.

## Backups and restore

Each apply is a transaction `/var/backups/sako-os-theme/login-<date>-<time>/`
(root only): previous values of the two keys, a copy of each replaced file
and of `plasmalogin.conf`, and the hash of everything it writes, all recorded
before the first change.

Restore:
- puts a key back only if it still holds the SAKO value;
- puts a file back (or removes it if it did not exist) only if it is still
  exactly what SAKO wrote; anything changed later is left and reported;
- after an interruption (power loss, kill) converges from any point; a new
  apply is blocked until that restore has run;
- does not restore the greeter cache (KDE rebuilds it).

## If the login screen does not come up

The greeter falls back to its defaults if a synced file is unusable. If it
does not start at all:

1. Switch to a text console: `Ctrl+Alt+F3`, log in.
2. `sudo sako-theme system login restore`.
3. Manual fallback: `sudo cp /var/backups/sako-os-theme/login-<id>/plasmalogin.conf /etc/plasmalogin.conf`
   and remove `/var/lib/plasmalogin/.config/*` (the greeter then uses KDE defaults).
4. `sudo systemctl restart plasmalogin` or reboot.

## Known limits

- Synced files are a snapshot: later changes to the user's own settings
  reach the greeter only on the next apply (`verify` lists them as notes).
- With several users, the greeter gets the settings of whoever ran apply.
- An update of plasma-login-manager could change the file list; the helper
  must be re-checked against the new version (same method as above).

## Removing SAKO OS Theme

Run `sudo sako-theme system login restore` before `pacman -R`. Without the
package, the manual fallback above (step 3) restores KDE's defaults.
