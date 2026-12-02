# Logout screen: how it works, failure modes, recovery

Component `logout` (user scope, explicit-only: never part of `--all` or of
"select all" in the GUI; install it by name). Covers KDE's logout, restart
and shutdown confirmation. Tested in virtual machines with Plasma 6.8.2 and
6.8.3, two monitors at different scales.

**Do not open the screen while you are typing in a terminal.** KDE puts
the keyboard focus on "Shut Down" and the greeter takes the keyboard:
Enter or Space then really shuts down (KDE's behaviour, with or without
SAKO). To look at it, open it with a delay, move the focus away first and
close it with Escape or the mouse:

    sleep 5; busctl --user call org.kde.LogoutPrompt /LogoutPrompt org.kde.LogoutPrompt promptAll

Never introspect or call `org.kde.Shutdown` for diagnosis: D-Bus
activation starts `plasma-shutdown`.

## What it installs

| Path (per user, no root) | What |
|---|---|
| `~/.local/share/plasma/shells/org.sako.os.logout/` | Plasma/Shell package used **only** by the logout greeter: `metadata.json` (fallback `org.kde.plasma.desktop`), `contents/logout/Logout.qml` + logo, `sako-launch.sh` |
| `~/.local/share/dbus-1/services/org.kde.LogoutPrompt.service` | per-user override of KDE's `/usr/share/dbus-1/services/org.kde.LogoutPrompt.service` |

After copying, the engine asks the session bus once to re-read its service
files (`dbus-send … org.freedesktop.DBus.ReloadConfig`, the only D-Bus call
a manifest can express). Without it the new file would count only from the
next login when `~/.local/share/dbus-1/services` did not exist before. No
KDE setting is written: `plasmashellrc`,
`plasma-org.kde.plasma.desktop-appletsrc`, `kdeglobals` and `ksmserverrc`
stay byte-identical (VM check).

## How it works

    ksmserver ──D-Bus──▶ org.kde.LogoutPrompt (session bus activation)
        per-user service file wins over /usr/share (dbus-broker: "Ignoring duplicate name")
        Exec=/bin/sh -c '… exec sh sako-launch.sh … else exec /usr/lib/ksmserver-logout-greeter'
    sako-launch.sh
        greeter = Exec line of KDE's own service file
        if package complete AND KDE logout QML fingerprint is a tested one:
            PLASMA_DEFAULT_SHELL=org.sako.os.logout   (greeter process only)
        exec greeter
    ksmserver-logout-greeter (KDE, unchanged)
        loads contents/logout/Logout.qml of that shell package
    SAKO Logout.qml = KDE's own Logout.qml as base type
        + opaque brand.background, logo, accent line, slogan underneath

Everything interactive is KDE's: buttons, keyboard navigation, Escape,
click outside to cancel, the 30 s countdown, "other users logged in",
firmware/boot-loader notes, software-update variants and every action.
KDE shows its controls on the monitor under the pointer and moves them when
the pointer moves; SAKO paints background and logo on every monitor.

The greeter reads `PLASMA_DEFAULT_SHELL` only when `plasmashellrc [Shell]
ShellPackage` is unset. That key is never changed: plasmashell reads it too
and names its panel/desktop layout file after it.

## Failure modes (tested in a VM)

Each row was triggered on purpose. "KDE look" = KDE's own screen, fully
working.

| Case | Result |
|---|---|
| SAKO `Logout.qml` has an error | greeter logs it, "Trying default theme": KDE look |
| SAKO `Logout.qml` missing | launcher: "SAKO package incomplete": KDE look |
| SAKO package folder missing, service file kept | Exec fallback: "launcher missing": KDE look |
| service file missing (package kept) | bus notices the removal by itself: KDE's service, KDE look |
| KDE's logout QML changed (KDE update not yet tested) | launcher: "… not tested with SAKO": KDE look; `doctor` warns; `plan`/`install` blocked |
| KDE's greeter binary missing | no dialog, **same as without SAKO** (unit fails either way); `doctor` fails `logout:greeter` |
| greeter pointed at a package that does not exist | no dialog and later prompts are ignored ("already showing"). The launcher prevents it (checks before setting the variable); only reachable by hand. Fix: "Greeter hangs" below |
| `sha256sum` unavailable | launcher: "cannot fingerprint": KDE look |
| KDE update 6.8.2 → 6.8.3 (real packages, reboot) | fingerprint unchanged, SAKO look, nothing to do |

