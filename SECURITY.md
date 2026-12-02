# Security

## Reporting a vulnerability

Please report security problems privately through GitHub's
**Report a vulnerability** button on the repository's *Security* tab
(private vulnerability reporting). Do not open a public issue for them.
Include the version (`sako-theme --version`), what you ran and what
happened. You should get an answer within two weeks.

Supported versions: the latest release.

## What needs root, and how it is protected

Only the system components run as root, and only when you start them with
`sudo sako-theme system plymouth|login …`. The desktop components, the
logout screen, SAKO Terminal Theme and SAKO Theme Manager never need root;
the app never runs `sudo`.

- **Code origin.** As root, `sako-theme` refuses to run unless every file
  of its engine, its launcher and the system components, and every
  directory above them, is owned by root, not writable by group or
  others, and not a symlink — what the installed package under `/usr`
  provides. A copy in a home folder is refused.
- **`--development-checkout`** is for the maintainer's own machine and
  test VMs. It accepts files owned by root or by the account that ran
  `sudo`, never by a third account, never group- or world-writable files
  or symlinks, and it is refused for an installed copy. It does not make
  user-writable code trustworthy: whoever can write to that folder can run
  code as root through it. It is not an installation method. `git` is
  never run as root (repository settings can execute commands).
- **Fixed tools.** System helpers call a fixed list of programs by
  absolute path with validated arguments; there is no free-form command in
  any manifest. `plymouth-set-default-theme -R`, `mkinitcpio -P` and
  `--allpresets` are refused.
- **Preflight before change.** Unsupported configurations are blocked
  before anything is written. The boot loader, EFI entries, BootOrder,
  Windows Boot Manager and the kernel command line are never changed.
- **Backups.** Every system change is a transaction under
  `/var/backups/sako-os-theme` (root only), written before the first
  change; restore is safe to repeat after an interruption.

## Other boundaries

- No network access, no telemetry, no background services, no automatic
  updates. Updates come from your package manager.
- SAKO Terminal Theme is driven only through its own scripts, called with
  an argument list (no shell), only when its contract file, version and
  file permissions check out; it is never downloaded by this program.
- The GUI calls the CLI with `--json`; it does not write files or import
  the engine (checked by tests).
