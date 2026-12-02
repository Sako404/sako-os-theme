# SPDX-License-Identifier: AGPL-3.0-or-later
"""`sako-theme` command line interface. Every command supports --json."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, contrast, detect, engine, report, terminal
from . import tokens as tokens_mod
from .build import build_component
from .manifest import ManifestError

EXIT_OK, EXIT_ERROR, EXIT_RESTORED, EXIT_NOTHING, EXIT_UNSUPPORTED, EXIT_PLAN_CHANGED = 0, 1, 2, 3, 4, 5


class Out:
    def __init__(self, as_json: bool):
        self.json = as_json
        self.color = not as_json and sys.stdout.isatty() and "NO_COLOR" not in os.environ

    def _c(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def head(self, text: str) -> None:
        print(self._c("1;38;2;0;166;200", text))

    def ok(self, text: str) -> str:
        return self._c("38;2;74;222;128", text)

    def warn(self, text: str) -> str:
        return self._c("38;2;251;191;36", text)

    def bad(self, text: str) -> str:
        return self._c("38;2;248;113;113", text)

    def dim(self, text: str) -> str:
        return self._c("38;2;148;163;184", text)

    def emit(self, data) -> None:
        print(json.dumps(data, indent=2, default=str))


def _ids(ctx, args) -> list[str]:
    if getattr(args, "all", False):
        # --all means every user-level component; system components (boot
        # splash, ...) and "explicit" ones (logout screen: it overrides a
        # session service) are never included implicitly.
        if args.cmd == "build":
            return sorted(ctx.components)
        return sorted(c for c, comp in ctx.components.items() if comp.scope == "user" and not comp.explicit)
    if not args.components:
        if args.cmd in ("install", "plan", "dry-run") and not getattr(args, "json", False) \
                and sys.stdin.isatty() and sys.stdout.isatty():
            return _pick(ctx)
        raise SystemExit("name components or use --all (see 'sako-theme list')")
    return args.components


def _pick(ctx) -> list[str]:
    """Interactive checklist for a terminal: numbers, 'all' or empty to cancel.
    System components are listed but cannot be picked (separate privileged step)."""
    user = sorted(c for c, comp in ctx.components.items() if comp.scope == "user")
    print("Components:")
    for i, cid in enumerate(user, 1):
        comp = ctx.components[cid]
        extra = " [optional]" if comp.optional else ""
        extra += " [only when picked]" if comp.explicit else ""
        extra += f" (needs {', '.join(comp.depends_on)})" if comp.depends_on else ""
        print(f"  {i}. {cid:<12} {comp.name}{extra}")
    for cid, comp in sorted(ctx.components.items()):
        if comp.scope != "user":
            print(f"  -  {cid:<12} {comp.name} (system: 'sako-theme system {comp.helper}')")
    answer = input("Pick numbers (e.g. 1 3), 'all', or Enter to cancel: ").strip().lower()
    if not answer:
        raise SystemExit("cancelled; nothing was changed")
    if answer == "all":
        return [c for c in user if not ctx.components[c].explicit]
    picked = []
    for tok in answer.replace(",", " ").split():
        if not tok.isdigit() or not 1 <= int(tok) <= len(user):
            raise SystemExit(f"invalid choice {tok!r}; nothing was changed")
        picked.append(user[int(tok) - 1])
    return list(dict.fromkeys(picked))


def _print_plan(out: Out, plan: dict) -> None:
    out.head("SAKO OS Theme — plan")
    for step in plan["steps"]:
        kind = step["kind"]
        if kind == "setting":
            line = f"{step['target']}: {step['current']!r} -> {step['desired']!r}"
        elif kind == "asset":
            line = f"install {step['target']}" + (" (replaces existing)" if step["current"] else "")
        else:
            line = f"run {step['target']}"
        print(f"  {step['component']:<12} user  {line}")
    for cid in plan["up_to_date"]:
        print(f"  {cid:<12} {out.ok('up to date')}")
    for w in plan["warnings"]:
        print("  " + out.warn("warning: " + w))
    for b in plan["blockers"]:
        print("  " + out.bad("blocked: " + b))


def cmd_detect(ctx, args, out):
    data = detect.report(ctx.env)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head("SAKO OS Theme — detect (read-only)")
    for k, v in data.items():
        print(f"  {k:<20} {v}")
    return EXIT_OK


def cmd_list(ctx, args, out):
    data = [{"id": c.id, "name": c.name, "scope": c.scope, "version": c.version,
             "depends_on": list(c.depends_on), "description": c.description, "optional": c.optional, "explicit": c.explicit}
            for c in ctx.components.values()]
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head("SAKO OS Theme — components")
    for c in data:
        deps = f" (needs {', '.join(c['depends_on'])})" if c["depends_on"] else ""
        deps += " [optional]" if c["optional"] else ""
        deps += " [only when named, never --all]" if c["explicit"] else ""
        print(f"  {c['id']:<12} {c['scope']:<6} {c['name']}{deps}")
        print("               " + out.dim(c["description"]))
    return EXIT_OK


def cmd_plan(ctx, args, out):
    plan = engine.plan(ctx, _ids(ctx, args)).to_dict()
    if out.json:
        out.emit(plan)
    else:
        _print_plan(out, plan)
    if plan["blockers"]:
        return EXIT_UNSUPPORTED
    return EXIT_NOTHING if not plan["steps"] else EXIT_OK


def cmd_install(ctx, args, out):
    def confirm(plan):
        if args.yes:
            return True
        if out.json or not sys.stdin.isatty():
            raise SystemExit("refusing to install without --yes in non-interactive mode")
        _print_plan(out, plan.to_dict())
        print(out.dim(f"Backup -> {ctx.env.state_dir}/transactions/<id>"))
        return input("Proceed? [y/N] ").strip().lower() in ("y", "yes")

    if args.expect_plan and not args.yes:
        raise SystemExit("--expect-plan is for frontends that confirmed the plan themselves; add --yes")
    result = engine.install(ctx, _ids(ctx, args), confirm, expect=args.expect_plan)
    if out.json:
        out.emit(result)
    else:
        status = result["status"]
        if status == "installed":
            print(out.ok(f"Installed. Transaction {result['tx']}. Undo: sako-theme restore {result['tx']}"))
        elif status == "nothing-to-do":
            print(out.ok("Nothing to do: everything is up to date."))
        elif status == "blocked":
            _print_plan(out, result["plan"])
        elif status == "cancelled":
            print("Cancelled. Nothing was changed.")
        elif status == "plan-changed":
            print(out.warn("The plan changed since it was confirmed. Nothing was changed; review it again:"))
            _print_plan(out, result["plan"])
        else:
            print(out.bad(f"Failed: {result.get('error')}"))
            _print_restore(out, result["restore"])
    return {"installed": EXIT_OK, "nothing-to-do": EXIT_NOTHING, "blocked": EXIT_UNSUPPORTED,
            "cancelled": EXIT_OK, "plan-changed": EXIT_PLAN_CHANGED}.get(result["status"], EXIT_RESTORED)


def _print_restore(out, report):
    verb = "would restore " if report.get("dry_run") else "restored "
    for line in report["restored"]:
        print("  " + out.ok(verb) + line)
    for line in report["skipped"]:
        print("  " + out.warn("skipped  ") + line)
    for line in report["errors"]:
        print("  " + out.bad("error    ") + line)


def cmd_status(ctx, args, out):
    data = engine.status(ctx)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head("SAKO OS Theme — status")
    for cid, entry in data["components"].items():
        if entry.get("scope") == "system":
            print(f"  {cid:<12} {out.dim('system component: ' + entry['see'])}")
        elif not entry["installed"]:
            print(f"  {cid:<12} {out.dim('not installed')}")
        elif entry.get("drift"):
            print(f"  {cid:<12} {out.warn('drifted')} (tx {entry['tx']})")
            for d in entry["drift"]:
                print("               " + d)
        else:
            upd = (" " + out.warn(f"update available: v{entry['available_version']} "
                                  f"(sako-theme plan {cid})")) if entry.get("update_available") else ""
            print(f"  {cid:<12} {out.ok('installed')} (tx {entry['tx']}, v{entry['version']}){upd}")
    for tx in data["interrupted"]:
        print(out.bad(f"  interrupted transaction {tx}: run 'sako-theme recover'"))
    if data.get("busy"):
        print(out.warn("  another sako-theme run is in progress"))
    return EXIT_OK


def cmd_validate(ctx, args, out):
    data = engine.status(ctx)
    bad = {c: e["drift"] for c, e in data["components"].items() if e["installed"] and e.get("drift")}
    if out.json:
        out.emit({"ok": not bad, "drift": bad})
    else:
        print(out.ok("All installed components verified.") if not bad else out.warn(f"Drift in: {', '.join(bad)}"))
    return EXIT_OK if not bad else EXIT_ERROR


def cmd_backups(ctx, args, out):
    data = engine.transactions(ctx.env)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head("SAKO OS Theme — transactions")
    for t in data:
        print(f"  {t['id']}  {t['status']:<20} {', '.join(t['components'])}")
    return EXIT_OK


def cmd_restore(ctx, args, out):
    rep = engine.restore(ctx, args.tx, only=args.component or None, force=args.force, dry_run=args.dry_run)
    if out.json:
        out.emit(rep)
    else:
        if args.dry_run:
            out.head(f"SAKO OS Theme — restore {args.tx} (dry run, nothing changed)")
        _print_restore(out, rep)
        if args.dry_run and not (rep["restored"] or rep["skipped"] or rep["errors"]):
            print("  nothing to restore")
    return EXIT_OK if not rep["errors"] else EXIT_ERROR


def cmd_uninstall(ctx, args, out):
    if args.dry_run:
        steps = engine.uninstall_steps(ctx, args.components)
        if out.json:
            return out.emit({"dry_run": True, "transactions": steps}) or EXIT_OK
        out.head("SAKO OS Theme — uninstall (dry run, nothing changed)")
        for s in steps:
            print(f"  restore {s['tx']}  {', '.join(s['components'])}")
        print(out.dim("  details per transaction: sako-theme restore <tx> --dry-run --component <id>"))
        return EXIT_OK
    reports = engine.uninstall(ctx, args.components, force=args.force)
    if out.json:
        out.emit(reports)
    else:
        for r in reports:
            _print_restore(out, r)
    return EXIT_OK if not any(r["errors"] for r in reports) else EXIT_ERROR


def cmd_recover(ctx, args, out):
    reports = engine.recover(ctx)
    if out.json:
        out.emit(reports)
    elif not reports:
        print(out.ok("No interrupted transactions."))
    else:
        for r in reports:
            print(f"Recovered {r['tx']}:")
            _print_restore(out, r)
    return EXIT_OK if not any(r["errors"] for r in reports) else EXIT_ERROR


def cmd_build(ctx, args, out):
    written = []
    for cid in _ids(ctx, args):
        written += [str(p) for p in build_component(ctx.env, ctx.components[cid], ctx.tokens_path)]
    if out.json:
        out.emit(written)
    else:
        print(f"Built {len(written)} file(s) into {ctx.env.build_dir}")
    return EXIT_OK


def cmd_contrast(ctx, args, out):
    results = contrast.check(tokens_mod.load_data(ctx.tokens_path))
    if out.json:
        out.emit([r.__dict__ for r in results])
    else:
        out.head("SAKO OS Theme — contrast contract")
        for r in results:
            target = f">= {r.minimum}" if r.minimum else "< 3.0 (forbidden)"
            mark = out.ok("pass") if r.ok else out.bad("FAIL")
            print(f"  {mark}  {r.variant:<14} {r.ratio:5.2f} {target:<18} {r.fg} on {r.bg} — {r.role}")
    return EXIT_OK if all(r.ok for r in results) else EXIT_ERROR


def cmd_audit(ctx, args, out):
    data = report.audit(ctx)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head("SAKO OS Theme — current appearance (read-only)")
    for s in data["settings"]:
        mark = out.ok(" SAKO: " + ", ".join(s["sako"])) if s["sako"] else ""
        print(f"  {s['area']:<22} {s['value'] if s['value'] is not None else out.dim('(default)')}{mark}")
    for w in data["desktop_wallpapers"]:
        print(f"  {'Desktop ' + w['desktop'] + ' wallpaper':<22} {w['image'] or out.dim('(default)')}"
              + (out.ok(" SAKO") if w["sako"] else ""))
    print(f"  {'Boot splash':<22} {data['boot_splash']}")
    print(f"  {'Display manager':<22} {data['display_manager']}")
    return EXIT_OK


def cmd_doctor(ctx, args, out):
    data = report.doctor(ctx)
    if out.json:
        out.emit(data)
    else:
        out.head("SAKO OS Theme — doctor (read-only)")
        paint = {"ok": out.ok, "warn": out.warn, "fail": out.bad, "info": out.dim}
        for c in data["checks"]:
            print(f"  {paint[c['level']](c['level'].upper()):<6} {c['id']:<22} {c['detail']}")
            if c["hint"] and c["level"] != "ok":
                print("         " + out.dim(c["hint"]))
    return EXIT_OK if data["ok"] else EXIT_ERROR


def cmd_preview(ctx, args, out):
    data = report.preview(ctx, args.component)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head(f"SAKO OS Theme — preview: {data['name']}")
    print("  " + data["description"])
    for s in data["swatches"]:
        print(f"  {s['scheme']}: " + "  ".join(f"{c['role']} {c['hex']}" for c in s["colors"]))
    for img in data["images"]:
        print(f"  image  {img['path']}")
    for q in data["qml"]:
        print(f"  qml    {q}")
    for s in data["settings"]:
        print(f"  set    {s['key']} = {s['value']!r}")
    for a in data["actions"]:
        print(f"  run    {a}")
    return EXIT_OK


def cmd_about(ctx, args, out):
    data = report.about(ctx)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head(f"{data['name']} {data['version']} — {data['project']}")
    print(f"  {data['slogan']}")
    print(f"  {data['copyright']}")
    print(f"  Licence: {data['license']}")
    print(f"  Home: {data['homepage']}" + (" (not published yet)" if not data["homepage_published"] else ""))
    print(f"  JSON contract: v{data['json_contract']}")
    return EXIT_OK


_TT_EXIT = {terminal.TT_OK: EXIT_OK, terminal.TT_RESTORED: EXIT_RESTORED, terminal.TT_NOTHING: EXIT_NOTHING,
            terminal.TT_BLOCKED: EXIT_UNSUPPORTED, terminal.TT_PLAN_CHANGED: EXIT_PLAN_CHANGED}


def _tt_exit(res: dict) -> int:
    if res["result"] is None:
        return EXIT_ERROR  # no valid contract document, whatever its exit code
    return _TT_EXIT.get(res["exit_code"], EXIT_ERROR)


def _print_tt_plan(out: Out, doc: dict) -> None:
    sel = ", ".join(doc.get("terminals") or []) or "prompt only (no terminal)"
    out.head(f"SAKO Terminal Theme {doc.get('version', '?')} — plan for {sel}")
    for st in doc.get("steps", []):
        mark = out.dim if st.get("status") == "unchanged" else (out.warn if st.get("status") == "skip-modified"
                                                                 else out.ok)
        print(f"  {mark(str(st.get('status', '?'))):<14} {st.get('label') or st.get('target')}")
    deps = doc.get("deps") or {}
    for name in deps.get("missing", []):
        print("  " + out.bad(f"missing program: {name}"))
    for p_ in doc.get("problems", []):
        print("  " + out.warn(p_))
    if doc.get("status") == "blocked":
        print("  " + out.bad("blocked: install the missing programs yourself first; nothing was changed"))
    print(out.dim(f"  plan fingerprint {doc.get('fingerprint', '')}"))


def _tt_confirm(out: Out, args, question: str) -> bool:
    if args.yes:
        return True
    if out.json or not sys.stdin.isatty():
        raise SystemExit("refusing to change anything without --yes in non-interactive mode")
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def _tt_emit(out: Out, res: dict) -> int:
    if out.json:
        out.emit(res)
    elif res["error"]:
        print(out.bad(f"error: {res['error']}"), file=sys.stderr)
    return _tt_exit(res)


def cmd_terminal(ctx, args, out):
    """SAKO Terminal Theme (separate project). status and verify read; the
    other actions call its own scripts through its contract v1 (plan ->
    confirm -> apply with the plan's fingerprint). Nothing of it is
    re-implemented here."""
    action = args.action
    if action not in ("restore",) and args.id:
        raise SystemExit("a backup id is only valid with 'restore'")
    if action not in ("plan", "install") and (args.terminal or args.core_only):
        raise SystemExit("--terminal and --core-only are only valid with 'plan' and 'install'")
    if args.expect_plan and action != "install":
        raise SystemExit("--expect-plan is only valid with 'install'")
    if action == "verify":
        data = terminal.verify(ctx.env)
        if out.json:
            out.emit(data)
        else:
            print(data["output"] or data["error"])
        return EXIT_OK if data["ok"] else EXIT_ERROR
    if action == "status":
        return _terminal_status(ctx, out)
    sel = {"terminals": args.terminal or [], "core_only": args.core_only}
    try:
        if action == "plan":
            res = terminal.run(ctx.env, "plan", **sel)
            if not out.json and res["result"]:
                _print_tt_plan(out, res["result"])
            return _tt_emit(out, res)
        if action == "install":
            fp = args.expect_plan
            if fp and not args.yes:
                raise SystemExit("--expect-plan is for frontends that confirmed the plan themselves; add --yes")
            if out.json and not fp:
                raise SystemExit("with --json, install needs --yes and --expect-plan from "
                                 "'sako-theme --json terminal plan'")
            if not fp:
                plan = terminal.run(ctx.env, "plan", **sel)
                if plan["result"]:
                    _print_tt_plan(out, plan["result"])
                if plan["status"] != "planned":
                    return _tt_emit(out, plan)
                if not _tt_confirm(out, args, "Apply this plan?"):
                    print("Cancelled. Nothing was changed.")
                    return EXIT_OK
                fp = plan["result"]["fingerprint"]
            res = terminal.run(ctx.env, "install", fingerprint=fp, **sel)
            if not out.json and res["result"]:
                doc = res["result"]
                st = doc.get("status")
                if st == "installed":
                    print(out.ok(f"Installed and verified. Its backup: {doc.get('backup_id')}"))
                elif st == "nothing-to-do":
                    print(out.ok("Nothing to do: it is already installed as planned."))
                elif st == "plan-changed":
                    print(out.warn("The plan changed since it was shown. Nothing was changed; review it again:"))
                    _print_tt_plan(out, doc)
                else:
                    print(out.bad(f"{st}: {doc.get('error')}"))
            return _tt_emit(out, res)
        if action == "backups":
            res = terminal.run(ctx.env, "backups")
            if not out.json and res["result"]:
                out.head("SAKO Terminal Theme — its backups")
                for b in res["result"].get("backups", []):
                    print(f"  {b.get('id')}  {b.get('reason') or '':<10} {b.get('version') or ''}  "
                          f"{b.get('files')} file(s)")
            return _tt_emit(out, res)
        if action == "restore":
            if not args.id:
                raise SystemExit("name a backup id (see 'sako-theme terminal backups')")
            preview = terminal.run(ctx.env, "restore-preview", backup_id=args.id)
            if args.dry_run or preview["result"] is None:
                if not out.json and preview["result"]:
                    _print_tt_files(out, f"restore {args.id} (dry run, nothing changed)", preview["result"])
                return _tt_emit(out, preview)
            if out.json and not args.yes:
                raise SystemExit("with --json, restore needs --yes (preview: --dry-run)")
            if not args.yes:
                _print_tt_files(out, f"restore {args.id}", preview["result"])
                if not _tt_confirm(out, args, "Restore this backup?"):
                    print("Cancelled. Nothing was changed.")
                    return EXIT_OK
            res = terminal.run(ctx.env, "restore", backup_id=args.id)
            if not out.json and res["result"]:
                doc = res["result"]
                print(out.ok(f"{doc.get('status')}: {len(doc.get('restored', []))} file(s)"))
                for e in doc.get("errors", []):
                    print("  " + out.bad(str(e)))
            return _tt_emit(out, res)
        # uninstall
        preview = terminal.run(ctx.env, "uninstall-preview")
        if args.dry_run or preview["result"] is None:
            if not out.json and preview["result"]:
                _print_tt_files(out, "uninstall (dry run, nothing changed)", preview["result"])
            return _tt_emit(out, preview)
        if out.json and not args.yes:
            raise SystemExit("with --json, uninstall needs --yes (preview: --dry-run)")
        if not args.yes:
            _print_tt_files(out, "uninstall", preview["result"])
            if not _tt_confirm(out, args, "Uninstall SAKO Terminal Theme?"):
                print("Cancelled. Nothing was changed.")
                return EXIT_OK
        res = terminal.run(ctx.env, "uninstall")
        if not out.json and res["result"]:
            doc = res["result"]
            print(out.ok(f"{doc.get('status')}; its backup: {doc.get('backup_id')}"))
            for k in doc.get("kept", []):
                print("  " + out.dim(f"kept {k}"))
        return _tt_emit(out, res)
    except terminal.TerminalError as exc:
        raise SystemExit(str(exc))


def _print_tt_files(out: Out, title: str, doc: dict) -> None:
    out.head(f"SAKO Terminal Theme — {title}")
    for f in doc.get("files", []):
        if isinstance(f, dict):
            print(f"  {f.get('action', ''):<8} {f.get('path')}")
    for k in doc.get("kept", []):
        print("  " + out.dim(f"kept     {k}"))


def _terminal_status(ctx, out):
    data = terminal.status(ctx.env, ctx.tokens_path)
    if out.json:
        return out.emit(data) or EXIT_OK
    out.head(f"{data['project']} — status (read-only)")
    co = data["checkout"]
    print(f"  folder       {co['path'] + ' (v' + str(co['version']) + ', from ' + co['found_by'] + ')' if co else out.dim('not found')}")
    print(f"  installed    {('v' + data['installed_version'] + ', ' + str(data['installed_date'])) if data['installed'] else out.dim('no')}")
    if data["update_available"]:
        print("  " + out.warn(f"a newer version is in its folder ({co['version']}): install it to update"))
    print(f"  compatible   {data['compatibility']}")
    drv = data["driver"]
    print(f"  automation   {out.ok('contract v1') if drv['ready'] else out.dim(drv['reason'])}")
    for name, ver in data["programs"].items():
        print(f"  {name:<12} {ver or out.dim('not installed')}")
    for m in data["managed"]:
        mark = out.ok(m["state"]) if m["state"] in ("ok", "present") else out.warn(m["state"])
        print(f"  managed      {mark:<8} {m['kind']:<6} {m['path']}")
    for b in data["brand"]:
        mark = out.ok("same") if b["match"] else out.warn("differs")
        print(f"  brand        {mark:<8} {b['token']} {b['os']} / {b['terminal_key']} {b['terminal']}")
    print(f"  backups      {len(data['backups'])}")
    for p_ in data["problems"]:
        print("  " + out.warn(p_))
    if drv["ready"]:
        print(out.dim("  From here: sako-theme terminal plan|install --terminal NAME, backups, restore ID, uninstall"))
    else:
        print(out.dim("  Install, update and restore are done with its own scripts:"))
        for k, v in data["commands"].items():
            print(out.dim(f"    {k:<10} {v}"))
    return EXIT_OK


def _user_build_dir(env):
    """Build directory of the user who ran sudo. The system helper reads what
    that user built with 'sako-theme build plymouth'; in installed mode that
    is their cache, not root's. A checkout's build/ is the same either way."""
    sudo_user = os.environ.get("SUDO_USER")
    if env.mode == "development" or os.geteuid() != 0 or not sudo_user:
        return env.build_dir
    import pwd
    try:
        home = Path(pwd.getpwnam(sudo_user).pw_dir)
    except KeyError:
        return env.build_dir
    return home / ".cache" / "sako-os-theme" / "build"


def cmd_system(ctx, args, out):
    # Root may only run SAKO code nobody else can change (M6 B18).
    from . import trust
    allowed, message = trust.check_root_invocation(
        ctx.env.mode, ctx.env.repo, os.geteuid(), os.environ.get("SUDO_UID"),
        getattr(args, "development_checkout", False))
    if not allowed:
        if out.json:
            out.emit({"error": message})
        else:
            print(f"error: {message}", file=sys.stderr)
        return EXIT_ERROR
    if message:
        print(message, file=sys.stderr)
    if args.helper == "plymouth":
        from . import plymouth
        if args.action != "restore" and args.tx:
            raise SystemExit("a transaction id is only valid with 'restore'")
        return plymouth.main(args, _user_build_dir(ctx.env), out.json)
    if args.helper == "login":
        from . import login
        if args.action != "restore" and args.tx:
            raise SystemExit("a transaction id is only valid with 'restore'")
        return login.main(args, out.json)
    raise SystemExit(f"unknown helper {args.helper}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sako-theme", description="SAKO OS Theme installer")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--version", action="version", version=f"sako-theme {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    def with_ids(p):
        p.add_argument("components", nargs="*")
        p.add_argument("--all", action="store_true")
        return p

    sub.add_parser("detect", help="read-only platform report").set_defaults(fn=cmd_detect)
    sub.add_parser("list", help="available components").set_defaults(fn=cmd_list)
    with_ids(sub.add_parser("plan", aliases=["dry-run"], help="show changes, change nothing")).set_defaults(fn=cmd_plan)
    p = with_ids(sub.add_parser("install", help="plan, confirm, back up, apply, verify"))
    p.add_argument("--yes", action="store_true", help="do not ask (safety checks still run)")
    p.add_argument("--expect-plan", metavar="FINGERPRINT",
                   help="with --yes: apply only if the plan still has this fingerprint (from plan --json)")
    p.set_defaults(fn=cmd_install)
    sub.add_parser("status", help="installed components and drift").set_defaults(fn=cmd_status)
    sub.add_parser("validate", help="verify installed components").set_defaults(fn=cmd_validate)
    sub.add_parser("backups", help="list transactions").set_defaults(fn=cmd_backups)
    p = sub.add_parser("restore", help="undo a transaction")
    p.add_argument("tx")
    p.add_argument("--component", action="append")
    p.add_argument("--force", action="store_true", help="also revert keys changed after install")
    p.add_argument("--dry-run", action="store_true", help="show what would be restored, change nothing")
    p.set_defaults(fn=cmd_restore)
    p = sub.add_parser("uninstall", help="restore the state before the given components were installed")
    p.add_argument("components", nargs="+")
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="list the transactions that would be restored")
    p.set_defaults(fn=cmd_uninstall)
    sub.add_parser("recover", help="restore interrupted transactions").set_defaults(fn=cmd_recover)
    with_ids(sub.add_parser("build", help="render assets into build/")).set_defaults(fn=cmd_build)
    sub.add_parser("contrast", help="check the colour contrast contract").set_defaults(fn=cmd_contrast)
    sub.add_parser("audit", help="current KDE appearance settings (read-only)").set_defaults(fn=cmd_audit)
    sub.add_parser("doctor", help="diagnostics and compatibility checks (read-only)").set_defaults(fn=cmd_doctor)
    p = sub.add_parser("preview", help="what a component looks like (builds into build/ only)")
    p.add_argument("component")
    p.set_defaults(fn=cmd_preview)
    sub.add_parser("about", help="version, licence, project").set_defaults(fn=cmd_about)
    p = sub.add_parser("terminal", help="SAKO Terminal Theme (separate project) through its own scripts: "
                                        "status | verify | plan | install | backups | restore | uninstall")
    p.add_argument("action", nargs="?", default="status",
                   choices=["status", "verify", "plan", "install", "backups", "restore", "uninstall"])
    p.add_argument("id", nargs="?", help="restore: its backup id (see 'terminal backups')")
    p.add_argument("--terminal", action="append", choices=list(terminal.TERMINALS),
                   help="plan/install: configure this terminal (repeat for more)")
    p.add_argument("--core-only", action="store_true", help="plan/install: prompt only, no terminal colours")
    p.add_argument("--yes", action="store_true", help="install/restore/uninstall: do not ask")
    p.add_argument("--expect-plan", metavar="FINGERPRINT",
                   help="install with --yes: apply only if its plan still has this fingerprint")
    p.add_argument("--dry-run", action="store_true", help="restore/uninstall: show what would change")
    p.set_defaults(fn=cmd_terminal)
    p = sub.add_parser("system", help="privileged steps for system components (see docs/recovery/)")
    ssub = p.add_subparsers(dest="helper", required=True)
    ply = ssub.add_parser("plymouth", help="boot splash: status | preflight | apply | restore")
    ply.add_argument("action", choices=["status", "preflight", "apply", "restore"])
    ply.add_argument("tx", nargs="?", help="restore: transaction id (default: the latest)")
    ply.add_argument("--kernel", default=None,
                     help="the kernel whose initramfs apply rebuilds (default: the running kernel)")
    ply.add_argument("--yes", action="store_true", help="apply: do not ask (preflight still runs)")
    ply.add_argument("--no-snapshot", action="store_true", help="apply: skip the snapper snapshot")
    ply.add_argument("--development-checkout", action="store_true",
                     help="run as root from a development checkout (own machine or test VM only)")
    ply.set_defaults(fn=cmd_system)
    lg = ssub.add_parser("login", help="login screen (Plasma Login Manager): status | plan | verify | apply | restore")
    lg.add_argument("action", choices=["status", "plan", "verify", "apply", "restore"])
    lg.add_argument("tx", nargs="?", help="restore: transaction id (default: interrupted, else the latest)")
    lg.add_argument("--yes", action="store_true", help="apply: do not ask (checks still run)")
    lg.add_argument("--development-checkout", action="store_true",
                    help="run as root from a development checkout (own machine or test VM only)")
    lg.set_defaults(fn=cmd_system)

    args = parser.parse_args(argv)
    out = Out(args.json)
    try:
        ctx = engine.load_context()
        return args.fn(ctx, args, out)
    except (engine.EngineError, ManifestError, tokens_mod.TokenError) as exc:
        if out.json:
            out.emit({"error": str(exc)})
        else:
            print(out.bad(f"error: {exc}"), file=sys.stderr)
        return EXIT_ERROR
    except SystemExit as exc:
        # Usage errors raised by the commands themselves: JSON callers get
        # the same {"error": ...} shape as engine errors.
        if out.json and isinstance(exc.code, str):
            out.emit({"error": exc.code})
            return EXIT_ERROR
        raise


if __name__ == "__main__":
    sys.exit(main())
