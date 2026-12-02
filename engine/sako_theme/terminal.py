# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only adapter for SAKO Terminal Theme (a separate project).

SAKO Terminal Theme owns Fish, Starship, the terminal palette and its own
install, backup and restore. This module never writes its files, never runs
its installer and never copies its configuration. It reads:

- the install record  ~/.local/state/sako-terminal-theme/installed
- its manifest        ~/.local/state/sako-terminal-theme/manifest.tsv
- its backups         ~/.local/state/sako-terminal-theme/backups/<id>/
- its checkout        VERSION, config/theme.conf, docs/screenshot.png
- the user overrides  ~/.config/sako-terminal-theme/local.conf

and may run `scripts/doctor.sh` (read-only by its own contract) for `verify`.

Where it lives is never assumed: [terminal_theme] path in local.toml, then
its own install record, then a packaged copy in $XDG_DATA_DIRS
(/usr/share/sako-terminal-theme). A static `contract.json` in that folder,
if the terminal theme ever ships one, announces a machine-readable interface;
it is read, never executed.

Version 1.0.0 of the terminal theme has no machine-readable interface:
for it, plan, install and restore are reported as unavailable from here and
the commands to run them in a terminal are reported instead.

From 1.1.0 it offers contract v1 (its docs/integration.md: `--json`, explicit
terminal selection, plan fingerprint, lock, stable exit codes). With that,
this module drives it (see "Contract v1 driver" below): it only ever calls
its own scripts with an argument list, never through a shell, never with
sudo, and shows its JSON. Its installer, transactions and backups stay its
own; nothing of it is copied or re-implemented here.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from .paths import Env

PROJECT = "SAKO Terminal Theme"
REPOSITORY = "https://github.com/Sako404/sako-terminal-theme"
# Major versions this adapter understands (layout of the state directory and
# of theme.conf). 1.0.0 was audited on 2026-11-16.
SUPPORTED_MAJOR = 1
TESTED = "1.1.0"

_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_BACKUP_ID = re.compile(r"^[0-9A-Za-z._-]+$")
_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
# Files a checkout must have; nothing else is assumed about its layout.
_CHECKOUT_FILES = ("VERSION", "install.sh", "config/theme.conf", "scripts/doctor.sh", "scripts/restore.sh")

# Brand values both projects use. tokens/sako.toml is canonical for them
# (DESIGN_TOKENS.md); the terminal theme keeps its own copy for now, so the
# adapter only reports whether they still match.
BRAND_PAIRS = [
    ("brand.background", "SAKO_BACKGROUND"),
    ("brand.cyan", "SAKO_CYAN"),
    ("brand.deep_blue", "SAKO_NAVY"),
    ("brand.slate", "SAKO_GREY"),
    ("meta.slogan", "SAKO_SLOGAN"),
]

# Versions of its machine-readable contract this adapter can drive, and the
# first release that implements it (docs/integration.md in that project).
SUPPORTED_CONTRACTS: frozenset[int] = frozenset({1})
CONTRACT_MIN_VERSION = "1.1.0"
TERMINALS = ("konsole", "kitty", "alacritty", "wezterm")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
# Scripts the contract driver calls, relative to its folder.
_CONTRACT_SCRIPTS = {"install": "install.sh", "uninstall": "uninstall.sh", "restore": "scripts/restore.sh",
                     "status": "scripts/status.sh", "doctor": "scripts/doctor.sh"}
# Its exit codes (contract v1).
TT_OK, TT_ERROR, TT_RESTORED, TT_NOTHING, TT_BLOCKED, TT_PLAN_CHANGED, TT_USAGE, TT_BUSY = 0, 1, 2, 3, 4, 5, 64, 75
_CONTRACT_FILE = "contract.json"
_CONTRACT_MAX = 64 * 1024

# Below the GUI runner's 60 s limit for read-only calls.
VERIFY_TIMEOUT_S = 45
# A changing call is never killed: its installer restores on its own failure,
# a kill in the middle would leave that to the user.
CHANGE_TIMEOUT_S = None
PROGRAM_TIMEOUT_S = 5


def state_dir(env: Env) -> Path:
    return env.state_home / "sako-terminal-theme"


