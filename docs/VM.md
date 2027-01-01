# Virtual machines

The `vm` target builds the same Cosmopod Wayland userspace for x86-64:

```powershell
.\scripts\build.ps1 -Board vm -Version 0.1.0
```

Outputs:

- `Cosmopod-OS-0.1.0-vm-x86_64.iso`: hybrid BIOS/UEFI live media.
- `Cosmopod-OS-0.1.0-vm-x86_64.iso.xz`: compressed GitHub Release download;
  decompress it to recover the byte-identical ISO.
- `Cosmopod-OS-0.1.0-vm-x86_64.qcow2`: persistent EFI disk for QEMU,
  libvirt, UTM, or conversion to another hypervisor format.

Use at least 4 GB RAM, two virtual CPUs, a compatible virtual GPU, and one
network adapter. Secure Boot must be disabled because version 0.1.0 does not
ship a Microsoft-signed EFI chain.

The generic x86-64 build targets the Core 2 instruction baseline. QEMU's old
default `qemu64` model is too small and caused invalid-opcode failures during
testing. Use `-cpu host` with hardware acceleration or `-cpu max` with TCG.
The tested QCOW2 UEFI path used EDK2 code and variable images as pflash drives;
passing the code image through QEMU's simple `-bios` option did not boot this
disk.

## Verify a published download

For a signed VM release, obtain `SHA256SUMS-vm` and `SHA256SUMS-vm.sig`
alongside the media. Use a separately trusted copy of the release public key.
For example, from the download directory on Linux, with the exact published
version in `version` and trusted key path in `public_key`:

```bash
set -euo pipefail
openssl dgst -sha256 -verify "$public_key" -signature SHA256SUMS-vm.sig SHA256SUMS-vm
stem="Cosmopod-OS-$version-vm-x86_64"
verify_file() {
    grep -Fxq "$(sha256sum "./$1")" SHA256SUMS-vm
}
# Live ISO
verify_file "$stem.iso.xz"
xz -dk -- "$stem.iso.xz"
verify_file "$stem.iso"
# Or, for the persistent disk, the signed digest covers the raw QCOW2.
xz -dk -- "$stem.qcow2.xz"
verify_file "$stem.qcow2"
```

Run only the media section you downloaded. Do not boot a file if verification
fails. Development images do not have release signatures.

## Automated smoke test

After building fresh VM media, run both isolated QEMU checks from Windows:

```powershell
.\scripts\smoke-vm.ps1 -Media all -Channel development -Version 0.43.0
```

Use `-Channel release` for release output. `-Channel auto` works only when
exactly one channel directory exists, preventing accidental testing of stale
media when both builds are present.

The test uses TCG with `-cpu max`, a loopback-only VNC display, restricted
user-mode networking, one temporary loopback-only SSH forward, and a temporary
QCOW2 overlay. The QCOW2 check boots that same disposable overlay twice. The
guest cannot use this network for external traffic. The test never modifies the
release disk or OVMF variables template. A fixed guest
reporter activates only when QEMU supplies one of two exact SMBIOS test
markers; it accepts no host commands or interactive login.

The reporter checks OS identity, root/data mount policy, persistent bind
mounts, swap layout, NetworkManager, key-only `sshd`, port 22, systemd health,
DRM connector/mode state, the UID 1000 Weston process, and a real
`wayland-info` client connection. It rechecks Weston after a stability window
and captures Weston's service state and journal before powering off. Host-side
`ssh-keyscan` proves loopback reachability and matches server fingerprints to
the guest's persistent host keys; it does not claim user authentication. The
second QCOW2 boot must recover both a `/data` sentinel and the exact same two
SSH host-key fingerprints. QMP also records a dimension-checked, non-uniform
PPM screen image. Raw/normalized serial, QEMU, Weston, SSH, screen, TAP, and
checksum evidence is written below
`out/<version>/vm-<channel>/smoke/`.

On Blackwall, also exercise an RC5 or newer ISO as read-only USB mass
storage. This is a separate emulated boot, not a physical PC qualification:

```bash
bash scripts/smoke-vm.sh --media iso --usb --channel development --version "$(cat VERSION)"
```

The guest must retain the USB backing mount at `/media/boot-live`. Results
go to `out/<version>/vm-<channel>-usb-smoke/` and do not replace the
optical boot or persistent disk checks.

The original 0.1.0 artifacts predate this reporter. A timeout against older
media is not a pass.

The ISO is ephemeral: `/data` uses tmpfs and changes disappear after shutdown.
The QCOW2 disk has a persistent `cosmopod-data` partition. Neither VM format
uses Raspberry Pi Mender A/B OTA; standalone A/B updates are Pi-only.

## Test a real SSH login on QCOW2

Run this additional check on a trusted development or release disk with
the expected SHA-256 from the build record. It needs Linux with KVM,
Python 3.11+, QEMU with Unix-socket user forwarding, OVMF 4M firmware in
`/usr/share/OVMF`, OpenSSH, OpenBSD netcat, `partx`, and mtools on `PATH`.
Use a private work directory with space for a raw copy of the VM disk.

```bash
python3 scripts/smoke-vm-login.py "$QCOW2" --sha256 "$EXPECTED_SHA256" --work-dir "$SCRATCH"
```

The check provisions a disposable public key through the copy's EFI partition
and boots it twice without the smoke reporter. SSH is forwarded to a private
Unix socket only. The second boot must have a different boot ID, accept the
same key and present the same SSH host key. Both logins check OS version,
first-boot completion, persistence, NetworkManager, sshd and Weston. The
check also verifies that the setup file was consumed, a receipt appeared
and the original QCOW2 digest did not change. The scratch disk and key are
discarded. This supplements the ISO and two-boot graphical smoke tests.

## First VM login and SSH

Weston starts the locked `cosmopod` account directly on the virtual console.
There is no password. Open a local terminal and add an SSH key:

```sh
install -d -m 0700 ~/.ssh
printf '%s\n' 'ssh-ed25519 AAAA... replace-with-your-real-key' > ~/.ssh/authorized_keys
chmod 0600 ~/.ssh/authorized_keys
```

Do this on QCOW2 for persistence. The live ISO cannot consume a mutable
`cosmopod.conf` file from its read-only ISO filesystem and deliberately leaves
remote SSH unavailable until a valid key is added locally.

To use Hyper-V, convert a copy with a trusted `qemu-img` installation:

```sh
qemu-img convert -p -f qcow2 -O vhdx Cosmopod-OS-0.1.0-vm-x86_64.qcow2 Cosmopod-OS-0.1.0-vm-x86_64.vhdx
```

Keep the original checksum and verify the converted disk in an isolated VM
before using it for important data.

## Version 0.1.0 VM evidence

Snapshot-mode QEMU testing reached serial login from both media types. QCOW2
mounted its ext4 root and `cosmopod-data` partitions read-write and activated
swap. The live ISO reached multi-user and graphical targets with tmpfs `/data`,
NetworkManager, provisioning, and OpenSSH active. Remaining qualification item:
Weston failed under the last tested virtio-vga run. Current source selects
Weston's Pixman software renderer and builds Hyper-V DRM/input/network/storage
drivers plus common virtual-display drivers into the VM kernel. The media exposes
its fatal log on the console. Source now also contains a non-interactive smoke
reporter and host runner, but the media must be rebuilt and pass that runner
before claiming a working VM desktop.
