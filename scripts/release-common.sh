#!/usr/bin/env bash

# Shared release-input validation. Callers choose their own error messages.
validate_https_origin() {
    local origin=${1-} authority host port label
    local -a labels

    [[ "$origin" == https://* ]] || return 1
    authority=${origin#https://}
    [[ "$authority" =~ ^([A-Za-z0-9.-]+)(:([0-9]+))?$ ]] || return 1
    host=${BASH_REMATCH[1]}
    port=${BASH_REMATCH[3]:-}
    ((${#host} <= 253)) || return 1
    [[ "$host" != .* && "$host" != *. && "$host" != *..* ]] || return 1

    IFS=. read -r -a labels <<< "$host"
    ((${#labels[@]} > 0)) || return 1
    for label in "${labels[@]}"; do
        [[ "$label" =~ ^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?$ ]] || return 1
    done

    if [[ -n "$port" ]]; then
        [[ "$port" =~ ^[1-9][0-9]{0,4}$ ]] || return 1
        ((10#$port <= 65535)) || return 1
    fi
}

# mender-artifact 4.4 reports "Compatible types". Accept the older label
# too, but never a partial match, multiple devices or conflicting records.
validate_pi_identity() {
    local metadata=$1 name=$2 device=$3
    [[ $(grep -c '^  Name:' <<<"$metadata") -eq 1 &&
       $(grep -Ec '^  Compatible (types|devices):' <<<"$metadata") -eq 1 ]] &&
        grep -Fqx "  Name: $name" <<<"$metadata" &&
        grep -Fqx -e "  Compatible types: [$device]" \
                  -e "  Compatible devices: [$device]" <<<"$metadata" || {
        echo "Unexpected or ambiguous Pi artifact name or device type" >&2
        return 1
    }
}

validate_pi_boot() {
    local image=$1 target=$2 start sectors fat listing file bytes
    local template=$3
    local -a files=(config.txt cmdline.txt boot.scr)
    case "$target" in
        pi4) files+=(kernel8.img bcm2711-rpi-4-b.dtb start4.elf fixup4.dat) ;;
        pi5) files+=(kernel_2712.img bcm2712-rpi-5-b.dtb) ;;
        *) return 1 ;;
    esac
    # Read the actual first partition without mounting or modifying the media.
    read -r start sectors < <(partx -g -n 1 -o START,SECTORS "$image") || return 1
    (( start > 0 && sectors > 0 )) || return 1
    fat="$image@@$((start * 512))"
    listing=$(mdir -b -i "$fat" ::/) || return 1
    if grep -Eiq '^::/cosmopod\.conf$' <<< "$listing"; then
        echo "Factory boot partition contains a live provisioning file" >&2
        return 1
    fi
    mtype -i "$fat" ::/cosmopod.conf.example | cmp - "$template" || {
        echo "Missing or changed factory provisioning template" >&2
        return 1
    }
    for file in "${files[@]}"; do
        if ! bytes=$(mtype -i "$fat" "::/$file" | wc -c) || (( bytes == 0 )); then
            echo "Missing, unreadable or empty $target boot file: $file" >&2
            return 1
        fi
    done
    if [[ "$target" == pi4 ]]; then
        local overlays
        overlays=$(mtype -i "$fat" ::/config.txt | tr -d '\r' |
            awk '/^[[:space:]]*dtoverlay[[:space:]]*=[[:space:]]*vc4-/ {print}') || return 1
        if [[ "$overlays" != "dtoverlay=vc4-kms-v3d,cma-256" ]]; then
            echo "Expected a single Pi 4 VC4 overlay with cma-256 in config.txt" >&2
            return 1
        fi
    fi
}

# Recovery must already work on the slot that a failed trial returns to.
validate_pi_recovery() {
    local image=$1 expected=$2 tool info
    local unit=cosmopod-reconcile.service
    local path=/usr/lib/systemd/system/$unit
    local wants=/etc/systemd/system/multi-user.target.wants/$unit
    LC_ALL=C debugfs -R "cat $path" "$image" 2>/dev/null | cmp - "$expected" || {
        echo "Missing or changed Pi recovery service" >&2
        return 1
    }
    LC_ALL=C debugfs -R "stat $wants" "$image" 2>/dev/null |
        grep -Fx "Fast link dest: \"$path\"" >/dev/null || {
        echo "Pi recovery service is not enabled" >&2
        return 1
    }
    for tool in cosmopod-update mender-update mdb_dump fw_printenv findmnt; do
        info=$(LC_ALL=C debugfs -R "stat /usr/bin/$tool" "$image" 2>/dev/null) || return 1
        if ! grep -Eq 'Type: regular +Mode: +0755 ' <<<"$info" ||
           ! grep -Eq '^User: +0 .* Size: +[1-9][0-9]*$' <<<"$info"; then
            echo "Missing or invalid Pi recovery executable: $tool" >&2
            return 1
        fi
    done
}

# Check the actual commit hook before signing and again before publishing.
validate_pi_health_script() {
    local artifact=$1 health=ArtifactCommit_Enter_50_cosmopod-health
    tar -xOf "$artifact" header.tar.gz | tar -xzOf - "scripts/$health" |
        cmp - "$root/meta-cosmopod/recipes-core/cosmopod-config/files/$health"
}

# Validate the payload, not just tar member names (which can name dangling links).
validate_spdx_bundle() {
    local archive=$1 board=$2
    zstd --decompress --stdout --quiet "$archive" |
        python3 "$(dirname -- "${BASH_SOURCE[0]}")/validate-spdx.py" --board "$board"
}

# Exact repository files allowed to influence a release build. Keeping this
# list shared prevents builder, validator, and offline signer policy drift.
release_input_paths() {
    local kas_config=${1-} kas_version=${2-}
    [[ "$kas_version" == 5.4 ]] || return 1
    case "$kas_config" in
        kas/raspberrypi4.yml|kas/raspberrypi5.yml|kas/vm-x86_64.yml) ;;
        *) return 1 ;;
    esac
    printf '%s\n' \
        scripts/build.sh \
        scripts/release-common.sh \
        scripts/validate-spdx.py \
        "scripts/requirements-kas-$kas_version-linux-x86_64.txt" \
        scripts/verify-kas-install.py \
        scripts/check-cve-report.py \
        scripts/inspect-cve-database.py \
        security/cve-waivers.json \
        kas/common.yml \
        "$kas_config" \
        meta-cosmopod/recipes-mender/mender/files/artifact-verify-key.pem
}

# Hash every tracked and non-ignored untracked source file plus Git status.
# This catches working-tree changes while a long build is running.
git_source_fingerprint() {
    local repo=$1 path file_hash
    (
        cd -- "$repo"
        printf 'commit\0'
        git rev-parse HEAD
        printf 'status\0'
        git status --porcelain=v1 -z --untracked-files=all
        printf 'files\0'
        git ls-files --cached --others --exclude-standard -z | \
            LC_ALL=C sort -zu | while IFS= read -r -d '' path; do
                printf 'path\0%s\0' "$path"
                if [[ -L "$path" ]]; then
                    printf 'symlink\0%s\0' "$(readlink -- "$path")"
                elif [[ -f "$path" ]]; then
                    file_hash=$(sha256sum -- "$path" | awk '{print $1}')
                    printf 'file\0%s\0' "$file_hash"
                elif [[ -d "$path" ]]; then
                    printf 'directory\0'
                else
                    printf 'missing\0'
                fi
            done
    ) | sha256sum | awk '{print $1}'
}
