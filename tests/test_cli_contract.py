# SPDX-License-Identifier: AGPL-3.0-or-later
"""M4: the JSON contract the GUI relies on, plus the engine features behind
it (plan fingerprint, restore dry-run, lock state, read-only reports).

Runs in the same isolated environment as test_integration.py (temp HOME and
XDG_*, fake Plasma tools first on PATH, dead D-Bus). The CLI is called
in-process through cli.main(["--json", ...]).
"""

import contextlib
import io
import json
import os
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "tests"))

from sako_theme import cli, engine, report  # noqa: E402
from test_integration import IsolatedTest  # noqa: E402


class CliMixin:
    def cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = cli.main(["--json", *argv])
        return code, json.loads(buf.getvalue())

    def fresh_ctx(self):
        return engine.load_context(self.env)


class PlanFingerprintTest(CliMixin, IsolatedTest):
    def test_fingerprint_is_stable_and_install_checks_it(self):
        code, plan = self.cli("plan", "fonts")
        self.assertEqual(code, cli.EXIT_OK)
        code2, again = self.cli("plan", "fonts")
        self.assertEqual(plan["fingerprint"], again["fingerprint"])
        code, res = self.cli("install", "fonts", "--yes", "--expect-plan", "0" * 16)
        self.assertEqual(code, cli.EXIT_PLAN_CHANGED)
        self.assertEqual(res["status"], "plan-changed")
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse((self.env.state_dir / "transactions").exists())
        code, res = self.cli("install", "fonts", "--yes", "--expect-plan", plan["fingerprint"])
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "installed"))

    def test_fingerprint_follows_a_change_made_after_planning(self):
        # A setting step records the current value; a user change between
        # showing and applying the plan must stop the run.
        _, plan = self.cli("plan", "fonts")
        with open(self.home / ".config/kdeglobals", "a") as fh:
            fh.write("\n[General]\nfixed=Hack,9,-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n")
        _, res = self.cli("install", "fonts", "--yes", "--expect-plan", plan["fingerprint"])
        self.assertEqual(res["status"], "plan-changed")
        self.assertTrue(self.key("kdeglobals", ["General"], "fixed").startswith("Hack,9"))

    def test_expect_plan_requires_yes(self):
        code, res = self.cli("install", "fonts", "--expect-plan", "abc")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("--yes", res["error"])


class RestoreDryRunTest(CliMixin, IsolatedTest):
    def test_dry_run_changes_nothing_and_predicts_the_restore(self):
        tx = self.install()["tx"]
        after = self.snapshot()
        meta = json.loads((self.env.state_dir / "transactions" / tx / "tx.json").read_text())
        installed = (self.env.state_dir / "installed.json").read_text()
        calls = len(self.tool_calls())
        code, dry = self.cli("restore", tx, "--dry-run")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(json.loads((self.env.state_dir / "transactions" / tx / "tx.json").read_text()), meta)
        self.assertEqual((self.env.state_dir / "installed.json").read_text(), installed)
        self.assertEqual(len(self.tool_calls()), calls, "dry run must not run any tool")
        self.assertTrue((self.env.data_home / "color-schemes/SAKO.colors").exists())
        self.maxDiff = None
        real = engine.restore(self.fresh_ctx(), tx)
        self.assertEqual(sorted(dry["restored"]), sorted(real["restored"]))
        self.assertEqual(sorted(dry["skipped"]), sorted(real["skipped"]))
        # (gtk-3.0 settings differ: the fake cursor tool writes them when the
        # restore re-applies the previous theme, as the real tool does.)
        self.assertEqual(self.snapshot()["kdeglobals"], self.before["kdeglobals"])

    def test_dry_run_reports_user_changes_as_skipped(self):
        tx = self.install(["cursor"])["tx"]
        (self.home / ".config/kcminputrc").write_text("[Mouse]\ncursorTheme=Mine\n")
        _, dry = self.cli("restore", tx, "--dry-run")
        self.assertTrue(any("cursorTheme" in s for s in dry["skipped"]), dry)
        self.assertEqual(self.key("kcminputrc", ["Mouse"], "cursorTheme"), "Mine")

    def test_uninstall_dry_run_lists_transactions(self):
        self.install(["fonts"])
        (self.home / ".config/kdeglobals").write_text(
            (self.home / ".config/kdeglobals").read_text().replace("JetBrains Mono,10", "Other,11"))
        self.install(["fonts"])
        _, res = self.cli("uninstall", "fonts", "--dry-run")
        self.assertTrue(res["dry_run"])
        self.assertEqual([s["components"] for s in res["transactions"]], [["fonts"], ["fonts"]])
        txs = [s["tx"] for s in res["transactions"]]
        self.assertEqual(txs, sorted(txs, reverse=True))
        self.assertTrue(all(t["status"] == "applied" for t in engine.transactions(self.env)))


