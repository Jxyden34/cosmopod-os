#!/usr/bin/env python3
"""Exercise a Pi image's ARM Mender binary with disposable test signatures.

No privilege, network, host block device, release signing key or board required.
Optional channel tests run the checkout's updater with a local release fixture.
No mode exercises the physical bootloader or a live release endpoint.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile


def run(*args, timeout=60):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def checked(*args):
    result = run(*args)
    if result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[-1200:]}")
    return result.stdout


def smoke(root, qemu, artifact, work, package=None, expected=None, previous=None):
    device = (root / "data/mender/device_type").read_text().strip().removeprefix("device_type=")
    boards = {"cosmopod-rpi4-64": "cosmopod-rpi5", "cosmopod-rpi5": "cosmopod-rpi4-64"}
    if device not in boards:
        raise RuntimeError("Not a supported Cosmopod Pi root filesystem")
    if os.geteuid() == 0:
        raise RuntimeError("Use an unprivileged account")
    binary = root / "usr/bin/mender-update"
    module = "rootfs-image" if package else "single-file"
    print(f"{device} Mender sha256={hashlib.sha256(binary.read_bytes()).hexdigest()}")
    state, files, target, media = (work / name for name in ("state", "files", "target", "media"))
    for directory in (state, files, target, media):
        directory.mkdir()
    shutil.copyfile(root / "data/mender/device_type", state / "device_type")
    for key in (("test",) if package else ("test", "other")):
        checked("openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                "-out", work / f"{key}.pem")
    checked("openssl", "pkey", "-in", work / "test.pem", "-pubout", "-out", work / "test.pub")

    # Keep /usr/bin replaceable for the channel CLI's absolute Mender path.
    sandbox = [
        "bwrap", "--die-with-parent", "--unshare-all", "--clearenv", "--setenv", "PATH", "/usr/bin:/bin",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib",
        "--symlink", "usr/lib64", "/lib64", "--ro-bind", "/usr/bin", "/bin",
        "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", "/run",
        "--ro-bind", root / "usr/lib", "/guest/usr/lib", "--symlink", "usr/lib", "/guest/lib",
        "--ro-bind", binary, "/mender-update", "--ro-bind", qemu, "/qemu",
        "--setenv", "MENDER_DATA_DIR", "/lab",
        "--ro-bind", root / "usr/share/mender/modules/v3" / module, f"/lab/modules/v3/{module}",
        "--ro-bind", root / "etc/mender/mender.conf", "/etc/mender/mender.conf",
        "--ro-bind", work / "test.pub", "/etc/mender/artifact-verify-key.pem",
        "--ro-bind", media, "/media", "--bind", target, "/target",
        "--bind", state, "/var/lib/mender", "--chdir", "/tmp",
        "/lib64/ld-linux-x86-64.so.2", "--library-path", "/usr/lib/x86_64-linux-gnu",
        "/qemu", "-L", "/guest", "/mender-update",
    ]
    print("Updater:", checked(*sandbox, "--version").strip())
    if package:
        return test_slots(root, work, artifact, package, expected, sandbox, state, media, previous, device)

    (files / "dest_dir").write_text("/target\n")
    (files / "filename").write_text("marker.txt\n")
    marker = target / "marker.txt"
    marker.write_text("baseline\n")

    def make(name, board, key):
        (files / "marker.txt").write_text(name + "\n")
        args = [artifact, "write", "module-image", "-T", "single-file", "-n", "lab-" + name,
                "-c", board, "-o", media / f"{name}.mender"]
        for entry in ("dest_dir", "filename", "marker.txt"):
            args.extend(["-f", files / entry])
        if key:
            args.extend(["-k", work / f"{key}.pem"])
        checked(*args)

    make("unsigned", device, None)
    make("untrusted", device, "other")
    make("incompatible", boards[device], "test")
    make("first", device, "test")
    make("second", device, "test")

    # Keep the first manifest and signature, but substitute the second data archive.
    with (tarfile.open(media / "first.mender") as first,
          tarfile.open(media / "second.mender") as second,
          tarfile.open(media / "tampered.mender", "w") as tampered):
        replaced = 0
        for member in first:
            source = first
            if member.isfile() and member.name.startswith("data/"):
                source = second
                member = second.getmember(member.name)
                replaced += 1
            tampered.addfile(member, source.extractfile(member) if member.isfile() else None)
        if replaced != 1:
            raise RuntimeError("Expected one test payload")

    failures = {
        "unsigned": "expecting signed artifact, but no signature file found",
        "untrusted": "Wrong manifest signature or wrong key",
        "incompatible": "Artifact device type doesn't match",
        "tampered": "Shasum mismatch error",
    }
    for name, reason in failures.items():
        result = run(*sandbox, "install", f"/media/{name}.mender")
        output = result.stdout + result.stderr
        if result.returncode != 1 or reason not in output or marker.read_text() != "baseline\n":
            raise RuntimeError(f"Unexpected result for {name}: {output[-600:]}")
        if run(*sandbox, "commit").returncode != 2:
            raise RuntimeError(f"Rejected update left an active transaction: {name}")
        print(f"PASS rejected {name}; original file unchanged and no update pending")

    def expect(value):
        if marker.read_text() != value + "\n":
            raise RuntimeError(f"Unexpected marker; expected {value}")

    checked(*sandbox, "install", "/media/first.mender")
    expect("first")
    checked(*sandbox, "rollback")
    expect("baseline")
    print("PASS rollback restored original file")
    checked(*sandbox, "install", "/media/second.mender")
    expect("second")
    checked(*sandbox, "commit")
    expect("second")
    if run(*sandbox, "rollback").returncode != 2:
        raise RuntimeError("Expected no rollback after commit")
    expect("second")
    if checked(*sandbox, "show-artifact").strip() != "lab-second":
        raise RuntimeError("Committed artifact not retained")
    print("PASS commit retained new file and artifact identity")


def test_slots(root, work, artifact, package, expected, sandbox, state, media, previous, device):
    """Model a pre-reboot rollback, with regular files in place of the SD card."""
    mocks = work / "mock"
    mocks.mkdir()
    for name, body in {
        "fw_printenv": 'grep "^$1=" /target/env',
        "fw_setenv": """if [ "$1" = -s ]; then
    cat > /target/changes
