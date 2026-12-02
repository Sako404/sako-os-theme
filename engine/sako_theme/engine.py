# SPDX-License-Identifier: AGPL-3.0-or-later
"""The installation engine shared by the CLI and the GUI.

Workflow per run: detect -> plan -> confirm -> backup -> apply -> verify,
and restore automatically if anything fails. Each run is a transaction with
its own directory under $XDG_STATE_HOME/sako-os-theme/transactions/<id>/.

Restoration guarantee (key level, not file level):
  * Every config key a component writes or declares in [capture] is recorded
    before the run, including "absent".
  * Right after a component is applied, the same keys are recorded again
    ("post" values).
  * Restore writes the previous value back only if the key still holds the
    post value. If the user changed it after installation, the key is left
    alone and reported as skipped (override with force=True).
  * Keys outside the captured set are never touched, so unrelated settings
    the user changes later survive a restore.
  * Installed files/directories are removed or replaced by their backup only
    if their content still matches what SAKO installed.
  * Whole-file safety copies ([capture] files) are kept for manual recovery
    and are never restored automatically.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from functools import cached_property
from pathlib import Path

from . import build as build_mod
from . import detect, kconfig
from . import tokens as tokens_mod
from .manifest import Component, KeyRef, discover, order
from .paths import CLI_NAME, Env, PathError, doc
from .render import render

INTERRUPTED_STATES = {"backup", "applying", "failed", "restoring"}
SAKO_WALLPAPER_MARK = "/wallpapers/SAKO-OS"


class EngineError(RuntimeError):
    pass


class SimulatedCrash(BaseException):
    """Test hook: behaves like a kill/power loss (not caught by the engine)."""


# --------------------------------------------------------------------------
# Context


@dataclass
class Context:
    env: Env
    components: dict[str, Component]
    tokens_path: Path
    log: list[str] = field(default_factory=list)

    @cached_property
    def tokens(self) -> tokens_mod.Tokens:
        return tokens_mod.load(self.tokens_path)

    def say(self, msg: str) -> None:
        self.log.append(msg)


def load_context(env: Env | None = None, components_dir: Path | None = None) -> Context:
    env = env or Env.from_environ()
    comps = discover(components_dir) if components_dir else discover()
    return Context(env, comps, env.repo / "tokens" / "sako.toml")


def _extra(ctx: Context) -> dict[str, str]:
    extra = {"path.data_home": str(ctx.env.data_home), "path.config_home": str(ctx.env.config_home)}
    mono = detect.first_font(list(ctx.tokens.get("font.mono_families")))
    if mono:
        extra["font.mono_installed"] = mono
    return extra


def desired_value(ctx: Context, raw: str | None, extra: dict[str, str]) -> str | None:
    if raw is None:
        return None
    if "@@font.mono_installed@@" in raw and "font.mono_installed" not in extra:
        raise EngineError("none of the fonts in font.mono_families is installed")
    return render(raw, ctx.tokens, extra)


# --------------------------------------------------------------------------
# Hashing and file helpers


def tree_hash(path: Path) -> str | None:
    if not path.exists():
        return None
    h = hashlib.sha256()
    if path.is_file():
        h.update(path.read_bytes())
        return h.hexdigest()
    for p in sorted(path.rglob("*")):
        if p.is_file():
            h.update(str(p.relative_to(path)).encode() + b"\0")
            h.update(p.read_bytes())
    return h.hexdigest()


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _read_json(path: Path, default=None):
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _copy_into_place(src: Path, dest: Path, kind: str) -> None:
    """Atomic for files; for directories, the swap is two renames."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name("." + dest.name + ".sako-tmp")
    if tmp.exists():
        shutil.rmtree(tmp) if tmp.is_dir() else tmp.unlink()
    if kind == "file":
        shutil.copy2(src, tmp)
        os.replace(tmp, dest)
        return
    shutil.copytree(src, tmp)
    old = dest.with_name("." + dest.name + ".sako-old")
    if old.exists():
        shutil.rmtree(old)
    if dest.exists():
        os.replace(dest, old)
    os.replace(tmp, dest)
    if old.exists():
        shutil.rmtree(old)


def _remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