class LockTest(CliMixin, IsolatedTest):
    def test_lock_state_is_reported_without_creating_state(self):
        self.assertFalse(engine.lock_held(self.env))
        self.assertFalse(self.env.state_dir.exists())
        with engine._lock(self.env):
            self.assertTrue(engine.lock_held(self.env))
            _, st = self.cli("status")
            self.assertTrue(st["busy"])
            with self.assertRaises(engine.EngineError):
                engine.recover(self.fresh_ctx())
            with self.assertRaises(engine.EngineError):
                engine.restore(self.fresh_ctx(), "20000101-000000", dry_run=True)
        self.assertFalse(engine.lock_held(self.env))

    def test_uninstall_holds_one_lock(self):
        self.install(["fonts"])
        seen = []
        original = engine._restore

        def spy(*a, **kw):
            seen.append(engine.lock_held(self.env))
            return original(*a, **kw)

        engine._restore = spy
        try:
            engine.uninstall(self.fresh_ctx(), ["fonts"])
        finally:
            engine._restore = original
        self.assertEqual(seen, [True])


class ReportTest(CliMixin, IsolatedTest):
    def test_audit_marks_sako_settings(self):
        _, before = self.cli("audit")
        areas = {s["area"]: s for s in before["settings"]}
        self.assertEqual(areas["Cursor theme"]["value"], "Sweet-cursors")
        self.assertEqual(areas["Cursor theme"]["sako"], [])
        self.install()
        _, after = self.cli("audit")
        areas = {s["area"]: s for s in after["settings"]}
        self.assertEqual(areas["Cursor theme"]["sako"], ["cursor"])
        self.assertEqual(areas["Colour scheme"]["sako"], ["colors"])
        self.assertTrue(any(w["sako"] for w in after["desktop_wallpapers"]))
        self.assertFalse(any(w["sako"] for w in before["desktop_wallpapers"]))

    def test_doctor_reports_interrupted_transactions(self):
        code, doc = self.cli("doctor")
        checks = {c["id"]: c for c in doc["checks"]}
        self.assertEqual(checks["transactions"]["level"], "ok")
        self.assertEqual(checks["plasma"]["detail"], "Plasma 6.8.2")
        with self.assertRaises(engine.SimulatedCrash):
            self.install(["fonts"], fail_after="crash:fonts")
        code, doc = self.cli("doctor")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertFalse(doc["ok"])
        checks = {c["id"]: c for c in doc["checks"]}
        self.assertEqual(checks["transactions"]["level"], "fail")
        self.assertIn("recover", checks["transactions"]["hint"])

    def test_doctor_and_audit_change_nothing(self):
        self.cli("doctor")
        self.cli("audit")
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse(self.env.state_dir.exists())

    def test_preview_reads_build_output(self):
        _, colors = self.cli("preview", "colors")
        schemes = {s["scheme"]: {c["role"]: c["hex"] for c in s["colors"]} for s in colors["swatches"]}
        tokens = self.fresh_ctx().tokens
        self.assertEqual(schemes["SAKO"]["Focus"], tokens.hex("state.focus"))
        self.assertEqual(schemes["SAKO"]["Selection"], tokens.hex("state.selection_bg"))
        self.assertIn("SAKO-HighContrast", schemes)
        _, splash = self.cli("preview", "splash")
        self.assertTrue(splash["qml"][0].endswith("Splash.qml"))
        self.assertTrue(any(i["path"].endswith(".svg") for i in splash["images"]))
        _, lock = self.cli("preview", "lockscreen")
        self.assertIn("wallpapers", lock["dependency_images"])
        code, err = self.cli("preview", "nope")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("unknown component", err["error"])


