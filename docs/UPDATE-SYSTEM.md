# Standalone signed updates

Cosmopod uses Mender's on-device A/B installer without a Mender server. Users
download board-specific signed files from public GitHub Releases. No device
registration, tenant token, Kubernetes cluster, or always-on home server is
required. Managed Mender daemons are disabled and masked in factory images.

This is implemented from development version 0.73.0. Implementation and source
tests are not proof of physical Pi update, rollback, watchdog, or power-loss
qualification. Do not label the OS 1.0.0 until those tests and security gates pass.

## User workflow

On a Pi already flashed with a matching standalone factory image:

```sh
cosmopod-update status
cosmopod-update check
sudo cosmopod-update install
sudo reboot
# Reconnect over SSH after the reboot and inspect the running system.
cosmopod-update status
sudo cosmopod-update commit
```

### Choosing an update channel

Stable is the default on every invocation, even on a Pi running a preview.
From RC4 source onward, opt in separately for each check and install:

| Option | Eligible releases |
|---|---|
| `--channel stable` or omitted | Stable only |
| `--channel rc` | Stable and release candidates |
| `--channel beta` | Stable, release candidates and betas |

```sh
cosmopod-update check --channel rc
sudo cosmopod-update install --channel rc
# Or, on a beta test device:
cosmopod-update check --channel beta
sudo cosmopod-update install --channel beta
```

Choose one pair, then follow the same reboot, inspection and commit steps above.
To pin what you checked, add e.g. `--version 1.1.0-rc.2` to the RC install.
An explicit version on `check` only compares versions, not download availability.
Preview discovery compares published GitHub tags numerically, not by upload date:
`1.0.0-beta.10 < 1.0.0-rc.1 < 1.0.0-rc.2 < 1.0.0`. Drafts and mislabeled
tags are skipped. If discovery reaches 200 entries it requires an exact version.
No eligible releases is normal before publication; an inaccessible index is an
error. Neither channel changes the verifier, signature requirements or the
shared boot partition. Older factory updaters need the channel-aware updater
before they can use these options.

Default `check` reads the latest non-draft, non-prerelease `vVERSION` GitHub release.
`install --version 1.0.1` selects an explicit stable version. Both select Pi 4
or Pi 5 from the Mender device type; VM images are explicitly rejected.
Installation rejects the current version, downgrades, and another pending
wrapper-managed transaction. It never reboots or commits automatically.

Before touching a rootfs slot, the command verifies the per-board SHA256SUMS
signature using the public key built into the OS and verifies the downloaded
artifact's SHA-256. Mender then independently checks the artifact signature and
device compatibility. A plain checksum from a website is not an authenticity
check. All downloads and redirects require HTTPS; no GitHub credentials are
sent by the device. Public API rate limits apply to release discovery; use an
explicit version if latest-release discovery is temporarily unavailable.

`commit` requires a new boot ID and the requested OS version. Mender executes
the artifact's health gate: 120 continuous healthy seconds within a 300-second
deadline, checking /data, persistence, networking, SSH, Weston/Wayland, and Pi
watchdog configuration. Managed update/auth daemons are not health dependencies.
Do not commit an unhealthy system. Explicit rollback is:

```sh
sudo cosmopod-update rollback
sudo reboot
```

U-Boot's trial-boot mechanism and the hardware watchdog remain necessary for
unattended recovery. Their behaviour must be tested on each Pi and storage
type; an inactive-slot design alone does not prove power-loss safety.

## Persistent state and interrupted operations

Home, SSH host keys, network profiles, and hostname remain under `/data`.
Starting with RC5, SSH offers only the persistent Ed25519 and RSA host keys.
If a client pinned an older slot's ECDSA key only, verify the device's
Ed25519 fingerprint through a trusted connection before updating known hosts.
The updater stores a root-only intent journal at `/data/cosmopod/update.json`
before invoking Mender and serializes mutations with an advisory lock.
An interrupted install retains that journal and blocks another install.
Mender's own transaction state remains authoritative; the journal is not a
replacement for it. A successfully committed or explicitly rolled-back update
removes the journal.

After U-Boot falls back, the original Pi slot must already contain
`cosmopod-reconcile.service` to clean up automatically. A new image cannot
retrofit that service into the slot it replaced. This service does not reboot,
accept updates, or decide whether the trial is healthy.

