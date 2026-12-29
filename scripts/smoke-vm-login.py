#!/usr/bin/env python3
"""Exercise QCOW2 first-boot key provisioning and SSH across two normal boots."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


def output(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def boot(work, version, number):
    # QEMU's Unix hostfwd grammar treats '-' in a path as a separator.
    # Use its private working directory, with a distinct socket on each boot.
    sock = f"ssh{number}.sock"
    cmd = [
        "qemu-system-x86_64", "-name", "cosmopod-login-test",
        "-machine", "q35,accel=kvm", "-cpu", "host", "-m", "3072", "-smp", "2",
        "-no-reboot", "-display", "none", "-vga", "none", "-device", "virtio-vga",
        "-serial", f"file:boot{number}.log", "-monitor", "none",
        "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=code.fd",
        "-drive", "if=pflash,format=raw,unit=1,file=vars.fd",
        "-drive", "if=virtio,format=raw,file=disk.raw",
        "-nic", f"user,model=virtio-net-pci,restrict=on,hostfwd=unix:/proc/self/cwd/{sock}-:22",
    ]
    ssh = [
        "ssh", "-F", "/dev/null", "-i", "testkey", "-o", "BatchMode=yes",
        "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none", "-o", "ConnectTimeout=4",
        "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "UserKnownHostsFile=./known_hosts",
        "-o", "GlobalKnownHostsFile=/dev/null", "-o", "UpdateHostKeys=no",
        "-o", "StrictHostKeyChecking=" + ("accept-new" if number == 1 else "yes"),
        "-o", f"ProxyCommand=nc -U ./{sock}", "cosmopod@cosmopod-test",
    ]
    # No smoke SMBIOS marker or test login service: use the normal user session.
    probe = """set -eu
test "$(id -un)" = cosmopod
grep -Fxq ID=cosmopod /etc/os-release
grep -Fxq VERSION_ID=VERSION_EXPECTED /etc/os-release
sudo -n test -f /data/cosmopod/provisioned-v1
systemctl is-active --quiet cosmopod-persist.service
systemctl is-active --quiet NetworkManager.service
systemctl is-active --quiet weston.service
systemctl is-active --quiet sshd.service
cat /proc/sys/kernel/random/boot_id
""".replace("VERSION_EXPECTED", version)
    with subprocess.Popen(cmd, cwd=work, stdin=subprocess.DEVNULL) as guest:
        try:
            deadline = time.monotonic() + 180
            error = "SSH socket not ready"
            while time.monotonic() < deadline:
                if guest.poll() is not None:
                    raise RuntimeError(f"QEMU exited before login: {guest.returncode}")
                time.sleep(3)
                if not (work / sock).is_socket():
                    continue
                result = subprocess.run([*ssh, probe], cwd=work, text=True, capture_output=True,
                                        timeout=20)
                if result.returncode == 0:
                    break
                error = result.stderr.strip()[-240:] or f"guest readiness status {result.returncode}"
            else:
                raise RuntimeError(f"boot {number}: {error}")
            boot_id = result.stdout.strip()
            if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", boot_id):
                raise RuntimeError("unexpected guest boot ID")
            print(f"boot {number}: SSH key login, provisioned state and desktop services passed", flush=True)
            # Pin the same server key for shutdown, including the first boot.
            if number == 1:
                ssh[ssh.index("StrictHostKeyChecking=accept-new")] = "StrictHostKeyChecking=yes"
            subprocess.run([*ssh, "sudo -n systemctl --no-block poweroff"], cwd=work,
                           timeout=20, check=True)
            if guest.wait(timeout=60) != 0:
                raise RuntimeError("guest shutdown failed")
            return boot_id
        finally:
            if guest.poll() is None:
                guest.terminate()
                try:
                    guest.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    guest.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--sha256", required=True, help="expected QCOW2 digest from trusted build")
    parser.add_argument("--work-dir", required=True, type=Path)
    args = parser.parse_args()
    image = args.image.resolve(strict=True)
    match = re.fullmatch(r"Cosmopod-OS-([0-9]+\.[0-9]+\.[0-9]+(?:-(?:beta|rc)\.[1-9][0-9]*)?)-vm-x86_64\.qcow2", image.name)
    if not match or not image.is_file() or digest(image) != args.sha256:
        parser.error("expected an intact, versioned Cosmopod QCOW2 image")
    info = json.loads(output("qemu-img", "info", "--output=json", "-f", "qcow2", image))
    if info.get("backing-filename") or info.get("format-specific", {}).get("data", {}).get("data-file"):
        parser.error("expected a standalone disk")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(dir=args.work_dir, prefix="login-") as scratch:
        work = Path(scratch).resolve()
        disk = work / "disk.raw"
        print(f"Checking {image.name} in a disposable VM", flush=True)
        subprocess.run(["qemu-img", "convert", "-f", "qcow2", "-O", "raw", image, disk], check=True)
        for name in ("CODE", "VARS"):
            shutil.copyfile(f"/usr/share/OVMF/OVMF_{name}_4M.fd", work / f"{name.lower()}.fd")
        start = int(output("partx", "-g", "-n", "1", "-o", "START", disk))
        if start <= 0:
            raise RuntimeError("missing EFI partition")
        fat = f"{disk}@@{start * 512}"
        files = output("mdir", "-b", "-i", fat, "::/").lower().splitlines()
        if "::/cosmopod.conf" in files or "::/cosmopod-provisioned.txt" in files:
            raise RuntimeError("expected an unprovisioned factory EFI partition")
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "disposable",
                        "-f", "testkey"], check=True, cwd=work)
        key = (work / "testkey.pub").read_text().strip()
        subprocess.run(["mcopy", "-i", fat, "-", "::/cosmopod.conf"],
                       input=f"SSH_PUBLIC_KEY={key}\n", text=True, check=True)
        first = boot(work, match[1], 1)
        listing = output("mdir", "-b", "-i", fat, "::/").lower().splitlines()
        if "::/cosmopod.conf" in listing or "::/cosmopod-provisioned.txt" not in listing:
            raise RuntimeError("first-boot configuration not consumed or missing receipt")
        if boot(work, match[1], 2) == first:
            raise RuntimeError("boot ID did not change")
    if digest(image) != args.sha256:
        raise RuntimeError("original image changed")
    print(f"PASS two distinct boots, SSH identity retained, original SHA256 {args.sha256}")


if __name__ == "__main__":
    main()