class ContractShapeTest(CliMixin, IsolatedTest):
    """Golden key sets: removing or renaming one breaks the GUI."""

    def keys(self, *argv):
        return set(self.cli(*argv)[1])

    def test_top_level_keys(self):
        self.assertLessEqual({"name", "version", "json_contract", "license", "homepage", "components",
                              "mode", "data_dir", "build_dir", "docs_dir", "copyright"}, self.keys("about"))
        self.assertEqual(self.cli("about")[1]["json_contract"], report.JSON_CONTRACT)
        self.assertLessEqual({"components", "interrupted", "busy"}, self.keys("status"))
        self.assertLessEqual({"components", "steps", "up_to_date", "blockers", "warnings", "needs_root",
                              "fingerprint"}, self.keys("plan", "--all"))
        self.assertLessEqual({"ok", "overall", "checks"}, self.keys("doctor"))
        self.assertLessEqual({"settings", "desktop_wallpapers", "boot_splash", "display_manager"},
                             self.keys("audit"))
        self.assertLessEqual({"id", "name", "description", "scope", "notes", "images", "qml", "swatches",
                              "settings", "actions", "dependency_images"}, self.keys("preview", "colors"))
        self.assertLessEqual({"ok", "drift"}, self.keys("validate"))

    def test_list_entries(self):
        _, data = self.cli("list")
        for entry in data:
            self.assertLessEqual({"id", "name", "scope", "version", "depends_on", "description", "optional", "explicit"},
                                 set(entry))

    def test_install_and_restore_results(self):
        code, res = self.cli("install", "--all", "--yes")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertLessEqual({"status", "tx", "plan", "log"}, set(res))
        _, txs = self.cli("backups")
        self.assertLessEqual({"id", "status", "components", "created"}, set(txs[0]))
        code, rep = self.cli("restore", res["tx"])
        self.assertLessEqual({"tx", "restored", "skipped", "errors", "dry_run"}, set(rep))
        code, res = self.cli("install", "--all", "--yes")
        _, again = self.cli("install", "--all", "--yes")
        self.assertEqual(again["status"], "nothing-to-do")

    def test_errors_are_json(self):
        code, err = self.cli("install")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertEqual(set(err), {"error"})
        code, err = self.cli("restore", "../etc")
        self.assertEqual((code, set(err)), (cli.EXIT_ERROR, {"error"}))
        code, err = self.cli("install", "--yes")
        self.assertEqual(set(err), {"error"})

    def test_install_without_yes_refuses_in_json_mode(self):
        code, err = self.cli("install", "fonts")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("--yes", err["error"])
        self.assertEqual(self.snapshot(), self.before)

    def test_system_component_is_never_installed_by_the_user_installer(self):
        for cid in ("plymouth", "login"):
            code, res = self.cli("install", cid, "--yes")
            self.assertEqual(code, cli.EXIT_UNSUPPORTED, cid)
            self.assertEqual(res["status"], "blocked", cid)
        _, plan = self.cli("plan", "--all")
        self.assertNotIn("login", plan["components"])
        self.assertEqual(self.snapshot(), self.before)


THEME_CONF = """# test copy of the terminal theme's settings format
SAKO_SLOGAN=Build • Automate • Solve
SAKO_NAVY=#0D567A
SAKO_CYAN=#00A6C8
SAKO_GREY=#94A3B8
SAKO_BACKGROUND=#0B1118
SAKO_TERM_BG=#141B24
SAKO_FONT_FAMILY="JetBrainsMonoNL Nerd Font"
"""
SCRIPT = "#!/bin/sh\n{body}\n"


