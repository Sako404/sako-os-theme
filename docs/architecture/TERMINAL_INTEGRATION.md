# SAKO Terminal Theme integration

SAKO Terminal Theme (`Sako404/sako-terminal-theme`) is a separate project
with its own release cycle, installer, backups and restore. SAKO OS Theme and
SAKO Theme Manager show its state next to the desktop components and call
its own tools; they never install, copy or edit its files.

State: read-only adapter since 2026-11-16 (finds a packaged copy, reads
an optional `contract.json`); contract v1 driver since 2026-12-02. Install, plan and restore through the Theme Manager are
**not available** until the terminal theme implements contract v1 below.

## Ownership

| Data | Owner | The other project |
|---|---|---|
| KDE appearance, desktop components, design tokens (`tokens/sako.toml`), OS installer | SAKO OS Theme | — |
| Fish module, Starship config, prompt, autosuggestion colour, terminal ANSI palette and font, emulator integrations (Konsole, Kitty, Alacritty, WezTerm), its install/backup/restore | SAKO Terminal Theme (`config/theme.conf`, `local.conf`) | OS Theme reads, never writes |
| Shared brand values: background `#0B1118`, cyan `#00A6C8`, deep blue `#0D567A`, slate `#94A3B8`, slogan | **canonical: `tokens/sako.toml`** (existing decision in DESIGN_TOKENS.md) | the terminal theme keeps its own copy; `sako-theme doctor` reports any difference |

Purple `#8B5CF6` is OS-only. The terminal theme's other colours (git orange,
ANSI 0–15, terminal background `#141B24`) are its own and are not compared.

No runtime dependency in either direction: the OS theme reads the terminal
theme's files when asked; the terminal theme does not know the OS theme.

## Audit of SAKO Terminal Theme 1.0.0 (2026-11-16)

Read from the local checkout and its state directory. The checkout path is
not assumed: it comes from the terminal theme's own install record
(`~/.local/state/sako-terminal-theme/installed`, key `source`) or, for a
checkout elsewhere, from `~/.config/sako-os-theme/local.toml`:

```toml
[terminal_theme]
path = "/path/to/sako-terminal-theme"
```

| Area | What 1.0.0 has |
|---|---|
| Install | `install.sh` (bash ≥ 4.4): plan → one confirmation → deps → validate → backup → apply → verify in a fresh fish → auto-restore on failure. Options `--dry-run`, `--yes`, `--core-only`, `--terminal NAME` (repeatable), `--font/--no-font`, `--no-deps`, `--force`, `--version`. Text output only. |
| Update / uninstall | `update.sh`, `uninstall.sh` |
| Verify | `scripts/doctor.sh`, read-only, exit code 0 = all checks pass, 1 = a check failed. Text output. |
| Backups | `~/.local/state/sako-terminal-theme/backups/<id>/{info, backup.tsv, files/}`; `scripts/restore.sh` with `--list`, `--show ID`, `--latest`, `ID [--yes]`; restore takes a pre-restore backup and checks SHA-256 |
| Install record | `installed` (`version`, `commit`, `source`, `date`), `manifest.tsv` (`kind`, path, SHA-256 or key) |
| Terminal detection | from the process tree, not `$TERM`; unknown terminal → core theme only |
| Lock against parallel runs | none |
| Machine-readable output | none (no `--json`) |
| Packages | may install fish/starship from the distro repositories via sudo, or pinned, SHA-256-checked downloads |

## What SAKO Theme Manager does with it (implemented)

