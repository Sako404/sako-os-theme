# Backups, restore and recovery

Every change SAKO OS Theme makes is a transaction with its own backup,
recorded **before** the first change. Nothing is changed without a plan
you have seen and confirmed.

| Level | Components | Where backups are | Restore with |
|---|---|---|---|
| A – your desktop | `colors`, `wallpapers`, `lockscreen`, `splash`, `cursor`, `fonts` | `~/.local/state/sako-os-theme/transactions/<id>/` | *Backups* in SAKO Theme Manager, or `sako-theme restore <id>` |
| B – integrations | `logout` | same as A | same as A; see [LOGOUT.md](LOGOUT.md) |
| B – SAKO Terminal Theme | a separate project | its own `~/.local/state/sako-terminal-theme/backups/<id>/` | its page in SAKO Theme Manager (1.1.0 and newer), or its `scripts/restore.sh` |
| C – system | `plymouth`, `login` | `/var/backups/sako-os-theme/<helper>-<id>/` (root only) | `sudo sako-theme system plymouth restore`, `sudo sako-theme system login restore`; see [PLYMOUTH.md](PLYMOUTH.md), [LOGIN.md](LOGIN.md) |

The desktop, the terminal theme and each system component are separate
transactions. There is no combined rollback: each is restored on its own.

## Desktop components (levels A and B)

```sh
sako-theme backups                          # transactions, newest last
sako-theme restore <id> --dry-run           # what would be put back; changes nothing
sako-theme restore <id>                     # put it back
sako-theme restore <id> --component colors  # only one component of it
sako-theme uninstall colors wallpapers      # undo every transaction that touched them
sako-theme recover                          # finish a transaction that was interrupted
```

How restore works:

- It works on single keys, not whole files: a value is put back only if
  it still holds what SAKO set. A setting you changed yourself after the
  install is kept and reported as *skipped* (`--force` overrides that; the
  GUI never uses it).
- Files SAKO added are removed only if they are unchanged since install.
- Whole-file safety copies of every configuration file are kept in the
  transaction for manual recovery; they are never restored automatically.

If an install fails its own verification, the engine restores the
previous state by itself before it reports the error. If the computer
loses power in the middle, the transaction is marked *interrupted*: the
GUI shows **Recover**, the CLI `sako-theme recover`, and no new change is
accepted until that has run.

## If the desktop does not start

The desktop components only change appearance settings; a broken one
falls back to KDE's defaults. From a text console (`Ctrl+Alt+F3`) as the
same user:

```sh
sako-theme recover
sako-theme status                    # lists the installed components
sako-theme uninstall <those ids>     # e.g. sako-theme uninstall colors splash
```

then log in again. `uninstall` accepts only installed components.

## Before removing the package

Restore first, then remove:

```sh
sako-theme status                           # which components are installed
sako-theme uninstall <those ids>
sudo sako-theme system plymouth restore     # only if you applied it
sudo sako-theme system login restore        # only if you applied it
sudo pacman -R sako-theme-manager sako-os-theme
```

What stays afterwards: your transaction records in
`~/.local/state/sako-os-theme` and `/var/backups/sako-os-theme`, and the
build cache in `~/.cache/sako-os-theme`. Delete them by hand once you no
longer need them.
