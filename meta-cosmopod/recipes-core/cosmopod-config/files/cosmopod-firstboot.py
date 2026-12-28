#!/usr/bin/env python3
"""One-time, non-eval provisioning for Cosmopod OS."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


BOOT_CONFIGS = (
    Path("/uboot/cosmopod.conf"),
    Path("/boot/efi/cosmopod.conf"),
    Path("/boot/cosmopod.conf"),
)
STATE_DIR = Path("/data/cosmopod")
HOSTNAME_FILE = Path("/etc/hostname")
ALLOWED_KEYS = {
    "COSMOPOD_HOSTNAME",
    "SSH_PUBLIC_KEY",
    "WIFI_COUNTRY",
    "WIFI_SSID",
    "WIFI_PASSWORD",
}
SSH_TYPES = {"ssh-ed25519", "ssh-rsa", "ecdsa-sha2-nistp256"}


def parse_config_text(text: str) -> dict[str, str]:
    """Parse strict KEY=VALUE data without shell evaluation."""
    if "\x00" in text:
        raise ValueError("NUL byte is not allowed")

    result: dict[str, str] = {}
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            raise ValueError(f"line {number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if key not in ALLOWED_KEYS:
            raise ValueError(f"line {number}: unknown key {key!r}")
        if key in result:
            raise ValueError(f"line {number}: duplicate key {key!r}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if "\n" in value or "\r" in value:
            raise ValueError(f"line {number}: newline in value")
        result[key] = value
    return result


def validate_hostname(value: str) -> str:
    if len(value) > 63 or not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", value):
        raise ValueError("COSMOPOD_HOSTNAME must be a valid single-label hostname")
    return value.lower()


def validate_ssh_key(value: str) -> str:
    fields = value.split()
    if len(fields) < 2 or fields[0] not in SSH_TYPES:
        raise ValueError("SSH_PUBLIC_KEY must be an ed25519, RSA, or P-256 OpenSSH public key")
    # Parse the entire public key with the image's OpenSSH, not just its
    # algorithm prefix. Exclude comments and never log the supplied value.
    check = subprocess.run(
        ["ssh-keygen", "-l", "-f", "-"],
        input=f"{fields[0]} {fields[1]}\n", text=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    if check.returncode:
        raise ValueError("SSH_PUBLIC_KEY is not a complete OpenSSH public key")
    return " ".join(fields)


def run(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, text=True, capture_output=True)


def provision(config: dict[str, str]) -> None:
    # Invalid input must not replace a working login or network profile.
    hostname = validate_hostname(config.get("COSMOPOD_HOSTNAME", "cosmopod"))
    ssh_key = config.get("SSH_PUBLIC_KEY", "").strip()
    if ssh_key:
        ssh_key = validate_ssh_key(ssh_key)
    country = config.get("WIFI_COUNTRY", "GB").upper()
    if not re.fullmatch(r"[A-Z]{2}", country):
        raise ValueError("WIFI_COUNTRY must be a two-letter country code")
    ssid = config.get("WIFI_SSID", "")
    wifi_password = config.get("WIFI_PASSWORD", "")
    if len(ssid.encode("utf-8")) > 32:
        raise ValueError("WIFI_SSID is longer than 32 bytes")
    if wifi_password and not ssid:
        raise ValueError("WIFI_PASSWORD requires WIFI_SSID")
    if wifi_password and not 8 <= len(wifi_password.encode("utf-8")) <= 63:
        raise ValueError("WIFI_PASSWORD must be 8-63 UTF-8 bytes for WPA-PSK")

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / "hostname").write_text(hostname + "\n", encoding="utf-8")
    HOSTNAME_FILE.write_text(hostname + "\n", encoding="utf-8")
    # Apply the live name before Avahi starts, just as on subsequent boots.
    # Writing /etc/hostname alone does not update the running kernel.
    run("hostname", hostname)

    if ssh_key:
        ssh_dir = STATE_DIR / "home" / ".ssh"
        ssh_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(ssh_dir, 0o700)
        authorized_keys = ssh_dir / "authorized_keys"
        authorized_keys.write_text(ssh_key + "\n", encoding="utf-8")
        os.chmod(authorized_keys, 0o600)
        run("chown", "-R", "cosmopod:cosmopod", str(ssh_dir))

    (STATE_DIR / "wifi-country").write_text(country + "\n", encoding="utf-8")
    run("iw", "reg", "set", country, check=False)

    if ssid:
        run("nmcli", "connection", "delete", "cosmopod-wifi", check=False)
        run("nmcli", "connection", "add", "type", "wifi", "ifname", "wlan0", "con-name", "cosmopod-wifi", "ssid", ssid)
        if wifi_password:
            run("nmcli", "connection", "modify", "cosmopod-wifi", "wifi-sec.key-mgmt", "wpa-psk")
        run("nmcli", "connection", "modify", "cosmopod-wifi", "connection.autoconnect", "yes")
        if wifi_password:
            password_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", prefix="cosmopod-nmcli-", dir="/run", delete=False
                ) as password_file:
                    password_path = Path(password_file.name)
                    os.chmod(password_path, 0o600)
                    password_file.write(f"802-11-wireless-security.psk:{wifi_password}\n")
                    password_file.flush()
                    os.fsync(password_file.fileno())
                run(
                    "nmcli", "connection", "up", "id", "cosmopod-wifi",
                    "passwd-file", str(password_path),
                )
            finally:
                if password_path is not None:
                    password_path.unlink(missing_ok=True)
        else:
            run("nmcli", "connection", "up", "id", "cosmopod-wifi", check=False)

def main() -> int:
    config_path = next((path for path in BOOT_CONFIGS if path.is_file()), None)
    if config_path is None:
        print("Cosmopod: no cosmopod.conf on boot partition; provisioning deferred")
        return 0

    try:
        config = parse_config_text(config_path.read_text(encoding="utf-8-sig"))
        provision(config)
        receipt = config_path.with_name("cosmopod-provisioned.txt")
        receipt.write_text("Provisioning complete. Remove this card only after clean shutdown.\n", encoding="utf-8")
        config_path.unlink()
        os.sync()
        marker = STATE_DIR / "provisioned-v1"
        marker.write_text("Cosmopod OS provisioning complete\n", encoding="utf-8")
        os.sync()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Cosmopod provisioning failed: {exc}", file=sys.stderr)
        return 1

    print("Cosmopod provisioning complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
