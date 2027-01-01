# Cosmopod OS

Cosmopod OS is a 64-bit Linux distribution project for Raspberry Pi 4,
Raspberry Pi 5, and x86-64 virtual machines. It is designed to start a Wayland
desktop, expose hardened OpenSSH, ship practical administration/development
tools, and receive signed A/B updates on Raspberry Pi without a Mender server.

Pi generations and x86 VMs use separate boot targets; one kernel/boot image is
not treated as universal hardware media.

## Where we are — 1 January 2027

**Development source: 1.0.0-rc.5. Last complete image set: 1.0.0-rc.2.
No stable release yet.** RC3 stopped at OpenSSH configuration. RC4 corrects
that option and adds
[opt-in RC and beta updates](docs/UPDATE-SYSTEM.md#choosing-an-update-channel);
the default stays stable. RC5 source updates both the Pi and VM kernels to 6.18.71 and
includes OpenEmbedded fixes for Expat, Python, SQLite and sudo. The image
security reports, not the number of patches, determine release readiness.

| Target | Verified so far | Still to verify or fix |
|---|---|---|
| Raspberry Pi 4 | [Signed RC2 update, rollback, automatic cleanup and permanent commit](docs/UPDATE-SYSTEM.md#pi-4-hardware-checkpoint). RC2 survived a normal reboot with Wi-Fi, SSH, home data and Wayland intact. | Verify the 256 MiB graphics reservation with fresh factory media; power-loss and repeat-cycle testing |
| Raspberry Pi 5 | RC2 factory image and update built; filesystem and isolated updater checks passed | Physical board tests, including boot and recovery |
| x86-64 VM | RC2 ISO and QCOW2 booted; SSH and persistence checked | Release security checks and final media qualification |

RC2 failed the release security checks on all three targets. The Pi tests used
a temporary signing key, not production release keys. No public update channel
is live. See [update and recovery behavior](docs/UPDATE-SYSTEM.md) and the
[1.0.0 acceptance criteria](docs/VERSIONING.md).

## What it produces

- `Cosmopod-OS-<version>-pi4.img.xz` or `...-pi5.img.xz`: factory image for a
  microSD card. The current Pi boot scripts and partition mounts target MMC.
- `Cosmopod-OS-<version>-<board>-unsigned.mender`: unsigned full-OS update
  emitted by the build. The offline signing helper creates the publishable
  `...-<board>.mender` artifact for devices already running Cosmopod OS.
- `Cosmopod-OS-<version>-vm-x86_64.iso`: hybrid BIOS/UEFI live VM boot media.
- `Cosmopod-OS-<version>-vm-x86_64.iso.xz`: compressed ISO for GitHub Release
  distribution; decompress it before attaching it to a VM.
- `Cosmopod-OS-<version>-vm-x86_64.qcow2`: persistent EFI VM disk.
- `SHA256SUMS`: exact release integrity hashes; signed Pi releases also contain
  `SHA256SUMS.sig`, authenticated by the device artifact key.
- required SPDX SBOM, license-manifest, CVE report, and CVE-gate evidence.

A Raspberry Pi does not boot a normal ISO9660 `.iso`. Its firmware needs a
partitioned disk image containing a FAT boot partition. The `.img.xz` file is
the Pi equivalent of an install ISO and can be flashed by Raspberry Pi Imager,
balenaEtcher, or `dd`. The ISO is for x86-64 VMs only.

## Included

- Yocto Project 6.0 Wrynose LTS, pinned by immutable commits
- Patched KAS 5.4 bootstrap with digest-pinned container and hash-locked native wheels
- Linux, systemd, U-Boot, NetworkManager, nftables, chrony
- Wayland with Weston and VC4 KMS graphics
- OpenSSH: public-key authentication only, no root/password login
- Bash, Git, curl, wget, rsync, jq, vim, nano, tmux, htop
- Python 3, GCC/G++, make, CMake, pkg-config
- Wi-Fi, Bluetooth, Avahi/mDNS, I2C, SPI, GPIO tools
- tcpdump, nmap, strace, lsof, iproute2, ethtool, storage tools
- Mender A/B rootfs updates with automatic rollback and signed-artifact checks
- Persistent `/data` state for SSH host keys, user home, network connections,
  Mender transaction state and update journal
- Update health gate checking data, NetworkManager, SSH, Weston, and Wayland
  before a new OS is committed

## Quick start on this Windows machine

Requirements: WSL2 Ubuntu, at least 150 GB free for a first build, internet,
and an 8 GB or larger SD card. Docker is optional.

```powershell
# Build Pi 4 image. Use pi5 for Raspberry Pi 5.
.\scripts\build.ps1 -Board pi4 -Version 0.1.0

# Build x86-64 ISO and QCOW2 media.
.\scripts\build.ps1 -Board vm -Version 0.1.0
```

Build stays in native WSL storage under `~/.cache/cosmopod-os`; only release
artifacts return to `out/`. This avoids slow and unreliable Yocto work on a
OneDrive/NTFS mount. When Docker is unavailable, the script installs Yocto's
pinned, unprivileged buildtools automatically.

Before first boot:

1. Flash the matching `.img.xz`.
2. Open the FAT boot partition.
3. Rename `cosmopod.conf.example` to `cosmopod.conf`.
4. Add your SSH public key and, optionally, Wi-Fi settings.
5. Boot the Pi and connect with `ssh cosmopod@cosmopod.local`.

Account `cosmopod` has no password. If no SSH key is provisioned, remote login
correctly remains unavailable; local Wayland desktop still starts.

## Standalone updates

Pi images use Mender's standalone installer. Signed board-specific updates are
published through GitHub Releases; no Mender account, managed server, or new
server hardware is required. The command checks the signed release index and
artifact hash before Mender verifies and installs the artifact. Commit is
explicit, after reboot and health checks. VM media is replaced separately.

```bash
# Values must come from an authenticated build record, independently of the
# bundle copied to the offline signer.
BUILD_INDEX_SHA256=<approved-sha256-of-SHA256SUMS>
UNSIGNED_SHA256=<approved-sha256-of-unsigned-mender>
scripts/sign-release.sh --standalone \
  --approve-build-index-sha256 "$BUILD_INDEX_SHA256" \
  --approve-unsigned-sha256 "$UNSIGNED_SHA256" \
  out/0.43.0/pi4-release/Cosmopod-OS-0.43.0-pi4-unsigned.mender

# On a Pi running a standalone factory image, once a qualified release exists:
cosmopod-update check
sudo cosmopod-update install
sudo reboot
# Reconnect, inspect the system, then accept it:
sudo cosmopod-update commit
```

Read [update system](docs/UPDATE-SYSTEM.md) before deploying an update.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Build](docs/BUILD.md)
- [Flash and first boot](docs/FIRST-BOOT.md)
- [Virtual machines](docs/VM.md)
- [Update system](docs/UPDATE-SYSTEM.md)
- [Security](docs/SECURITY.md)
- [Vulnerability reporting](SECURITY.md)
- [Historical optional backend tooling](backend/README.md)


## License

Cosmopod OS layer, scripts, and documentation are MIT licensed. Built images
contain upstream projects under their own licenses; Yocto emits license
manifests and an SPDX SBOM.
