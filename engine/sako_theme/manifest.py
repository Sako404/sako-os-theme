# SPDX-License-Identifier: AGPL-3.0-or-later
"""Component manifests: discovery and strict validation.

A manifest describes *data* (files, config keys, a short list of allow-listed
tool invocations). It can never contain a shell command or code. Unknown
fields are rejected so typos do not silently disable safety features.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .paths import REPO_ROOT

COMPONENTS_DIR = REPO_ROOT / "components"

_ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_NAME_ARG = re.compile(r"^[A-Za-z0-9_.-]+$")


def _arg_name(value: str) -> bool:
    return bool(_NAME_ARG.match(value))


def _arg_data_path(value: str) -> bool:
    return value.startswith("data:")


def _literal(expected: str):
    """Validator for an argument that must be exactly this string."""
    return lambda value: value == expected


# Tool allow-list: tool -> list of argument validators (exact arity).
TOOLS = {
    "plasma-apply-colorscheme": [_arg_name],
    "plasma-apply-cursortheme": [_arg_name],
    "plasma-apply-wallpaperimage": [_arg_data_path],
    # Only one call is allowed: ask the session bus to re-read its service
    # files (logout component). No other D-Bus call can be expressed.
    "dbus-send": [_literal("--session"), _literal("--type=method_call"),
                  _literal("--dest=org.freedesktop.DBus"), _literal("/org/freedesktop/DBus"),
                  _literal("org.freedesktop.DBus.ReloadConfig")],
}
# Read-only pre-install checks a component can ask for; implemented in the
# engine (name -> function), never in the manifest.
PROBES = {"kde-logout"}
# Tools the engine itself uses; components may list them as requirements.
# Privileged helpers that install system components (engine/sako_theme/<name>.py).
SYSTEM_HELPERS = {"plymouth", "login"}
INTERNAL_TOOLS = {"kwriteconfig6", "kreadconfig6", "dbus-send", "rsvg-convert", "magick"}


class ManifestError(ValueError):
    pass


@dataclass(frozen=True)
class KeyRef:
    file: str
    group: tuple[str, ...]
    key: str

    def label(self) -> str:
        return f"{self.file} [{']['.join(self.group)}] {self.key}"


@dataclass(frozen=True)
class GroupRef:
    file: str
    group: tuple[str, ...]


@dataclass(frozen=True)
class Setting:
    ref: KeyRef
    value: str | None  # None = delete
    notify: bool


@dataclass(frozen=True)
class Render:
    template: str
    output: str
    variant: str | None
    rasterize: tuple[tuple[int, int], ...] = ()
    role: str | None = None  # "logo": may be replaced by the private-edition logo
    layout: str | None = None  # "splash-watermark": canvas computed from [splash] tokens


@dataclass(frozen=True)
class Asset:
    src: str
    dest: str
    kind: str  # file | dir


@dataclass(frozen=True)
class Action:
    tool: str
    args: tuple[str, ...]
    # Key deleted right before the tool runs, so a tool that short-circuits on
    # "already set" (plasma-apply-colorscheme compares the scheme name) really
    # re-applies updated content. Always backed up (see Component.all_keys).
    reset: "KeyRef | None" = None


@dataclass(frozen=True)
class RestoreAction:
    tool: str
    arg_from: KeyRef


@dataclass
class Component:
    id: str
    name: str
    description: str
    scope: str
    version: str
    path: Path
    tools: tuple[str, ...] = ()
    plasma_min: str | None = None
    icon_themes: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    renders: tuple[Render, ...] = ()
    assets: tuple[Asset, ...] = ()
    settings: tuple[Setting, ...] = ()
    actions: tuple[Action, ...] = ()
    capture_keys: tuple[KeyRef, ...] = ()
    capture_groups: tuple[GroupRef, ...] = ()
    capture_files: tuple[str, ...] = ()
    capture_wallpapers: bool = False
    restore_action: RestoreAction | None = None
    helper: str | None = None  # system scope: the privileged helper that installs it
    verify_keys: tuple[tuple[KeyRef, str], ...] = ()
    verify_files: tuple[str, ...] = ()
    notes: tuple[str, ...] = field(default_factory=tuple)
    optional: bool = False  # cosmetic extra; part of --all, labelled in `list`
    probe: str | None = None  # read-only pre-install check (PROBES)
    explicit: bool = False  # installed only when named; never by --all or 'all'

    def all_keys(self) -> list[KeyRef]:
        """Every individual key whose previous value must be backed up."""
        seen: dict[KeyRef, None] = {}
        for s in self.settings:
            seen[s.ref] = None
        for k in self.capture_keys:
            seen[k] = None
        for k, _ in self.verify_keys:
            seen[k] = None
        if self.restore_action:
            seen[self.restore_action.arg_from] = None
        for a in self.actions:
            if a.reset:
                seen[a.reset] = None
        return list(seen)


def _check_keys(table: dict, allowed: set[str], where: str) -> None:
    unknown = set(table) - allowed
    if unknown:
        raise ManifestError(f"{where}: unknown field(s) {sorted(unknown)}")


def _str(table: dict, key: str, where: str, required: bool = True) -> str | None:
    value = table.get(key)
    if value is None:
        if required:
            raise ManifestError(f"{where}: missing '{key}'")
        return None
    if not isinstance(value, str):
        raise ManifestError(f"{where}: '{key}' must be a string")
    return value


def _group(value, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise ManifestError(f"{where}: 'group' must be a non-empty list of strings")
    return tuple(value)


def _keyref(table: dict, where: str, extra: set[str] = frozenset()) -> KeyRef:
    _check_keys(table, {"file", "group", "key"} | set(extra), where)
    return KeyRef(_str(table, "file", where), _group(table.get("group"), where), _str(table, "key", where))


def parse(path: Path) -> Component:
    where = str(path)
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    _check_keys(data, {"id", "name", "description", "scope", "version", "requires", "depends_on",
                       "render", "asset", "setting", "action", "capture", "restore", "verify", "notes",
                       "optional", "explicit", "system"},
                where)
    cid = _str(data, "id", where)
    if not _ID.match(cid) or cid != path.parent.name:
        raise ManifestError(f"{where}: id must match directory name and [a-z0-9-]")
    scope = _str(data, "scope", where)
    if scope not in ("user", "system"):
        raise ManifestError(f"{where}: scope must be 'user' or 'system' (got {scope!r})")
    helper = None
    if scope == "system":
        # System components are only *built* by the engine. Installing them is
        # a separate privileged step with its own backup and recovery notes,
        # so the manifest may not describe user-level changes at all.
        forbidden = {"asset", "setting", "action", "capture", "restore", "verify", "depends_on",
                     "optional", "explicit"} & set(data)
        if forbidden:
            raise ManifestError(f"{where}: a system component may not declare {sorted(forbidden)}")
        sysd = data.get("system", {})
        _check_keys(sysd, {"helper"}, where + " [system]")
        helper = _str(sysd, "helper", where + " [system]")
        if helper not in SYSTEM_HELPERS:
            raise ManifestError(f"{where}: unknown system helper {helper!r}")
    elif "system" in data:
        raise ManifestError(f"{where}: [system] is only valid with scope='system'")

    req = data.get("requires", {})
    _check_keys(req, {"tools", "plasma", "icon_themes", "probe"}, where + " [requires]")
    tools = tuple(req.get("tools", []))
    probe = _str(req, "probe", where + " [requires]", False)
    if probe is not None and probe not in PROBES:
        raise ManifestError(f"{where}: unknown probe {probe!r}")
    for t in tools:
        if t not in TOOLS and t not in INTERNAL_TOOLS:
            raise ManifestError(f"{where}: tool {t!r} is not allow-listed")

    renders = []
    for i, r in enumerate(data.get("render", [])):
        w = f"{where} [[render]] #{i}"
        _check_keys(r, {"template", "output", "variant", "rasterize", "role", "layout"}, w)
        role = _str(r, "role", w, False)
        if role not in (None, "logo"):
            raise ManifestError(f"{w}: unknown role {role!r}")
        template = _str(r, "template", w)
        rel = template.split(":", 1)[1] if template.startswith("assets:") else template
        if rel.startswith("/") or ".." in rel.split("/") or ":" in rel:
            raise ManifestError(f"{w}: invalid template path {template!r}")
        raster = []
        for size in r.get("rasterize", []):
            if not (isinstance(size, list) and len(size) == 2 and all(isinstance(n, int) and 0 < n <= 8192 for n in size)):
                raise ManifestError(f"{w}: rasterize entries must be [width, height]")
            raster.append((size[0], size[1]))
        output = _str(r, "output", w)
        if ".." in output.split("/") or output.startswith("/"):
            raise ManifestError(f"{w}: output must be a relative path inside build/")
        layout = _str(r, "layout", w, False)
        if layout not in (None, "splash-watermark"):
            raise ManifestError(f"{w}: unknown layout {layout!r}")
        if layout and (raster or not output.endswith(".png") or role):
            raise ManifestError(f"{w}: layout renders need a .png output and no rasterize/role")
        renders.append(Render(template, output, _str(r, "variant", w, False), tuple(raster), role, layout))

    assets = []
    for i, a in enumerate(data.get("asset", [])):
        w = f"{where} [[asset]] #{i}"
        _check_keys(a, {"src", "dest", "kind"}, w)
        src, dest, kind = _str(a, "src", w), _str(a, "dest", w), a.get("kind", "file")
        if not src.split(":")[0] in ("build", "component"):
            raise ManifestError(f"{w}: src must start with build: or component:")
        if not dest.split(":")[0] in ("data", "config"):
            raise ManifestError(f"{w}: dest must start with data: or config:")
        if kind not in ("file", "dir"):
            raise ManifestError(f"{w}: kind must be 'file' or 'dir'")
        assets.append(Asset(src, dest, kind))

    settings = []
    for i, s in enumerate(data.get("setting", [])):
        w = f"{where} [[setting]] #{i}"
        ref = _keyref(s, w, {"value", "delete", "notify"})
        delete = bool(s.get("delete", False))
        value = _str(s, "value", w, required=not delete)
        if delete and value is not None:
            raise ManifestError(f"{w}: use either value or delete")
        settings.append(Setting(ref, None if delete else value, bool(s.get("notify", False))))

    actions = []
    for i, a in enumerate(data.get("action", [])):
        w = f"{where} [[action]] #{i}"
        _check_keys(a, {"tool", "args", "reset"}, w)
        tool = _str(a, "tool", w)
        args = a.get("args", [])
        if tool not in TOOLS:
            raise ManifestError(f"{w}: tool {tool!r} is not allow-listed")
        validators = TOOLS[tool]
        if len(args) != len(validators) or not all(isinstance(x, str) and v(x) for x, v in zip(args, validators)):
            raise ManifestError(f"{w}: invalid arguments for {tool}: {args!r}")
        reset = _keyref(a["reset"], w + " reset") if "reset" in a else None
        actions.append(Action(tool, tuple(args), reset))

    cap = data.get("capture", {})
    _check_keys(cap, {"keys", "groups", "files", "plasma_wallpapers"}, where + " [capture]")
    capture_keys = tuple(_keyref(k, where + " capture.keys") for k in cap.get("keys", []))
    capture_groups = []
    for g in cap.get("groups", []):
        _check_keys(g, {"file", "group"}, where + " capture.groups")
        capture_groups.append(GroupRef(_str(g, "file", where), _group(g.get("group"), where)))
    capture_files = tuple(cap.get("files", []))
    for f in capture_files:
        if not f.startswith("config:"):
            raise ManifestError(f"{where}: capture.files must be config: paths")

    restore_action = None
    rest = data.get("restore", {})
    _check_keys(rest, {"action"}, where + " [restore]")
    if "action" in rest:
        ra = rest["action"]
        _check_keys(ra, {"tool", "arg_from"}, where + " restore.action")
        tool = _str(ra, "tool", where)
        if tool not in TOOLS or TOOLS[tool] != [_arg_name]:
            raise ManifestError(f"{where}: restore.action tool must take a single name argument")
        restore_action = RestoreAction(tool, _keyref(ra.get("arg_from", {}), where + " restore.action.arg_from"))

    ver = data.get("verify", {})
    _check_keys(ver, {"keys", "files"}, where + " [verify]")
    verify_keys = []
    for k in ver.get("keys", []):
        ref = _keyref(k, where + " verify.keys", {"equals"})
        verify_keys.append((ref, _str(k, "equals", where)))

    deps = tuple(data.get("depends_on", []))
    return Component(
        id=cid, name=_str(data, "name", where), description=_str(data, "description", where),
        scope=scope, version=_str(data, "version", where), path=path.parent,
        tools=tools, plasma_min=req.get("plasma"), icon_themes=tuple(req.get("icon_themes", [])),
        depends_on=deps, renders=tuple(renders), assets=tuple(assets),
        settings=tuple(settings), actions=tuple(actions), capture_keys=capture_keys,
        capture_groups=tuple(capture_groups), capture_files=capture_files,
        capture_wallpapers=bool(cap.get("plasma_wallpapers", False)),
        restore_action=restore_action, verify_keys=tuple(verify_keys),
        verify_files=tuple(ver.get("files", [])), notes=tuple(data.get("notes", [])),
        optional=bool(data.get("optional", False)), helper=helper, probe=probe,
        explicit=bool(data.get("explicit", False)),
    )


def discover(components_dir: Path = COMPONENTS_DIR) -> dict[str, Component]:
    found: dict[str, Component] = {}
    for path in sorted(components_dir.glob("*/component.toml")):
        comp = parse(path)
        found[comp.id] = comp
    for comp in found.values():
        for dep in comp.depends_on:
            if dep not in found:
                raise ManifestError(f"{comp.id}: unknown dependency {dep!r}")
            if found[dep].scope != "user":
                raise ManifestError(f"{comp.id}: may not depend on system component {dep!r}")
    order(found, list(found))  # detects cycles
    return found


def order(components: dict[str, Component], wanted: list[str]) -> list[str]:
    """Dependency-closed, topologically ordered list of component ids."""
    result: list[str] = []
    visiting: set[str] = set()

    def visit(cid: str, chain: tuple[str, ...]) -> None:
        if cid in result:
            return
        if cid in visiting:
            raise ManifestError("dependency cycle: " + " -> ".join(chain + (cid,)))
        if cid not in components:
            raise ManifestError(f"unknown component {cid!r}")
        visiting.add(cid)
        for dep in components[cid].depends_on:
            visit(dep, chain + (cid,))
        visiting.discard(cid)
        result.append(cid)

    for cid in wanted:
        visit(cid, ())
    return result