def parse_conf(path: Path) -> dict[str, str]:
    """KEY=value lines as the terminal theme writes them (parsed, never
    sourced). Quotes around a value are removed; comments and anything that
    is not KEY=value are ignored."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return out
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if not _KEY.match(key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key] = value
    return out


def _kv(path: Path) -> dict[str, str]:
    out = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except (OSError, UnicodeDecodeError):
        pass
    return out


def _configured_path(env: Env) -> tuple[Path | None, str | None]:
    """[terminal_theme] path in ~/.config/sako-os-theme/local.toml."""
    if not env.local_config.exists():
        return None, None
    try:
        with open(env.local_config, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return None, f"local.toml unreadable: {exc}"
    raw = data.get("terminal_theme", {}).get("path")
    if not raw:
        return None, None
    if not isinstance(raw, str):
        return None, "local.toml terminal_theme.path must be a string"
    return Path(raw).expanduser(), None


def _check_checkout(path: Path) -> str | None:
    if not path.is_absolute():
        return f"{path} is not an absolute path"
    if not path.is_dir():
        return f"{path} does not exist"
    missing = [f for f in _CHECKOUT_FILES if not (path / f).is_file()]
    if missing:
        return f"{path} is not a SAKO Terminal Theme checkout (missing {', '.join(missing)})"
    return None


def _system_locations(env: Env) -> list[Path]:
    """Where a distribution package would put it ($XDG_DATA_DIRS)."""
    dirs = env.subprocess_env().get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [Path(d) / "sako-terminal-theme" for d in dirs.split(":") if d.startswith("/")]


def locate(env: Env) -> tuple[Path | None, str | None, list[str]]:
    """(folder, found_by, problems). Never guesses a location: the path comes
    from local.toml, the terminal theme's own install record (or, after its
    uninstall, its last-source pointer), or a standard package location."""
    problems = []
    configured, err = _configured_path(env)
    if err:
        problems.append(err)
    candidates = []
    if configured is not None:
        candidates.append((configured, "local.toml"))
    source = _kv(state_dir(env) / "installed").get("source")
    if source:
        candidates.append((Path(source), "install-record"))
    # After its uninstall.sh (1.1.0+) the record is gone, but last-source
    # still names the release folder, so its backups can be restored.
    last = _kv(state_dir(env) / "last-source").get("source")
    if last and not source:
        candidates.append((Path(last), "previous-install"))
    for path, how in candidates:
        bad = _check_checkout(path)
        if bad is None:
            return path, how, problems
        problems.append(f"{how}: {bad}")
    for path in _system_locations(env):
        if path.is_dir() and _check_checkout(path) is None:
            return path, "package", problems
    return None, None, problems


def source_kind(path: Path | None) -> str | None:
    """git (a clone: update.sh works), package (system location), folder."""
    if path is None:
        return None
    if (path / ".git").exists():
        return "git"
    if str(path).startswith(("/usr/", "/opt/")):
        return "package"
    return "folder"


def read_contract(checkout: Path | None) -> tuple[dict | None, str | None]:
    """The terminal theme's static contract.json, if it has one (proposal in
    TERMINAL_INTEGRATION.md). Read as data; nothing is executed."""
    if checkout is None:
        return None, None
    f = checkout / _CONTRACT_FILE
    if not f.is_file():
        return None, None
    if f.is_symlink() or f.stat().st_size > _CONTRACT_MAX:
        return None, f"{_CONTRACT_FILE} ignored (symlink or larger than {_CONTRACT_MAX} bytes)"
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"{_CONTRACT_FILE} unreadable: {exc}"
    version = data.get("contract") if isinstance(data, dict) else None
    commands = data.get("commands", []) if isinstance(data, dict) else []
    if not isinstance(version, int) or isinstance(version, bool) or version < 1 \
            or not isinstance(commands, list) or not all(isinstance(c, str) for c in commands):
        return None, f"{_CONTRACT_FILE} has no valid contract number or command list"
    return {"version": version, "commands": sorted(set(commands)),
            "supported": version in SUPPORTED_CONTRACTS}, None


def _version(text: str | None) -> str | None:
    text = (text or "").strip()
    return text if _VERSION.match(text) else None


def _major(version: str | None) -> int | None:
    return int(version.split(".")[0]) if version else None


def _vtuple(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in version.split("."))


def _sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.resolve().read_bytes()).hexdigest()
    except OSError:
        return None


def _managed(env: Env) -> list[dict]:
    """Entries of the terminal theme's manifest. Whole files are checked
    against their recorded SHA-256; for other kinds (ini keys, text blocks,
    fonts) only presence is checked here; its doctor checks the rest."""
    out = []
    try:
        lines = (state_dir(env) / "manifest.tsv").read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return out
    for line in lines:
        parts = line.split("\t")
        if len(parts) < 2 or not parts[1].startswith("/"):
            continue
        kind, path = parts[0], Path(parts[1])
        if not path.exists():
            state = "missing"
        elif kind == "file" and len(parts) > 2:
            state = "ok" if _sha256(path) == parts[2] else "edited"
        else:
            state = "present"
        out.append({"kind": kind, "path": str(path), "state": state})
    return out


def _backups(env: Env) -> list[dict]:
    root = state_dir(env) / "backups"
    out = []
    if not root.is_dir():
        return out
    for d in sorted(root.iterdir()):
        info = _kv(d / "info") if d.is_dir() else {}
        bid = info.get("id", "")
        if not _BACKUP_ID.match(bid) or bid != d.name:
            continue
        try:
            files = len((d / "backup.tsv").read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError):
            files = None
        out.append({"id": bid, "date": info.get("date"), "reason": info.get("reason"),
                    "version": info.get("version"), "files": files})
    return out


def _program(env: Env, name: str) -> str | None:
    exe = shutil.which(name, path=env.subprocess_env().get("PATH"))
    if exe is None:
        return None
    try:
        # `starship --version` creates ~/.cache/starship for its log; point
        # it at a throw-away directory so a status read writes nothing.
        with tempfile.TemporaryDirectory(prefix="sako-terminal-") as tmp:
            run_env = {**env.subprocess_env(), "STARSHIP_CACHE": tmp}
            res = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=PROGRAM_TIMEOUT_S,
                                 env=run_env, cwd=tmp, stdin=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return "installed (version unknown)"
    first = (res.stdout or res.stderr).strip().splitlines()
    return first[0] if first else "installed (version unknown)"


def _token(data: dict, dotted: str):
    group, _, name = dotted.partition(".")
    return data.get(group, {}).get(name)


def _commands(checkout: Path | None) -> dict:
    if checkout is None:
        return {"get": f"git clone {REPOSITORY}.git"}
    q = shlex.quote(str(checkout))
    cmds = {
        "plan": f"{q}/install.sh --dry-run",
        "install": f"{q}/install.sh",
        "update": f"{q}/update.sh",
        "verify": f"{q}/scripts/doctor.sh",
        "backups": f"{q}/scripts/restore.sh --list",
        "restore": f"{q}/scripts/restore.sh <ID>",
        "uninstall": f"{q}/uninstall.sh",
    }
    if source_kind(checkout) != "git":
        # update.sh pulls with git; a packaged or unpacked copy is updated by
        # its package manager or a newer release instead.
        del cmds["update"]
    return cmds


def capabilities(checkout: Path | None, compatible: bool | None, contract: dict | None = None,
                 driver: dict | None = None) -> dict:
    """What SAKO Theme Manager can do with the terminal theme, and why not."""
    usable = checkout is not None and compatible is True
    ready = bool(driver and driver.get("ready"))
    if ready:
        none = ""
    elif contract is None:
        none = "this version of SAKO Terminal Theme has no machine-readable interface (it arrives in " \
               f"{CONTRACT_MIN_VERSION}); "
    else:
        none = ((driver or {}).get("reason") or f"its contract v{contract['version']} cannot be used") + "; "
    how = (lambda text: text) if ready else (lambda text: none + text)
    return {
        "detect": {"available": True, "how": "reads its install record and manifest"},
        "version": {"available": True, "how": "VERSION in its folder, version in the install record"},
        "compatibility": {"available": True, "how": f"major version {SUPPORTED_MAJOR}; automation through "
                          f"contract v1 from {CONTRACT_MIN_VERSION}"},
        "preview": {"available": checkout is not None, "how": "palette from config/theme.conf + local.conf, "
                    "screenshot from its docs" if checkout else "not found"},
        "verify": {"available": usable, "how": "runs its scripts/doctor.sh (read-only); the exit code is the result"
                   if usable else "needs a compatible copy"},
        "plan": {"available": ready, "how": "its install.sh --dry-run --json for the terminals you pick" if ready
                 else how("its dry run prints text and detects the terminal from its own process tree, so run "
                          "it in the terminal you want to theme")},
        "install": {"available": ready, "how": "its install.sh with the plan you confirmed (--expect-plan); it "
                    "backs up, verifies and restores on failure itself; never installs programs" if ready
                    else how("run its installer in a terminal (it asks once, backs up, verifies and restores on "
                             "failure itself)")},
        "restore": {"available": ready, "how": "its scripts/restore.sh, after showing what it would restore"
                    if ready else how("restore with its scripts/restore.sh in a terminal; its backups are "
                                      "listed here read-only")},
        "uninstall": {"available": ready, "how": "its uninstall.sh, after showing what it would remove; files "
                      "you edited are kept" if ready else how("run its uninstall.sh in a terminal")},
    }


def _writable_by_others(path: Path) -> bool:
    import stat
    try:
        st = path.lstat()
    except OSError:
        return True
    return bool(st.st_mode & (stat.S_IWGRP | stat.S_IWOTH))


def driver_state(checkout: Path | None, version: str | None, contract: dict | None) -> dict:
    """Can this adapter drive the terminal theme through contract v1?
    Static checks only (nothing is run): contract.json announces a supported
    version, the release is new enough, its scripts are regular files that
    nobody else can change."""
    def no(reason):
        return {"ready": False, "reason": reason}
    if checkout is None:
        return no("SAKO Terminal Theme was not found")
    if contract is None:
        return no(f"version {version or 'unknown'} has no automation interface (needs {CONTRACT_MIN_VERSION} "
                  "or newer)")
    if contract["version"] not in SUPPORTED_CONTRACTS:
        return no(f"its contract v{contract['version']} is not supported by this version of SAKO Theme Manager")
    if version is None or _vtuple(version) < _vtuple(CONTRACT_MIN_VERSION):
        return no(f"version {version or 'unknown'} announces contract v{contract['version']}, but the contract "
                  f"is only trusted from {CONTRACT_MIN_VERSION}")
    if _major(version) != SUPPORTED_MAJOR:
        return no(f"version {version} is not supported by this adapter (understands major {SUPPORTED_MAJOR})")
    for script in _CONTRACT_SCRIPTS.values():
        f = checkout / script
        if f.is_symlink() or not f.is_file():
            return no(f"{script} is missing or a symlink")
        if _writable_by_others(f) or _writable_by_others(f.parent):
            return no(f"{script} or its folder can be changed by other users")
    return {"ready": True, "reason": ""}


class TerminalError(Exception):
    """A request that cannot be passed to the terminal theme (bad name, id,
    fingerprint, or no usable contract). Nothing was run."""


def _run_env(env: Env) -> dict[str, str]:
    """Its own SAKO_* variables (assume-yes, force, lock-held, ...) never leak
    in from the caller: every option is passed explicitly."""
    run_env = {k: v for k, v in env.subprocess_env().items() if not k.startswith("SAKO_")}
    run_env["NO_COLOR"] = "1"
    return run_env


def _call(env: Env, checkout: Path, script: str, args: list[str], timeout: float | None) -> dict:
    """Run one of its scripts with --json; exactly one JSON document with
    "contract": 1 is expected on stdout (its human text is on stderr)."""
    cmd = ["bash", str(checkout / _CONTRACT_SCRIPTS[script]), "--json", *args]
    try:
        res = subprocess.run(cmd, cwd=str(checkout), capture_output=True, text=True, timeout=timeout,
                             env=_run_env(env), stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        return {"exit_code": None, "document": None, "log": "", "error": f"{script} did not finish in {timeout} s"}
    except OSError as exc:
        return {"exit_code": None, "document": None, "log": "", "error": f"could not run {script}: {exc}"}
    log = res.stderr.strip()[-8000:]
    try:
        doc = json.loads(res.stdout)
    except json.JSONDecodeError:
        doc = None
    if not isinstance(doc, dict) or doc.get("contract") not in SUPPORTED_CONTRACTS:
        return {"exit_code": res.returncode, "document": None, "log": log,
                "error": f"{script} did not answer with a contract v1 document (exit code {res.returncode})"}
    return {"exit_code": res.returncode, "document": doc, "log": log, "error": doc.get("error")}


def _selection(terminals, core_only: bool) -> list[str]:
    names = list(dict.fromkeys(terminals or []))
    bad = [t for t in names if t not in TERMINALS]
    if bad:
        raise TerminalError(f"unknown terminal {bad[0]!r} (one of {', '.join(TERMINALS)})")
    if core_only and names:
        raise TerminalError("choose terminals or --core-only, not both")
    if not core_only and not names:
        raise TerminalError(f"choose at least one terminal ({', '.join(TERMINALS)}) or --core-only")
    if core_only:
        return ["--core-only"]
    return [a for t in names for a in ("--terminal", t)]


ACTIONS = ("plan", "install", "backups", "restore-preview", "restore", "uninstall-preview", "uninstall")
CHANGING_ACTIONS = ("install", "restore", "uninstall")


def run(env: Env, action: str, terminals=(), core_only: bool = False, fingerprint: str | None = None,
        backup_id: str | None = None) -> dict:
    """One contract v1 call. Returns {action, terminal_theme, exit_code,
    status, result, error, log}; `result` is its JSON document unchanged.
    Validation errors raise TerminalError before anything runs."""
    if action not in ACTIONS:
        raise TerminalError(f"unknown action {action}")
    checkout, _, problems = locate(env)
    version = None
    if checkout is not None:
        try:
            version = _version((checkout / "VERSION").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            version = None
    contract, contract_problem = read_contract(checkout)
    state = driver_state(checkout, version, contract)
    if not state["ready"]:
        raise TerminalError(state["reason"] + (f" ({'; '.join(problems)})" if problems else "")
                            + (f" ({contract_problem})" if contract_problem else ""))
    if action in ("restore-preview", "restore") and not (backup_id and _BACKUP_ID.match(backup_id)):
        raise TerminalError("a backup id from its backup list is needed")
    if action == "install" and not (fingerprint and _FINGERPRINT.match(fingerprint)):
        raise TerminalError("install needs the fingerprint of the plan that was shown (--expect-plan)")
    timeout = CHANGE_TIMEOUT_S if action in CHANGING_ACTIONS else VERIFY_TIMEOUT_S
    if action == "plan":
        res = _call(env, checkout, "install", ["--dry-run", *_selection(terminals, core_only)], timeout)
    elif action == "install":
        res = _call(env, checkout, "install", ["--yes", "--expect-plan", fingerprint,
                                               *_selection(terminals, core_only)], timeout)
    elif action == "backups":
        res = _call(env, checkout, "restore", ["--list"], timeout)
    elif action == "restore-preview":
        res = _call(env, checkout, "restore", ["--dry-run", backup_id], timeout)
    elif action == "restore":
        res = _call(env, checkout, "restore", ["--yes", backup_id], timeout)
    elif action == "uninstall-preview":
        res = _call(env, checkout, "uninstall", ["--dry-run"], timeout)
    else:
        res = _call(env, checkout, "uninstall", ["--yes"], timeout)
    doc = res["document"]
    return {"action": action, "terminal_theme": {"path": str(checkout), "version": version},
            "exit_code": res["exit_code"], "status": doc.get("status") if doc else None,
            "result": doc, "error": res["error"], "log": res["log"]}


def status(env: Env, tokens_path: Path) -> dict:
    checkout, found_by, problems = locate(env)
    contract, contract_problem = read_contract(checkout)
    if contract_problem:
        problems.append(contract_problem)
    record = _kv(state_dir(env) / "installed")
    installed_version = _version(record.get("version"))
    installed = installed_version is not None
    checkout_version = None
    if checkout is not None:
        try:
            checkout_version = _version((checkout / "VERSION").read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            pass
        if checkout_version is None:
            problems.append(f"{checkout}/VERSION is not a version number")

    version = checkout_version or installed_version
    if version is None:
        compatible, compat = None, "unknown (no checkout and no install record)"
    elif _major(version) == SUPPORTED_MAJOR:
        compatible, compat = True, f"version {version} is supported (major {SUPPORTED_MAJOR}, audited {TESTED})"
    else:
        compatible, compat = False, (f"version {version} is not supported by this adapter "
                                     f"(understands major {SUPPORTED_MAJOR}); status only")

    driver = driver_state(checkout, checkout_version, contract)
    contract_status = None
    if driver["ready"]:
        # Its own read-only status (contract v1) confirms the interface works
        # and reports what it installed and whether it is busy.
        res = _call(env, checkout, "status", [], VERIFY_TIMEOUT_S)
        if res["document"] is None:
            driver = {"ready": False, "reason": res["error"] or "its status did not answer"}
        else:
            doc = res["document"]
            inst = doc.get("installed") if isinstance(doc.get("installed"), dict) else None
            contract_status = {"version": doc.get("version"), "busy": bool(doc.get("busy")),
                               "installed": inst}

    effective, overrides, palette, brand = {}, [], [], []
    screenshot = None
    if checkout is not None:
        effective = parse_conf(checkout / "config" / "theme.conf")
        local = parse_conf(env.config_home / "sako-terminal-theme" / "local.conf")
        overrides = sorted(k for k in local if k in effective and local[k] != effective[k])
        effective.update({k: v for k, v in local.items() if k in effective})
        palette = [{"key": k, "hex": v.upper()} for k, v in effective.items() if _HEX.match(v)]
        shot = checkout / "docs" / "screenshot.png"
        if shot.is_file() and not shot.is_symlink():
            screenshot = str(shot)
        try:
            tokens = tomllib.loads(tokens_path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            tokens = {}
        for token, key in BRAND_PAIRS:
            ours, theirs = _token(tokens, token), effective.get(key)
            if ours is None or theirs is None:
                continue
            same = ours.upper() == theirs.upper() if _HEX.match(str(ours)) else ours == theirs
            brand.append({"token": token, "terminal_key": key, "os": ours, "terminal": theirs, "match": same})

    return {
        "project": PROJECT,
        "repository": REPOSITORY,
        # Version of a machine-readable interface offered by the terminal
        # theme itself; null = none (1.0.0). See TERMINAL_INTEGRATION.md.
        "contract": None if contract is None else contract["version"],
        "contract_supported": bool(contract and contract["supported"]),
        # Whether plan/install/restore/uninstall can be driven from here, and
        # why not; `contract_status` is its own status.sh --json, summarised.
        "driver": driver,
        "contract_status": contract_status,
        "terminals": list(TERMINALS),
        "checkout": None if checkout is None else {"path": str(checkout), "found_by": found_by,
                                                   "version": checkout_version, "kind": source_kind(checkout)},
        "problems": problems,
        "installed": installed,
        "installed_version": installed_version,
        "installed_date": record.get("date") if installed else None,
        "update_available": bool(installed and checkout_version
                                 and _vtuple(checkout_version) > _vtuple(installed_version)),
        "compatible": compatible,
        "compatibility": compat,
        "programs": {"fish": _program(env, "fish"), "starship": _program(env, "starship")},
        "managed": _managed(env),
        "backups": _backups(env),
        "brand": brand,
        "palette": palette,
        "local_overrides": overrides,
        "screenshot": screenshot,
        "capabilities": capabilities(checkout, compatible, contract, driver),
        "commands": _commands(checkout),
    }


def verify(env: Env) -> dict:
    """Run the terminal theme's own read-only doctor and report its exit code."""
    checkout, _, problems = locate(env)
    if checkout is None:
        return {"ok": False, "exit_code": None, "output": "", "error": "; ".join(problems)
                or "SAKO Terminal Theme checkout not found"}
    version = _version((checkout / "VERSION").read_text(encoding="utf-8", errors="replace"))
    if _major(version) != SUPPORTED_MAJOR:
        return {"ok": False, "exit_code": None, "output": "",
                "error": f"version {version or 'unknown'} is not supported by this adapter"}
    contract, _ = read_contract(checkout)
    if driver_state(checkout, version, contract)["ready"]:
        res = _call(env, checkout, "doctor", [], VERIFY_TIMEOUT_S)
        doc = res["document"]
        if doc is None:
            return {"ok": False, "exit_code": res["exit_code"], "output": res["log"], "error": res["error"],
                    "checks": []}
        checks = [c for c in doc.get("checks", []) if isinstance(c, dict)]
        lines = [f"{str(c.get('level', '?')).upper():<5} {c.get('id', '')}: {c.get('detail', '')}" for c in checks]
        return {"ok": res["exit_code"] == 0 and bool(doc.get("ok")), "exit_code": res["exit_code"],
                "output": "\n".join(lines), "error": None, "checks": checks}
    run_env = env.subprocess_env()
    run_env["NO_COLOR"] = "1"
    try:
        res = subprocess.run(["bash", str(checkout / "scripts" / "doctor.sh")], cwd=str(checkout),
                             capture_output=True, text=True, timeout=VERIFY_TIMEOUT_S, env=run_env,
                             stdin=subprocess.DEVNULL, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": None, "output": "", "error": f"doctor.sh did not finish in {VERIFY_TIMEOUT_S} s"}
    except OSError as exc:
        return {"ok": False, "exit_code": None, "output": "", "error": f"could not run doctor.sh: {exc}"}
    output = (res.stdout + ("\n" + res.stderr if res.stderr.strip() else "")).strip()
    return {"ok": res.returncode == 0, "exit_code": res.returncode, "output": output[-20000:], "error": None}
