# SPDX-License-Identifier: AGPL-3.0-or-later
"""Privileged helper for the Plymouth component (system scope).

    sako-theme system plymouth status      what is configured and what each initramfs contains
    sako-theme system plymouth preflight   read-only safety checks; nothing is changed
    sudo sako-theme system plymouth apply  back up, install theme 'sako', rebuild ONE kernel's initramfs
    sudo sako-theme system plymouth restore [TX]   undo (also after a partial failure)

Rules (docs/recovery/PLYMOUTH.md):
  * Only configurations proven in a VM are supported (SUPPORTED below:
    distribution, boot loader, initramfs backend). Anything else, and any
    system where Plymouth is not enabled (no plymouth hook, no `splash` on
    the kernel command line), is blocked by preflight before any change.
    SAKO never enables Plymouth itself and never edits the boot loader,
    EFI or the kernel command line.
  * The main kernel is the running one (its pkgbase), unless --kernel names
    another preset.
  * Apply rebuilds only the main kernel's initramfs (`mkinitcpio -p <kernel>`,
    or `limine-mkinitcpio <kernel>` on Limine-managed systems). Later kernel
    updates rebuild every image with the configured theme, so restore
    rebuilds every image that contains 'sako', one preset at a time.
    The theme is selected with plymouth-set-default-theme WITHOUT its
    rebuild option, because that option rebuilds every preset.
  * The original theme and its package are never touched.
  * Every apply is a transaction under /var/backups/sako-os-theme/plymouth-<id>/
    with a copy of plymouthd.conf, the main initramfs and checksums. Restore
    is idempotent and converges from any interrupted state.
  * Tools are called by absolute path (never through PATH, since this runs as
    root), with a fixed argument list.

Sandbox mode (tests only): SAKO_PLYMOUTH_SANDBOX=<dir> treats <dir> as "/"
and SAKO_PLYMOUTH_FAKE_TOOLS=<dir> supplies every external tool.
"""

from __future__ import annotations

from .paths import CLI_NAME, doc

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

THEME = "sako"
REQUIRED_FILES = ("sako.plymouth", "watermark.png", "lock.png", "entry.png", "bullet.png")
OPTIONAL_FILES = ("box.png", "capslock.png")
STAMP = ".sako-os-theme.json"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
# Configurations proven in a VM (support policy: docs/COMPATIBILITY.md).
# Add a row only with a recorded VM test; preflight blocks every
# configuration that is not listed here.
SUPPORTED = (
    {"distro": "cachyos", "bootloader": "grub", "backend": "mkinitcpio",
     "evidence": "VM 2026-11-17 (GRUB path) and a real machine"},
    {"distro": "cachyos", "bootloader": "limine", "backend": "limine",
     "evidence": "VM 2026-11-14 (Limine)"},
)
INSTALLED_STATES = ("applied",)
FINAL_STATES = ("applied", "restored", "failed-restored", "cancelled")
TOOLS = ("plymouth-set-default-theme", "mkinitcpio", "limine-mkinitcpio", "lsinitcpio", "snapper",
         "journalctl")
_KERNEL = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_TX = re.compile(r"^plymouth-\d{8}-\d{6}(-\d+)?$")


class HelperError(RuntimeError):
    pass


class SimulatedCrash(BaseException):
    """Test hook: like a power loss; not caught by the helper."""


# --------------------------------------------------------------------------
# Environment


