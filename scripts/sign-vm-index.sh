#!/usr/bin/env bash
# Sign only an independently approved VM index on an offline checkout.
# Media, guest logs and the Yocto build tree never need to reach this host.
set -euo pipefail
umask 077
export LC_ALL=C
[[ $# == 2 && $1 == --approve-build-index-sha256 && $2 =~ ^[0-9a-f]{64}$ ]] || {
    echo 'Usage: scripts/sign-vm-index.sh --approve-build-index-sha256 SHA256' >&2
    exit 2
}
approved=$2
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
source scripts/release-common.sh
version=$(<VERSION)
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(rc|beta)\.[1-9][0-9]*)?$ ]]
status=$(git status --porcelain)
[[ -z "$status" ]] || { echo "Sign only from a clean checkout" >&2; exit 1; }
dir="$root/out/$version/vm-release"
[[ "$(realpath -e -- "$dir")" == "$dir" ]]
public="$root/meta-cosmopod/recipes-mender/mender/files/artifact-verify-key.pem"
private="${COSMOPOD_KEY_DIR:-"$HOME/.config/cosmopod-os/keys"}/artifact-signing-private.pem"
signature="$dir/SHA256SUMS.sig"
[[ ! -e "$signature" && ! -L "$signature" ]] || { echo "Refusing to overwrite $signature" >&2; exit 1; }
for file in "$dir/SHA256SUMS" "$dir/BUILD-MANIFEST.txt" "$public" "$private"; do
    [[ -f "$file" && -s "$file" && ! -L "$file" ]] || { echo "Invalid input: $file" >&2; exit 1; }
done
[[ "$(stat -c '%a' "$private")" =~ ^(400|600)$ && -O "$private" ]] || {
    echo "Signing key must belong to you and have mode 0400 or 0600" >&2
    exit 1
}
snapshot=$(mktemp -d "$dir/.sign-vm.XXXXXXXX")
trap 'rm -rf -- "$snapshot"' EXIT
cp -- "$dir/SHA256SUMS" "$dir/BUILD-MANIFEST.txt" "$snapshot/"
index="$snapshot/SHA256SUMS"
manifest="$snapshot/BUILD-MANIFEST.txt"
[[ "$(sha256sum "$index" | cut -d' ' -f1)" == "$approved" ]] || {
    echo 'VM index does not match the approved digest' >&2
    exit 1
}
stem="Cosmopod-OS-$version-vm"
expected=$(printf './%s\n' BUILD-MANIFEST.txt BUILD-KAS-OVERLAY.yml \
    "$stem"-{cve-database.txt,cve-gate.txt,cve.json,licenses.tar.xz,spdx.tar.zst} \
    "$stem"-x86_64.{iso,iso.xz,qcow2} | sort)
if grep -Eqv '^[a-f0-9]{64}  \./[A-Za-z0-9._-]+$' "$index" ||
   [[ "$(cut -c67- "$index" | sort)" != "$expected" ]]; then
    echo 'Unexpected VM checksum file set' >&2
    exit 1
fi
grep -Fxq "$(sha256sum "$manifest" | cut -d' ' -f1)  ./BUILD-MANIFEST.txt" "$index"
validate_release_qualification "$manifest"
for field in format=cosmopod-build-manifest-v1 board=vm machine=genericx86-64 \
    "version=$version" source_dirty=false environment_sanitized=true task_network_isolation=true \
    "source_commit=$(git rev-parse HEAD)" "source_tree=$(git rev-parse 'HEAD^{tree}')" \
    "verification_key_sha256=$(sha256sum "$public" | cut -d' ' -f1)"; do
    [[ "$(grep -c "^${field%%=*}=" "$manifest")" == 1 ]] && grep -Fxq "$field" "$manifest" || {
        echo "Unexpected VM manifest field: ${field%%=*}" >&2
        exit 1
    }
done
openssl dgst -sha256 -sign "$private" -out "$snapshot/signature" "$index"
openssl dgst -sha256 -verify "$public" -signature "$snapshot/signature" "$index"
cmp "$index" "$dir/SHA256SUMS"
cmp "$manifest" "$dir/BUILD-MANIFEST.txt"
ln -T -- "$snapshot/signature" "$signature"
echo "Signed approved VM index: $signature"
