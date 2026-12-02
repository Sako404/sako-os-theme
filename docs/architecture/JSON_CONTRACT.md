# JSON contract (`sako-theme --json`)

The SAKO Theme Manager GUI talks to the engine only through this interface:
it runs `bin/sako-theme --json <command> …`, reads one JSON document from
stdout and the exit code. Contract version: **1** (`about.json_contract`).

Rules:

- Adding a field is compatible. Removing or renaming one, or changing its
  meaning, bumps the contract version. The golden key sets live in
  `tests/test_cli_contract.py`.
- Every failure is `{"error": "<message>"}` with exit code 1, including usage
  errors raised by a command (missing component names, `install` without
  `--yes`). argparse errors (unknown command or flag) are not JSON; the GUI
  only sends arguments it was built for.
- Nothing is interactive in `--json` mode. `install` refuses without `--yes`.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | error (`{"error": …}`), drift (`validate`), failed checks (`doctor`), restore errors |
| 2 | install failed and was restored automatically (`failed-restored`, `failed-restore-incomplete`) |
| 3 | nothing to do (`plan`, `install`) |
| 4 | blocked: missing tool, unsupported, system component (`plan`, `install`) |
| 5 | `install --expect-plan`: the plan changed since it was shown; nothing was changed |

## Read-only commands

| Command | Result |
|---|---|
| `about` | `name, project, slogan, version, tokens_version, json_contract, license, copyright, homepage, homepage_published, python, components{id: version}, mode: development\|installed, data_dir, build_dir, docs_dir, terminal_repository, assets[{path, licence, status}]` (`mode` etc.: see [PACKAGING.md](PACKAGING.md)) |
| `list` | `[{id, name, scope, version, depends_on, description, optional, explicit}]` (`explicit`: installed only when named, never by `--all`) |
| `status` | `{components{id: {name, installed, available_version?, tx?, version?, update_available?, drift?[] , scope?, see?}}, interrupted[], busy}`; `busy` = another run holds the lock; `update_available` = the package ships a newer version of an installed component |
| `validate` | `{ok, drift{id: [problem]}}` |
| `backups` | `[{id, components[], status, created, updated, restored_components?, error?}]` |
| `detect` | platform report (session, Plasma, tools, bootloader, display manager, …) |
| `audit` | `{settings[{area, file, group[], key, value, sako[component]}], desktop_wallpapers[{desktop, plugin, image, sako}], boot_splash, display_manager, session_type}` |
| `doctor` | `{ok, overall: ok\|warn\|fail, checks[{id, level: ok\|warn\|fail\|info, detail, hint}]}` |
| `preview <id>` | `{id, name, description, scope, notes[], images[{path, label}], qml[path], swatches[{scheme, colors[{role, hex}]}], settings[{key, value}], actions[], dependency_images{id: images[]}, build_dir}` (builds into `build_dir`; the GUI shows only files inside it) |
| `plan <ids…>\|--all` | `{components[], steps[{component, kind: asset\|setting\|action, target, current, desired}], up_to_date[], blockers[], warnings[], needs_root, fingerprint}` |
| `restore <tx> --dry-run [--component id]` | same shape as `restore`, `dry_run: true`, plus `components[]`; changes nothing |
| `uninstall <ids…> --dry-run` | `{dry_run: true, transactions[{tx, components[]}]}` newest first |
| `terminal [status]` | SAKO Terminal Theme (separate project), read-only: `{project, repository, contract, contract_supported, checkout{path, found_by: local.toml\|install-record\|previous-install\|package, version, kind: git\|package\|folder}\|null, problems[], driver{ready, reason}, contract_status{version, busy, installed}\|null, terminals[], installed, installed_version, installed_date, update_available, compatible, compatibility, programs{fish, starship}, managed[{kind, path, state}], backups[{id, date, reason, version, files}], brand[{token, terminal_key, os, terminal, match}], palette[{key, hex}], local_overrides[], screenshot, capabilities{name: {available, how}}, commands{name: command}}`; always exit 0. See [TERMINAL_INTEGRATION.md](TERMINAL_INTEGRATION.md) |
| `terminal verify` | runs the terminal theme's own read-only `scripts/doctor.sh` (`--json` when its contract v1 is usable, then also `checks[]`): `{ok, exit_code, output, error}`; exit 0 if `ok`, else 1 |
| `terminal plan (--terminal T…\|--core-only)` | its `install.sh --json --dry-run`, wrapped (below) |
| `terminal backups` | its `scripts/restore.sh --json --list`, wrapped |
| `terminal restore <id> --dry-run`, `terminal uninstall --dry-run` | its previews, wrapped; change nothing |
| `system plymouth status` | see `docs/recovery/PLYMOUTH.md`; parts need root and read `"unreadable (run with sudo)"` |

## Changing commands

| Command | Result |
|---|---|
| `install <ids…>\|--all --yes [--expect-plan FP]` | `{status: installed\|nothing-to-do\|blocked\|cancelled\|plan-changed\|failed-restored\|failed-restore-incomplete, tx?, plan, log?, error?, restore?}` |
| `restore <tx> [--component id]` | `{tx, restored[], skipped[], errors[], dry_run: false}` |
| `uninstall <ids…>` | `[restore result]`, one per transaction, newest first |
| `recover` | `[restore result]`, one per interrupted transaction |
| `terminal install (--terminal T…\|--core-only) --yes --expect-plan FP` | its `install.sh --json --yes --expect-plan FP`, wrapped |
| `terminal restore <id> --yes` | its `scripts/restore.sh --json --yes <id>`, wrapped |
| `terminal uninstall --yes` | its `uninstall.sh --json --yes`, wrapped |

Wrapped terminal-theme results (contract v1 of SAKO Terminal Theme, its
`docs/integration.md`): `{action, terminal_theme{path, version}, exit_code,
status, result, error, log}`. `result` is its JSON document unchanged (or
null if it did not answer with one), `exit_code` its own exit code, `log`
its human messages. Our exit code: 0, 2, 3, 4 (its "blocked"), 5 as
theirs; anything else, or no valid document, 1. Requests that cannot be
passed on (no usable contract v1, unknown terminal, bad id or fingerprint,
JSON without `--yes`/`--expect-plan`) are `{"error": ...}` with exit 1 and
run nothing.

`--force` exists on `restore`/`uninstall` for the terminal. The GUI does not
offer it: it would overwrite changes the user made after installation.

## How the GUI keeps the safety order

detect → plan → confirm → backup → apply → verify → restore on failure:

1. `status`, `doctor`, `audit` (detect).
2. `plan --json <ids>`; the GUI shows every step and keeps `fingerprint`.
3. The user confirms in the GUI.
4. `install --json --yes --expect-plan <fingerprint> <ids>`: the engine
   re-plans under its lock and refuses (exit 5) if anything changed, then
   backs up, applies, verifies and restores on failure itself.
5. Restore: `restore --dry-run` first, confirm, then `restore`.

The GUI never writes files, never imports the engine's install or restore
code and never runs `sudo`. System components are shown with their status
and the terminal command to run; there is no button for them.

SAKO Terminal Theme follows the same order through its own contract v1
(from its release 1.1.0): `terminal plan` → the user confirms → `terminal
install --yes --expect-plan FP`; restore and uninstall show their preview
first. Without a usable contract (1.0.0, unknown contract, changed scripts)
the GUI only reads its status and shows its own commands to copy.