@dataclass
class Sys:
    root: Path
    build_dir: Path
    fake_tools: Path | None = None
    fail_at: str | None = None  # test hook, sandbox only
    log: list[str] = field(default_factory=list)

    @classmethod
    def from_environ(cls, build_dir: Path) -> "Sys":
        sandbox = os.environ.get("SAKO_PLYMOUTH_SANDBOX")
        if sandbox:
            fake = os.environ.get("SAKO_PLYMOUTH_FAKE_TOOLS")
            if not fake:
                raise HelperError("sandbox mode needs SAKO_PLYMOUTH_FAKE_TOOLS")
            return cls(Path(sandbox), build_dir, Path(fake), os.environ.get("SAKO_PLYMOUTH_FAIL_AT"))
        return cls(Path("/"), build_dir)

    @property
    def sandbox(self) -> bool:
        return self.fake_tools is not None

    def p(self, abs_path: str) -> Path:
        return self.root / abs_path.lstrip("/")

    @property
    def conf(self) -> Path:
        return self.p("/etc/plymouth/plymouthd.conf")

    @property
    def themes(self) -> Path:
        return self.p("/usr/share/plymouth/themes")

    @property
    def theme_dir(self) -> Path:
        return self.themes / THEME

    @property
    def backups(self) -> Path:
        return self.p("/var/backups/sako-os-theme")

    @property
    def source(self) -> Path:
        return self.build_dir / "plymouth" / THEME

    def tool(self, name: str) -> Path:
        if name not in TOOLS:
            raise HelperError(f"tool {name!r} is not allow-listed")
        return (self.fake_tools / name) if self.sandbox else Path("/usr/bin") / name

    def has_tool(self, name: str) -> bool:
        return self.tool(name).is_file()

    def run(self, name: str, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        cmd = [str(self.tool(name)), *args]
        # Never these two: they rebuild the initramfs of every kernel.
        if name == "mkinitcpio" and any(a in ("-P", "--allpresets") for a in args):
            raise HelperError("refusing to rebuild all presets")
        if name == "plymouth-set-default-theme" and any(a in ("-R", "--rebuild-initrd") for a in args):
            raise HelperError("refusing plymouth-set-default-theme --rebuild-initrd")
        env = {"PATH": "/usr/bin:/usr/sbin", "LC_ALL": "C"}
        if self.sandbox:
            env.update({k: v for k, v in os.environ.items() if k.startswith("SAKO_")})
            env.update(SAKO_PLYMOUTH_SANDBOX=str(self.root), PATH=f"{self.fake_tools}:/usr/bin")
        self.log.append(" ".join(cmd))
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
        if check and proc.returncode != 0:
            raise HelperError(f"{name} failed ({proc.returncode}): {(proc.stderr or proc.stdout).strip()[-800:]}")
        return proc

    def hook(self, point: str) -> None:
        if self.sandbox and self.fail_at:
            if self.fail_at == point:
                raise HelperError(f"simulated failure at {point}")
            if self.fail_at == "crash:" + point:
                raise SimulatedCrash(point)


# --------------------------------------------------------------------------
# Small helpers


def sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_hash(path: Path) -> str | None:
    if not path.is_dir():
        return None
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        if p.is_file() and p.name != STAMP:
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
    if not path.is_file():
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _atomic_copy(src: Path, dest: Path) -> None:
    """Copy next to the destination, fsync, then rename over it."""
    tmp = dest.with_name("." + dest.name + ".sako-tmp")
    shutil.copy2(src, tmp)
    with open(tmp, "rb") as fh:
        os.fsync(fh.fileno())
    os.replace(tmp, dest)


def configured_theme(s: Sys) -> str | None:
    """Theme named in plymouthd.conf [Daemon] Theme=, or None if unset."""
    if not s.conf.is_file():
        return None
    section = None
    for line in s.conf.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif section == "Daemon" and line.startswith("Theme") and "=" in line:
            key, value = line.split("=", 1)
            if key.strip() == "Theme":
                return value.strip() or None
    return None


# --------------------------------------------------------------------------
# Boot setup: which tool builds which image


@dataclass
class Kernel:
    name: str
    vmlinuz: Path
    images: list[Path]


@dataclass
class Boot:
    backend: str  # "mkinitcpio" (GRUB and other loaders reading /boot) | "limine"
    kernels: dict[str, Kernel]

    def rebuild_args(self, kernel: str) -> tuple[str, list[str]]:
        if self.backend == "limine":
            return "limine-mkinitcpio", [kernel]
        return "mkinitcpio", ["-p", kernel]


def _preset_value(text: str, key: str) -> str | None:
    m = re.search(rf'^\s*{key}\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else None


def _installed_kernels(s: Sys) -> set[str]:
    """Kernel packages that are installed: pkgbase of /usr/lib/modules/*."""
    out = set()
    mods = s.p("/usr/lib/modules")
    for f in sorted(mods.glob("*/pkgbase")) if mods.is_dir() else []:
        try:
            name = f.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if _KERNEL.match(name):
            out.add(name)
    return out


def detect_boot(s: Sys) -> Boot:
    presets = s.p("/etc/mkinitcpio.d")
    limine = s.has_tool("limine-mkinitcpio") and s.p("/etc/default/limine").is_file()
    esp = None
    if limine:
        text = s.p("/etc/default/limine").read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^\s*ESP_PATH\s*=\s*"?([^"\n]+)"?', text, re.M)
        esp = s.p(m.group(1).strip() if m else "/boot")
    kernels: dict[str, Kernel] = {}
    for preset in sorted(presets.glob("*.preset")) if presets.is_dir() else []:
        name = preset.stem
        if not _KERNEL.match(name):
            continue
        text = preset.read_text(encoding="utf-8", errors="replace")
        kver = _preset_value(text, "ALL_kver") or f"/boot/vmlinuz-{name}"
        images = []
        if limine:
            # limine-mkinitcpio-hook writes the image Limine boots to
            # <esp>/<machine-id>/<kernel>/initramfs (verified in the VM,
            # limine-mkinitcpio-hook 1.40). /boot/initramfs-<kernel>.img may
            # also exist but is not what Limine loads.
            images = sorted(p for p in esp.glob(f"*/{name}/initramfs") if p.is_file())
        else:
            img = _preset_value(text, "default_image")
            if img:
                images = [s.p(img)]
        kernels[name] = Kernel(name, s.p(kver), images)
    if limine:
        # On Limine systems a kernel update removes the mkinitcpio presets
        # ("Removing linux initcpios") and limine-mkinitcpio does not write
        # new ones (VM 2026-12-02, limine-mkinitcpio-hook 1.40): find every
        # installed kernel by its image on the ESP instead.
        installed = _installed_kernels(s)
        for img in sorted(esp.glob("*/*/initramfs")):
            name = img.parent.name
            if name in kernels or name not in installed or not img.is_file():
                continue
            vmlinuz = img.parent / "vmlinuz"
            images = sorted(p for p in esp.glob(f"*/{name}/initramfs") if p.is_file())
            kernels[name] = Kernel(name, vmlinuz if vmlinuz.is_file() else s.p(f"/boot/vmlinuz-{name}"), images)
    return Boot("limine" if limine else "mkinitcpio", kernels)


def os_id(s: Sys) -> str | None:
    """ID= from /etc/os-release (lower case), or None."""
    path = s.p("/etc/os-release")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r'^ID\s*=\s*"?([A-Za-z0-9._-]+)"?\s*$', text, re.M)
    return m.group(1).lower() if m else None


# Read-only markers of each boot loader (existence only; nothing executed).
_LOADER_MARKERS = {
    "grub": ("/boot/grub/grub.cfg", "/efi/grub/grub.cfg", "/boot/efi/grub/grub.cfg"),
    "limine": ("/etc/default/limine", "/boot/limine.conf", "/boot/limine/limine.conf",
               "/efi/limine.conf", "/boot/efi/limine.conf"),
    "systemd-boot": ("/boot/loader/loader.conf", "/efi/loader/loader.conf",
                     "/boot/efi/loader/loader.conf"),
    "refind": ("/boot/refind_linux.conf", "/efi/EFI/refind", "/boot/efi/EFI/refind",
               "/boot/EFI/refind"),
}


