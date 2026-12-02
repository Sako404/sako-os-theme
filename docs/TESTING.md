# Testing

```sh
tests/run.sh
```

runs every automated test. None of them touches your desktop, your boot
or your home folder:

| Suite | What it covers | Isolation |
|---|---|---|
| `test_unit.py` | tokens, manifests, rendering, path rules, asset licence register, release consistency (versions, documents referenced by the program) | pure Python |
| `test_integration.py` | install, verify, restore, uninstall, recover, interrupted runs | temporary `HOME` and all `XDG_*`, fake Plasma tools first on `PATH`, dead D-Bus |
| `test_cli_contract.py` | the `--json` contract used by the GUI; plan fingerprints; SAKO Terminal Theme adapter and its contract v1 driver (fake implementation; the real release when `SAKO_TEST_TERMINAL_THEME` points at an unpacked copy) | same |
| `test_gui.py` | SAKO Theme Manager with a fake runner: plan → confirm → apply, restore after preview, keyboard navigation, static rules (no file writes, no engine imports, no sudo); one end-to-end run of the real CLI | offscreen Qt (skipped without PySide6/Kirigami) |
| `test_plymouth.py` | boot screen helper: supported configurations, preflight blocks, apply/restore of every image, crash at every step | sandbox root with fake `mkinitcpio`, `lsinitcpio`, … |
| `test_login.py` | login screen helper | sandbox root, real `kwriteconfig6` on sandbox files |
| `test_logout.py` | logout screen launcher and D-Bus service, engine install/restore, offscreen layout | sandbox, no session bus |
| `test_trust.py` | root may run only root-owned code | fake file metadata; nothing runs as root |
| `test_real_tools.py` | real `plasma-apply-colorscheme`, `plasma-apply-cursortheme`, `kwriteconfig6`, `kreadconfig6` | full sandbox, no display; asserts your real configuration is unchanged |

`sako-theme contrast` checks the WCAG contrast contract of the palette.

Continuous integration (`.github/workflows/ci.yml`) runs the suites,
ShellCheck, the contrast and licence checks, the public-tree check and a
package build in an Arch Linux container.

Virtual-machine tests (real KDE sessions, boot screen on real boot
loaders, upgrades) are run before every release; see
[COMPATIBILITY.md](COMPATIBILITY.md).
