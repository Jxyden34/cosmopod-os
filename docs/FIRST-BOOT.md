# Flash and first boot

## Choose correct image

- Raspberry Pi 4: `...-pi4.img.xz`
- Raspberry Pi 5: `...-pi5.img.xz`

Use an 8 GB or larger microSD card. A USB card reader is fine for writing the
card, but insert it into the Pi's microSD slot for boot. The current U-Boot
script selects MMC, and the OS mounts `/uboot` and `/data` from `mmcblk0`.
These images are not USB-boot images. Use the partitioned `.img.xz`, not the
x86 ISO.

## Verify release

From Linux/WSL in the release directory:

```bash
openssl dgst -sha256 -verify artifact-verify-key.pem \
  -signature SHA256SUMS.sig SHA256SUMS
sha256sum --check SHA256SUMS
```

Obtain `artifact-verify-key.pem` through the trusted project source or release
key channel, never from the same unauthenticated download alone. VM-only or
unsigned factory-test bundles do not contain `SHA256SUMS.sig`; their checksum
index needs an authenticated release-ledger digest instead.

From PowerShell, compare `Get-FileHash -Algorithm SHA256 <file>` with the entry
in `SHA256SUMS`.

## Flash

Use Raspberry Pi Imager or balenaEtcher and choose the compressed `.img.xz` as
a custom image. Confirm the destination drive twice; flashing overwrites it.

After flashing, remove and reconnect the media so the FAT boot partition is
visible.

## Provision

Rename `cosmopod.conf.example` to `cosmopod.conf`. For headless use, paste
your entire OpenSSH **public** key on one line. Do not copy the private key.
Leaving `SSH_PUBLIC_KEY` empty is for local desktop use only. Leave both Wi-Fi
fields empty for wired Ethernet. Save the file as UTF-8, not UTF-16.

```ini
COSMOPOD_HOSTNAME=cosmopod
SSH_PUBLIC_KEY=ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAA... laptop

WIFI_COUNTRY=GB
WIFI_SSID=My WiFi
WIFI_PASSWORD=correct horse battery staple

```

Generate a client SSH key if needed:

```powershell
ssh-keygen -t ed25519 -a 64 -f $HOME\.ssh\cosmopod
Get-Content $HOME\.ssh\cosmopod.pub
```

Parser accepts only documented keys and never evaluates shell expressions.
Standalone update downloads require HTTPS. No backend credentials are needed.

Before powering the Pi on, make sure you can unlock the matching **private**
key on your laptop. In PowerShell, compare the two SHA256 fingerprints below.
Only the public key belongs on the card. The example's `...` is a placeholder.

```powershell
ssh-keygen -lf $HOME\.ssh\cosmopod.pub
ssh-keygen -y -f $HOME\.ssh\cosmopod | ssh-keygen -lf -
```

If the second command fails or the fingerprints differ, fix the key pair
before first boot. A valid public key alone does not guarantee you can log in.
If setup rejects the file, correct `cosmopod.conf` on the boot partition
after a clean shutdown and boot again. Once provisioning completes,
editing the boot partition does not replace the account's SSH keys.

The first-boot service:

- moves hostname, home, network settings, and SSH host keys to
  persistent `/data` storage;
- deletes `cosmopod.conf` from the boot partition after applying it;
- writes `cosmopod-provisioned.txt` as a receipt.

Deleting a secret from flash is not guaranteed to erase all physical remnants
because flash controllers remap blocks. Treat physical access to the media as
trusted during provisioning.

## Connect

No monitor is required. For wired setup, leave the Wi-Fi fields empty and
connect Ethernet to a network with DHCP before powering up. Weston uses its
headless backend when no display is connected. SSH requires your key:

```bash
ssh -i ~/.ssh/cosmopod cosmopod@cosmopod.local
```

If you set a custom hostname, use that name instead of `cosmopod.local`.
Use a distinct hostname on each Pi sharing the same network. Older images
may advertise the board name (for example, `raspberrypi4-64.local`).
If mDNS is unavailable, find the address from router DHCP leases or the local
Weston terminal with `ip address`.

Useful checks:

```bash
systemctl --failed
systemctl status weston sshd
nmcli device status
journalctl -b
mender-update show-artifact
```

Cosmopod OS is Yocto-based; it does not use `apt upgrade`. Build and deploy a
new signed `.mender` artifact for operating-system changes.

## Install updates

No backend registration is needed. On standalone images, use
`cosmopod-update check`, then `sudo cosmopod-update install`. Reboot and inspect
the new system before `sudo cosmopod-update commit`. See
[standalone updates](UPDATE-SYSTEM.md) for signatures, recovery and release gates.
Old provisioning files must omit MENDER_SERVER_URL, MENDER_TENANT_TOKEN and
ALLOW_INSECURE_MENDER; these managed-mode fields are no longer accepted.