class TerminalAdapterTest(CliMixin, IsolatedTest):
    """`sako-theme terminal`: read-only adapter for SAKO Terminal Theme, a
    separate project. A fake checkout stands in for it; its install.sh and
    restore.sh leave a marker if they are ever run."""

    def setUp(self):
        super().setUp()
        self.co = self.tmp / "terminal-checkout"
        (self.co / "config").mkdir(parents=True)
        (self.co / "scripts").mkdir()
        (self.co / "docs").mkdir()
        (self.co / "VERSION").write_text("1.0.0\n")
        (self.co / "config" / "theme.conf").write_text(THEME_CONF)
        (self.co / "docs" / "screenshot.png").write_bytes(b"\x89PNG\r\n")
        self.marker = self.tmp / "ran"
        for name in ("install.sh", "scripts/restore.sh", "update.sh", "uninstall.sh"):
            (self.co / name).write_text(SCRIPT.format(body=f"echo {name} >> '{self.marker}'"))
        (self.co / "scripts" / "doctor.sh").write_text(SCRIPT.format(
            body='echo "doctor output"; exit "${SAKO_FAKE_DOCTOR_RC:-0}"'))
        self.state = self.home / ".local/state/sako-terminal-theme"
        self.managed_file = self.home / ".config/starship.toml"

    def install_record(self, version="1.0.0"):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "installed").write_text(f"version={version}\ncommit=abc\nsource={self.co}\n"
                                             "date=2026-11-09T19:23:40+00:00\n")
        self.managed_file.write_text("format = 'x'\n")
        import hashlib
        sha = hashlib.sha256(self.managed_file.read_bytes()).hexdigest()
        (self.state / "manifest.tsv").write_text(f"file\t{self.managed_file}\t{sha}\t\n")
        b = self.state / "backups" / "20261109-192232"
        b.mkdir(parents=True)
        (b / "info").write_text("id=20261109-192232\ndate=2026-11-09T19:22:32+00:00\nreason=install\nversion=1.0.0\n")
        (b / "backup.tsv").write_text(f"{self.managed_file}\tabsent\t-\t-\n")
        (self.state / "backups" / "..evil").mkdir()

    def tree(self):
        return {str(p): (p.read_bytes() if p.is_file() else None)
                for p in sorted(self.tmp.rglob("*")) if p.name != "tools.log"}

    def test_not_found_is_reported_not_guessed(self):
        code, t = self.cli("terminal")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertIsNone(t["checkout"])
        self.assertFalse(t["installed"])
        self.assertIsNone(t["compatible"])
        self.assertIn("get", t["commands"])
        _, doc = self.cli("doctor")
        self.assertEqual([c["level"] for c in doc["checks"] if c["id"] == "terminal"], ["info"])

    def test_status_from_install_record(self):
        self.install_record()
        _, t = self.cli("terminal", "status")
        self.assertLessEqual({"project", "repository", "contract", "checkout", "problems", "installed",
                              "installed_version", "installed_date", "update_available", "compatible",
                              "compatibility", "programs", "managed", "backups", "brand", "palette",
                              "local_overrides", "screenshot", "capabilities", "commands"}, set(t))
        self.assertIsNone(t["contract"])
        self.assertEqual(t["checkout"], {"path": str(self.co), "found_by": "install-record", "version": "1.0.0",
                                         "kind": "folder"})
        self.assertFalse(t["contract_supported"])
        # update.sh needs git; an unpacked or packaged copy is not offered it.
        self.assertNotIn("update", t["commands"])
        self.assertTrue(t["installed"] and t["compatible"])
        self.assertFalse(t["update_available"])
        self.assertEqual(t["managed"], [{"kind": "file", "path": str(self.managed_file), "state": "ok"}])
        self.assertEqual([b["id"] for b in t["backups"]], ["20261109-192232"])
        self.assertTrue(all(b["match"] for b in t["brand"]) and len(t["brand"]) == 5)
        self.assertEqual(t["screenshot"], str(self.co / "docs" / "screenshot.png"))
        self.assertIn({"key": "SAKO_TERM_BG", "hex": "#141B24"}, t["palette"])
        _, doc = self.cli("doctor")
        levels = {c["id"]: c["level"] for c in doc["checks"]}
        self.assertEqual((levels["terminal"], levels["terminal:brand"]), ("ok", "ok"))

    def test_install_and_restore_are_never_offered(self):
        self.install_record()
        _, t = self.cli("terminal")
        caps = t["capabilities"]
        for name in ("plan", "install", "restore"):
            self.assertFalse(caps[name]["available"], name)
            self.assertTrue(caps[name]["how"])
        self.assertTrue(caps["verify"]["available"])
        self.assertTrue(t["commands"]["install"].endswith("/install.sh"))

    def test_edits_overrides_and_updates_are_reported(self):
        self.install_record()
        self.managed_file.write_text("edited\n")
        conf = self.home / ".config/sako-terminal-theme"
        conf.mkdir(parents=True)
        (conf / "local.conf").write_text("SAKO_CYAN=#112233\nNOT_A_THEME_KEY=1\n")
        (self.co / "VERSION").write_text("1.1.0\n")
        _, t = self.cli("terminal")
        self.assertEqual(t["managed"][0]["state"], "edited")
        self.assertEqual(t["local_overrides"], ["SAKO_CYAN"])
        cyan = next(b for b in t["brand"] if b["terminal_key"] == "SAKO_CYAN")
        self.assertEqual((cyan["terminal"], cyan["match"]), ("#112233", False))
        self.assertTrue(t["update_available"])
        _, doc = self.cli("doctor")
        levels = {c["id"]: c["level"] for c in doc["checks"]}
        self.assertEqual((levels["terminal"], levels["terminal:brand"]), ("warn", "warn"))

    def test_local_toml_path_wins_and_bad_paths_are_problems(self):
        self.install_record()
        other = self.tmp / "other"
        shutil.copytree(self.co, other)
        cfg = self.home / ".config/sako-os-theme"
        cfg.mkdir(parents=True)
        (cfg / "local.toml").write_text(f'[terminal_theme]\npath = "{other}"\n')
        _, t = self.cli("terminal")
        self.assertEqual(t["checkout"]["found_by"], "local.toml")
        (cfg / "local.toml").write_text(f'[terminal_theme]\npath = "{self.tmp / "nope"}"\n')
        _, t = self.cli("terminal")
        self.assertEqual(t["checkout"]["found_by"], "install-record")
        self.assertTrue(any("does not exist" in p for p in t["problems"]))

    def test_packaged_copy_is_found_in_xdg_data_dirs(self):
        # No install record, no local.toml: a distribution package in
        # $XDG_DATA_DIRS/sako-terminal-theme is found; nothing is guessed.
        share = self.tmp / "usr-share"
        shutil.copytree(self.co, share / "sako-terminal-theme")
        os.environ["XDG_DATA_DIRS"] = f"relative/ignored:{self.tmp / 'empty'}:{share}"
        _, t = self.cli("terminal")
        self.assertEqual(t["checkout"]["found_by"], "package")
        self.assertEqual(t["checkout"]["path"], str(share / "sako-terminal-theme"))
        self.assertFalse(t["installed"])

    def test_contract_file_is_read_not_executed(self):
        self.install_record()
        (self.co / "contract.json").write_text('{"contract": 1, "commands": ["plan", "install", "restore"]}')
        before = self.tree()
        _, t = self.cli("terminal")
        self.assertEqual(t["contract"], 1)
        # Contract v1 is understood, but this copy says it is 1.0.0, which
        # never implemented it: write operations stay unavailable, with the
        # reason, and nothing is run.
        self.assertTrue(t["contract_supported"])
        self.assertFalse(t["driver"]["ready"])
        for name in ("plan", "install", "restore", "uninstall"):
            self.assertFalse(t["capabilities"][name]["available"])
            self.assertIn("contract v1", t["capabilities"][name]["how"])
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.tree(), before)
        for bad in ('{"contract": "1"}', '{"contract": true}', "[1]", "not json", '{"contract": 1, "commands": [1]}'):
            (self.co / "contract.json").write_text(bad)
            _, t = self.cli("terminal")
            self.assertIsNone(t["contract"], bad)
            self.assertTrue(any("contract.json" in p for p in t["problems"]), bad)

    def test_unsupported_major_is_status_only(self):
        self.install_record(version="2.0.0")
        (self.co / "VERSION").write_text("2.0.0\n")
        _, t = self.cli("terminal")
        self.assertFalse(t["compatible"])
        self.assertFalse(t["capabilities"]["verify"]["available"])
        code, v = self.cli("terminal", "verify")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIn("not supported", v["error"])

    def test_verify_runs_its_doctor_and_maps_the_exit_code(self):
        self.install_record()
        code, v = self.cli("terminal", "verify")
        self.assertEqual((code, v["ok"], v["exit_code"]), (cli.EXIT_OK, True, 0))
        self.assertIn("doctor output", v["output"])
        os.environ["SAKO_FAKE_DOCTOR_RC"] = "1"
        code, v = self.cli("terminal", "verify")
        self.assertEqual((code, v["ok"], v["exit_code"]), (cli.EXIT_ERROR, False, 1))

    def test_adapter_changes_nothing_and_runs_no_installer(self):
        self.install_record()
        before = self.tree()
        self.cli("terminal")
        self.cli("terminal", "verify")
        self.cli("doctor")
        self.assertEqual(self.tree(), before)
        self.assertFalse(self.marker.exists())