def boot_loaders(s: Sys) -> list[str]:
    found = []
    for name, markers in _LOADER_MARKERS.items():
        for m in markers:
            try:
                if s.p(m).exists():
                    found.append(name)
                    break
            except OSError:
                continue
    return found


def _alpm_hooks(s: Sys) -> list[str]:
    names = []
    for d in ("/usr/share/libalpm/hooks", "/etc/pacman.d/hooks"):
        try:
            names += [p.name for p in s.p(d).iterdir()]
        except OSError:
            continue
    return names


def backend_problems(s: Sys, boot: "Boot") -> list[str]:
    """Initramfs generators other than mkinitcpio, or UKI presets: unsupported."""
    problems = []
    hooks = _alpm_hooks(s)
    for gen in ("dracut", "booster"):
        if any(gen in h for h in hooks) or s.p(f"/usr/bin/{gen}").is_file():
            problems.append(f"{gen} is installed as an initramfs generator (only mkinitcpio is supported)")
    if not (s.has_tool("mkinitcpio") and (s.sandbox or s.p("/usr/bin/mkinitcpio").is_file())):
        problems.append("mkinitcpio not found")
    presets = s.p("/etc/mkinitcpio.d")
    for preset in sorted(presets.glob("*.preset")) if presets.is_dir() else []:
        text = preset.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*[A-Za-z_]*_uki\s*=", text, re.M):
            problems.append(f"{preset.name} builds a unified kernel image (UKI): not supported")
    return problems


def _bash_array(text: str, name: str) -> list[str] | None:
    """Last value of NAME=(...) / NAME+=(...) in a bash-style config."""
    value = None
    for m in re.finditer(rf"^\s*{name}(\+?)=\(([^)]*)\)", text, re.M):
        items = [w for w in m.group(2).split() if not w.startswith("#")]
        value = (value or []) + items if m.group(1) else items
    return value


def mkinitcpio_hooks(s: Sys, kernel: str) -> tuple[list[str] | None, str]:
    """HOOKS used for this kernel's image: the preset's config (or
    /etc/mkinitcpio.conf), then the drop-ins in /etc/mkinitcpio.conf.d."""
    conf = "/etc/mkinitcpio.conf"
    preset = s.p(f"/etc/mkinitcpio.d/{kernel}.preset")
    if preset.is_file():
        text = preset.read_text(encoding="utf-8", errors="replace")
        conf = _preset_value(text, "default_config") or _preset_value(text, "ALL_config") or conf
    files = [s.p(conf)]
    dropins = s.p("/etc/mkinitcpio.conf.d")
    if dropins.is_dir():
        files += sorted(dropins.glob("*.conf"))
    texts, sources = [], []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        texts.append(text)
        if _bash_array(text, "HOOKS") is not None:
            sources.append(f.name)
    # Read in the same order as mkinitcpio: later files override (HOOKS=)
    # or extend (HOOKS+=) earlier ones.
    hooks = _bash_array("\n".join(texts), "HOOKS")
    return hooks, ", ".join(sources) or "no HOOKS found"


def kernel_cmdline(s: Sys) -> list[str] | None:
    try:
        return s.p("/proc/cmdline").read_text(encoding="utf-8", errors="replace").split()
    except OSError:
        return None


def running_kernel(s: Sys) -> str | None:
    """pkgbase of the running kernel (/usr/lib/modules/<release>/pkgbase)."""
    try:
        release = s.p("/proc/sys/kernel/osrelease").read_text(encoding="utf-8").strip()
        base = s.p(f"/usr/lib/modules/{release}/pkgbase").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return base if _KERNEL.match(base) else None


def main_kernel(s: Sys, requested: str | None) -> tuple[str | None, str]:
    """The kernel whose image apply rebuilds, and how it was chosen."""
    if requested is not None:
        if not _KERNEL.match(requested):
            return None, f"invalid kernel name {requested!r}"
        return requested, f"{requested} (chosen with --kernel)"
    running = running_kernel(s)
    if running is None:
        return None, "cannot tell which kernel is running (no pkgbase for /proc/sys/kernel/osrelease)"
    return running, f"{running} (the running kernel)"


def config_row(s: Sys, boot: "Boot") -> tuple[dict | None, str]:
    """The SUPPORTED row this machine matches, and what was detected."""
    distro, loaders = os_id(s), boot_loaders(s)
    detected = f"distribution {distro or 'unknown'}, boot loader {'+'.join(loaders) or 'none found'}, " \
               f"initramfs backend {boot.backend}"
    if len(loaders) != 1:
        return None, detected + (": more than one boot loader found" if loaders else "")
    for row in SUPPORTED:
        if (row["distro"], row["bootloader"], row["backend"]) == (distro, loaders[0], boot.backend):
            return row, detected
    return None, detected


def image_themes(s: Sys, image: Path) -> set[str] | None:
    """Plymouth theme directories inside an initramfs (None: unreadable)."""
    if not image.is_file():
        return None
    try:
        proc = s.run("lsinitcpio", "-l", str(image), check=False)
    except PermissionError:
        return None
    if proc.returncode != 0:
        return None
    found = set()
    for line in proc.stdout.splitlines():
        m = re.match(r"^\.?/?usr/share/plymouth/themes/([^/]+)/\1\.plymouth$", line.strip())
        if m:
            found.add(m.group(1))
    return found


