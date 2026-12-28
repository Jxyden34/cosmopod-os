from __future__ import annotations

import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


MODULE_PATH = (
    Path(__file__).resolve().parents[1]
    / "meta-cosmopod/recipes-core/cosmopod-config/files/cosmopod-firstboot.py"
)
SPEC = importlib.util.spec_from_file_location("cosmopod_firstboot", MODULE_PATH)
assert SPEC and SPEC.loader
FIRSTBOOT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIRSTBOOT)


class ConfigParserTests(unittest.TestCase):
    def test_parses_comments_quotes_and_spaces(self) -> None:
        parsed = FIRSTBOOT.parse_config_text(
            "# test\nCOSMOPOD_HOSTNAME=pod-1\nSSH_PUBLIC_KEY='ssh-ed25519 AAAA comment'\n"
        )
        self.assertEqual(parsed["COSMOPOD_HOSTNAME"], "pod-1")
        self.assertEqual(parsed["SSH_PUBLIC_KEY"], "ssh-ed25519 AAAA comment")

    def test_shell_content_stays_inert(self) -> None:
        parsed = FIRSTBOOT.parse_config_text("WIFI_PASSWORD=$(touch /tmp/pwned)\n")
        self.assertEqual(parsed["WIFI_PASSWORD"], "$(touch /tmp/pwned)")

    def test_rejects_unknown_and_duplicate_keys(self) -> None:
        for value in (
            "UNKNOWN=x\n",
            "COSMOPOD_HOSTNAME=a\nCOSMOPOD_HOSTNAME=b\n",
            "COSMOPOD_HOSTNAME\n",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                FIRSTBOOT.parse_config_text(value)

    def test_hostname_validation(self) -> None:
        self.assertEqual(FIRSTBOOT.validate_hostname("Pod-01"), "pod-01")
        for value in ("-pod", "pod_1", "a" * 64):
            with self.subTest(value=value), self.assertRaises(ValueError):
                FIRSTBOOT.validate_hostname(value)

    def test_hostname_is_live_and_persistent_before_network_setup(self) -> None:
        for config, expected in (({}, "cosmopod"), ({"COSMOPOD_HOSTNAME": "Pod-02"}, "pod-02")):
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "state"
                static = Path(tmp) / "hostname"
                with (
                    patch.object(FIRSTBOOT, "STATE_DIR", state),
                    patch.object(FIRSTBOOT, "HOSTNAME_FILE", static),
                    patch.object(FIRSTBOOT, "run") as run,
                ):
                    FIRSTBOOT.provision(config)
                self.assertEqual(static.read_text(), expected + "\n")
                self.assertEqual((state / "hostname").read_text(), static.read_text())
                self.assertEqual(run.call_args_list[0].args, ("hostname", expected))
                self.assertNotIn("check", run.call_args_list[0].kwargs)

    def test_failed_live_hostname_does_not_acknowledge_provisioning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            boot = Path(tmp) / "cosmopod.conf"
            boot.write_text("COSMOPOD_HOSTNAME=pod-02\n")
            with (
                patch.object(FIRSTBOOT, "BOOT_CONFIGS", (boot,)),
                patch.object(FIRSTBOOT, "STATE_DIR", Path(tmp)),
                patch.object(FIRSTBOOT, "HOSTNAME_FILE", Path(tmp) / "hostname-file"),
                patch.object(FIRSTBOOT, "run", side_effect=subprocess.CalledProcessError(1, "hostname")),
                patch("sys.stderr", io.StringIO()),
            ):
                self.assertEqual(FIRSTBOOT.main(), 1)
            self.assertTrue(boot.exists())
            self.assertFalse((Path(tmp) / "provisioned-v1").exists())
            self.assertFalse((Path(tmp) / "cosmopod-provisioned.txt").exists())

    def test_standalone_provisioning_rejects_backend_configuration(self) -> None:
        for key in ("MENDER_SERVER_URL", "MENDER_TENANT_TOKEN", "ALLOW_INSECURE_MENDER"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                FIRSTBOOT.parse_config_text(f"{key}=unexpected\n")

    def test_ssh_key_blob_type_must_match(self) -> None:
        valid_blob = "AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        self.assertEqual(
            FIRSTBOOT.validate_ssh_key(f"ssh-ed25519 {valid_blob} operator"),
            f"ssh-ed25519 {valid_blob} operator",
        )
        for value in (
            "ssh-ed25519 AAAA operator",
            "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 type-without-payload",
            f"ssh-rsa {valid_blob} operator",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                FIRSTBOOT.validate_ssh_key(value)

    def test_real_openssh_public_keys(self) -> None:
        for algorithm in ("ed25519", "rsa", "ecdsa"):
            with self.subTest(algorithm=algorithm), tempfile.TemporaryDirectory() as tmp:
                key = Path(tmp) / "disposable"
                subprocess.run(["ssh-keygen", "-q", "-t", algorithm, "-N", "",
                                "-C", "headless test", "-f", str(key)], check=True)
                line = key.with_suffix(".pub").read_text(encoding="utf-8").strip()
                self.assertEqual(FIRSTBOOT.validate_ssh_key(line), line)

    def test_invalid_setup_keeps_config_for_retry_without_changing_state(self) -> None:
        for invalid in (
            "SSH_PUBLIC_KEY=ssh-ed25519 AAAAC3NzaC1lZDI1NTE5",
            "WIFI_COUNTRY=UKX",
            "WIFI_PASSWORD=not-a-real-secret",
            "WIFI_SSID=test\nWIFI_PASSWORD=short",
            "WIFI_SSID=" + "é" * 17,
        ):
            with self.subTest(field=invalid.split("=")[0]), tempfile.TemporaryDirectory() as tmp:
                boot = Path(tmp) / "cosmopod.conf"
                state = Path(tmp) / "persistent"
                boot.write_text(invalid, encoding="utf-8")
                errors = io.StringIO()
                with (
                    patch.object(FIRSTBOOT, "BOOT_CONFIGS", (boot,)),
                    patch.object(FIRSTBOOT, "STATE_DIR", state),
                    patch.object(FIRSTBOOT, "run") as run,
                    patch.object(Path, "write_text") as write,
                    patch("sys.stderr", errors),
                ):
                    self.assertEqual(FIRSTBOOT.main(), 1)
                    run.assert_not_called()
                    write.assert_not_called()
                self.assertFalse(state.exists())
                self.assertEqual(boot.read_text(encoding="utf-8"), invalid)
                self.assertNotIn("not-a-real-secret", errors.getvalue())

    def test_windows_utf8_boot_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            boot = Path(tmp) / "cosmopod.conf"
            boot.write_bytes(b"\xef\xbb\xbfCOSMOPOD_HOSTNAME=headless\r\n")
            with (
                patch.object(FIRSTBOOT, "BOOT_CONFIGS", (boot,)),
                patch.object(FIRSTBOOT, "STATE_DIR", Path(tmp)),
                patch.object(FIRSTBOOT, "provision") as provision,
                patch.object(FIRSTBOOT.os, "sync", create=True),
            ):
                self.assertEqual(FIRSTBOOT.main(), 0)
                provision.assert_called_once_with({"COSMOPOD_HOSTNAME": "headless"})
            self.assertFalse(boot.exists())
            self.assertTrue((Path(tmp) / "provisioned-v1").is_file())


if __name__ == "__main__":
    unittest.main()
