#!/usr/bin/env bash
set -euo pipefail

[[ $# == 1 && $1 =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-(beta|rc)\.[1-9][0-9]*)?$ ]] || {
    echo 'Usage: scripts/publish-release.sh VERSION' >&2
    exit 2
}
version=$1
release_flags=()
if [[ "$version" == *-* ]]; then
    release_flags+=(--prerelease --latest=false)
fi
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
[[ "$(cat VERSION)" == "$version" && -z "$(git status --porcelain)" ]] || {
    echo 'Publish from the clean matching release checkout' >&2
    exit 1
}
command -v gh >/dev/null
# Reuse the full signature, provenance, CVE and integrity validators.
for board in vm pi4 pi5; do
    bash scripts/validate-artifacts.sh "$board" "$version" --channel release
    test -s "out/$version/$board-release/SHA256SUMS.sig" || {
        echo "Missing signed $board release index" >&2
        exit 1
    }
done
for board in pi4 pi5; do
    test -s "out/$version/$board-release/Cosmopod-OS-$version-$board.mender"
done
if gh release view "v$version" --repo Jxyden34/cosmopod-os >/dev/null 2>&1; then
    echo 'Release already exists; refusing to overwrite assets' >&2
    exit 1
fi
stage=$(mktemp -d "${COSMOPOD_BUILD_ROOT:-"${TMPDIR:-/tmp}"}/cosmopod-draft.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
for board in vm pi4 pi5; do
    directory="out/$version/$board-release"
    for file in "$directory"/*; do
        # Mandatory local boot evidence has already been validated. Do not
        # upload console logs, host paths or screenshots as public assets.
        if [[ "$board" == vm && "${file##*/}" == smoke && -d "$file" && ! -L "$file" ]]; then
            continue
        fi
        [[ -f "$file" && ! -L "$file" ]] || exit 1
        name=${file##*/}
        case "$name" in
            SHA256SUMS) name="SHA256SUMS-$board" ;;
            SHA256SUMS.sig) name="SHA256SUMS-$board.sig" ;;
            BUILD-MANIFEST.txt) name="BUILD-MANIFEST-$board.txt" ;;
            BUILD-KAS-OVERLAY.yml) name="BUILD-KAS-OVERLAY-$board.yml" ;;
            *.iso) continue ;;
            *.qcow2)
                test ! -e "$stage/$name.xz"
                xz -T2 -6 --stdout -- "$file" > "$stage/$name.xz"
                xz -dc -- "$stage/$name.xz" | cmp - "$file"
                continue
                ;;
        esac
        test ! -e "$stage/$name"
        cp --reflink=auto -- "$file" "$stage/$name"
    done
done
for file in "$stage"/*; do
    (( $(stat -c '%s' "$file") < 2147483648 )) || {
        echo "Asset exceeds GitHub's per-file 2 GiB limit: ${file##*/}" >&2
        exit 1
    }
done
gh release create "v$version" "$stage"/* --repo Jxyden34/cosmopod-os \
    --target "$(git rev-parse HEAD)" --title "Cosmopod OS $version" --draft "${release_flags[@]}" \
    --notes 'Signed standalone Pi updates and factory/VM media. Physical qualification and release approval must be reviewed before publishing this draft. See docs/UPDATE-SYSTEM.md for installation and recovery.'
echo 'Draft uploaded. Publish only after hardware, power-loss and signed update/rollback qualification passes.'