def kernel_version(s: Sys, name: str) -> str | None:
    """Module directory (= uname -r) owned by the kernel package `name`."""
    mods = s.p("/usr/lib/modules")
    for d in sorted(mods.iterdir()) if mods.is_dir() else []:
        base = d / "pkgbase"
        if base.is_file() and base.read_text(encoding="utf-8", errors="replace").strip() == name:
            return d.name
    return None


def fallback_booted(s: Sys, name: str) -> bool:
    """True if the journal holds a boot of this kernel that reached the
    graphical or multi-user target (not just the kernel banner)."""
    ver = kernel_version(s, name)
    if not ver or not s.has_tool("journalctl"):
        return False
    proc = s.run("journalctl", "--list-boots", "--no-pager", "-q", "-o", "json", check=False)
    if proc.returncode != 0:
        return False
    try:
        boots = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError:
        return False
    for b in boots[-50:]:
        bid = str(b.get("boot_id", ""))
        if not re.fullmatch(r"[0-9a-f]{32}", bid):
            continue
        k = s.run("journalctl", "-b", bid, "-k", "-q", "--no-pager", "-o", "cat", "-n", "1",
                  "-g", f"^Linux version {re.escape(ver)} ", check=False)
        if k.returncode != 0 or ver not in k.stdout:
            continue
        t = s.run("journalctl", "-b", bid, "-q", "--no-pager", "-o", "cat", "-n", "1",
                  "-g", "Reached target (Graphical Interface|Multi-User System)", check=False)
        if t.returncode == 0 and "Reached target" in t.stdout:
            return True
    return False


# --------------------------------------------------------------------------
# Build artefacts


def check_source(s: Sys) -> list[str]:
    """Problems with build/plymouth/sako (empty list: complete and valid)."""
    src, problems = s.source, []
    if not src.is_dir():
        return [f"{src} is missing; run 'sako-theme build plymouth' as your user first"]
    for name in REQUIRED_FILES:
        if not (src / name).is_file():
            problems.append(f"missing {name}")
    for name in REQUIRED_FILES + OPTIONAL_FILES:
        f = src / name
        if f.suffix == ".png" and f.is_file() and f.read_bytes()[:8] != PNG_MAGIC:
            problems.append(f"{name} is not a PNG file")
    allowed = set(REQUIRED_FILES + OPTIONAL_FILES)
    for f in src.iterdir():
        if f.name not in allowed or f.is_symlink() or not f.is_file():
            problems.append(f"unexpected entry {f.name}")
    desc = src / "sako.plymouth"
    if desc.is_file():
        text = desc.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^ModuleName=two-step$", text, re.M):
            problems.append("sako.plymouth must use ModuleName=two-step")
        if not re.search(rf"^ImageDir=/usr/share/plymouth/themes/{THEME}$", text, re.M):
            problems.append("sako.plymouth ImageDir must be /usr/share/plymouth/themes/sako")
        if "@@" in text:
            problems.append("sako.plymouth contains unrendered placeholders")
    return problems


# --------------------------------------------------------------------------
# Transactions


def _transactions(s: Sys) -> list[Path]:
    if not s.backups.is_dir():
        return []
    return sorted(p for p in s.backups.iterdir() if p.is_dir() and _TX.match(p.name))


def _state(txd: Path) -> dict:
    return _read_json(txd / "state.json", {})


def _set(txd: Path, state: dict, status: str, **extra) -> None:
    state.update(status=status, **extra)
    state.setdefault("history", []).append([time.strftime("%Y-%m-%dT%H:%M:%S"), status])
    _write_json(txd / "state.json", state)


def interrupted(s: Sys) -> list[str]:
    return [t.name for t in _transactions(s) if _state(t).get("status") not in FINAL_STATES]


def _new_tx(s: Sys) -> Path:
    base = "plymouth-" + time.strftime("%Y%m%d-%H%M%S")
    name, n = base, 1
    while (s.backups / name).exists():
        n += 1
        name = f"{base}-{n}"
    txd = s.backups / name
    txd.mkdir(parents=True, mode=0o700)
    return txd


# --------------------------------------------------------------------------
# Preflight


@dataclass
class Check:
    id: str
    level: str  # pass | warn | fail
    detail: str