The launcher writes one line per prompt to the user journal:
`journalctl --user -b | grep sako-logout`.

## Install, check, undo

    sako-theme plan logout          # read-only; blockers explain themselves
    sako-theme install logout       # plan, confirm, backup, apply, reload, verify
    sako-theme status               # drift = files changed or missing
    sako-theme doctor               # logout:greeter / logout:kde / logout:service
    sako-theme uninstall logout     # back to KDE's own screen, effective immediately

`install` is refused (blocker) when KDE's greeter or its service file is
missing, when KDE's logout QML is not a tested version, when `ShellPackage`
is set, or when another per-user override of the service exists.

## Recovery without a working desktop (text console)

Ctrl+Alt+F3, log in as the same user. Any one of these is enough:

    sako-theme uninstall logout

or by hand (fish or bash):

    rm -f ~/.local/share/dbus-1/services/org.kde.LogoutPrompt.service
    rm -rf ~/.local/share/plasma/shells/org.sako.os.logout
    busctl --user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig

The last line is optional (the bus notices the removal by itself); it is
harmless. Afterwards `sako-theme uninstall logout` reconciles the
engine's record ("not installed", validate clean). Shutting down from
the console never needs the greeter: `systemctl poweroff` / `systemctl reboot`.

### Greeter hangs (no dialog, prompts ignored)

    systemctl --user stop 'dbus-*org.kde.LogoutPrompt@*'

The next prompt starts a fresh greeter.

### No dialog, journal says "org.kde.Shutdown D-Bus service is already registered"

KDE's greeter quits when `plasma-shutdown` is already running (a session
end is in progress, or an idle instance was started by D-Bus activation).
Not SAKO-specific. Check without activating anything:

    busctl --user list | grep org.kde.Shutdown
    systemctl --user list-units --all 'dbus-*org.kde.Shutdown@*'

Only if no logout/shutdown is in progress and the process is idle (no CPU
time, nothing in `journalctl --user -b | grep -i shutdown` after its
start), stop that one unit by its exact name, e.g.
`systemctl --user stop 'dbus-:1.2-org.kde.Shutdown@1.service'`.

### Leftover after a repair re-install

If `install logout` was run over a damaged copy (e.g. to repair drift), the
engine keeps the damaged copy as that transaction's "before" state, and
`uninstall` leaves the package folder in place (it never deletes content
SAKO did not produce). The folder is inert once the service file is gone.
Remove it with `sako-theme restore <first tx> --component logout --force`
(`--dry-run` first) or by hand as above.

## After a KDE update

Nothing breaks: if KDE changed its logout QML, the launcher falls back to
KDE's look by itself and `doctor` says so. To enable SAKO for the new
version (developer, VM first):

1. `python3 -c 'import sys; sys.path.insert(0,"engine"); from sako_theme import logout; print(logout.fingerprint())'`
   on the updated system (or the VM).
2. Read the diff of KDE's `Logout.qml` / `LogoutControls.qml`: the SAKO
   QML relies on `Logout.qml` being the root with its existing signals and
   on the avatar box ending at the vertical centre, `gridUnit * 9` high.
3. Run `tools/preview_logout.py OUT` (must pass) and the VM checklist below.
4. Only then add the line `<fingerprint> plasma-desktop <version> (VM <date>)`
   to `tested=` in `components/logout/sako-launch.sh.in`, rebuild, re-install.

## VM checklist (repeat for a new KDE version)

A throwaway VM with two outputs set with `kscreen-doctor` to different
scales (for example 1.2 and 1.0). Trigger with
`busctl --user call org.kde.LogoutPrompt /LogoutPrompt org.kde.LogoutPrompt promptAll`
(`promptShutDown`, `promptReboot` for the countdown).

1. Install via the engine; prompt without re-login: SAKO on both monitors.
2. Pointer moves between monitors: KDE's controls follow.
3. Keyboard: arrows move focus, Enter on Cancel closes; Escape closes;
   click on the background closes.
4. `promptShutDown`: countdown text; Escape before it ends.
5. `promptReboot`, let the countdown expire: the machine restarts.
6. After a fresh boot: SAKO without any reload.
7. Click Log Out: the session ends.
8. Failure rows of the table above.
9. `plasmashellrc`, appletsrc, `kdeglobals`, `ksmserverrc` unchanged;
   plasmashell's environment has no `PLASMA_DEFAULT_SHELL`.
10. `uninstall`: KDE's screen at the next prompt, both paths gone.
