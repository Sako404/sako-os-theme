# Troubleshooting

Start with the read-only diagnostics; they change nothing:

```sh
sako-theme doctor        # checks with hints (also: Diagnostics in the app)
sako-theme status        # installed components and what changed since
sako-theme audit         # current KDE appearance and what SAKO set
```

## Install or plan

| Symptom | Cause and fix |
|---|---|
| `blocked: …` in a plan | The plan names the reason (missing tool, unsupported KDE version, missing font). Nothing was changed. Fix the reason and plan again. |
| `The plan changed since it was confirmed` (exit 5) | Something changed between review and apply (you edited a setting, another program changed it). Nothing was changed; review the new plan. |
| `another sako-theme run is in progress` | One change at a time. Wait for the other run (app or terminal) to finish. If none is running, `sako-theme status` shows whether a transaction was interrupted. |
| `interrupted transaction …: run 'sako-theme recover'` | A run was stopped (power loss, kill). `sako-theme recover` (app: **Recover**) puts its changes back; new changes are refused until then. |
| `failed-restored` after install | The engine's own check failed and the previous state was restored. The message says which value did not match; `sako-theme doctor` helps. Report it with the diagnostics report. |
| `fonts` blocked | None of the listed monospace fonts is installed. Install one yourself (e.g. `ttf-jetbrains-mono`) and plan again. |
| `logout` blocked | KDE's logout screen is missing, has a version SAKO has not tested, or another per-user override exists; the blocker says which. See [recovery/LOGOUT.md](recovery/LOGOUT.md). |
| First preview is slow | An unpacked source archive renders the 5K wallpapers once (ImageMagick); the packages ship them prebuilt. |

## After install

| Symptom | Cause and fix |
|---|---|
| Colours look tinted | A custom accent colour was set after install. `sako-theme status` shows it as a change; re-install `colors` or remove the accent colour in System Settings. |
| `status` says *changed since installation* | You or another program changed a value SAKO set. Nothing is wrong; restore keeps your change (it is reported as *skipped*). Re-install the component to apply SAKO's value again. |
| `update available` in `status` | The installed package ships a newer version of that component. `sako-theme plan <id>`, then `sako-theme install <id>`. |
| The logout screen looks like KDE's | SAKO fell back by design (KDE updated its logout screen, or a file is missing). `sako-theme doctor` says which; `journalctl --user -b \| grep sako-logout` too. |
| No logout dialog at all | See "No dialog" in [recovery/LOGOUT.md](recovery/LOGOUT.md). Shut down from a console with `systemctl poweroff`. |

## Boot and login screen

| Symptom | Where to look |
|---|---|
| Preflight fails `config`, `plymouth-hook` or `splash-param` | Your configuration is not supported or Plymouth is not enabled; SAKO never enables it. [COMPATIBILITY.md](COMPATIBILITY.md), [recovery/PLYMOUTH.md](recovery/PLYMOUTH.md). |
| Preflight fails `fallback-boot` | Boot your second kernel once from the boot menu, then run preflight again. |
| `refusing to run as root` | System commands run as root only from the installed package. Use `/usr/bin/sako-theme`, not a copy in your home folder. |
| Black screen while booting | [recovery/PLYMOUTH.md](recovery/PLYMOUTH.md), "Recovery ladder". |
| Login screen does not start | [recovery/LOGIN.md](recovery/LOGIN.md). |

## SAKO Terminal Theme

| Symptom | Cause and fix |
|---|---|
| "not found" | Install it from its release (see [USER_GUIDE.md](USER_GUIDE.md#sako-terminal-theme)), or set its folder in `~/.config/sako-os-theme/local.toml`. |
| Only status and check, no install button | It is older than 1.1.0, its scripts were changed by another user, or its contract is not supported; the page and `sako-theme terminal` show the reason. |
| Plan `blocked` | Fish or Starship is missing. Install them with your package manager; its installer never installs programs when driven from here. |

## Reporting a problem

Copy the report from *Diagnostics* (it replaces your home folder path with
`~`) or attach `sako-theme doctor --json`. Remove anything you consider
private before sharing. Security problems: see [SECURITY.md](../SECURITY.md).
