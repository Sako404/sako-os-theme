#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Release archive of the public tree plus SHA256SUMS and the PKGBUILD with
# that checksum, in dist/. Publishes nothing.
#
#   tools/make-dist.sh                 # in a public tree (has .public-manifest.json)
#   tools/make-dist.sh --private-test  # in the private repository: git archive of
#                                      # HEAD, for local tests only, never released
#   cd dist && makepkg
#
# The public archive is reproducible: files from the manifest only, sorted,
# owner root, the manifest's source date as every mtime, gzip without a
# timestamp. The same tree gives the same SHA-256.
set -eu
cd "$(dirname "$0")/.."
ver=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' engine/sako_theme/__init__.py)
name="sako-os-theme-$ver"
mkdir -p dist
if [ -f .public-manifest.json ]; then
    epoch=$(python3 -I -c 'import json; print(json.load(open(".public-manifest.json"))["source_date_epoch"])')
    list=$(mktemp)
    trap 'rm -f "$list"' EXIT
    python3 -I -c 'import json
for f in json.load(open(".public-manifest.json"))["files"]: print(f["path"])
print(".public-manifest.json")' > "$list"
    tar --format=gnu --sort=name --mtime="@$epoch" --owner=0 --group=0 --numeric-owner \
        --mode='u+rwX,go+rX,go-w' --transform "s,^,$name/," -cf - -T "$list" \
        | gzip -n -9 > "dist/$name.tar.gz"
    origin="public tree"
elif [ "${1:-}" = --private-test ]; then
    echo "warning: archive of the PRIVATE repository (HEAD), for local tests only; never publish it" >&2
    git archive --format=tar.gz --prefix="$name/" -o "dist/$name.tar.gz" HEAD
    origin="private HEAD $(git rev-parse --short HEAD)"
else
    echo "refusing: not a public tree (no .public-manifest.json). Export one with tools/make-public-tree.py," >&2
    echo "or use --private-test for a local test package that is never released." >&2
    exit 1
fi
(cd dist && sha256sum "$name.tar.gz" > SHA256SUMS)
sum=$(cut -d' ' -f1 dist/SHA256SUMS)
sed "s/^sha256sums=('SKIP')/sha256sums=('$sum')/" packaging/arch/PKGBUILD > dist/PKGBUILD
echo "dist/$name.tar.gz ($origin)"
echo "sha256 $sum"