FAKE_CONTRACT = r'''#!/bin/bash
# Fake SAKO Terminal Theme contract v1 script: logs its arguments and the
# SAKO_* variables it sees, then prints the canned answer for its name.
name=$(basename "$0" .sh)
{ printf '%s' "$name"; printf ' <%s>' "$@"; printf ' env:%s' "$(env | grep -c '^SAKO_')"; echo; } >> "$FAKE_TT_LOG"
echo "human text for $name" >&2
answer="$FAKE_TT_DIR/$name.json"
[[ -f $answer ]] && cat "$answer" || echo '{"contract": 1, "status": "error", "error": "no answer"}'
exit "$(cat "$FAKE_TT_DIR/$name.rc" 2>/dev/null || echo 0)"
'''
FP = "a" * 64


class TerminalContractDriverTest(CliMixin, IsolatedTest):
    """Contract v1 driver (W6) against a fake implementation: exact argument
    lists, validation before anything runs, exit-code mapping, no leaked
    SAKO_* variables, no shell."""

    def setUp(self):
        super().setUp()
        self.co = self.tmp / "tt-1.1.0"
        (self.co / "config").mkdir(parents=True)
        (self.co / "scripts").mkdir()
        (self.co / "VERSION").write_text("1.1.0\n")
        (self.co / "config" / "theme.conf").write_text(THEME_CONF)
        (self.co / "contract.json").write_text('{"contract": 1, "name": "sako-terminal-theme", "commands": '
                                               '["status", "plan", "install", "verify", "backups", "restore", '
                                               '"uninstall"]}')
        for rel in ("install.sh", "uninstall.sh", "update.sh", "scripts/restore.sh", "scripts/status.sh",
                    "scripts/doctor.sh", "scripts/backup.sh"):
            f = self.co / rel
            f.write_text(FAKE_CONTRACT)
            f.chmod(0o755)
        self.answers = self.tmp / "answers"
        self.answers.mkdir()
        self.log = self.tmp / "tt.log"
        os.environ.update(FAKE_TT_DIR=str(self.answers), FAKE_TT_LOG=str(self.log), SAKO_ASSUME_YES="1",
                          SAKO_LOCK_HELD="1", SAKO_FORCE="1")
        cfg = self.home / ".config/sako-os-theme"
        cfg.mkdir(parents=True)
        (cfg / "local.toml").write_text(f'[terminal_theme]\npath = "{self.co}"\n')
        self.answer("status", {"contract": 1, "version": "1.1.0", "installed": None, "busy": False})

    def answer(self, name, doc, rc=0):
        (self.answers / f"{name}.json").write_text(json.dumps(doc))
        (self.answers / f"{name}.rc").write_text(str(rc))

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_status_reports_a_usable_contract(self):
        code, t = self.cli("terminal")
        self.assertEqual(code, cli.EXIT_OK)
        self.assertEqual(t["driver"], {"ready": True, "reason": ""})
        self.assertEqual(t["contract_status"], {"version": "1.1.0", "busy": False, "installed": None})
        for name in ("plan", "install", "restore", "uninstall"):
            self.assertTrue(t["capabilities"][name]["available"], name)
        self.assertEqual(t["terminals"], ["konsole", "kitty", "alacritty", "wezterm"])
        # Its scripts never see our SAKO_* variables.
        self.assertEqual(self.calls(), ["status <--json> env:0"])

    def test_plan_and_install_pass_exact_arguments(self):
        plan = {"contract": 1, "status": "planned", "version": "1.1.0", "terminals": ["konsole", "kitty"],
                "steps": [{"kind": "file", "target": "/x", "status": "create", "label": "Starship prompt"}],
                "deps": {"decision": "check", "missing": [], "would_install": []}, "fingerprint": FP}
        self.answer("install", plan)
        code, res = self.cli("terminal", "plan", "--terminal", "konsole", "--terminal", "kitty")
        self.assertEqual((code, res["status"], res["result"]["fingerprint"]), (cli.EXIT_OK, "planned", FP))
        self.assertEqual(res["terminal_theme"], {"path": str(self.co), "version": "1.1.0"})
        self.assertEqual(self.calls()[-1], "install <--json> <--dry-run> <--terminal> <konsole> <--terminal> "
                                           "<kitty> env:0")
        self.answer("install", {"contract": 1, "status": "installed", "backup_id": "20261202-1", "verify": []})
        code, res = self.cli("terminal", "install", "--terminal", "konsole", "--yes", "--expect-plan", FP)
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "installed"))
        self.assertEqual(self.calls()[-1], f"install <--json> <--yes> <--expect-plan> <{FP}> <--terminal> "
                                           "<konsole> env:0")
        self.cli("terminal", "plan", "--core-only")
        self.assertEqual(self.calls()[-1], "install <--json> <--dry-run> <--core-only> env:0")

    def test_exit_codes_are_mapped(self):
        for rc, status, ours in ((2, "failed-restored", cli.EXIT_RESTORED), (3, "nothing-to-do", cli.EXIT_NOTHING),
                                 (4, "blocked", cli.EXIT_UNSUPPORTED), (5, "plan-changed", cli.EXIT_PLAN_CHANGED),
                                 (75, "busy", cli.EXIT_ERROR), (64, "usage", cli.EXIT_ERROR), (1, "error", cli.EXIT_ERROR)):
            with self.subTest(rc=rc):
                self.answer("install", {"contract": 1, "status": status, "error": "x" if rc in (1, 64, 75) else None},
                            rc)
                code, res = self.cli("terminal", "install", "--core-only", "--yes", "--expect-plan", FP)
                self.assertEqual((code, res["exit_code"], res["status"]), (ours, rc, status))

    def test_bad_requests_run_nothing(self):
        cases = [
            ("terminal", "plan"),                                           # no selection
            ("terminal", "plan", "--core-only", "--terminal", "kitty"),    # both
            ("terminal", "install", "--core-only"),                         # JSON without --yes/--expect-plan
            ("terminal", "install", "--core-only", "--yes"),                # JSON without --expect-plan
            ("terminal", "install", "--core-only", "--expect-plan", FP),    # without --yes
            ("terminal", "install", "--core-only", "--yes", "--expect-plan", "--force"),
            ("terminal", "install", "--core-only", "--yes", "--expect-plan", "abc"),
            ("terminal", "restore", "--yes"),                               # no id
            ("terminal", "restore", "../x", "--yes"),
            ("terminal", "restore", "-x", "--yes"),
            ("terminal", "restore", "20261202-1"),                          # JSON without --yes (preview only)
            ("terminal", "uninstall"),                                      # JSON without --yes
            ("terminal", "status", "--terminal", "kitty"),
            ("terminal", "backups", "20261202-1"),
        ]
        self.answer("restore", {"contract": 1, "id": "20261202-1", "files": []})
        self.answer("uninstall", {"contract": 1, "status": "planned", "files": [], "kept": [], "errors": []})
        for argv in cases:
            with self.subTest(argv=argv):
                self.log.unlink(missing_ok=True)
                try:
                    code, res = self.cli(*argv)
                except SystemExit as exc:  # argparse rejects some before the command runs
                    code, res = exc.code, {"error": "argparse"}
                self.assertNotEqual(code, cli.EXIT_OK)
                self.assertIn("error", res)
                changing = [c for c in self.calls() if "<--yes>" in c]
                self.assertEqual(changing, [], argv)

    def test_restore_and_uninstall_preview_then_apply(self):
        self.answer("restore", {"contract": 1, "id": "20261202-1",
                                "files": [{"path": "/h/.config/starship.toml", "action": "restore"}]})
        code, res = self.cli("terminal", "restore", "20261202-1", "--dry-run")
        self.assertEqual((code, res["action"]), (cli.EXIT_OK, "restore-preview"))
        self.assertEqual(self.calls()[-1], "restore <--json> <--dry-run> <20261202-1> env:0")
        self.answer("restore", {"contract": 1, "status": "restored", "id": "20261202-1", "restored": ["/x"],
                                "errors": [], "pre_restore_backup": "20261202-2"})
        code, res = self.cli("terminal", "restore", "20261202-1", "--yes")
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "restored"))
        self.assertEqual(self.calls()[-2:], ["restore <--json> <--dry-run> <20261202-1> env:0",
                                             "restore <--json> <--yes> <20261202-1> env:0"])
        self.answer("uninstall", {"contract": 1, "status": "uninstalled", "backup_id": "b", "files": [], "kept": [],
                                  "errors": []})
        code, res = self.cli("terminal", "uninstall", "--yes")
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "uninstalled"))
        self.assertEqual(self.calls()[-1], "uninstall <--json> <--yes> env:0")

    def test_backup_id_with_shell_characters_is_refused(self):
        for bad in ("$(touch x)", "a;b", "a b", "a`b`"):
            with self.subTest(bad=bad):
                code, res = self.cli("terminal", "restore", bad, "--dry-run")
                self.assertEqual(code, cli.EXIT_ERROR)
        self.assertFalse(any("restore" in c for c in self.calls()))

    def test_not_a_contract_document_is_an_error(self):
        (self.answers / "install.json").write_text('{"status": "installed"}')
        code, res = self.cli("terminal", "plan", "--core-only")
        self.assertEqual(code, cli.EXIT_ERROR)
        self.assertIsNone(res["result"])
        self.assertIn("contract v1 document", res["error"])

    def test_not_ready_copies_are_refused_before_running(self):
        for setup, reason in (
                (lambda: (self.co / "VERSION").write_text("1.0.0\n"), "only trusted from 1.1.0"),
                (lambda: (self.co / "contract.json").write_text('{"contract": 2, "commands": []}'),
                 "contract v2 is not supported"),
                (lambda: (self.co / "scripts/status.sh").chmod(0o777), "changed by other users"),
                (lambda: ((self.co / "uninstall.sh").unlink(), (self.co / "uninstall.sh").symlink_to("/bin/true")),
                 "symlink")):
            with self.subTest(reason=reason):
                self.setUp_copy = None
                setup()
                self.log.unlink(missing_ok=True)
                code, res = self.cli("terminal", "plan", "--core-only")
                self.assertEqual(code, cli.EXIT_ERROR)
                self.assertIn(reason, res["error"])
                self.assertEqual(self.calls(), [])
                _, t = self.cli("terminal")
                self.assertFalse(t["driver"]["ready"])
                self.assertFalse(t["capabilities"]["install"]["available"])
                # restore the fixture for the next case
                (self.co / "VERSION").write_text("1.1.0\n")
                (self.co / "contract.json").write_text('{"contract": 1, "commands": []}')
                (self.co / "scripts/status.sh").chmod(0o755)
                if (self.co / "uninstall.sh").is_symlink():
                    (self.co / "uninstall.sh").unlink()
                    (self.co / "uninstall.sh").write_text(FAKE_CONTRACT)
                    (self.co / "uninstall.sh").chmod(0o755)

    def test_verify_uses_its_json_doctor(self):
        self.answer("doctor", {"contract": 1, "ok": False, "checks": [
            {"id": "section-1", "level": "ok", "detail": "fish found"},
            {"id": "section-2", "level": "fail", "detail": "starship.toml edited"}]}, rc=1)
        code, v = self.cli("terminal", "verify")
        self.assertEqual((code, v["ok"], v["exit_code"]), (cli.EXIT_ERROR, False, 1))
        self.assertIn("FAIL  section-2: starship.toml edited", v["output"])
        self.assertEqual(len(v["checks"]), 2)


