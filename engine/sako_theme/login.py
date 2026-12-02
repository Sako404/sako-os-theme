# SPDX-License-Identifier: AGPL-3.0-or-later
"""Privileged helper for the login screen (Plasma Login Manager, system scope).

    sako-theme system login status         greeter configuration, SAKO state, transactions
    sako-theme system login plan           what apply would change; changes nothing
    sako-theme system login verify         is the SAKO login screen in place (exit 0/1)
    sudo sako-theme system login apply     back up, then set the SAKO wallpaper and sync settings
    sudo sako-theme system login restore [TX]   undo (also after an interrupted apply)

It does what KDE's own "Login Screen" settings module does through its
KAuth helper (verified against plasma-login-manager 6.8.3: strings in
kcm_plasmalogin.so and kcmplasmalogin_authhelper):

  * the wallpaper package is copied to <greeter home>/wallpapers/ and
    [Greeter][Wallpaper][org.kde.image][General] Image is set in
    /etc/plasmalogin.conf;
  * "Apply Plasma Settings": kdeglobals, plasmarc, plasma-localerc,
    kcminputrc, kwinoutputconfig.json, kxkbrc and fontconfig/fonts.conf are
    copied from the user to <greeter home>/.config, and the greeter's
    .cache is cleared.

Colours, fonts and the cursor reach the greeter through those files
(kdeglobals, kcminputrc, fonts.conf); the greeter QML itself is never
patched. Nothing else is touched: no display-manager service, no PAM, no
bootloader, no initramfs.

Every apply is a transaction under /var/backups/sako-os-theme/login-<id>/:
the previous values of the two keys, a copy of every file it replaces and
the hash of what it writes, recorded BEFORE the first change. Restore puts
back only what still matches what SAKO wrote (a file or key changed later
is left alone and reported) and converges from an interrupted apply.

Sandbox mode (tests only): SAKO_LOGIN_SANDBOX=<dir> treats <dir> as "/";
SAKO_LOGIN_USER_HOME and SAKO_LOGIN_GREETER_HOME (relative to the sandbox)
replace the account lookups; ownership changes are skipped.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pwd
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .paths import doc

CONF = "/etc/plasmalogin.conf"
GREETER_USER = "plasmalogin"
WALLPAPER = "SAKO-OS"
IMAGE_GROUP = ("Greeter", "Wallpaper", "org.kde.image", "General")
SYNC_FILES = (".config/kdeglobals", ".config/plasmarc", ".config/plasma-localerc", ".config/kcminputrc",
              ".config/kwinoutputconfig.json", ".config/kxkbrc", ".config/fontconfig/fonts.conf")
_TX = re.compile(r"^login-\d{8}-\d{6}(-\d+)?$")
FINAL_STATES = ("applied", "restored", "failed-restored", "cancelled")


class HelperError(RuntimeError):
    pass


class SimulatedCrash(BaseException):
    """Test hook: like a power loss; not caught by the helper."""


def sha256(path: Path) -> str | None:
    """File hash, or a hash over a directory tree; None if absent."""
    if path.is_symlink():
        return "symlink:" + os.readlink(path)
    if path.is_file():
        return hashlib.sha256(path.read_bytes()).hexdigest()
    if path.is_dir():
        h = hashlib.sha256()
        for p in sorted(path.rglob("*")):
            if p.is_file() and not p.is_symlink():
                h.update(str(p.relative_to(path)).encode() + b"\0" + p.read_bytes())
        return "tree:" + h.hexdigest()
    return None


# --------------------------------------------------------------------------
# Environment


@dataclass
class Sys:
    root: Path
    user_home: Path | None
    greeter_home: Path | None
    sandbox: bool = False
    fail_at: str | None = None  # test hook, sandbox only
    log: list[str] = field(default_factory=list)

    @classmethod
    def from_environ(cls) -> "Sys":
        sandbox = os.environ.get("SAKO_LOGIN_SANDBOX")
        if sandbox:
            root = Path(sandbox)
            uh, gh = os.environ.get("SAKO_LOGIN_USER_HOME"), os.environ.get("SAKO_LOGIN_GREETER_HOME")
            return cls(root, root / uh.lstrip("/") if uh else None, root / gh.lstrip("/") if gh else None,
                       True, os.environ.get("SAKO_LOGIN_FAIL_AT"))
        user_home = None
        sudo_user = os.environ.get("SUDO_USER")
        try:
            if sudo_user and sudo_user != "root":
                user_home = Path(pwd.getpwnam(sudo_user).pw_dir)
            elif os.geteuid() != 0:
                user_home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        except KeyError:
            pass
        try:
            greeter_home = Path(pwd.getpwnam(GREETER_USER).pw_dir)
        except KeyError:
            greeter_home = None
        return cls(Path("/"), user_home, greeter_home)

    def p(self, abs_path: str) -> Path:
        return self.root / abs_path.lstrip("/")

    @property
    def conf(self) -> Path:
        return self.p(CONF)

    @property
    def backups(self) -> Path:
        return self.p("/var/backups/sako-os-theme")

    @property
    def source_wallpaper(self) -> Path | None:
        return None if self.user_home is None else self.user_home / ".local/share/wallpapers" / WALLPAPER

    @property
    def target_wallpaper(self) -> Path:
        return self.greeter_home / "wallpapers" / WALLPAPER

    @property
    def image_value(self) -> str:
        # The value as the greeter sees it (outside the sandbox root).
        real = Path("/") / self.target_wallpaper.relative_to(self.root)
        return real.as_uri()

    def chown_greeter(self, path: Path) -> None:
        if self.sandbox:
            return
        pw = pwd.getpwnam(GREETER_USER)
        os.chown(path, pw.pw_uid, pw.pw_gid, follow_symlinks=False)

    def crash_point(self, name: str) -> None:
        if self.sandbox and self.fail_at == name:
            raise SimulatedCrash(name)


# --------------------------------------------------------------------------
# /etc/plasmalogin.conf keys (KDE's own tools, absolute paths)


def _kreadconfig() -> str:
    return shutil.which("kreadconfig6", path="/usr/bin") or "/usr/bin/kreadconfig6"


def _kwriteconfig() -> str:
    return shutil.which("kwriteconfig6", path="/usr/bin") or "/usr/bin/kwriteconfig6"


def read_key(s: Sys, key: str) -> str | None:
    if not s.conf.is_file():
        return None
    args = [_kreadconfig(), "--file", str(s.conf)]
    for g in IMAGE_GROUP:
        args += ["--group", g]
    proc = subprocess.run(args + ["--key", key], capture_output=True, text=True,
                          env={"PATH": "/usr/bin", "LC_ALL": "C", "HOME": str(s.root)})
    value = proc.stdout.rstrip("\n")
    if value:
        return value
    # kreadconfig6 prints "" both for an empty and a missing key.
    return "" if _key_present(s.conf, key) else None


def _key_present(conf: Path, key: str) -> bool:
    header = "[" + "][".join(IMAGE_GROUP) + "]"
    current = None
    for line in conf.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("["):
            current = line
        elif current == header and line.split("=", 1)[0].strip() == key:
            return True
    return False


def write_key(s: Sys, key: str, value: str | None) -> None:
    args = [_kwriteconfig(), "--file", str(s.conf)]
    for g in IMAGE_GROUP:
        args += ["--group", g]
    args += ["--key", key]
    args += ["--delete", "--", ""] if value is None else ["--", value]
    s.log.append(" ".join(args))
    proc = subprocess.run(args, capture_output=True, text=True,
                          env={"PATH": "/usr/bin", "LC_ALL": "C", "HOME": str(s.root)})
    if proc.returncode != 0:
        raise HelperError(f"kwriteconfig6 failed for {key}: {proc.stderr.strip()[:200]}")


# --------------------------------------------------------------------------
# Transactions


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, data) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _transactions(s: Sys) -> list[Path]:
    """Raises PermissionError without root (the backup directory is 0700)."""
    if not s.backups.is_dir():
        return []
    return sorted(d for d in s.backups.iterdir() if d.is_dir() and _TX.match(d.name))


UNREADABLE = "unreadable (run with sudo)"


def _set(txd: Path, state: dict, status: str) -> None:
    state["status"] = status
    state["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _write_json(txd / "state.json", state)


def interrupted(s: Sys) -> list[str]:
    return [t.name for t in _transactions(s) if _read_json(t / "state.json").get("status") not in FINAL_STATES]


@contextmanager
def _lock(s: Sys):
    s.backups.mkdir(parents=True, exist_ok=True, mode=0o700)
    fh = open(s.backups / "login.lock", "w")
    try:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HelperError("another login-screen change is running") from None
        yield
    finally:
        fh.close()


def legacy_backups(s: Sys) -> list[str]:
    """Archives written by the earlier tools/login-screen.sh (restored with it)."""
    if not s.backups.is_dir():
        return []
    return sorted(p.name for p in s.backups.iterdir() if p.name.startswith("login-") and p.name.endswith(".tar.gz"))


# --------------------------------------------------------------------------
# Plan


def _checks(s: Sys, for_apply: bool) -> list[dict]:
    out = []

    def add(cid, level, detail):
        out.append({"id": cid, "level": level, "detail": detail})

    if s.greeter_home is None:
        add("greeter", "fail", f"user '{GREETER_USER}' not found: Plasma Login Manager is not installed")
    elif not s.greeter_home.is_dir():
        add("greeter", "fail", f"{s.greeter_home} (greeter home) does not exist")
    elif not os.access(s.greeter_home, os.R_OK | os.X_OK):
        add("greeter", "info", f"greeter home {s.greeter_home} is {UNREADABLE}; the file steps below are "
                               "what apply checks again as root")
    else:
        add("greeter", "ok", f"greeter home {s.greeter_home}")
    if not s.conf.is_file():
        add("config", "fail", f"{CONF} not found")
    else:
        add("config", "ok", CONF)
    # Only Plasma Login Manager is supported (M6 B15): with any other display
    # manager, or none enabled, apply is blocked before any change.
    dm = s.p("/etc/systemd/system/display-manager.service")
    target = os.readlink(dm) if dm.is_symlink() else None
    if target is None:
        add("display-manager", "fail", "no display manager is enabled (display-manager.service); only Plasma "
                                       "Login Manager is supported")
    elif Path(target).name != "plasmalogin.service":
        add("display-manager", "fail", f"the active display manager is {Path(target).name}; only Plasma Login "
                                       "Manager (plasmalogin.service) is supported")
    else:
        add("display-manager", "ok", "plasmalogin.service")
    if s.user_home is None:
        add("user", "fail", "run with sudo from your own account (SUDO_USER is needed)")
    elif s.source_wallpaper is None or not (s.source_wallpaper / "metadata.json").is_file():
        add("wallpaper", "fail", f"{s.source_wallpaper} missing: install the user-level 'wallpapers' "
                                 "component first (sako-theme install wallpapers)")
    else:
        add("wallpaper", "ok", str(s.source_wallpaper))
        kdeglobals = s.user_home / ".config/kdeglobals"
        scheme = None
        if kdeglobals.is_file():
            m = re.search(r"^ColorScheme=(.*)$", kdeglobals.read_text(encoding="utf-8", errors="replace"), re.M)
            scheme = m.group(1).strip() if m else None
        add("colors", "ok" if scheme == "SAKO" else "warn",
            "the greeter gets your colour scheme SAKO" if scheme == "SAKO"
            else f"your colour scheme is {scheme or 'the default'}; the greeter gets that, not SAKO "
                 "(install the 'colors' component first for a SAKO login screen)")
    try:
        stuck = interrupted(s)
    except PermissionError:
        stuck = None
        add("interrupted", "info", "earlier transactions " + UNREADABLE)
    if stuck:
        add("interrupted", "fail", "an earlier login-screen change was interrupted: run restore first")
    if for_apply and not s.sandbox and os.geteuid() != 0:
        add("root", "fail", "apply needs root: sudo sako-theme system login apply")
    return out


def _blocked(checks: list[dict]) -> bool:
    return any(c["level"] == "fail" for c in checks)


def plan(s: Sys, for_apply: bool = False) -> dict:
    checks = _checks(s, for_apply)
    steps = []
    if not _blocked(checks) or (s.greeter_home and s.user_home):
        if s.greeter_home is not None and s.source_wallpaper is not None:
            readable = os.access(s.greeter_home, os.R_OK | os.X_OK)

            def change(cur, want):
                if not readable:
                    return "unknown"
                return "unchanged" if cur == want else ("replace" if cur else "create")
            cur, want = sha256(s.target_wallpaper), sha256(s.source_wallpaper)
            steps.append({"kind": "wallpaper", "target": str(s.target_wallpaper), "change": change(cur, want)})
            steps.append({"kind": "key", "target": f"{CONF} [{']['.join(IMAGE_GROUP)}] Image",
                          "current": read_key(s, "Image"), "desired": s.image_value})
            for rel in SYNC_FILES:
                src, dst = s.user_home / rel, s.greeter_home / rel
                if not src.is_file():
                    continue
                steps.append({"kind": "sync", "target": str(dst), "change": change(sha256(dst), sha256(src))})
            steps.append({"kind": "cache", "target": str(s.greeter_home / ".cache"), "change": "clear"})
    return {"checks": checks, "blocked": _blocked(checks), "steps": steps,
            "changes": sum(1 for st in steps if st.get("change") not in ("unchanged", "clear")
                           and not (st["kind"] == "key" and st["current"] == st["desired"]))}


# --------------------------------------------------------------------------
# Apply


def _copy_into_place(s: Sys, src: Path, dst: Path) -> None:
    """Replace dst with src (file or directory) through a temporary sibling."""
    tmp = dst.with_name("." + dst.name + ".sako-tmp")
    _remove(tmp)
    if src.is_dir():
        shutil.copytree(src, tmp, symlinks=False)
        for p in [tmp, *tmp.rglob("*")]:
            os.chmod(p, 0o755 if p.is_dir() else 0o644)
            s.chown_greeter(p)
    else:
        shutil.copyfile(src, tmp)
        os.chmod(tmp, 0o600 if dst.parent.name in (".config", "fontconfig") else 0o644)
        s.chown_greeter(tmp)
    if dst.exists() or dst.is_symlink():
        old = dst.with_name("." + dst.name + ".sako-old")
        _remove(old)  # leftover of an interrupted run
        os.replace(dst, old)
        os.replace(tmp, dst)
        _remove(old)
    else:
        os.replace(tmp, dst)


def _remove(p: Path) -> None:
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p)
    elif p.exists() or p.is_symlink():
        p.unlink()


def _ensure_dir(s: Sys, d: Path) -> None:
    if not d.is_dir():
        d.mkdir(parents=True, mode=0o755)
        s.chown_greeter(d)


def _new_txd(s: Sys) -> Path:
    base = "login-" + time.strftime("%Y%m%d-%H%M%S")
    name, n = base, 1
    while (s.backups / name).exists() or (s.backups / f"{name}.tar.gz").exists():
        n += 1
        name = f"{base}-{n}"
    txd = s.backups / name
    txd.mkdir(mode=0o700)
    return txd


def apply(s: Sys, confirm=lambda p: True) -> dict:
    with _lock(s):
        p = plan(s, for_apply=True)
        if p["blocked"]:
            return {"status": "blocked", "plan": p}
        if p["changes"] == 0:
            return {"status": "nothing-to-do", "plan": p}
        if not confirm(p):
            return {"status": "cancelled", "plan": p}
        txd = _new_txd(s)
        # Everything restore needs is recorded before the first change.
        managed = {str(s.target_wallpaper): s.source_wallpaper}
        for rel in SYNC_FILES:
            if (s.user_home / rel).is_file():
                managed[str(s.greeter_home / rel)] = s.user_home / rel
        state = {"tx": txd.name, "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
                 "user_home": str(s.user_home), "greeter_home": str(s.greeter_home),
                 "keys": {k: read_key(s, k) for k in ("Image", "PreviewImage")},
                 "image_value": s.image_value, "files": {}}
        (txd / "files").mkdir()
        for i, (dst, src) in enumerate(managed.items()):
            d = Path(dst)
            before = sha256(d)
            backup = None
            if d.exists() and not d.is_symlink():
                backup = f"files/{i}-{d.name}"
                (shutil.copytree(d, txd / backup, symlinks=True) if d.is_dir() else shutil.copy2(d, txd / backup))
            state["files"][dst] = {"before": before, "backup": backup, "written": sha256(src)}
        shutil.copy2(s.conf, txd / "plasmalogin.conf")
        _set(txd, state, "applying")
        try:
            _ensure_dir(s, s.target_wallpaper.parent)
            for dst, src in managed.items():
                d = Path(dst)
                if sha256(d) == state["files"][dst]["written"]:
                    continue
                _ensure_dir(s, d.parent)
                _copy_into_place(s, src, d)
                s.crash_point("file:" + d.name)
            write_key(s, "Image", s.image_value)
            write_key(s, "PreviewImage", None)
            s.crash_point("keys")
            cache = s.greeter_home / ".cache"
            if cache.is_dir() and not cache.is_symlink():
                shutil.rmtree(cache)
            problems = verify(s)["problems"]
            if problems:
                raise HelperError("verification failed: " + "; ".join(problems))
            _set(txd, state, "applied")
            return {"status": "applied", "tx": txd.name, "plan": p}
        except HelperError as exc:
            state["error"] = str(exc)
            _set(txd, state, "failed")
            report = _restore_tx(s, txd)
            return {"status": "failed-restored" if not report["errors"] else "failed-restore-incomplete",
                    "tx": txd.name, "error": str(exc), "restore": report}


# --------------------------------------------------------------------------
# Verify / restore


def verify(s: Sys) -> dict:
    problems, notes = [], []
    if s.greeter_home is None or s.user_home is None:
        return {"ok": False, "problems": ["greeter or user account not found"], "notes": []}
    if not os.access(s.greeter_home, os.R_OK | os.X_OK):
        ok = read_key(s, "Image") == s.image_value
        return {"ok": None, "problems": [] if ok else [f"{CONF} Image is not the SAKO wallpaper"],
                "notes": [f"only the configuration was checked; the greeter home is {UNREADABLE}"]}
    if read_key(s, "Image") != s.image_value:
        problems.append(f"{CONF} Image is {read_key(s, 'Image')!r}, not the SAKO wallpaper")
    if not (s.target_wallpaper / "metadata.json").is_file():
        problems.append(f"{s.target_wallpaper} missing")
    elif s.source_wallpaper is not None and sha256(s.target_wallpaper) != sha256(s.source_wallpaper):
        notes.append("the greeter's wallpaper differs from your installed SAKO wallpaper (re-apply to sync)")
    for rel in SYNC_FILES:
        src, dst = s.user_home / rel, s.greeter_home / rel
        if src.is_file() and not dst.is_file():
            problems.append(f"{dst} missing")
        elif src.is_file() and sha256(src) != sha256(dst):
            notes.append(f"{rel}: your settings changed since the last sync (re-apply to sync)")
    return {"ok": not problems, "problems": problems, "notes": notes}


def _restore_tx(s: Sys, txd: Path) -> dict:
    state = _read_json(txd / "state.json")
    report = {"tx": txd.name, "restored": [], "skipped": [], "errors": []}
    was_failed = state.get("status") in ("failed",)
    # 1. Keys: only if they still hold what SAKO wrote.
    for key, prev in (state.get("keys") or {}).items():
        cur = read_key(s, key)
        ours = state.get("image_value") if key == "Image" else None
        if cur == prev:
            continue
        if cur == ours:
            try:
                write_key(s, key, prev)
                report["restored"].append(f"{CONF} {key}")
            except HelperError as exc:
                report["errors"].append(str(exc))
        else:
            report["skipped"].append(f"{CONF} {key} changed after apply ({cur!r}); left as is")
    # 2. Files and the wallpaper directory.
    for dst, rec in (state.get("files") or {}).items():
        d = Path(dst)
        for leftover in (d.with_name("." + d.name + ".sako-tmp"), d.with_name("." + d.name + ".sako-old")):
            _remove(leftover)
        cur = sha256(d)
        if cur == rec["before"]:
            continue
        if cur != rec["written"]:
            report["skipped"].append(f"{d} changed after apply; left as is")
            continue
        try:
            if rec["backup"]:
                _copy_into_place(s, txd / rec["backup"], d) if not (txd / rec["backup"]).is_dir() \
                    else _replace_dir_from_backup(s, txd / rec["backup"], d)
                report["restored"].append(f"{d} restored from backup")
            else:
                _remove(d)
                report["restored"].append(f"{d} removed (did not exist before)")
        except OSError as exc:
            report["errors"].append(f"{d}: {exc}")
    final = ("failed-restored" if was_failed else "restored") if not report["errors"] else \
        ("failed-restore-incomplete" if was_failed else "restore-incomplete")
    _set(txd, state, final)
    return report


def _replace_dir_from_backup(s: Sys, src: Path, dst: Path) -> None:
    tmp = dst.with_name("." + dst.name + ".sako-tmp")
    _remove(tmp)
    shutil.copytree(src, tmp, symlinks=True)
    for p in [tmp, *tmp.rglob("*")]:
        s.chown_greeter(p)
    shutil.rmtree(dst)
    os.replace(tmp, dst)


def restore(s: Sys, tx: str | None = None) -> dict:
    with _lock(s):
        txs = _transactions(s)
        if tx is not None:
            if not _TX.match(tx):
                raise HelperError(f"invalid transaction id {tx!r}")
            txd = s.backups / tx
            if txd not in txs:
                raise HelperError(f"no transaction {tx}")
        else:
            # Interrupted ones first, else the newest applied one.
            stuck = [t for t in txs if _read_json(t / "state.json").get("status") not in FINAL_STATES]
            applied = [t for t in txs if _read_json(t / "state.json").get("status") == "applied"]
            if not (stuck or applied):
                raise HelperError("nothing to restore" + (
                    "; older backups made by tools/login-screen.sh are restored with that script"
                    if legacy_backups(s) else ""))
            txd = (stuck or applied)[-1]
        return _restore_tx(s, txd)


def status(s: Sys) -> dict:
    image = read_key(s, "Image")
    try:
        txs = [{"id": t.name, "status": _read_json(t / "state.json").get("status")} for t in _transactions(s)]
        stuck, legacy = interrupted(s), legacy_backups(s)
    except PermissionError:
        txs = stuck = legacy = UNREADABLE
    return {"config": str(s.conf), "greeter_home": None if s.greeter_home is None else str(s.greeter_home),
            "image": image,
            "sako_wallpaper": bool(image) and image.rstrip("/").endswith("/wallpapers/" + WALLPAPER),
            "transactions": txs, "interrupted": stuck, "legacy_backups": legacy}


# --------------------------------------------------------------------------
# CLI (called from cli.py: sako-theme system login ...)


def main(args, as_json: bool) -> int:
    s = Sys.from_environ()
    out = (lambda d: print(json.dumps(d, indent=2, default=str))) if as_json else None
    try:
        if args.action == "status":
            data = status(s)
            if out:
                out(data)
            else:
                for k, v in data.items():
                    print(f"{k:<16} {v}")
            return 0
        if args.action in ("plan", "preflight"):
            p = plan(s)
            if out:
                out(p)
            else:
                for c in p["checks"]:
                    print(f"  {c['level'].upper():<4}  {c['id']:<16} {c['detail']}")
                for st in p["steps"]:
                    print(f"  {st['kind']:<9} {st.get('change') or (str(st['current']) + ' -> ' + str(st['desired']))}"
                          f"  {st['target']}")
                print("Plan: " + ("BLOCKED" if p["blocked"] else f"{p['changes']} change(s); nothing applied"))
            return 1 if p["blocked"] else 0
        if args.action == "verify":
            v = verify(s)
            if out:
                out(v)
            else:
                print("SAKO login screen: " + {True: "in place", False: "not in place",
                                               None: "configured (files not checked)"}[v["ok"]])
                for line in v["problems"] + v["notes"]:
                    print("  " + line)
            return 0 if v["ok"] or (v["ok"] is None and not v["problems"]) else 1
        if args.action == "apply":
            def confirm(p):
                if args.yes:
                    return True
                if as_json or not sys.stdin.isatty():
                    raise HelperError("refusing to apply without --yes in non-interactive mode")
                for st in p["steps"]:
                    print(f"  {st['kind']:<9} {st.get('change', '')}  {st['target']}")
                print(f"\nRecovery: {doc('recovery/LOGIN.md')} (restore: sudo sako-theme system login restore)")
                return input("Apply the SAKO login screen? [y/N] ").strip().lower() in ("y", "yes")
            result = apply(s, confirm)
            if out:
                out(result)
            else:
                st = result["status"]
                if st == "applied":
                    print(f"Applied. Transaction {result['tx']}. Log out to see it. "
                          "Undo: sudo sako-theme system login restore")
                elif st == "blocked":
                    for c in result["plan"]["checks"]:
                        if c["level"] == "fail":
                            print(f"  blocked: {c['id']}: {c['detail']}")
                elif st in ("cancelled", "nothing-to-do"):
                    print("Nothing was changed." if st == "cancelled" else "Already in place; nothing to do.")
                else:
                    print(f"Failed: {result['error']}")
                    _print_report(result["restore"])
            return {"applied": 0, "cancelled": 0, "nothing-to-do": 3, "blocked": 4}.get(result["status"], 2)
        if args.action == "restore":
            report = restore(s, args.tx)
            if out:
                out(report)
            else:
                _print_report(report)
            return 0 if not report["errors"] else 1
    except HelperError as exc:
        if out:
            out({"error": str(exc)})
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1
    raise HelperError(f"unknown action {args.action}")


def _print_report(report: dict) -> None:
    for line in report["restored"]:
        print("  restored " + line)
    for line in report["skipped"]:
        print("  skipped  " + line)
    for line in report["errors"]:
        print("  ERROR    " + line)
