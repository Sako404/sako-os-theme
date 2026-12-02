# Contributing

Thank you for helping. Issues and pull requests are welcome on GitHub.

## Ground rules

- **Safety order.** Every change goes detect → plan → confirm → backup →
  apply → verify → restore on failure. Nothing is installed automatically.
- **One engine.** The CLI and the GUI call the same engine; the GUI runs
  the CLI with `--json` and never contains install logic or writes files.
- **Manifests are data.** A component is one `components/<id>/component.toml`.
  New external tools go into `manifest.TOOLS` with an argument validator;
  never add a free-form command field.
- **Single source of truth.** Colours and other design values live in
  `tokens/sako.toml`; every rendered file is generated from it. The
  terminal palette belongs to SAKO Terminal Theme and is never copied here.
- **System components** (boot, login) need their own preflight, transaction
  and recovery guide; they never become part of `install --all`. The boot
  loader, EFI and the kernel command line are out of scope.
- **Prefer KDE's own tools** (`plasma-apply-*`, `kwriteconfig6`) over
  editing Plasma files by hand. No Kvantum, no daemons.
- **Artwork** must be original or clearly licensed, listed in
  `assets/LICENSES.toml`, with no third-party brands or characters.
- **No personal data** in documents or screenshots (hostnames, user names
  in paths, private windows).

## Development

```sh
bin/sako-theme detect        # runs from the source folder (writes only to build/)
bin/sako-theme-manager       # GUI (needs pyside6 and kirigami)
tests/run.sh                 # all tests; nothing touches your desktop
tools/check-licences.py      # SPDX headers and the asset register
```

Tests isolate `HOME` and every `XDG_*` variable, put fake Plasma tools
first on `PATH` and point D-Bus at a dead socket. Keep it that way: a test
must never change the real desktop. A new KDE tool interaction needs a
sandboxed real-tool test (`tests/test_real_tools.py`) as well as an
isolated one.

Changing a `--json` field means updating
`docs/architecture/JSON_CONTRACT.md` and the golden keys in
`tests/test_cli_contract.py`; removing or renaming one bumps
`report.JSON_CONTRACT`.

## Pull requests

- Small, focused changes with tests; `tests/run.sh` must pass.
- Python: standard library only in `engine/`; Python 3.11 or newer.
- New files need an SPDX licence header.
- By contributing you agree that your contribution is licensed under the
  project's licences (AGPL-3.0-or-later for code, CC BY-SA 4.0 for
  artwork).