# --------------------------------------------------------------------------
# Plasma wallpapers (desktop containments)


def _desktop_wallpapers(env: Env) -> dict[str, dict]:
    data = kconfig.parse(env, "plasma-org.kde.plasma.desktop-appletsrc")
    result = {}
    for group, keys in data.items():
        if len(group) == 2 and group[0] == "Containments":
            if keys.get("plugin") in ("org.kde.plasma.folder", "org.kde.desktopcontainment"):
                img = data.get(group + ("Wallpaper", "org.kde.image", "General"), {}).get("Image")
                result[group[1]] = {"plugin": keys.get("wallpaperplugin", "org.kde.image"), "image": img}
    return result


def _same_wallpapers(a: dict, b: dict) -> bool:
    norm = lambda m: {k: (v.get("plugin"), v.get("image") or None) for k, v in m.items()}
    return norm(a) == norm(b)


def _restore_wallpapers(ctx: Context, saved: dict[str, dict]) -> None:
    script = (
        "var m = " + json.dumps(saved) + ";"
        "var ds = desktops();"
        "for (var i = 0; i < ds.length; i++) {"
        " var d = ds[i]; var e = m[String(d.id)]; if (!e) continue;"
        " d.wallpaperPlugin = e.plugin || 'org.kde.image';"
        " d.currentConfigGroup = ['Wallpaper', 'org.kde.image', 'General'];"
        # No Image key before install means "the default wallpaper"; an empty
        # value is how Plasma expresses that (verified in a live session).
        " d.writeConfig('Image', e.image === null ? '' : e.image); }"
    )
    _run_tool(ctx, ["dbus-send", "--session", "--print-reply", "--dest=org.kde.plasmashell",
                    "--type=method_call", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript",
                    "string:" + script])


# --------------------------------------------------------------------------
# Plan


@dataclass
class Step:
    component: str
    kind: str  # asset | setting | action
    target: str
    current: str | None = None
    desired: str | None = None


@dataclass
class Plan:
    components: list[str]
    steps: list[Step] = field(default_factory=list)
    up_to_date: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def fingerprint(self) -> str:
        """Identifies exactly this plan. A frontend that showed a plan passes
        it back to install(expect=...), so the run applies what was confirmed
        and nothing else (the state may change between showing and applying)."""
        data = {"components": self.components, "steps": [asdict(s) for s in self.steps],
                "up_to_date": self.up_to_date, "blockers": self.blockers}
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        return {"components": self.components, "steps": [asdict(s) for s in self.steps],
                "up_to_date": self.up_to_date, "blockers": self.blockers, "warnings": self.warnings,
                "needs_root": False, "fingerprint": self.fingerprint()}


def _check_requirements(ctx: Context, comp: Component, plan: Plan) -> None:
    for tool in comp.tools:
        if shutil.which(tool) is None:
            plan.blockers.append(f"{comp.id}: required tool '{tool}' not found")
    if comp.plasma_min:
        have = detect.plasma_version()
        if have is None:
            plan.warnings.append(f"{comp.id}: Plasma version unknown (needs >= {comp.plasma_min})")
        elif detect.version_tuple(have) < detect.version_tuple(comp.plasma_min):
            plan.blockers.append(f"{comp.id}: Plasma {have} < required {comp.plasma_min}")
    themes = detect.icon_themes(ctx.env) if comp.icon_themes else set()
    for t in comp.icon_themes:
        if t not in themes:
            plan.blockers.append(f"{comp.id}: icon/cursor theme '{t}' is not installed")


def _probe_blockers(ctx: Context, comp: Component) -> list[str]:
    """Component-specific read-only pre-install checks ([requires] probe)."""
    if comp.probe == "kde-logout":
        from . import logout
        return [f"{comp.id}: {b}" for b in logout.blockers(ctx.env, comp)]
    return []


