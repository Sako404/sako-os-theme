#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Check built packages without installing them: unpack into a temporary
# directory and verify what the release needs.
#
#   tools/check-package.sh dist/sako-os-theme-*.pkg.tar.zst [dist/sako-theme-manager-*.pkg.tar.zst]
#
# * every document path the program prints exists under usr/share/doc/sako-os-theme
# * licence texts, TRADEMARKS.md and the asset register are in usr/share/licenses
# * no private document, no tests, no __pycache__ outside compiled byte-code
# * the packaged CLI runs (isolated HOME), reports mode "installed", its
#   version equals pkgver, and its docs_dir is the packaged documentation
set -eu
[ $# -ge 1 ] || { echo "usage: $0 PACKAGE..." >&2; exit 64; }
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
for p in "$@"; do bsdtar -xf "$p" -C "$root"; done
fail=0
bad() { echo "FAIL: $*"; fail=1; }
share="$root/usr/share/sako-os-theme"
doc="$root/usr/share/doc/sako-os-theme"
[ -x "$share/bin/sako-theme" ] || bad "no packaged CLI"
for rel in $(grep -rhoE "doc\(['\"][A-Za-z0-9_./-]+\.md['\"]\)" "$share/engine" | sed -E "s/doc\(['\"]//; s/['\"]\)//" | sort -u) \
           $(grep -rhoE '^helper = "[a-z]+"' "$share/components" | sed -E 's/helper = "([a-z]+)"/\1/' | tr '[:lower:]' '[:upper:]' | sed 's,^,recovery/,; s,$,.md,'); do
    [ -f "$doc/$rel" ] || bad "printed document missing: $rel"
done
for f in README.md CHANGELOG.md SECURITY.md INSTALL.md USER_GUIDE.md recovery/README.md; do
    [ -f "$doc/$f" ] || bad "documentation missing: $f"
done
# every licence the packages declare must have its full text
pkginfo_licences=$(bsdtar -xOf "$1" .PKGINFO | sed -n 's/^license = //p')
for lic in "$root"/usr/share/licenses/*/; do
    for f in LICENSE TRADEMARKS.md LICENSES.toml; do
        [ -f "$lic$f" ] || bad "licence file missing: ${lic#"$root"}$f"
    done
    for id in $pkginfo_licences; do
        [ -f "${lic}LICENSES/$id.txt" ] || bad "licence text missing: ${lic#"$root"}LICENSES/$id.txt"
    done
done
[ -n "$pkginfo_licences" ] || bad "no licence declared in .PKGINFO"
[ -d "$doc/private" ] && bad "private documents in the package"
find "$root" -name 'V1_READINESS.md' -o -name '*_HOST.md' -o -name '*_PL.md' | grep -q . && bad "private files in the package"
[ -d "$share/tests" ] && bad "tests in the package"
h="$root/home"
mkdir -p "$h"
about=$(HOME="$h" XDG_CONFIG_HOME="$h/.config" XDG_DATA_HOME="$h/.local/share" XDG_STATE_HOME="$h/.local/state" \
        XDG_CACHE_HOME="$h/.cache" python3 -I "$share/bin/sako-theme" --json about) || bad "packaged CLI does not run"
echo "$about" | python3 -I -c '
import json, sys
a = json.load(sys.stdin)
root, ver = sys.argv[1], sys.argv[2]
assert a["mode"] == "installed", a["mode"]
assert a["docs_dir"] == root + "/usr/share/doc/sako-os-theme", a["docs_dir"]
assert a["version"] == ver, (a["version"], ver)
print("packaged CLI: version", a["version"], "mode", a["mode"])
' "$root" "$(basename "$1" | sed -E 's/^sako-os-theme-([0-9][^-]*)-.*/\1/')" || bad "packaged CLI reports wrong mode, version or docs_dir"
[ "$fail" = 0 ] && echo "package check: OK"
exit "$fail"