@unittest.skipUnless(os.environ.get("SAKO_TEST_TERMINAL_THEME"),
                     "set SAKO_TEST_TERMINAL_THEME to an unpacked SAKO Terminal Theme >= 1.1.0 release")
class RealTerminalThemeTest(CliMixin, IsolatedTest):
    """The real SAKO Terminal Theme release (a copy of it, isolated HOME):
    plan -> install with the fingerprint -> verify -> uninstall -> restore,
    all through `sako-theme terminal`. Needs fish and starship on PATH."""

    def setUp(self):
        super().setUp()
        if not (shutil.which("fish") and shutil.which("starship")):
            self.skipTest("fish and starship are needed for its dependency check")
        self.co = self.tmp / "sako-terminal-theme"
        shutil.copytree(os.environ["SAKO_TEST_TERMINAL_THEME"], self.co, ignore=shutil.ignore_patterns(".git"))
        cfg = self.home / ".config/sako-os-theme"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "local.toml").write_text(f'[terminal_theme]\npath = "{self.co}"\n')

    def test_full_cycle(self):
        code, t = self.cli("terminal")
        self.assertTrue(t["driver"]["ready"], t["driver"])
        code, plan = self.cli("terminal", "plan", "--terminal", "konsole")
        self.assertEqual((code, plan["status"]), (cli.EXIT_OK, "planned"))
        fp = plan["result"]["fingerprint"]
        code, res = self.cli("terminal", "install", "--terminal", "kitty", "--yes", "--expect-plan", fp)
        self.assertEqual((code, res["status"]), (cli.EXIT_PLAN_CHANGED, "plan-changed"))
        self.assertFalse((self.home / ".config/starship.toml").exists())
        code, res = self.cli("terminal", "install", "--terminal", "konsole", "--yes", "--expect-plan", fp)
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "installed"), res)
        self.assertTrue((self.home / ".config/starship.toml").is_file())
        code, t = self.cli("terminal")
        self.assertEqual((t["installed"], t["contract_status"]["installed"]["version"]), (True, t["installed_version"]))
        code, v = self.cli("terminal", "verify")
        self.assertTrue(v["ok"], v)
        code, prev = self.cli("terminal", "uninstall", "--dry-run")
        self.assertEqual((code, prev["status"]), (cli.EXIT_OK, "planned"))
        code, res = self.cli("terminal", "uninstall", "--yes")
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "uninstalled"))
        self.assertFalse((self.home / ".config/starship.toml").exists())
        backup = res["result"]["backup_id"]
        code, res = self.cli("terminal", "restore", backup, "--yes")
        self.assertEqual((code, res["status"]), (cli.EXIT_OK, "restored"), res)
        self.assertTrue((self.home / ".config/starship.toml").is_file())