On boot, `cosmopod-update reconcile` takes the installer lock. It acts only
when the trial flag is clear, the boot count exceeded the limit, the running
root and firmware agree on the original slot, and the committed artifact
matches the running OS. It reads the Mender 5.2 standalone record (v2) via
`mdb_dump` and requires a newer, same-board rootfs trial waiting for commit.
If a wrapper journal exists it must also match. Direct Mender trials may
have no wrapper journal. The service calls Mender's rollback command to
finish cleanup, verifies the result, and only then removes the wrapper record.
An interrupted cleanup can resume from the recorded `recovering` state.

If evidence conflicts, check `systemctl status cosmopod-reconcile`, the
boot environment, `findmnt /`, `mender-update show-artifact`, and the journal
before intervening. Never clear Mender's database or rewrite boot variables
to bypass a failed check. An interrupted install is not a proven fallback.
Back up persistent data before any factory reflash.

An ordinary rootfs artifact does not safely replace shared Raspberry Pi boot
firmware, kernel/DTB files on the FAT partition, or the entire disk layout.
Changes there require newly flashed factory media until a separately qualified
boot-component update strategy exists. Do not distribute incompatible rootfs
and boot firmware combinations.

## Pi 4 hardware checkpoint

29 December 2026, Pi 4 Model B, headless over Wi-Fi. This was a local
standalone Mender test with a temporary verification key, not a production
channel update. The stable-only wrapper was not used to install a prerelease.

1. From RC1 on slot A, boot a signed RC2 trial on B. A deliberately failing
   test service requested a reboot before commit. U-Boot returned to A after
   the boot count exceeded its limit. The recovery service on A cleared the
   pending transaction without a manual rollback.
2. Reinstall the same RC2 image. Its inactive partition matched the expected
   SHA-256. On B, the embedded health hook required 120 continuous healthy
   seconds before Mender accepted the commit.
3. Reboot normally. The running root and committed artifact still agreed on
   RC2 on B, the trial flag was clear and no transaction remained. Home files,
   Wi-Fi, SSH identity and access, the watchdog and Wayland all survived.

The recovery service was a live patch on A and was added to B **after** the
commit test. The original RC1 and RC2 images do not ship it. This test did
not cut power or test a watchdog reset. The Pi 4 graphics reservation change
also needs a new factory image; a rootfs-only update cannot test it.

## Build, sign, and publish

All Cosmopod builds run on Blackwall under `/mnt/nvmestorage` for this project.
The builder records `update_mode=standalone` and an empty `mender_server_url`.
Release builds still fail closed on fresh denied CVEs. Development artifacts
with a failed gate must not be signed or published as stable updates.

Initialize a private signing key outside Git with the existing
`scripts/generate-signing-key.sh --replace-device-key` helper, if no usable key
exists. It installs only the public key into future factory images. Back up the
private key offline, protect it with mode 0400/0600, and rebuild factory images
after changing trust. Do not silently rotate keys for already deployed devices.
The checked-in key is a historical development trust root; production trust and
key custody require separate approval and verification.

```sh
bash scripts/build.sh --board pi4 --version VERSION --channel release --engine native
# Also build pi5 and vm at the same clean source commit.
bash scripts/sign-release.sh --standalone \
  --approve-build-index-sha256 APPROVED_INDEX_SHA256 \
  --approve-unsigned-sha256 APPROVED_ARTIFACT_SHA256 \
  out/VERSION/pi4-release/Cosmopod-OS-VERSION-pi4-unsigned.mender
# Sign Pi 5 independently, then follow the VM index procedure in BUILD.md.
# Return the signed files to the validated release directories on Blackwall.
bash scripts/publish-release.sh VERSION
```

The signer retains exact-file-set validation, provenance replay, fresh CVE
checks, required health scripts, wrong-key rejection, and signed release-index
creation. Obtain approved digests through an independent trusted channel, not
just from an untrusted copy of the files being signed.