def preflight(s: Sys, kernel: str | None = None) -> list[Check]:
    checks: list[Check] = []

    def add(cid: str, ok: bool, detail: str, level_if_bad: str = "fail") -> None:
        checks.append(Check(cid, "pass" if ok else level_if_bad, detail))

    # Supported configuration (D12): proven in a VM, otherwise blocked.
    boot = detect_boot(s)
    row, detected = config_row(s, boot)
    add("config", row is not None,
        f"{detected}: supported ({row['evidence']})" if row else
        f"{detected}: not a supported configuration; only configurations proven in a VM are "
        f"supported: {[(r['distro'], r['bootloader'], r['backend']) for r in SUPPORTED]}")
    bad_backend = backend_problems(s, boot)
    add("backend-support", not bad_backend, "initramfs: mkinitcpio only, no UKI" if not bad_backend
        else "; ".join(bad_backend))
    kernel, how = main_kernel(s, kernel)
    add("kernel-choice", kernel is not None, f"main kernel: {how}")

    # Plymouth must already be enabled by the system's own configuration.
    hooks, where = mkinitcpio_hooks(s, kernel) if kernel else (None, "")
    has_hook = bool(hooks) and any(h in ("plymouth", "sd-plymouth") for h in hooks)
    add("plymouth-hook", has_hook,
        f"plymouth hook in HOOKS ({where})" if has_hook else
        f"no plymouth hook in mkinitcpio HOOKS ({where}): Plymouth is not enabled on this system; "
        "enable it in your own system configuration first (SAKO never edits HOOKS)")
    cmdline = kernel_cmdline(s)
    splash = cmdline is not None and "splash" in cmdline and "plymouth.enable=0" not in cmdline \
        and "nosplash" not in cmdline
    add("splash-param", splash,
        "'splash' on the kernel command line" if splash else
        "the running kernel was not started with 'splash' (or Plymouth is disabled on the command line): "
        "the theme would never show; SAKO never edits the boot loader or kernel parameters")

    add("plymouth", s.p("/usr/lib/plymouth/two-step.so").is_file(),
        "Plymouth two-step module present" if s.p("/usr/lib/plymouth/two-step.so").is_file()
        else "Plymouth two-step module missing (/usr/lib/plymouth/two-step.so)")
    for t in ("plymouth-set-default-theme", "lsinitcpio"):
        add("tool:" + t, s.has_tool(t), f"{t} {'found' if s.has_tool(t) else 'missing'}")

    current = configured_theme(s)
    if current == THEME:
        unreadable = False
        try:
            stuck = [t for t in _transactions(s) if _state(t).get("status") not in
                     ("restored", "failed-restored", "cancelled")]
        except PermissionError:
            stuck, unreadable = [], True
        add("current-theme", False, "theme 'sako' is already configured"
            + (f" (transaction {stuck[-1].name}); run restore first to re-apply" if stuck else
               f"; {s.backups} is not readable, so its transactions cannot be checked (run with sudo)"
               if unreadable else
               " but no SAKO transaction exists; set the original theme by hand (see recovery notes)"))
    else:
        cur_dir = s.themes / (current or "text")
        add("current-theme", current is not None and cur_dir.is_dir(),
            f"current theme '{current}' installed at {cur_dir}" if current and cur_dir.is_dir()
            else f"current theme {current!r} is not set or not installed; restore would have no target")

    problems = check_source(s)
    add("build", not problems, "build/plymouth/sako complete" if not problems else "; ".join(problems))

    if s.theme_dir.exists():
        stamp = _read_json(s.theme_dir / STAMP)
        add("theme-dir", False, f"{s.theme_dir} already exists" +
            (" (installed by SAKO; run restore first)" if stamp else " and was NOT installed by SAKO; refusing"))
    else:
        add("theme-dir", True, f"{s.theme_dir} free")

    try:
        stuck = interrupted(s)
        add("interrupted", not stuck, "no interrupted transaction" if not stuck
            else f"interrupted transaction(s) {stuck}; run restore first")
    except PermissionError:
        add("interrupted", False, f"{s.backups} not readable (run with sudo)", "warn")

    add("pacman-lock", not s.p("/var/lib/pacman/db.lck").exists(),
        "no package transaction running" if not s.p("/var/lib/pacman/db.lck").exists()
        else "pacman database is locked (update running?); wait for it to finish")

    if kernel is None:
        return checks
    tool, args = boot.rebuild_args(kernel)
    add("backend", s.has_tool(tool), f"initramfs backend: {boot.backend} ({tool} {' '.join(args)})")
    main = boot.kernels.get(kernel)
    if main is None:
        add("kernel", False, f"no mkinitcpio preset or boot image for {kernel!r} (found: {sorted(boot.kernels)})")
    else:
        ok = main.vmlinuz.is_file() and len(main.images) == 1 and main.images[0].is_file()
        add("kernel", ok, f"{kernel}: kernel {main.vmlinuz} and one image {[str(i) for i in main.images]}"
            if ok else f"{kernel}: expected the kernel and exactly one initramfs image, found "
            f"{main.vmlinuz if main.vmlinuz.is_file() else 'no kernel'} / {[str(i) for i in main.images]}")
        if ok:
            themes = image_themes(s, main.images[0])
            add("main-image", themes is not None, f"main initramfs readable, themes: {sorted(themes or [])}"
                if themes is not None else "main initramfs cannot be listed (run with sudo)", "warn")

    fallbacks = [k for n, k in boot.kernels.items() if n != kernel and k.vmlinuz.is_file() and k.images
                 and all(i.is_file() for i in k.images)]
    add("fallback-kernel", bool(fallbacks),
        f"fallback kernel(s) with their own initramfs: {[k.name for k in fallbacks]} (not rebuilt by apply)"
        if fallbacks else "no second kernel with its own initramfs: no fallback if the main image breaks")
    for k in fallbacks:
        for img in k.images:
            themes = image_themes(s, img)
            if themes is None:
                add("fallback-image", False, f"{img} cannot be listed (run with sudo)", "warn")
            else:
                add("fallback-image", THEME not in themes,
                    f"{k.name} image keeps theme(s) {sorted(themes)}" if THEME not in themes
                    else f"{k.name} image already contains 'sako'; it is not an independent fallback", "warn")
    booted = [k.name for k in fallbacks if fallback_booted(s, k.name)]
    add("fallback-boot", bool(booted),
        f"the journal records a successful boot of {booted}" if booted else
        "no boot of a fallback kernel is recorded in the journal: boot it once from the boot menu "
        "(GRUB: Advanced options), log in, then run preflight again")

    snapper = s.p("/etc/snapper/configs/root").is_file()
    add("snapshots", snapper, "snapper config 'root' present" if snapper
        else "no snapper config 'root': no pre-apply snapshot; recovery is restore from a text "
             "console or the live-USB procedure in the recovery notes", "warn")
    menu = (s.p("/usr/bin/grub-btrfsd").is_file() if boot.backend == "mkinitcpio"
            else s.p("/usr/bin/limine-snapper-sync").is_file())
    add("snapshot-menu", menu, "snapshots are offered in the boot menu" if menu
        else "snapshots are not offered in the boot menu", "warn")
    if main is not None and main.images:
        try:
            same = os.stat(main.images[0]).st_dev == os.stat(s.root).st_dev
        except OSError:
            same = False
        add("snapshot-has-boot", same,
            "/boot is inside the root subvolume: snapshots contain kernels and initramfs" if same else
            "/boot is a separate filesystem: a snapshot does not contain the initramfs, so booting "
            "a snapshot alone cannot repair a broken image", "warn")

    if main is not None and main.images and main.images[0].is_file():
        need = main.images[0].stat().st_size
        probe = s.backups
        while not probe.exists():
            probe = probe.parent
        free_backup = shutil.disk_usage(probe).free
        free_boot = shutil.disk_usage(main.images[0].parent).free
        add("space", free_backup > 3 * need and free_boot > 2 * need,
            f"free: backups {free_backup >> 20} MiB, image dir {free_boot >> 20} MiB, image {need >> 20} MiB")
    return checks