else
    echo "$1=$2" > /target/changes
fi
while IFS='=' read -r name value; do
    sed -i "/^$name=/d" /target/env
    echo "$name=$value" >> /target/env
done < /target/changes""",
        "findfs": "echo /dev/mmcblk0p2",
        "sync": 'if [ "$#" = 0 ]; then set -- /dev/mmcblk0p3; fi\nexec /bin/sync "$@"',
    }.items():
        command = mocks / name
        command.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        command.chmod(0o755)
    env = work / "target/env"
    env.write_text("mender_boot_part=2\nmender_boot_part_hex=2\nupgrade_available=0\n"
                   "mender_check_saveenv_canary=1\nmender_saveenv_canary=1\n")
    active, passive = work / "slot2", work / "slot3"
    active.write_bytes(b"original")
    passive.touch()
    shutil.copyfile(root / "data/mender/mender.conf", state / "mender.conf")
    checked(artifact, "sign", "-k", work / "test.pem", "-o", media / "os.mender", package)
    sandbox[sandbox.index("/usr/bin:/bin")] = "/mock:/usr/bin:/bin"
    pos = sandbox.index("--chdir")
    sandbox[pos:pos] = [
        "--ro-bind", mocks, "/mock", "--ro-bind", active, "/dev/mmcblk0p2",
        "--bind", passive, "/dev/mmcblk0p3",
    ]

    def verify(slot, pending):
        lines = env.read_text().splitlines()
        if active.read_bytes() != b"original" or any(lines.count(line) != 1 for line in (
                f"mender_boot_part={slot}", f"mender_boot_part_hex={slot}", f"upgrade_available={pending}")):
            raise RuntimeError(f"Unexpected boot state: {lines}")

    client = sandbox
    install = ["install", "/media/os.mender"]
    if previous:
        client, install = channel_client(work, media, sandbox, previous, package, device)
    print("Installing signed test copy into a regular file", flush=True)
    result = run(*client, *install, timeout=1200)
    if result.returncode:
        raise RuntimeError(f"Install failed: {result.returncode}: {result.stdout[-600:]} {result.stderr[-1500:]}")
    verify(3, 1)
    digest = hashlib.sha256()
    with passive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise RuntimeError(f"Slot content mismatch: {digest.hexdigest()}")
    print(f"PASS inactive file matches factory root: {passive.stat().st_size} bytes; B selected")
    if previous:
        record = json.loads((work / "data/cosmopod/update.json").read_text())
        if (record["state"] != "awaiting-reboot" or
                package.name != f"Cosmopod-OS-{record['version']}-{record['board']}-unsigned.mender"):
            raise RuntimeError("Unexpected wrapper transaction")
        print("PASS signed channel install recorded matching target and awaiting-reboot state")
    checked(*client, "rollback")
    verify(2, 0)
    if (work / "data/cosmopod/update.json").exists():
        raise RuntimeError("Rollback left wrapper state")
    if run(*sandbox, "commit").returncode != 2:
        raise RuntimeError("Rollback left an active transaction")
    print("PASS rollback reselected A, cleared pending flag and preserved active file")


def channel_client(work, media, sandbox, previous, package, device):
    """Run the production CLI in a private user namespace, with only curl and board I/O simulated."""
    board = "pi4" if device == "cosmopod-rpi4-64" else "pi5"
    match = re.fullmatch(rf"Cosmopod-OS-([0-9a-z.-]+)-{board}-unsigned\.mender", package.name)
    if not match or not re.fullmatch(r"[0-9a-z.-]+", previous):
        raise ValueError("Expected matching board artifact and installed version")
    version = match[1]
    # Fixtures must not make a renamed or wrong-board payload look successful.
    with tarfile.open(package, "r|") as outer:
        for member in outer:
            if member.name == "header.tar.gz":
                with tarfile.open(fileobj=outer.extractfile(member), mode="r|gz") as header:
                    info = next(item for item in header if item.name == "header-info")
                    identity = json.load(header.extractfile(info))
                break
        else:
            raise ValueError("Missing Mender header")
    if (identity["artifact_provides"]["artifact_name"] != f"cosmopod-os-{version}-{board}"
            or identity["artifact_depends"]["device_type"] != [device]
            or identity["payloads"] != [{"type": "rootfs-image"}]):
        raise ValueError("Fixture identity does not match the selected release and board")
    channel = "beta" if "-beta." in version else "rc" if "-rc." in version else "stable"
    filename = f"Cosmopod-OS-{version}-{board}.mender"
    with (media / "os.mender").open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    index = media / f"SHA256SUMS-{board}"
    index.write_text(f"{digest}  ./{filename}\n")
    checked("openssl", "dgst", "-sha256", "-sign", work / "test.pem", "-out", str(index) + ".sig", index)
    entry = {"tag_name": "v" + version, "prerelease": channel != "stable", "draft": False}
    (media / "release.json").write_text(json.dumps([entry] if entry["prerelease"] else entry))
    (work / "os-release").write_text(f"ID=cosmopod\nVERSION_ID={previous}\n")
    (work / "data/cosmopod").mkdir(mode=0o700, parents=True)
    repo = "Jxyden34/cosmopod-os"
    api = f"https://api.github.com/repos/{repo}/releases"
    base = f"https://github.com/{repo}/releases/download/v{version}"
    lookup = api + ("?per_page=20&page=1" if entry["prerelease"] else "/latest")
    urls = {lookup: "release.json", f"{base}/{filename}": "os.mender",
            f"{base}/{index.name}": index.name, f"{base}/{index.name}.sig": index.name + ".sig"}
    mocks = work / "mock"
    curl = mocks / "curl"
    curl.write_text(f"""#!/bin/python3