def _component_changes(ctx: Context, comp: Component, extra: dict) -> list[Step]:
    env, steps = ctx.env, []
    for a in comp.assets:
        src, dest = env.resolve(a.src, comp.path), env.resolve(a.dest, no_symlinks=True)
        if tree_hash(src) != tree_hash(dest):
            steps.append(Step(comp.id, "asset", str(dest), "present" if dest.exists() else None, a.src))
    for s in comp.settings:
        want = desired_value(ctx, s.value, extra)
        cur = _current(env, s.ref, want)
        if cur != want:
            steps.append(Step(comp.id, "setting", s.ref.label(), cur, want))
    verified = all(_current(env, k, desired_value(ctx, v, extra)) == desired_value(ctx, v, extra)
                   for k, v in comp.verify_keys)
    if steps or not verified:
        for act in comp.actions:
            args = [str(env.resolve(x)) if x.startswith("data:") else x for x in act.args]
            steps.append(Step(comp.id, "action", " ".join([act.tool, *args])))
    return steps


def _check_restorable(ctx: Context, comp: Component) -> None:
    """Refuse changes that the backup could not undo exactly."""
    env = ctx.env
    for k in comp.all_keys():
        if kconfig.is_flagged(env, k.file, k.group, k.key):
            raise EngineError(f"{k.label()} uses KConfig flags ([$e]/[$i]); it cannot be restored "
                              "exactly through kwriteconfig6, so it will not be changed")
    for g in comp.capture_groups:
        flagged = [key for grp, key in kconfig.parse(env, g.file).flagged if grp == tuple(g.group)]
        if flagged:
            raise EngineError(f"{g.file} [{']['.join(g.group)}] has flagged keys {flagged}; refusing")
    for a in comp.assets:
        env.resolve(a.dest, no_symlinks=True)


def _current(env: Env, ref: KeyRef, want: str | None) -> str | None:
    """Deletions are checked in the user file; values as KDE resolves them."""
    if want is None:
        return kconfig.read_key(env, ref.file, ref.group, ref.key)
    return kconfig.read_effective(env, ref.file, ref.group, ref.key)


def plan(ctx: Context, wanted: list[str], do_build: bool = True) -> Plan:
    ids = order(ctx.components, wanted)
    p = Plan(ids)
    try:
        extra = _extra(ctx)
    except Exception as exc:  # noqa: BLE001 - surfaced as a blocker
        p.blockers.append(str(exc))
        return p
    for cid in ids:
        comp = ctx.components[cid]
        if comp.scope != "user":
            p.blockers.append(f"{cid}: system component; the user-level installer never installs it. "
                              f"Build it with 'sako-theme build {cid}', install it with "
                              f"'sudo {CLI_NAME} system {comp.helper} apply' after reading "
                              f"{doc('recovery/' + comp.helper.upper() + '.md')}")
            continue
        _check_requirements(ctx, comp, p)
        p.blockers += _probe_blockers(ctx, comp)
        if do_build:
            try:
                build_mod.build_component(ctx.env, comp, ctx.tokens_path)
            except build_mod.BuildError as exc:
                p.blockers.append(f"{cid}: build failed: {exc}")
                continue
        try:
            _check_restorable(ctx, comp)
            steps = _component_changes(ctx, comp, extra)
        except (EngineError, PathError) as exc:
            p.blockers.append(f"{cid}: {exc}")
            continue
        if steps:
            p.steps += steps
        else:
            p.up_to_date.append(cid)
    return p


# --------------------------------------------------------------------------
# Transactions


@contextmanager
def _lock(env: Env):
    env.state_dir.mkdir(parents=True, exist_ok=True)
    fh = open(env.state_dir / "lock", "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise EngineError("another sako-theme run is in progress") from None
    try:
        yield
    finally:
        fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()


def lock_held(env: Env) -> bool:
    """True while another sako-theme run holds the lock. Read-only: never
    creates the state directory or the lock file."""
    path = env.state_dir / "lock"
    if not path.exists():
        return False
    with open(path) as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fh, fcntl.LOCK_UN)
    return False


def _tx_dir(env: Env, tx: str) -> Path:
    if not tx.replace("-", "").isdigit():
        raise EngineError(f"invalid transaction id {tx!r}")
    return env.state_dir / "transactions" / tx


def transactions(env: Env) -> list[dict]:
    base = env.state_dir / "transactions"
    if not base.exists():
        return []
    return [_read_json(d / "tx.json") for d in sorted(base.iterdir()) if (d / "tx.json").exists()]