class ComponentUpdateTest(CliMixin, IsolatedTest):
    def test_status_reports_a_newer_packaged_component(self):
        code, res = self.cli("install", "fonts", "--yes")
        self.assertEqual(res["status"], "installed")
        _, st = self.cli("status")
        fonts = st["components"]["fonts"]
        self.assertFalse(fonts["update_available"])
        self.assertEqual(fonts["available_version"], fonts["version"])
        state = self.env.state_dir / "installed.json"
        data = json.loads(state.read_text())
        data["fonts"]["version"] = "0.0.9"
        state.write_text(json.dumps(data))
        _, st = self.cli("status")
        self.assertTrue(st["components"]["fonts"]["update_available"])
        self.assertNotIn("update_available", st["components"]["colors"])  # not installed


class TerminalLastSourceTest(CliMixin, IsolatedTest):
    """Found in the RC VM (2026-12-02): after its uninstall.sh the install
    record is gone; its last-source pointer keeps the folder findable so
    its backups can be restored from the Manager."""

    def test_previous_install_is_found(self):
        co = self.tmp / "Downloads/sako-terminal-theme-1.1.0"
        (co / "config").mkdir(parents=True)
        (co / "scripts").mkdir()
        (co / "VERSION").write_text("1.1.0\n")
        (co / "config/theme.conf").write_text(THEME_CONF)
        for rel in ("install.sh", "scripts/restore.sh", "scripts/doctor.sh"):
            (co / rel).write_text("#!/bin/sh\n")
        state = self.home / ".local/state/sako-terminal-theme"
        state.mkdir(parents=True)
        (state / "last-source").write_text(f"source={co}\nversion=1.1.0\n")
        _, t = self.cli("terminal")
        self.assertEqual(t["checkout"]["found_by"], "previous-install")
        self.assertFalse(t["installed"])
        # A current install record wins.
        (state / "installed").write_text(f"version=1.1.0\nsource={self.tmp / 'nope'}\n")
        _, t = self.cli("terminal")
        self.assertIsNone(t["checkout"])


if __name__ == "__main__":
    unittest.main()