def blocking(checks: list[Check]) -> list[Check]:
    return [c for c in checks if c.level == "fail"]


# --------------------------------------------------------------------------
# Apply


def apply(s: Sys, kernel: str | None = None, confirm=lambda checks: True, snapshot: bool = True) -> dict:
    if not s.sandbox and os.geteuid() != 0:
        raise HelperError(f"apply needs root: sudo {CLI_NAME} system plymouth apply")
    if kernel is not None and not _KERNEL.match(kernel):
        raise HelperError(f"invalid kernel name {kernel!r}")
    checks = preflight(s, kernel)
    if blocking(checks):
        return {"status": "blocked", "checks": [c.__dict__ for c in checks]}
    kernel, _how = main_kernel(s, kernel)
    if not confirm(checks):
        return {"status": "cancelled", "checks": [c.__dict__ for c in checks]}

    boot = detect_boot(s)
    main = boot.kernels[kernel]
    image = main.images[0]
    fallback_images = [str(i) for n, k in boot.kernels.items() if n != kernel for i in k.images]
    txd = _new_tx(s)
    state = {"id": txd.name, "kernel": kernel, "backend": boot.backend, "image": str(image),
             "vmlinuz": str(main.vmlinuz), "vmlinuz_sha256": sha256(main.vmlinuz),
             "previous_theme": configured_theme(s), "conf_existed": s.conf.is_file(),
             "conf_sha256": sha256(s.conf), "image_sha256": sha256(image),
             "fallback_sha256": {p: sha256(Path(p)) for p in fallback_images},
             "source_tree": tree_hash(s.source), "steps": []}
    _set(txd, state, "backup")
    if s.conf.is_file():
        shutil.copy2(s.conf, txd / "plymouthd.conf")
    shutil.copy2(image, txd / "initramfs.img")
    if sha256(txd / "initramfs.img") != state["image_sha256"]:
        raise HelperError("backup copy of the initramfs does not match the original")
    os.sync()
    s.hook("backup")

    if snapshot and s.p("/etc/snapper/configs/root").is_file() and s.has_tool("snapper"):
        proc = s.run("snapper", "-c", "root", "create", "--print-number",
                     "-d", f"SAKO Plymouth: before {txd.name}", check=False)
        state["snapshot"] = proc.stdout.strip() if proc.returncode == 0 else None
        if proc.returncode != 0:
            state["snapshot_error"] = (proc.stderr or proc.stdout).strip()[-300:]

    _set(txd, state, "applying")
    try:
        _step(txd, state, "theme-dir")
        tmp = s.themes / f".{THEME}.sako-tmp"
        if tmp.exists():
            shutil.rmtree(tmp)
        shutil.copytree(s.source, tmp)
        _write_json(tmp / STAMP, {"tx": txd.name, "tree": tree_hash(tmp)})
        os.replace(tmp, s.theme_dir)
        s.hook("theme-dir")

        _step(txd, state, "conf")
        s.run("plymouth-set-default-theme", THEME)
        if configured_theme(s) != THEME:
            raise HelperError("plymouthd.conf does not name 'sako' after plymouth-set-default-theme")
        s.hook("conf")

        _step(txd, state, "initramfs")
        tool, args = boot.rebuild_args(kernel)
        s.hook("before-initramfs")
        s.run(tool, *args)
        s.hook("initramfs")

        _step(txd, state, "verify")
        problems = verify(s, state)
        if problems:
            raise HelperError("verification failed: " + "; ".join(problems))
    except Exception as exc:  # noqa: BLE001 - every failure triggers restore
        _set(txd, state, "failed", error=str(exc))
        report = _restore(s, txd)
        return {"status": "failed-restored" if not report["errors"] else "failed-restore-incomplete",
                "tx": txd.name, "error": str(exc), "restore": report, "log": s.log}
    _set(txd, state, "applied", image_after_sha256=sha256(image))
    return {"status": "applied", "tx": txd.name, "kernel": kernel, "image": str(image),
            "snapshot": state.get("snapshot"), "checks": [c.__dict__ for c in checks], "log": s.log}


def _step(txd: Path, state: dict, name: str) -> None:
    state["steps"].append(name)
    _write_json(txd / "state.json", state)