def interrupted(env: Env) -> list[str]:
    return [t["id"] for t in transactions(env) if t["status"] in INTERRUPTED_STATES]


def _new_tx_id(env: Env) -> str:
    base = time.strftime("%Y%m%d-%H%M%S")
    tx, n = base, 1
    while (env.state_dir / "transactions" / tx).exists():
        n += 1
        tx = f"{base}-{n}"
    return tx


def _set_status(txd: Path, status: str, **extra) -> None:
    meta = _read_json(txd / "tx.json", {})
    meta.update(status=status, updated=time.strftime("%Y-%m-%dT%H:%M:%S"), **extra)
    _write_json(txd / "tx.json", meta)


def _journal(txd: Path, event: str, **data) -> None:
    with open(txd / "journal.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.time(), "event": event, **data}) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _key_dict(k: KeyRef) -> dict:
    return {"file": k.file, "group": list(k.group), "key": k.key}


def _snapshot(ctx: Context, comp: Component, extra: dict) -> dict:
    env = ctx.env
    snap = {
        "keys": [{**_key_dict(k), "value": kconfig.read_key(env, k.file, k.group, k.key),
                  "flagged": kconfig.is_flagged(env, k.file, k.group, k.key)}
                 for k in comp.all_keys()],
        "groups": [{"file": g.file, "group": list(g.group),
                    "values": kconfig.read_group(env, g.file, g.group),
                    "flagged": sorted(key for grp, key in kconfig.parse(env, g.file).flagged
                                      if grp == tuple(g.group))} for g in comp.capture_groups],
        "assets": {},
        "wallpapers": _desktop_wallpapers(env) if comp.capture_wallpapers else None,
        "config_files": {f: kconfig.config_path(env, f).exists() for f in _config_files(comp)},
    }
    for a in comp.assets:
        dest = env.resolve(a.dest, no_symlinks=True)
        snap["assets"][str(dest)] = tree_hash(dest)
    return snap


def _config_files(comp: Component) -> list[str]:
    files = {k.file for k in comp.all_keys()} | {g.file for g in comp.capture_groups}
    return sorted(files)


def _backup_component(ctx: Context, comp: Component, txd: Path, extra: dict) -> dict:
    env = ctx.env
    snap = _snapshot(ctx, comp, extra)
    assets = []
    for i, a in enumerate(comp.assets):
        dest = env.resolve(a.dest, no_symlinks=True)
        entry = {"dest": str(dest), "kind": a.kind, "existed": dest.exists(), "backup": None,
                 "backup_hash": None}
        if dest.exists():
            rel = f"assets/{comp.id}/{i}-{dest.name}"
            target = txd / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_dir():
                shutil.copytree(dest, target, symlinks=True)
            else:
                shutil.copy2(dest, target)
            entry["backup"] = rel
            entry["backup_hash"] = tree_hash(target)
        assets.append(entry)
    files = []
    for ref in comp.capture_files:
        path = env.resolve(ref)
        if path.is_file():
            rel = f"files/{comp.id}/{ref.split(':', 1)[1]}"
            (txd / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, txd / rel)
            files.append({"path": str(path), "backup": rel})
    snap["asset_backups"] = assets
    snap["safety_copies"] = files
    return snap


def _run_tool(ctx: Context, cmd: list[str]) -> None:
    ctx.say("run: " + " ".join(cmd[:3]) + (" ..." if len(cmd) > 3 else ""))
    proc = subprocess.run(cmd, env=ctx.env.subprocess_env(), capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise EngineError(f"{cmd[0]} failed ({proc.returncode}): {(proc.stderr or proc.stdout).strip()[:300]}")


def _apply_component(ctx: Context, comp: Component, txd: Path, extra: dict) -> None:
    env = ctx.env
    for a in comp.assets:
        src, dest = env.resolve(a.src, comp.path), env.resolve(a.dest, no_symlinks=True)
        if not src.exists():
            raise EngineError(f"{comp.id}: build output missing: {a.src}")
        _journal(txd, "asset", component=comp.id, dest=str(dest))
        _copy_into_place(src, dest, a.kind)
    for s in comp.settings:
        value = desired_value(ctx, s.value, extra)
        _journal(txd, "setting", component=comp.id, key=s.ref.label())
        kconfig.write_key(env, s.ref.file, s.ref.group, s.ref.key, value, notify=s.notify)
    for act in comp.actions:
        args = [str(env.resolve(x)) if x.startswith("data:") else x for x in act.args]
        if act.reset:
            _journal(txd, "reset", component=comp.id, key=act.reset.label())
            kconfig.write_key(env, act.reset.file, act.reset.group, act.reset.key, None)
        _journal(txd, "action", component=comp.id, tool=act.tool)
        _run_tool(ctx, [act.tool, *args])


def verify_component(ctx: Context, comp: Component, extra: dict | None = None,
                     installed_hashes: dict | None = None) -> list[str]:
    """Problems with an applied component. Right after applying, files are
    compared with the build output. For `status`, `installed_hashes` (from the
    transaction's post-install record) is the reference instead: "changed
    since installation" must not depend on a build cache that may be empty
    (an installed copy builds into ~/.cache, which can be cleared)."""
    env = ctx.env
    extra = extra if extra is not None else _extra(ctx)
    problems = []
    for s in comp.settings:
        want = desired_value(ctx, s.value, extra)
        got = _current(env, s.ref, want)
        if got != want:
            problems.append(f"{s.ref.label()}: expected {want!r}, found {got!r}")
    for k, v in comp.verify_keys:
        want = desired_value(ctx, v, extra)
        got = _current(env, k, want)
        if got != want:
            problems.append(f"{k.label()}: expected {want!r}, found {got!r}")
    for a in comp.assets:
        src, dest = env.resolve(a.src, comp.path), env.resolve(a.dest, no_symlinks=True)
        if installed_hashes is not None and str(dest) in installed_hashes:
            if tree_hash(dest) != installed_hashes[str(dest)]:
                problems.append(f"{dest}: " + ("missing" if not dest.exists() else "changed since installation"))
        elif installed_hashes is not None and not src.exists():
            if not dest.exists():
                problems.append(f"{dest}: missing")
            # No record and no build output to compare with: nothing to claim.
        elif tree_hash(dest) != tree_hash(src):
            problems.append(f"{dest}: content differs from build output")
    for ref in comp.verify_files:
        if not env.resolve(ref).exists():
            problems.append(f"{ref}: missing")
    return problems


def install(ctx: Context, wanted: list[str], confirm=lambda plan: True, fail_after: str | None = None,
            expect: str | None = None) -> dict:
    """Install components. `expect` is the fingerprint of the plan the user
    confirmed; if the plan differs now, nothing is changed ("plan-changed").
    `fail_after` is a test hook that simulates a crash or failure after the
    named component has been applied."""
    env = ctx.env
    with _lock(env):
        stuck = interrupted(env)
        if stuck:
            raise EngineError(f"interrupted transaction(s) {stuck}; run 'sako-theme recover' first")
        p = plan(ctx, wanted)
        if p.blockers:
            return {"status": "blocked", "plan": p.to_dict()}
        if expect is not None and p.fingerprint() != expect:
            return {"status": "plan-changed", "plan": p.to_dict()}
        todo = [c for c in p.components if c not in p.up_to_date]
        if not todo:
            return {"status": "nothing-to-do", "plan": p.to_dict()}
        if not confirm(p):
            return {"status": "cancelled", "plan": p.to_dict()}
        extra = _extra(ctx)
        tx = _new_tx_id(env)
        txd = _tx_dir(env, tx)
        txd.mkdir(parents=True)
        _write_json(txd / "tx.json", {"id": tx, "components": todo, "status": "backup",
                                      "created": time.strftime("%Y-%m-%dT%H:%M:%S")})
        backup = {cid: _backup_component(ctx, ctx.components[cid], txd, extra) for cid in todo}
        _write_json(txd / "backup.json", backup)
        os.sync()  # backups must be on disk before the first change
        _set_status(txd, "applying")
        post: dict = {}
        failed: str | None = None
        error = None
        for cid in todo:
            comp = ctx.components[cid]
            try:
                _journal(txd, "start", component=cid)
                _apply_component(ctx, comp, txd, extra)
                if fail_after == cid:
                    raise EngineError(f"simulated failure after {cid}")
                if fail_after == "crash:" + cid:
                    raise SimulatedCrash(cid)
                problems = verify_component(ctx, comp, extra)
                post[cid] = _snapshot(ctx, comp, extra)
                _write_json(txd / "post.json", post)
                if problems:
                    raise EngineError(f"{cid}: verification failed: " + "; ".join(problems))
                _journal(txd, "done", component=cid)
            except Exception as exc:  # noqa: BLE001 - every failure triggers restore
                failed, error = cid, str(exc)
                _journal(txd, "failed", component=cid, error=error)
                break
        if failed is None:
            _set_status(txd, "applied")
            installed = _read_json(env.state_dir / "installed.json", {})
            for cid in todo:
                installed[cid] = {"tx": tx, "version": ctx.components[cid].version}
            _write_json(env.state_dir / "installed.json", installed)
            return {"status": "installed", "tx": tx, "plan": p.to_dict(), "log": ctx.log}
        _set_status(txd, "failed", error=error)
        # Restore inside the same lock: no other run can start in between.
        report = _restore(ctx, tx, None, False)
    return {"status": "failed-restored" if not report["errors"] else "failed-restore-incomplete",
            "tx": tx, "error": error, "restore": report, "log": ctx.log}


# --------------------------------------------------------------------------
# Restore


def restore(ctx: Context, tx: str, only: list[str] | None = None, force: bool = False,
            _crash_after: str | None = None, dry_run: bool = False) -> dict:
    """Undo a transaction. Idempotent: running it again, or after it was
    interrupted, converges on the same state and reports nothing new.
    dry_run: report what would be restored or skipped, change nothing."""
    with _lock(ctx.env):
        return _restore(ctx, tx, only, force, _crash_after, dry_run)


def _restore(ctx: Context, tx: str, only: list[str] | None, force: bool,
             _crash_after: str | None = None, dry_run: bool = False) -> dict:
    env = ctx.env
    txd = _tx_dir(env, tx)
    meta = _read_json(txd / "tx.json")
    if meta is None:
        raise EngineError(f"unknown transaction {tx}")
    backup = _read_json(txd / "backup.json", {})
    post = _read_json(txd / "post.json", {})
    report = {"tx": tx, "restored": [], "skipped": [], "errors": [], "dry_run": dry_run}
    if not dry_run:
        _set_status(txd, "restoring", restoring=only)
    already = set(meta.get("restored_components") or [])
    comps = [c for c in reversed(meta["components"]) if c in backup and (only is None or c in only)
             and (force or c not in already)]
    for cid in comps:
        snap, after = backup[cid], post.get(cid)
        try:
            _restore_component(ctx, cid, snap, after, txd, force, report, dry_run)
        except Exception as exc:  # noqa: BLE001
            report["errors"].append(f"{cid}: {exc}")
        if _crash_after == cid:
            raise SimulatedCrash(cid)
    for k in ("restored", "skipped", "errors"):
        report[k] = list(dict.fromkeys(report[k]))
    if dry_run:
        report["components"] = comps
        return report
    installed = _read_json(env.state_dir / "installed.json", {})
    for cid in comps:
        if installed.get(cid, {}).get("tx") == tx:
            installed.pop(cid)
    _write_json(env.state_dir / "installed.json", installed)
    done = sorted(set(meta.get("restored_components", [])) | set(comps))
    remaining = [c for c in meta["components"] if c not in done]
    status = "restore-incomplete" if report["errors"] else ("restored" if not remaining else "partially-restored")
    _set_status(txd, status, restored_components=done, restoring=None)
    return report


def _restore_key(ctx, file, group, key, prev, post_val, post_known, force, report, cid, dry_run=False):
    cur = kconfig.read_key(ctx.env, file, tuple(group), key)
    label = f"{file} [{']['.join(group)}] {key}"
    if cur == prev:
        return
    if post_known and cur != post_val and not force:
        report["skipped"].append(f"{cid}: {label} changed after install (now {cur!r}); left as is")
        return
    if not dry_run:
        kconfig.write_key(ctx.env, file, tuple(group), key, prev, notify=True)
    report["restored"].append(f"{cid}: {label} -> {prev!r}")


def _restore_component(ctx: Context, cid: str, snap: dict, after: dict | None, txd: Path,
                       force: bool, report: dict, dry_run: bool = False) -> None:
    env = ctx.env
    comp = ctx.components.get(cid)
    post_keys = {(k["file"], tuple(k["group"]), k["key"]): k["value"] for k in (after or {}).get("keys", [])}

    # 1. A tool-based restore first (e.g. re-apply the previous cursor theme so
    #    the tool's side effects - GTK settings, running apps - follow).
    # Keys a dry run assumes the restore tool puts back (the real run then
    # finds them already restored in step 3 and reports nothing for them).
    by_tool: set[tuple] = set()
    if comp and comp.restore_action:
        ref = comp.restore_action.arg_from
        prev = next((k["value"] for k in snap["keys"]
                     if (k["file"], tuple(k["group"]), k["key"]) == (ref.file, ref.group, ref.key)), None)
        cur = kconfig.read_key(env, ref.file, ref.group, ref.key)
        post_val = post_keys.get((ref.file, ref.group, ref.key))
        user_changed = after is not None and cur != post_val and cur != prev
        if prev and cur != prev and (force or not user_changed) and _valid_name(prev):
            try:
                if dry_run:
                    by_tool.add((ref.file, tuple(ref.group), ref.key))
                else:
                    _run_tool(ctx, [comp.restore_action.tool, prev])
                report["restored"].append(f"{cid}: {comp.restore_action.tool} {prev}")
            except EngineError as exc:
                # e.g. the previous theme was uninstalled meanwhile: fall back
                # to restoring the config keys only (step 3 below).
                report["skipped"].append(f"{cid}: {comp.restore_action.tool} {prev} failed ({exc}); "
                                         "restored config keys only")

    # 2. Desktop wallpapers: only if the desktops still show SAKO wallpaper.
    if snap.get("wallpapers") and not _same_wallpapers(_desktop_wallpapers(env), snap["wallpapers"]):
        current = _desktop_wallpapers(env)
        sako_now = any(SAKO_WALLPAPER_MARK in (v.get("image") or "") for v in current.values())
        if sako_now or force:
            if not dry_run:
                _restore_wallpapers(ctx, snap["wallpapers"])
            report["restored"].append(f"{cid}: desktop wallpapers")
        else:
            report["skipped"].append(f"{cid}: desktop wallpaper changed after install; left as is")

    # 3. Individual keys.
    for k in snap["keys"]:
        key_id = (k["file"], tuple(k["group"]), k["key"])
        if key_id in by_tool:
            continue
        if k.get("flagged"):
            report["skipped"].append(f"{cid}: {k['file']} {k['key']} has KConfig flags; restore it "
                                     "manually from the safety copy if needed")
            continue
        _restore_key(ctx, k["file"], k["group"], k["key"], k["value"], post_keys.get(key_id),
                     after is not None, force, report, cid, dry_run)

    # 4. Whole groups (key by key, including keys that did not exist before).
    post_groups = {(g["file"], tuple(g["group"])): g["values"] for g in (after or {}).get("groups", [])}
    for g in snap["groups"]:
        gid = (g["file"], tuple(g["group"]))
        before, post_vals = g["values"], post_groups.get(gid, {})
        current = kconfig.read_group(env, g["file"], tuple(g["group"]))
        for key in sorted(set(before) | set(post_vals) | set(current)):
            if key not in before and key not in post_vals:
                continue  # added by someone else after install
            _restore_key(ctx, g["file"], g["group"], key, before.get(key), post_vals.get(key),
                         after is not None, force, report, cid, dry_run)

    # 4b. Config files that did not exist before and are now empty: KConfig
    #     leaves an empty file behind after the last key is deleted.
    for file, existed in snap.get("config_files", {}).items() if not dry_run else ():
        path = kconfig.config_path(env, file)
        if not existed and path.exists() and not any(kconfig.parse(env, file).values()):
            path.unlink()

    # 5. Files and directories.
    post_assets = (after or {}).get("assets", {})
    pre_assets = snap.get("assets", {})
    for a in snap["asset_backups"]:
        dest = Path(a["dest"])
        for leftover in (dest.with_name("." + dest.name + ".sako-tmp"),
                         dest.with_name("." + dest.name + ".sako-old")):
            if leftover.exists() and not dry_run:
                _remove(leftover)  # half-finished swap from an interrupted run
        cur_hash = tree_hash(dest)
        if cur_hash == pre_assets.get(a["dest"]):
            continue  # already in the pre-install state (e.g. second restore)
        if after is not None and cur_hash != post_assets.get(a["dest"]) and not force:
            report["skipped"].append(f"{cid}: {dest} changed after install; left as is")
            continue
        if a["existed"]:
            src = txd / a["backup"]
            if a.get("backup_hash") and tree_hash(src) != a["backup_hash"]:
                raise EngineError(f"backup of {dest} is damaged; not restoring it")
            if not dry_run:
                _copy_into_place(src, dest, a["kind"])
            report["restored"].append(f"{cid}: {dest} restored from backup")
        elif dest.exists():
            if not dry_run:
                _remove(dest)
            report["restored"].append(f"{cid}: {dest} removed")


def _valid_name(value: str) -> bool:
    return bool(re.match(r"^[A-Za-z0-9_.-]+$", value))


def recover(ctx: Context) -> list[dict]:
    """Restore every interrupted transaction (crash, power loss, kill). One
    lock for the whole run, so no install can start between two restores."""
    with _lock(ctx.env):
        return [_restore(ctx, tx, None, False) for tx in interrupted(ctx.env)]


def uninstall_steps(ctx: Context, ids: list[str]) -> list[dict]:
    """The transactions uninstall() would restore, newest first. Read-only."""
    installed = _read_json(ctx.env.state_dir / "installed.json", {})
    for cid in ids:
        if cid not in installed:
            raise EngineError(f"{cid} is not installed")
    steps = []
    for meta in sorted(transactions(ctx.env), key=lambda t: t["id"], reverse=True):
        done = set(meta.get("restored_components") or [])
        wanted = [c for c in ids if c in meta.get("components", []) and c not in done]
        if wanted and meta.get("status") != "failed-restored":
            steps.append({"tx": meta["id"], "components": wanted})
    return steps


def uninstall(ctx: Context, ids: list[str], force: bool = False) -> list[dict]:
    """Return the given components to their state before the *first* SAKO
    install: every transaction that touched them is restored, newest first
    (a later re-install's backup only holds the earlier SAKO state). One lock
    for the whole run."""
    with _lock(ctx.env):
        return [_restore(ctx, s["tx"], s["components"], force) for s in uninstall_steps(ctx, ids)]


def _newer(available: str, installed: str | None) -> bool:
    def key(v):
        return tuple(int(x) if x.isdigit() else 0 for x in str(v).split("."))
    return bool(installed) and key(available) > key(installed)


def status(ctx: Context) -> dict:
    installed = _read_json(ctx.env.state_dir / "installed.json", {})
    try:
        extra = _extra(ctx)
    except Exception:  # noqa: BLE001
        extra = {}
    comps = {}
    for cid, comp in ctx.components.items():
        if comp.scope != "user":
            comps[cid] = {"name": comp.name, "installed": False, "scope": comp.scope,
                          "see": f"sako-theme system {comp.helper} status"}
            continue
        entry = {"name": comp.name, "installed": cid in installed, "available_version": comp.version}
        if cid in installed:
            entry.update(installed[cid])
            # A newer package ships a newer component: re-install to update
            # (the plan shows exactly what changes).
            entry["update_available"] = _newer(comp.version, installed[cid].get("version"))
            try:
                post = _read_json(_tx_dir(ctx.env, installed[cid]["tx"]) / "post.json", {}) \
                    if "tx" in installed[cid] else {}
                hashes = (post.get(cid) or {}).get("assets") or {}
                entry["drift"] = verify_component(ctx, comp, extra, installed_hashes=hashes)
            except Exception as exc:  # noqa: BLE001
                entry["drift"] = [str(exc)]
        comps[cid] = entry
    return {"components": comps, "interrupted": interrupted(ctx.env), "busy": lock_held(ctx.env)}
