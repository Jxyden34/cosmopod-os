#!/usr/bin/env python3
"""Install signed public Pi releases with Mender's standalone A/B installer."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

REPOSITORY = "Jxyden34/cosmopod-os"
STATE = Path("/data/cosmopod")
KEY = Path("/etc/mender/artifact-verify-key.pem")
DEVICE_TYPE = Path("/var/lib/mender/device_type")
OS_RELEASE = Path("/etc/os-release")
BOOT_ID = Path("/proc/sys/kernel/random/boot_id")
MENDER = "/usr/bin/mender-update"
CONFIG = Path("/etc/mender/mender.conf")
PERSISTENT_CONFIG = Path("/data/mender/mender.conf")
ORIGINAL = Path("/data/mender/modules/v3/payloads/0000/tree/tmp/orig-part")
UNITS = Path("/etc/systemd/system")
DEVICES = {"cosmopod-rpi4-64": "pi4", "cosmopod-rpi5": "pi5"}


CHANNELS = {"stable": 2, "rc": 1, "beta": 0}
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases"


def version_tuple(value, *, channel="stable"):
    # Compare the numeric base first, then beta.N < rc.N < final.
    match = re.fullmatch(
        r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(beta|rc)\.([1-9][0-9]*))?", value)
    if not match or len(value) > 64:
        raise ValueError("Expected a version such as 1.0.0, 1.0.0-rc.2 or 1.0.0-beta.1")
    stage = CHANNELS[match[4] or "stable"]
    if stage < CHANNELS[channel]:
        raise ValueError(f"{value} is not allowed on the {channel} channel")
    return (int(match[1]), int(match[2]), int(match[3]), stage, int(match[5] or 0))


def device_board():
    if not DEVICE_TYPE.is_file():
        raise ValueError("This image has no Pi A/B update layout; VM media must be replaced separately")
    device = DEVICE_TYPE.read_text().strip()
    if device.startswith("device_type="):
        device = device.removeprefix("device_type=")
    if device not in DEVICES:
        raise ValueError("Unsupported Mender device type")
    return DEVICES[device]


def installed_version():
    values = dict(line.split("=", 1) for line in OS_RELEASE.read_text().splitlines()
                  if "=" in line and not line.startswith("#"))
    if values.get("ID", "").strip('"') != "cosmopod":
        raise ValueError("This is not a Cosmopod OS image")
    value = values["VERSION_ID"].strip('"').removesuffix("-dev")
    version_tuple(value, channel="beta")
    return value


def run(*args):
    subprocess.run(args, check=True)


class NoRelease(ValueError):
    pass


class HttpNotFound(ValueError):
    pass


def download(url, destination, limit):
    # No bearer tokens or user-controlled URLs; redirects must also use TLS.
    response = subprocess.run([
        "curl", "--disable", "--fail", "--silent", "--show-error", "--location", "--max-redirs", "5",
        "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "15",
        "--max-time", "1800", "--max-filesize", str(limit),
        "--write-out", "%{http_code}", "--output", str(destination), url,
    ], capture_output=True, text=True)
    if response.returncode == 22 and response.stdout == "404":
        raise HttpNotFound(f"HTTP 404: {url}")
    if response.returncode or response.stdout != "200":
        raise ValueError(f"Download failed (curl {response.returncode}, HTTP {response.stdout}): {url}")
    if not 0 < destination.stat().st_size <= limit:
        raise ValueError("Download is empty or exceeds the size limit")


def preview_version(metadata, channel):
    # GitHub's latest endpoint excludes prereleases. Never assume API ordering
    # or use release-supplied URLs for payloads.
    best = None
    for page in range(1, 11):
        download(f"{RELEASES}?per_page=20&page={page}", metadata, 4194304)
        entries = json.loads(metadata.read_text())
        if not isinstance(entries, list) or len(entries) > 20:
            raise ValueError("Invalid GitHub release index")
        for item in entries:
            if not isinstance(item, dict) or not isinstance(item.get("tag_name"), str):
                raise ValueError("Invalid GitHub release entry")
            tag = item["tag_name"]
            if item.get("draft") is not False or not tag.startswith("v"):
                continue
            try:
                rank = version_tuple(tag[1:], channel=channel)
            except ValueError:
                continue
            if item.get("prerelease") is not ("-" in tag):
                continue
            if best is None or rank > best[0]:
                best = (rank, tag[1:])
        if len(entries) < 20:
            if best is None:
                raise NoRelease(f"No eligible release published on the {channel} channel yet.")
            return best[1]
    raise ValueError("Release index too large; specify an exact --version")


def release_version(requested=None, *, channel="stable"):
    if requested is not None:
        version_tuple(requested, channel=channel)
        return requested
    with tempfile.TemporaryDirectory(prefix="cosmopod-release-") as directory:
        metadata = Path(directory) / "release.json"
        if channel != "stable":
            return preview_version(metadata, channel)
        try:
            download(f"{RELEASES}/latest", metadata, 1048576)
        except HttpNotFound:
            # A 404 can also mean an inaccessible repo. Confirm via the public index.
            download(f"{RELEASES}?per_page=100", metadata, 4194304)
            entries = json.loads(metadata.read_text())
            if isinstance(entries, list) and len(entries) < 100 and all(
                isinstance(item, dict) and item.get("prerelease") is True for item in entries
            ):
                raise NoRelease("No stable release published yet.") from None
            raise ValueError("Could not confirm latest stable release from GitHub") from None
        release = json.loads(metadata.read_text())
    if not isinstance(release, dict) or release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("Latest release is not a published stable release")
    tag = release.get("tag_name", "")
    if not isinstance(tag, str) or not tag.startswith("v"):
        raise ValueError("Release tag must be vVERSION")
    version_tuple(tag[1:])
    return tag[1:]


def artifact_digest(index, filename):
    entries = {}
    for line in index.splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (?:\./)?([A-Za-z0-9][A-Za-z0-9._+-]*)", line)
        if not match or match[2] in entries:
            raise ValueError("Malformed or duplicate signed checksum entry")
        entries[match[2]] = match[1]
    if filename not in entries:
        raise ValueError("Signed index does not contain this board's update")
    return entries[filename]


def verify_configuration():
    config = json.loads(CONFIG.read_text())
    if PERSISTENT_CONFIG.exists():
        config.update(json.loads(PERSISTENT_CONFIG.read_text()))
    if config.get("ArtifactVerifyKey") != str(KEY) or config.get("ArtifactVerifyKeys") or not KEY.is_file():
        raise ValueError("Mender artifact-signature verification is not configured")
    for unit in ("mender-updated.service", "mender-authd.service"):
        mask = UNITS / unit
        if not mask.is_symlink() or os.readlink(mask) != "/dev/null":
            raise ValueError("Managed Mender services must be masked for standalone updates")


def save_pending(record):
    target = STATE / "update.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=STATE, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, target)
            directory = os.open(STATE, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)


def install_release(version, board, *, channel="stable"):
    if version_tuple(version, channel=channel) <= version_tuple(installed_version(), channel="beta"):
        raise ValueError("Refusing a same-version update or downgrade")
    if (STATE / "update.json").exists():
        raise ValueError("An update is already pending; inspect status before recovery")
    filename = f"Cosmopod-OS-{version}-{board}.mender"
    base = f"https://github.com/{REPOSITORY}/releases/download/v{version}"
    with tempfile.TemporaryDirectory(prefix="update-", dir=STATE) as directory:
        directory = Path(directory)
        # Each board has its own signed index; release asset names must be unique.
        index = directory / "SHA256SUMS"
        signature = directory / "SHA256SUMS.sig"
        download(f"{base}/SHA256SUMS-{board}", index, 1048576)
        download(f"{base}/SHA256SUMS-{board}.sig", signature, 16384)
        run("openssl", "dgst", "-sha256", "-verify", str(KEY),
            "-signature", str(signature), str(index))
        digest = artifact_digest(index.read_text(), filename)
        limit = min(1073741824, shutil.disk_usage(STATE).free - 67108864)
        if limit <= 0:
            raise ValueError("Insufficient space on /data for an update")
        artifact = directory / filename
        download(f"{base}/{filename}", artifact, limit)
        with artifact.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError("Downloaded artifact does not match the signed checksum")
        # Persist intent before touching slots so interrupted installs are visible.
        pending = {"version": version, "board": board,
                   "boot_id": BOOT_ID.read_text().strip(), "state": "installing"}
        save_pending(pending)
        run(MENDER, "install", str(artifact))
        pending["state"] = "awaiting-reboot"
        save_pending(pending)
    print("Installed, not committed. Reboot, reconnect over SSH, then run sudo cosmopod-update commit.")
    print("If the new system is unhealthy, do not commit; use rollback and reboot.")


def read_store():
    # lmdb's default bytevalue format avoids escaping issues with printable dumps.
    # Never edit the store: only Mender is allowed to complete the transaction.
    lines = subprocess.check_output(
        ["mdb_dump", "-n", "/data/mender/mender-store"], text=True).splitlines()
    if "format=bytevalue" not in lines or not lines or lines[-1] != "DATA=END":
        raise ValueError("Unsupported Mender store format")
    rows = lines[lines.index("HEADER=END") + 1:-1]
    if len(rows) % 2:
        raise ValueError("Incomplete Mender store")
    return {bytes.fromhex(key): bytes.fromhex(value) for key, value in zip(rows[::2], rows[1::2])}


def boot_slot():
    names = ("upgrade_available", "bootcount", "bootlimit", "mender_boot_part",
             "mender_boot_part_hex", "mender_saveenv_canary")
    env = dict(line.split("=", 1) for line in subprocess.check_output(
        ["fw_printenv", *names], text=True).splitlines())
    if env["upgrade_available"] == "1":
        return None  # Normal trial boot: never decide its outcome.
    if env["upgrade_available"] != "0" or env["mender_saveenv_canary"] != "1":
        raise ValueError("Unexpected bootloader state")
    if not 0 < int(env["bootlimit"]) < int(env["bootcount"]):
        return None
    slot = env["mender_boot_part"]
    root = subprocess.check_output(["findmnt", "-n", "-o", "SOURCE", "-M", "/"], text=True).strip()
    if slot not in ("2", "3") or env["mender_boot_part_hex"] != slot or root != "/dev/mmcblk0p" + slot:
        raise ValueError("Bootloader and running root disagree")
    return slot


def reconcile(board):
    """Close a pending rootfs trial only after proven U-Boot fallback."""
    journal = STATE / "update.json"
    if not ORIGINAL.is_file() and not journal.exists():
        return
    slot = boot_slot()
    if slot is None:
        return
    current = installed_version()
    identity = f"cosmopod-os-{current}-{board}"
    store = read_store()
    if store.get(b"artifact-name") != identity.encode():
        raise ValueError("Running OS does not match the committed artifact")
    record = json.loads(journal.read_text()) if journal.exists() else None
    if journal.exists() and (
            not isinstance(record, dict) or record.get("board") != board
            or record.get("state") not in ("awaiting-reboot", "recovering")
            or not record.get("boot_id") or record["boot_id"] == BOOT_ID.read_text().strip()):
        raise ValueError("Unconfirmed wrapper transaction")
    if b"standalone-state" in store:
        trial = json.loads(store[b"standalone-state"])
        if (not isinstance(trial, dict) or trial["Version"] != 2 or trial["PayloadTypes"] != ["rootfs-image"]
                or trial["InState"] != "Before_ArtifactCommit_Enter"
                or trial["Failed"] is not False or trial["RolledBack"] is not False):
            raise ValueError("Not a pending rootfs trial")
        target = trial["ArtifactName"]
        match = re.fullmatch(r"cosmopod-os-(.+)-" + board, target)
        if not match or version_tuple(match[1], channel="beta") <= version_tuple(current, channel="beta"):
            raise ValueError("Unexpected trial identity")
        if record is not None and record.get("version") != match[1]:
            raise ValueError("Trial and wrapper versions disagree")
        if ORIGINAL.read_text() != f"orig_part_num={slot}\norig_part_num_hex={slot}\n":
            raise ValueError("Not running the original slot")
        if record is not None:
            save_pending(dict(record, state="recovering", original=identity, slot=slot))
        run(MENDER, "rollback")
        store = read_store()
        if (b"standalone-state" in store or store.get(b"artifact-name") != identity.encode()
                or boot_slot() != slot):
            raise ValueError("Fallback cleanup could not be verified")
    elif not record or (record["state"], record.get("original"), record.get("slot")) != (
            "recovering", identity, slot):
        raise ValueError("Missing rollback evidence; inspect transaction")
    if record is not None:
        journal.unlink()
    os.sync()
    print(f"Reconciled automatic fallback to {identity} on slot {slot}")


def finish_update(action, board):
    pending = json.loads((STATE / "update.json").read_text())
    if pending.get("board") != board:
        raise ValueError("Pending update belongs to another device type")
    if action == "commit":
        if pending.get("state") != "awaiting-reboot" or pending.get("boot_id") == BOOT_ID.read_text().strip():
            raise ValueError("Reboot into the new OS before committing")
        if pending.get("version") != installed_version():
            raise ValueError("Running version does not match the pending update; rollback may have occurred")
    # Mender executes ArtifactCommit health scripts before accepting a commit.
    run(MENDER, action)
    (STATE / "update.json").unlink()
    os.sync()
    print("Update committed." if action == "commit" else "Rollback requested. Reboot to the previous OS.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "install", "status", "commit", "rollback", "reconcile"))
    parser.add_argument("--channel", choices=CHANNELS, help="opt in for this command: stable (default), rc or beta")
    parser.add_argument("--version", help="explicit version permitted on the selected channel")
    args = parser.parse_args(argv)
    if (args.version is not None or args.channel) and args.action not in ("check", "install"):
        parser.error("--version and --channel are only valid for check/install")
    channel = args.channel or "stable"
    try:
        board = device_board()
        if args.action == "check":
            current = installed_version()
            try:
                version = release_version(args.version, channel=channel)
            except NoRelease as error:
                print(f"Board: {board}; installed: {current}. {error}")
                return 0
            print(f"Board: {board}; installed: {current}; channel: {channel}; release: {version}")
            newer = version_tuple(version, channel=channel) > version_tuple(current, channel="beta")
            if args.version is not None:
                print("Newer version; availability not checked." if newer else "Not a newer version.")
            else:
                print("Update available." if newer else "No newer release on this channel.")
            return 0
        if args.action == "status":
            print(f"Board: {board}; installed: {installed_version()}")
            if os.geteuid() != 0:
                print("Run sudo cosmopod-update status to inspect the private update journal.")
                return 0
            path = STATE / "update.json"
            print(path.read_text() if path.exists() else "No wrapper-managed update pending.")
            return 0
        if os.geteuid() != 0:
            raise ValueError("Run install/commit/rollback/reconcile with sudo")
        if not os.path.ismount("/data") or not STATE.is_dir():
            raise ValueError("Persistent /data must be mounted and initialized")
        if STATE.stat().st_uid != 0 or STATE.stat().st_mode & 0o077:
            raise ValueError("/data/cosmopod must be root-owned and mode 0700")
        verify_configuration()
        descriptor = os.open(STATE / "update.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if args.action == "install":
                install_release(release_version(args.version, channel=channel), board, channel=channel)
            elif args.action == "reconcile":
                reconcile(board)
            else:
                finish_update(args.action, board)
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f"Cosmopod update failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