def verify(s: Sys, state: dict) -> list[str]:
    problems = []
    if configured_theme(s) != THEME:
        problems.append("plymouthd.conf does not select 'sako'")
    stamp = _read_json(s.theme_dir / STAMP)
    if not stamp or stamp.get("tree") != tree_hash(s.theme_dir):
        problems.append(f"{s.theme_dir} is missing or was modified")
    image = Path(state["image"])
    themes = image_themes(s, image)
    if themes is None:
        problems.append(f"cannot list {image}")
    elif THEME not in themes:
        problems.append(f"{image} does not contain the sako theme (found {sorted(themes)})")
    for path, digest in state.get("fallback_sha256", {}).items():
        if sha256(Path(path)) != digest:
            problems.append(f"fallback image {path} changed; it must not be rebuilt")
    return problems


# --------------------------------------------------------------------------
# Restore


def restore(s: Sys, tx: str | None = None) -> dict:
    if not s.sandbox and os.geteuid() != 0:
        raise HelperError(f"restore needs root: sudo {CLI_NAME} system plymouth restore")
    txs = _transactions(s)
    if tx is None:
        candidates = [t for t in txs if _state(t).get("status") not in ("restored", "failed-restored",
                                                                          "cancelled")]
        if not candidates:
            raise HelperError("nothing to restore: no applied or interrupted SAKO Plymouth transaction")
        txd = candidates[-1]
    else:
        if not _TX.match(tx) or not (s.backups / tx).is_dir():
            raise HelperError(f"unknown transaction {tx!r}")
        txd = s.backups / tx
    newer = [t.name for t in txs if t.name > txd.name and _state(t).get("status") in INSTALLED_STATES]
    if newer:
        raise HelperError(f"restore the newer transaction(s) first: {newer}")
    return _restore(s, txd)


def _restore(s: Sys, txd: Path) -> dict:
    """Converge on the state recorded in the backup. Safe to run repeatedly
    and from any interrupted point; each step checks before it acts."""
    state = _state(txd)
    report = {"tx": txd.name, "restored": [], "skipped": [], "errors": []}
    if not state:
        report["errors"].append(f"state.json missing; restore by hand ({doc('recovery/PLYMOUTH.md')})")
        return report
    was_failed = state.get("status") in ("failed", "failed-restore-incomplete")
    _set(txd, state, "restoring")

    # 1. plymouthd.conf first, so any rebuild below picks the original theme.
    conf_ok = False
    try:
        backup_conf = txd / "plymouthd.conf"
        if state.get("conf_existed"):
            if sha256(s.conf) != state["conf_sha256"]:
                if sha256(backup_conf) != state["conf_sha256"]:
                    raise HelperError("backup of plymouthd.conf is damaged")
                s.conf.parent.mkdir(parents=True, exist_ok=True)
                _atomic_copy(backup_conf, s.conf)
                report["restored"].append(f"{s.conf} (theme {state.get('previous_theme')!r})")
            else:
                report["skipped"].append(f"{s.conf} already original")
        elif s.conf.exists():
            s.conf.unlink()
            report["restored"].append(f"{s.conf} removed (did not exist before)")
        s.hook("restore-conf")
        conf_ok = True
    except HelperError as exc:
        report["errors"].append(str(exc))

    # 2. Initramfs of the main kernel.
    image = Path(state["image"])
    try:
        if sha256(image) == state["image_sha256"]:
            report["skipped"].append(f"{image} already original")
        elif state["backend"] != "limine" and sha256(Path(state["vmlinuz"])) == state["vmlinuz_sha256"] and \
                sha256(txd / "initramfs.img") == state["image_sha256"]:
            # Never on Limine: limine.conf pins a BLAKE2 hash of every image,
            # and only limine-mkinitcpio updates it. A copied-back image would
            # no longer match the hash in the boot menu.
            # Same kernel as at backup time: the saved image matches its modules.
            _atomic_copy(txd / "initramfs.img", image)
            report["restored"].append(f"{image} (copy from backup)")
        else:
            # Limine, or the kernel was updated since (the old image would not
            # match its modules): rebuild this one kernel with the original theme.
            tool, args = Boot(state["backend"], {}).rebuild_args(state["kernel"])
            s.run(tool, *args)
            report["restored"].append(f"{image} (rebuilt for the current kernel with the original theme)")
        s.hook("restore-image")
        themes = image_themes(s, image)
        if themes is not None and THEME in themes:
            report["errors"].append(f"{image} still contains the sako theme")
    except HelperError as exc:
        report["errors"].append(f"initramfs: {exc}")

    # 2b. Every other image that contains 'sako' (D13): a kernel, mkinitcpio
    #     or plymouth update rebuilds all images with the configured theme.
    #     One preset at a time, never all presets; only with the original
    #     plymouthd.conf in place, otherwise the rebuild would add 'sako' again.
    report["images"] = {}
    try:
        boot = detect_boot(s)
    except OSError as exc:
        boot = None
        report["errors"].append(f"cannot read the boot setup: {exc}")
    for name, k in sorted(boot.kernels.items()) if boot else []:
        if name == state["kernel"]:
            continue
        with_sako = []
        for img in k.images:
            themes = image_themes(s, img)
            if themes is None:
                if img.is_file():
                    report["errors"].append(f"{img} cannot be listed (run with sudo); not checked")
                continue
            if THEME in themes:
                with_sako.append(img)
        if not with_sako:
            continue
        if not conf_ok:
            report["errors"].append(f"{name}: image(s) {[str(i) for i in with_sako]} contain 'sako' but "
                                    "plymouthd.conf is not original; not rebuilt")
            continue
        try:
            tool, args = boot.rebuild_args(name)
            s.run(tool, *args)
            s.hook("restore-other-image")
            for img in with_sako:
                after = image_themes(s, img)
                if after is None or THEME in after:
                    report["errors"].append(f"{img} still contains the sako theme after rebuilding {name}")
                else:
                    report["restored"].append(f"{img} (rebuilt with the original theme; it contained 'sako' "
                                              "after an update)")
        except HelperError as exc:
            report["errors"].append(f"{name}: {exc}")

    # 3. Theme directory last, and only when no image references it any more.
    tmp = s.themes / f".{THEME}.sako-tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
        report["restored"].append(f"{tmp} (leftover) removed")
    stamp = _read_json(s.theme_dir / STAMP)
    if s.theme_dir.exists():
        if stamp and stamp.get("tx") == txd.name and stamp.get("tree") == tree_hash(s.theme_dir):
            shutil.rmtree(s.theme_dir)
            report["restored"].append(f"{s.theme_dir} removed")
        elif stamp and stamp.get("tx") == txd.name:
            report["errors"].append(f"{s.theme_dir} was modified after install; left in place")
        else:
            report["skipped"].append(f"{s.theme_dir} not installed by {txd.name}; left in place")

    for path, digest in state.get("fallback_sha256", {}).items():
        if sha256(Path(path)) != digest and not any(path in r for r in report["restored"]):
            report["skipped"].append(f"note: image {path} changed since backup (e.g. a kernel update) "
                                     "and does not contain 'sako'; left as it is")
    final = ("failed-restored" if was_failed else "restored") if not report["errors"] else \
        ("failed-restore-incomplete" if was_failed else "restore-incomplete")
    _set(txd, state, final)
    return report


