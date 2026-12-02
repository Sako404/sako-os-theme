#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Run all tests. None of them touch the real desktop:
#   test_unit.py         pure Python
#   test_integration.py  isolated HOME/XDG, fake Plasma tools, dead D-Bus
#   test_cli_contract.py the JSON contract used by the GUI (same isolation)
#   test_gui.py          SAKO Theme Manager: offscreen Qt, fake runner, plus one
#                        end-to-end run of the real CLI in the isolated HOME
#                        (skipped without PySide6/Kirigami)
#   test_plymouth.py     privileged Plymouth helper in a sandbox root with fake
#                        mkinitcpio/lsinitcpio/...; crash and failure injection
#   test_login.py        login-screen helper (Plasma Login Manager) in a sandbox root,
#                        real kwriteconfig6/kreadconfig6 on the sandbox config only
#   test_logout.py       logout screen: launcher and D-Bus Exec under /bin/sh with a
#                        fake greeter in a sandbox, engine install/restore in the
#                        isolated HOME, offscreen layout check (no session bus)
#   test_trust.py        code origin check for root runs of the system helpers (fake lstat,
#                        patched geteuid; nothing runs as root)
#   test_real_tools.py   real plasma-apply-colorscheme/-cursortheme, kwriteconfig6,
#                        kreadconfig6 in a full sandbox (no display, dead D-Bus);
#                        asserts the real user's config files are unchanged
set -eu
cd "$(dirname "$0")/.."
# A copy without .git (public tree, unpacked archive) builds into
# $XDG_CACHE_HOME; no suite may leave anything in the real cache.
XDG_CACHE_HOME=$(mktemp -d "${TMPDIR:-/tmp}/sako-tests-cache.XXXXXX")
export XDG_CACHE_HOME
trap 'rm -rf "$XDG_CACHE_HOME"' EXIT
python3 -I tests/test_unit.py
python3 -I tests/test_integration.py
python3 -I tests/test_cli_contract.py
python3 -I tests/test_gui.py
python3 -I tests/test_plymouth.py
python3 -I tests/test_login.py
python3 -I tests/test_logout.py
python3 -I tests/test_trust.py
python3 -I tests/test_real_tools.py
./bin/sako-theme contrast >/dev/null && echo "contrast contract: OK"