The publisher validates all targets, signed Pi sidecars and the
[signed VM index](BUILD.md#vm-release-index) before creating a
**draft** GitHub release. Existing releases are never overwritten. The owner
must review physical qualification and approve public promotion. On publication,
use the tag `vVERSION` and do not mark it prerelease if it is intended for stable
discovery. The publisher aliases indexes to `SHA256SUMS-pi4` / `-pi5` and their
`.sig` files so both boards can share one release. Signatures authenticate the
unchanged index bytes, not their public download filenames. The VM uses
`SHA256SUMS-vm` and `SHA256SUMS-vm.sig`. Build manifests and
KAS overlays are also suffixed by board to avoid duplicate asset names. Restore
their original names when replaying a full board-specific checksum set. The
raw VM ISO is represented by its compressed archive and QCOW2 is compressed at
publication time to stay below the per-asset limit; decompress before checking
the raw media digests. Unsigned intermediate Pi artifacts are included as build
evidence, but the updater selects only the signed `.mender` file.

## Offline Pi updater smoke test

After building a Pi image, run this from the checkout on the x86-64 Linux
builder as an unprivileged user. Use a glibc host with a merged `/usr`,
Bubblewrap with user namespaces, OpenSSL and Python 3.10+. Point `cache` at
the build cache containing Yocto's `tmp` directory. For Pi 5 substitute
`raspberrypi5-poky-linux` for `raspberrypi4_64-poky-linux`.

```sh
cache=/path/to/cosmopod-os-cache
python3 scripts/smoke-pi-update.py \
  --rootfs "$cache/tmp/work/raspberrypi4_64-poky-linux/cosmopod-image/1.0/rootfs" \
  --qemu "$cache/tmp/sysroots-components/x86_64/qemu-native/usr/bin/qemu-aarch64" \
  --mender-artifact "$cache/tmp/work/x86_64-linux/mender-artifact-native/4.4.2/build/bin/mender-artifact" \
  --work-dir "$cache"
```

The test runs the image's ARM updater under QEMU with its configuration,
device type and single-file module. The module runs under the host shell.
Temporary keys and a disposable marker file let it check unsigned, wrong-key,
wrong-board and tampered artifact rejection, rollback and commit. The sandbox
has no network or host disks attached. No release key is needed.

To exercise the full OS payload instead, add both options below to the same
command. Use a trusted unsigned build artifact and the SHA-256 of the
**uncompressed active partition** (partition 2, not the entire SD image)
from the corresponding factory build. Allow at least 4 GiB of scratch space.

```sh
  --rootfs-artifact /path/to/board-unsigned.mender \
  --slot-sha256 "$partition2_sha256"
```

This signs a temporary copy, runs the image's `rootfs-image` module with
regular files in place of the two partitions, compares the bytes written
to slot B against the expected digest, then requests rollback before reboot.
It checks the simulated boot selection and pending flag after each operation.
The module uses its file-copy fallback; firmware commands and root device
discovery are simulated.

To include the checkout's channel-aware CLI in the full payload test, also
pass `--from-version 1.0.0-rc.1` (or another older installed version). Use
Python 3.11+ at `/bin/python3`, allow 5 GiB scratch, and keep the original
`Cosmopod-OS-VERSION-BOARD-unsigned.mender` filename. This mode runs the
CLI as namespace root only; start the test as an unprivileged user. It uses
a local release listing, a disposable signed checksum index and the real ARM
Mender client. It checks the channel choice, the pending journal after the
write, and cleanup after pre-reboot rollback. The installed version is a
fixture, not a booted older image. These tests do not prove live GitHub
downloads, production trust, physical flash writes, firmware behavior,
reboot or persistence.

## Acceptance gates before 1.0.0

- Fresh passing CVE evidence, clean immutable inputs, SPDX and licence evidence.
- VM ISO/QCOW2 boot, persistence, SSH, Wayland, and artifact integrity checks.
- Pi 4 and Pi 5 factory boot and hardware tests, headless SSH and watchdog proof.
- Real signed standalone installation, reboot, health-checked explicit commit.
- Unsigned, tampered, wrong-key, wrong-board, and downgrade rejection.
- Forced health failure, automatic rollback, retained user/network/SSH state.
- Power interruption during download, slot write, first boot, and pre-commit.
- At least 100 update/recovery cycles per qualified board/storage class.
- Public release assets and download/install instructions verified end to end.

The old `backend/` templates are retained as optional historical tooling, not a
release prerequisite. They do not describe the default update path.

References: [Mender standalone deployment](https://docs.mender.io/artifact-creation/standalone-deployment),
[signing and verification](https://docs.mender.io/artifact-creation/sign-and-verify),
[state scripts](https://docs.mender.io/artifact-creation/state-scripts).