# --------------------------------------------------------------------------
# Status


def status(s: Sys, kernel: str | None = None) -> dict:
    boot = detect_boot(s)
    kernel, _how = main_kernel(s, kernel)
    stamp = _read_json(s.theme_dir / STAMP)
    try:
        txs = [{"id": t.name, "status": _state(t).get("status")} for t in _transactions(s)]
        stuck = interrupted(s)
    except PermissionError:
        txs, stuck = "unreadable (run with sudo)", "unknown"
    kernels = {}
    for name, k in boot.kernels.items():
        kernels[name] = {"images": {str(i): (sorted(t) if (t := image_themes(s, i)) is not None
                                             else "unreadable (run with sudo)") for i in k.images},
                         "main": name == kernel}
    row, detected = config_row(s, boot)
    with_sako = sorted(img for k in kernels.values() for img, th in k["images"].items()
                       if isinstance(th, list) and THEME in th)
    return {"configured_theme": configured_theme(s), "backend": boot.backend,
            "configuration": detected, "supported": row is not None,
            "sako_installed": s.theme_dir.is_dir(), "sako_stamp": stamp,
            "kernels": kernels, "images_with_sako": with_sako,
            "transactions": txs, "interrupted": stuck}


# --------------------------------------------------------------------------
# CLI (called from cli.py: sako-theme system plymouth ...)


def main(args, build_dir: Path, as_json: bool) -> int:
    s = Sys.from_environ(build_dir)
    out = (lambda d: print(json.dumps(d, indent=2, default=str))) if as_json else None
    try:
        if args.action == "status":
            data = status(s, args.kernel)
            if out:
                out(data)
            else:
                print(f"configured theme : {data['configured_theme']}")
                print(f"configuration    : {data['configuration']} "
                      f"({'supported' if data['supported'] else 'NOT supported'})")
                print(f"backend          : {data['backend']}")
                print(f"sako installed   : {data['sako_installed']}")
                for name, k in data["kernels"].items():
                    for img, themes in k["images"].items():
                        print(f"{'main' if k['main'] else 'other':<5} {name:<22} {img}: {themes}")
                if isinstance(data["transactions"], str):
                    print(f"transactions     : {data['transactions']}")
                else:
                    for t in data["transactions"]:
                        print(f"transaction {t['id']}: {t['status']}")
            return 0
        if args.action == "preflight":
            checks = preflight(s, args.kernel)
            if out:
                out([c.__dict__ for c in checks])
            else:
                for c in checks:
                    print(f"  {c.level.upper():<4}  {c.id:<18} {c.detail}")
                print("Preflight: " + ("BLOCKED" if blocking(checks) else "no blockers (warnings need a human check)"))
            return 1 if blocking(checks) else 0
        if args.action == "apply":
            def confirm(checks):
                if args.yes:
                    return True
                if as_json or not sys.stdin.isatty():
                    raise HelperError("refusing to apply without --yes in non-interactive mode")
                for c in checks:
                    print(f"  {c.level.upper():<4}  {c.id:<18} {c.detail}")
                kname = next((c["detail"] for c in map(lambda c: c.__dict__, checks) if c["id"] == "kernel-choice"),
                             "the main kernel")
                print(f"\nThis rebuilds one initramfs ({kname}). Later kernel updates rebuild every image with "
                      f"the SAKO theme; restore covers all of them. Recovery: {doc('recovery/PLYMOUTH.md')}")
                return input("Apply the SAKO Plymouth theme? [y/N] ").strip().lower() in ("y", "yes")
            result = apply(s, args.kernel, confirm, snapshot=not args.no_snapshot)
            if out:
                out(result)
            else:
                st = result["status"]
                if st == "applied":
                    print(f"Applied. Transaction {result['tx']}, snapshot {result.get('snapshot')}.")
                    print(f"Reboot to see it. Undo: sudo {CLI_NAME} system plymouth restore")
                elif st == "blocked":
                    for c in result["checks"]:
                        if c["level"] == "fail":
                            print(f"  blocked: {c['id']}: {c['detail']}")
                elif st == "cancelled":
                    print("Cancelled. Nothing was changed.")
                else:
                    print(f"Failed: {result['error']}")
                    _print_report(result["restore"])
            return {"applied": 0, "cancelled": 0, "blocked": 4}.get(result["status"], 2)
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
