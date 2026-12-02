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

## Workflow

Development happens in this repository. Bugs and proposals: GitHub
Issues; security problems: privately, see [SECURITY.md](SECURITY.md).

1. Open or pick an issue; create a branch from `main`.
2. Change code, tests and documents together; add a line under
   `## [Unreleased]` in `CHANGELOG.md` for anything a user notices.
3. `tests/run.sh` and `tools/check-licences.py .`.
4. `tools/update-manifest.py` (CI compares `.public-manifest.json` with
   the tracked files), then commit.
5. Open a pull request; CI (`.github/workflows/ci.yml`) must be green
   before merging into `main`. `main` accepts no force-push.

## Releases

1. On a branch: set the version in `engine/sako_theme/__init__.py` and
   `packaging/arch/PKGBUILD` (`pkgver`; reset `pkgrel=1`); rename
   `## [Unreleased]` to `## [X.Y.Z] — YYYY-MM-DD` in `CHANGELOG.md`
   (a test checks that the three agree); bump the version of every
   component whose manifest or files changed; `tools/update-manifest.py`.
2. Pull request, green CI, merge.
3. On `main`: `tools/make-dist.sh` (twice: the SHA-256 must not change),
   `cd dist && makepkg`, `tools/check-package.sh dist/*.pkg.tar.zst`,
   `sha256sum sako-os-theme-X.Y.Z.tar.gz *.pkg.tar.zst > SHA256SUMS`.
   The CI run of `main` builds the same archive; compare its checksum.
4. Tag `vX.Y.Z` on the merged commit, push the tag, wait for its CI, then
   create the GitHub Release with the archive, both packages and
   `SHA256SUMS`, notes from the changelog entry.

## Pull requests

- Small, focused changes with tests; `tests/run.sh` must pass.
- Python: standard library only in `engine/`; Python 3.11 or newer.
- New files need an SPDX licence header.
- By contributing you agree that your contribution is licensed under the
  project's licences (AGPL-3.0-or-later for code, CC BY-SA 4.0 for
  artwork).