import shutil, sys
urls = {urls!r}
shutil.copyfile('/media/' + urls[sys.argv[-1]], sys.argv[sys.argv.index('--output') + 1])
print('200', end='')
""")
    curl.chmod(0o755)
    launcher = mocks / "mender-update"
    launcher.write_text('#!/bin/sh\nexec /lib64/ld-linux-x86-64.so.2 --library-path '
                        '/usr/lib/x86_64-linux-gnu /qemu -L /guest /mender-update "$@"\n')
    launcher.chmod(0o755)
    updater = Path(__file__).resolve().parents[1] / "meta-cosmopod/recipes-core/cosmopod-config/files/cosmopod-update.py"
    client = sandbox[:sandbox.index("--chdir")]
    client.extend([
        "--ro-bind", mocks, "/usr/bin",
        "--uid", "0", "--gid", "0", "--bind", work / "data", "/data",
        "--ro-bind", work / "os-release", "/etc/os-release",
        "--symlink", "/dev/null", "/etc/systemd/system/mender-authd.service",
        "--symlink", "/dev/null", "/etc/systemd/system/mender-updated.service",
        "--ro-bind", updater, "/updater", "--chdir", "/tmp", "/bin/python3", "-B", "/updater",
    ])
    flags = ["--channel", channel]
    status = checked(*client, "check", *flags)
    if f"release: {version}\nUpdate available." not in status:
        raise RuntimeError(f"Unexpected channel check: {status}")
    print(f"PASS {channel} discovery: {previous} -> {version} ({board})", flush=True)
    return client, ["install", *flags]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("rootfs", "qemu", "mender-artifact", "work-dir"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--rootfs-artifact", type=Path)
    parser.add_argument("--slot-sha256")
    parser.add_argument("--from-version", help="also run the channel wrapper from this simulated installed OS")
    args = parser.parse_args()
    if bool(args.rootfs_artifact) != bool(args.slot_sha256):
        parser.error("Supply --rootfs-artifact and --slot-sha256 together")
    if args.from_version is not None and (not args.from_version or not args.rootfs_artifact):
        parser.error("--from-version requires an installed version and a rootfs artifact")
    with tempfile.TemporaryDirectory(dir=args.work_dir.resolve(), prefix="pi-update-") as tmp:
        smoke(args.rootfs.resolve(), args.qemu.resolve(), args.mender_artifact.resolve(), Path(tmp),
              args.rootfs_artifact, args.slot_sha256, args.from_version)
