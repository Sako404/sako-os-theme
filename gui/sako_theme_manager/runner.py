# SPDX-License-Identifier: AGPL-3.0-or-later
"""Runs `sako-theme --json <command>` asynchronously and parses the result.

This is the GUI's only way to reach the engine (docs/architecture/
JSON_CONTRACT.md). It never imports the engine, never writes files and never
runs anything through sudo.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal, Slot

REPO = Path(__file__).resolve().parents[2]
DEFAULT_CLI = REPO / "bin" / "sako-theme"

# Commands that change the desktop. Everything else is read-only.
CHANGING = {"install", "restore", "uninstall", "recover"}
# `sako-theme terminal <action>` that change SAKO Terminal Theme's files
# (through its own scripts).
TERMINAL_CHANGING = {"install", "restore", "uninstall"}
READ_TIMEOUT_MS = 60_000


def is_changing(args: list[str]) -> bool:
    if not args or "--dry-run" in args:
        return False
    if args[0] == "terminal":
        return len(args) > 1 and args[1] in TERMINAL_CHANGING
    return args[0] in CHANGING


class CliRunner(QObject):
    """One QProcess per call. `finished(request, args, code, data, error)`:
    `data` is the parsed JSON (or None), `error` a message or ""."""

    finished = Signal(int, list, int, object, str)

    def __init__(self, cli: Path | str = DEFAULT_CLI, parent=None):
        super().__init__(parent)
        self.cli = str(cli)
        self._next = 0
        self._procs: dict[int, QProcess] = {}
        self._args: dict[int, list[str]] = {}

    def request(self, args: list[str]) -> int:
        if args and args[0] == "system" and args[-1] != "status":
            raise ValueError("the GUI only reads system component status")
        self._next += 1
        req = self._next
        proc = QProcess(self)
        proc.setProgram(sys.executable)
        proc.setArguments(["-I", self.cli, "--json", *args])
        proc.setProperty("sako_request", req)
        # Bound methods of this QObject (not lambdas): Qt drops the
        # connections when the runner is destroyed, e.g. at application exit.
        proc.finished.connect(self._on_finished)
        proc.errorOccurred.connect(self._on_error)
        self._procs[req] = proc
        self._args[req] = list(args)
        if not is_changing(args):
            # Read-only calls may be stopped if they hang; a changing call is
            # never killed (the engine journals it; an interrupted run would
            # need 'recover').
            # The timer is bound to proc: it is dropped when proc is deleted.
            QTimer.singleShot(READ_TIMEOUT_MS, proc, proc.kill)
        proc.start()
        return req

    def running(self) -> int:
        return len(self._procs)

    @Slot(QProcess.ProcessError)
    def _on_error(self, err) -> None:
        proc = self.sender()
        req = proc.property("sako_request") if proc is not None else None
        if err == QProcess.FailedToStart and req in self._procs:
            self._procs.pop(req).deleteLater()
            self.finished.emit(req, self._args.pop(req, []), -1, None, f"could not start {self.cli}")

    @Slot(int, QProcess.ExitStatus)
    def _on_finished(self, code: int, _status) -> None:
        proc = self.sender()
        req = proc.property("sako_request") if proc is not None else None
        proc = self._procs.pop(req, None)
        if proc is None:
            return
        args = self._args.pop(req, [])
        out = bytes(proc.readAllStandardOutput()).decode("utf-8", "replace")
        err = bytes(proc.readAllStandardError()).decode("utf-8", "replace").strip()
        proc.deleteLater()
        data, message = parse(out, err, code)
        self.finished.emit(req, args, code, data, message)


def parse(stdout: str, stderr: str, code: int) -> tuple[object, str]:
    """(data, error message). A JSON {"error": ...} document is an error."""
    try:
        data = json.loads(stdout) if stdout.strip() else None
    except json.JSONDecodeError:
        return None, (stderr or stdout.strip() or f"exit code {code}")[:2000]
    if isinstance(data, dict) and set(data) == {"error"}:
        return None, str(data["error"])
    if data is None:
        return None, (stderr or f"no output (exit code {code})")[:2000]
    return data, ""