| Capability | State | How |
|---|---|---|
| detect installed / version | ✅ | install record + `VERSION` in the checkout |
| compatibility | ✅ | adapter understands major version 1 (audited 1.0.0 and 1.1.0); other majors are status only |
| update available | ✅ local only | checkout `VERSION` newer than the installed version; no network check |
| managed files | ✅ | `manifest.tsv`: whole files checked against their SHA-256 (`ok`/`edited`/`missing`); ini keys, text blocks, fonts: presence only (its doctor checks the rest) |
| missing dependencies | ✅ | `fish`, `starship` versions (run with `--version`; Starship's cache is pointed at a temp dir so nothing is written) |
| preview | ✅ | its palette (`theme.conf` + `local.conf` overrides) as swatches; its own `docs/screenshot.png`, shown in place (no copy) |
| brand consistency | ✅ | the five shared values compared with `tokens/sako.toml`; `doctor` warns on a difference |
| backups | ✅ read-only | list from its backup directory |
| verify | ✅ | `sako-theme terminal verify` runs its `scripts/doctor.sh` (`--json` with contract v1), reports exit code and output |
| plan | ✅ 1.1.0+ / ❌ 1.0.0 | contract v1: its `install.sh --json --dry-run` with the terminals the user picks (never guessed); 1.0.0 detects the terminal from its own process tree, so it is not offered |
| install | ✅ 1.1.0+ / ❌ 1.0.0 | contract v1: its `install.sh --json --yes --expect-plan FP` with the plan shown and confirmed; `--deps=check` only (never installs programs, never sudo) |
| restore / uninstall | ✅ 1.1.0+ / ❌ 1.0.0 | contract v1: its preview first (`--dry-run`), confirmation, then `--yes`; files the user edited are kept (no `--force` from here) |
| update | ❌ | a release archive is updated by installing the newer release; a git copy with its `update.sh` in a terminal |

Driver (W6, 2026-12-02): `terminal.driver_state` accepts the terminal theme
only when its `contract.json` says contract 1, its `VERSION` is 1.1.0 or
newer (major 1) and the five scripts it calls are regular files, not
symlinks, that no other user can change. Its own `status.sh --json` must
answer (`contract_status`). Anything else: read-only with the reason
(`driver.reason`), and its commands to copy. Scripts are run with
`bash <script> --json …` from an argument list (no shell), with every
`SAKO_*` variable removed from the environment, no timeout for changing
calls (its installer restores on its own failure). Its JSON document is
passed through unchanged in `result`. Nothing of it is copied: no second
installer, no second backup store.

Where the copy comes from: `local.toml` path, then `source=` in its own
install record (the folder the release was unpacked to), then
`$XDG_DATA_DIRS/sako-terminal-theme`. No network, no source checkout, no git.
If it is not found the page says how to get it safely (release archive +
SHA256SUMS + its own `install.sh`); the Manager never downloads or runs it.
After its `uninstall.sh` the install record is gone; from 1.1.0 it keeps
`last-source` (`source=`, `version=`), which the Manager uses (found by
"previous-install"), so its backups can still be restored from here (found
missing in the RC VM run, 2026-12-02). If that folder was deleted, restore
from a new copy of the release or point `local.toml` at it.

Commands: `sako-theme terminal [status|verify|plan|install|backups|restore|uninstall]`.
JSON shapes in [JSON_CONTRACT.md](JSON_CONTRACT.md). Tests:
`tests/test_cli_contract.py` (`TerminalContractDriverTest` against a fake
contract implementation; `RealTerminalThemeTest` against an unpacked
release when `SAKO_TEST_TERMINAL_THEME` points at one), `tests/test_gui.py`
(`TerminalContractGuiTest`).

Verified read-only on a real desktop (2026-11-16): `terminal`,
`terminal verify` and `doctor` left `~/.config/fish`, `~/.config/starship.toml`,
`~/.config/sako-terminal-theme`, `~/.local/share/konsole` and the terminal
theme's state directory unchanged (paths, mtimes, sizes compared).

## Installation modes in the Theme Manager

| Mode | Desktop | Terminal |
|---|---|---|
| Complete SAKO experience | every desktop component (plan → confirm → apply here) | shown as **step 2**, separate, with a link to the Terminal Theme page |
| Desktop theme only | every desktop component | — |
| Terminal theme only | — | the Terminal Theme page: status, preview, check; with 1.1.0+ plan → confirm → install, restore, uninstall |
| Custom | the user's selection | — (Terminal Theme has its own page in the sidebar) |

The four modes are started from Overview (2026-11-17 redesign).

No mode includes system components (Plymouth, login screen, bootloader).

## Transactions across the two projects

They are **not one transaction** and the Theme Manager does not pretend
otherwise:

- the desktop step has its own transaction id and backup
  (`~/.local/state/sako-os-theme/transactions/<tx>`), restored in *Backups*;
- the terminal step has its own backup id
  (`~/.local/state/sako-terminal-theme/backups/<id>`), restored with its
  `scripts/restore.sh`;
- order is desktop first, terminal second; if the terminal step fails, the
  desktop step stays applied (and vice versa) and each is restored on its own;
- there is no combined automatic rollback.

## Contract v1 for SAKO Terminal Theme: original patch plan

Status 2026-12-02: **implemented in the terminal theme repository, not
released** (version 1.1.0; reference `docs/integration.md` there; details
and differences in the release notes of 1.1.0). The Manager side
(W6) is implemented above. Original proposal (2026-11-17) below.

Reviewed against the 1.0.0 code: `install.sh` already has plan → confirm →
deps → validate → backup → apply → verify → auto-restore, `--dry-run`,
`--yes`, `--core-only`, `--terminal NAME`, and `--no-deps` (which already
*checks* and fails on missing programs instead of installing them).
What a GUI cannot do safely today: read results (text only), pick the
terminal (detection walks the process tree, which from a GUI is the GUI),
run without a race (no lock), or be sure the applied plan is the one shown.

### Requirements → design

| Requirement | Design in the terminal theme |
|---|---|
| Discovery without running code | static `contract.json` in the project root: `{"contract": 1, "commands": ["status", "plan", "install", "verify", "backups", "restore", "uninstall"]}`. The OS Theme adapter already reads it (`read_contract`, never executed) |
| Versioned machine-readable output | `--json` on `install.sh`, `scripts/doctor.sh`, `scripts/restore.sh`, `uninstall.sh`: exactly one JSON document on stdout, every document has `"contract": 1`; human text goes to stderr; nothing interactive |
| Explicit terminal selection | with `--json`, one of `--terminal NAME…` / `--core-only` is **required**; without it: usage error (exit 64), no process-tree guess. Manual runs keep today's detection |
| Dependency check ≠ install | `--deps=check` (verify fish, starship, font, report missing in the plan, block if a required one is missing) and `--deps=install` (today's default). `--json` implies `check`; the GUI never triggers sudo. `--no-deps` stays as an alias of `--deps=check` for existing users |
| Plan binding | `--dry-run --json` returns `fingerprint` = SHA-256 over version, selected terminals, deps decision and the sorted step list (`kind`, `target`, `status`); `--yes --expect-plan FP` re-plans under the lock and refuses with exit 5 if it differs |
| Concurrency | `flock -n` on `$XDG_STATE_HOME/sako-terminal-theme/lock`, held by install, update, backup, restore, uninstall; busy → exit 75, `{"error": "busy"}`; `status --json` reports `busy` |
| Stable exit codes | 0 done, 1 error, 2 failed and restored, 3 nothing to do, 4 blocked (deps/validation), 5 plan changed, 64 usage, 75 busy (aligned with SAKO OS Theme where they overlap) |
| Backup id | install/restore/uninstall results carry `backup_id`; restore takes a pre-restore backup and returns its id too |
| Restore / uninstall preview | `restore.sh --json --dry-run ID`, `uninstall.sh --json --dry-run` list files and what happens to each; changes nothing |
| Argument safety | ids matched against `^[0-9A-Za-z._-]+$`, terminals against the supported list, unknown flags rejected (already the case) |
| Compatibility | without `--json` every script behaves exactly like 1.0.0 |

### JSON shapes (v1)

- `install.sh --json --dry-run (--core-only | --terminal T…) [--deps=check]` →
  `{contract, version, terminals[], deps{missing[], would_install[], decision}, steps[{kind, target, status, label}], problems[], busy, fingerprint}`
- `install.sh --json --yes --expect-plan FP (same selection)` →
  `{contract, status: installed|nothing-to-do|blocked|plan-changed|failed-restored|failed-restore-incomplete, backup_id?, verify[{id, ok, detail}], error?}`
- `scripts/doctor.sh --json` → `{contract, ok, checks[{id, level: ok|warn|fail, detail}]}`
- `scripts/restore.sh --json --list` → `{contract, backups[{id, date, reason, version, files}]}`;
  `--json --dry-run ID` → `{contract, id, files[{path, action}]}`;
  `--json --yes ID` → `{contract, restored[], errors[], pre_restore_backup}`
- `uninstall.sh --json --dry-run` / `--json --yes` → `{contract, files[{path, action}], backup_id?, errors[]}`

### Patch plan per file (estimate ~350 lines of bash + tests)

| File | Change |
|---|---|
| `contract.json` (new) | contract number and command list |
| `lib/common.sh` | `json_*` helpers (escape via `jq` if present, else a small escaper), `with_lock` (flock), `die` → JSON error + exit code in JSON mode, stdout/stderr split |
| `install.sh` | parse `--json`, `--deps=`, `--expect-plan`; require terminal selection in JSON mode; build the fingerprint from the op list; take the lock before planning; emit plan/result JSON |
| `lib/engine.sh` | expose the op list (`OP_KIND/OP_TARGET/OP_STATUS/OP_LABEL`) as JSON steps |
| `lib/deps.sh` | split check and install paths; report `would_install` without running sudo |
| `scripts/doctor.sh`, `scripts/restore.sh`, `uninstall.sh`, `update.sh`, `scripts/backup.sh` | `--json`, `--dry-run` where listed; take the lock |
| `tests/run.sh` | JSON shape tests, lock contention, fingerprint mismatch, required terminal in JSON mode, unchanged text mode |
| docs | `docs/integration.md` with the contract; README note |

Separately, for packaging: `update.sh` should report "updated by your package
manager" when the project is not a git checkout (see
[PACKAGING.md](PACKAGING.md)).

### Manager side once v1 exists (not before)

1. `terminal.SUPPORTED_CONTRACTS = {1}`; new CLI subcommands
   `sako-theme terminal plan|install|restore|uninstall` that call the
   terminal theme's scripts with an argument list (no shell), validated
   terminal names and ids, and pass its JSON through.
2. GUI: buttons appear per `capabilities` (already capability-driven); plan →
   confirm → `--expect-plan` apply, exactly like the desktop flow; separate
   transaction, separate result line; partial outcomes reported per project.
3. Tests against a fake terminal theme that implements the contract, plus one
   VM run with the real one.

## Brand values: how they stay in sync

Recommendation: keep the current state (values in both files, `doctor`
compares them) while the palette is stable. If the brand values ever change,
add an **install-time** option to the terminal theme, e.g.
`SAKO_BRAND_TOKENS=/path/to/tokens/sako.toml ./install.sh`, that reads
`[brand]` and `[meta].slogan` and overrides the five keys, the same way
`local.conf` does. That keeps one canonical source without a runtime
dependency and without copying values by hand.
