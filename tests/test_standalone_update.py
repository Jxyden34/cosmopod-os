"""Exercise the real standalone updater with isolated storage and signatures."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
UPDATER = None
if os.name == "posix":
    spec = importlib.util.spec_from_file_location(
        "cosmopod_update", ROOT / "meta-cosmopod/recipes-core/cosmopod-config/files/cosmopod-update.py")
    UPDATER = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(UPDATER)


@unittest.skipUnless(UPDATER and shutil.which("openssl"), "requires POSIX and OpenSSL")
class StandaloneUpdateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="cosmopod-update-test-")
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        self.state = self.base / "state"
        self.state.mkdir(mode=0o700)
        self.key = self.base / "public.pem"
        self.private = self.base / "private.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:P-256", "-out", str(self.private)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(self.private), "-pubout",
                        "-out", str(self.key)], check=True, capture_output=True)
        self.device = self.base / "device_type"
        self.device.write_text("device_type=cosmopod-rpi4-64\n")
        self.os_release = self.base / "os-release"
        self.os_release.write_text('ID=cosmopod\nVERSION_ID="0.73.0"\n')
        self.boot = self.base / "boot-id"
        self.boot.write_text("boot-1\n")
        for name, value in (("STATE", self.state), ("KEY", self.key), ("DEVICE_TYPE", self.device),
                            ("OS_RELEASE", self.os_release), ("BOOT_ID", self.boot)):
            patch = mock.patch.object(UPDATER, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.filename = "Cosmopod-OS-0.74.0-pi4.mender"
        self.payload = b"signed artifact fixture; Mender itself is mocked"
        self.index = self.base / "index"
        self.index.write_text(f"{hashlib.sha256(self.payload).hexdigest()}  ./{self.filename}\n")
        self.signature = self.base / "index.sig"
        subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(self.private),
                        "-out", str(self.signature), str(self.index)], check=True, capture_output=True)
        self.calls = []
        self.real_run = UPDATER.run

    def fake_download(self, url, destination, limit):
        if url.endswith("SHA256SUMS-pi4"):
            destination.write_bytes(self.index.read_bytes())
        elif url.endswith("SHA256SUMS-pi4.sig"):
            destination.write_bytes(self.signature.read_bytes())
        elif url.endswith(self.filename):
            destination.write_bytes(self.payload)
        else:
            self.fail(f"Unexpected URL: {url}")

    def fake_run(self, *args):
        if args[0] == UPDATER.MENDER:
            self.calls.append(args)
        else:
            self.real_run(*args)

    def install(self):
        with mock.patch.object(UPDATER, "download", side_effect=self.fake_download), \
             mock.patch.object(UPDATER, "run", side_effect=self.fake_run):
            UPDATER.install_release("0.74.0", "pi4")

    def test_signed_index_hash_and_board_install_then_explicit_commit(self):
        self.install()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][:2], (UPDATER.MENDER, "install"))
        with self.assertRaisesRegex(ValueError, "Reboot"):
            UPDATER.finish_update("commit", "pi4")
        self.boot.write_text("boot-2")
        self.os_release.write_text('ID=cosmopod\nVERSION_ID="0.74.0"\n')
        with mock.patch.object(UPDATER, "run", side_effect=self.fake_run):
            UPDATER.finish_update("commit", "pi4")
        self.assertEqual(self.calls[-1], (UPDATER.MENDER, "commit"))
        self.assertFalse((self.state / "update.json").exists())

    def test_tampered_index_never_reaches_mender(self):
        self.index.write_text(self.index.read_text().replace(self.filename, "other.mender"))
        with self.assertRaises(subprocess.CalledProcessError):
            self.install()
        self.assertEqual(self.calls, [])
        self.assertFalse((self.state / "update.json").exists())

    def test_wrong_key_never_reaches_mender(self):
        other = self.base / "other.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt",
                        "ec_paramgen_curve:P-256", "-out", str(other)], check=True, capture_output=True)
        subprocess.run(["openssl", "pkey", "-in", str(other), "-pubout",
                        "-out", str(self.key)], check=True, capture_output=True)
        with self.assertRaises(subprocess.CalledProcessError):
            self.install()
        self.assertEqual(self.calls, [])

    def test_unsigned_index_never_reaches_mender(self):
        self.signature.write_bytes(b"")
        with self.assertRaises(subprocess.CalledProcessError):
            self.install()
        self.assertEqual(self.calls, [])

    def test_tampered_artifact_never_reaches_mender(self):
        self.payload += b"tampered"
        with self.assertRaisesRegex(ValueError, "signed checksum"):
            self.install()
        self.assertEqual(self.calls, [])

    def test_install_failure_retains_recovery_record_and_blocks_commit(self):
        def fail_install(*args):
            if args[0] == UPDATER.MENDER:
                raise subprocess.CalledProcessError(1, args)
            self.real_run(*args)
        with mock.patch.object(UPDATER, "download", side_effect=self.fake_download), \
             mock.patch.object(UPDATER, "run", side_effect=fail_install):
            with self.assertRaises(subprocess.CalledProcessError):
                UPDATER.install_release("0.74.0", "pi4")
        self.assertEqual(json.loads((self.state / "update.json").read_text())["state"], "installing")
        with self.assertRaisesRegex(ValueError, "Reboot"):
            UPDATER.finish_update("commit", "pi4")

    def test_no_commit_after_automatic_rollback(self):
        self.install()
        self.boot.write_text("boot-2")
        with self.assertRaisesRegex(ValueError, "Running version"):
            UPDATER.finish_update("commit", "pi4")

    def test_same_version_downgrade_and_pending_update_rejected(self):
        for value in ("0.73.0", "0.72.0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                UPDATER.install_release(value, "pi4")
        UPDATER.save_pending({"state": "installing"})
        with self.assertRaisesRegex(ValueError, "already pending"):
            self.install()

    def test_board_mismatch_never_commits(self):
        UPDATER.save_pending({"board": "pi5"})
        with self.assertRaisesRegex(ValueError, "another device"):
            UPDATER.finish_update("commit", "pi4")

    def test_checksum_parser_rejects_duplicates_paths_and_missing_board(self):
        digest = "a" * 64
        for text in (f"{digest}  ../bad\n", f"{digest}  ./x\n{digest}  ./x\n",
                     f"{digest}  ./other.mender\n", "not a checksum"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                UPDATER.artifact_digest(text, self.filename)

    def test_default_channel_accepts_final_but_never_offers_candidates(self):
        self.os_release.write_text('ID=cosmopod\nVERSION_ID=1.0.0-rc.1\n')
        current = UPDATER.installed_version()
        self.assertEqual(current, "1.0.0-rc.1")
        self.assertLess(UPDATER.version_tuple(current, channel="beta"),
                        UPDATER.version_tuple("1.0.0"))
        with self.assertRaisesRegex(ValueError, "downgrade"):
            UPDATER.install_release("0.99.0", "pi4")
        with self.assertRaises(ValueError):
            UPDATER.release_version("1.0.0-rc.2")
        for bad in ("1.0.0-rc.0", "1.0.0-rc.01", "1.0.0-rc.", "1.0.0-rc.1+extra"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                UPDATER.version_tuple(bad, channel="beta")

    def test_preview_order_and_channel_boundaries(self):
        versions = ["0.99.9", "1.0.0-beta.2", "1.0.0-beta.10", "1.0.0-rc.1",
                    "1.0.0-rc.10", "1.0.0", "1.0.1-beta.1"]
        ranks = [UPDATER.version_tuple(v, channel="beta") for v in versions]
        self.assertEqual(ranks, sorted(set(ranks)))
        for channel, target in (("stable", versions[1]), ("stable", versions[3]), ("rc", versions[2])):
            with self.assertRaises(ValueError):
                UPDATER.release_version(target, channel=channel)
            with self.assertRaises(ValueError):
                UPDATER.install_release(target, "pi4", channel=channel)
        self.os_release.write_text("ID=cosmopod\nVERSION_ID=1.0.0-rc.2\n")
        for target in ("1.0.0-rc.2", "1.0.0-beta.99", "1.0.0-rc.1"):
            with self.assertRaisesRegex(ValueError, "downgrade"):
                UPDATER.install_release(target, "pi4", channel="beta")
        for value in ("1.0.0-beta.0", "1.0.0-beta.01", "1.0.0-alpha.1", "1.0.0-rc.2+test", ""):
            with self.assertRaises(ValueError):
                UPDATER.release_version(value, channel="beta")

    def test_preview_discovery_pages_and_ignores_drafts_and_mislabeled_tags(self):
        def entry(tag, preview=True, draft=False):
            return dict(tag_name="v" + tag, draft=draft, prerelease=preview)

        pages = [[entry("1.0.0-rc.9")] * 20,
                 [entry("1.0.0-rc.10"), entry("1.0.1-beta.1"), entry("2.0.0-rc.1", draft=True),
                  entry("2.0.0-rc.3", False), entry("2.0.0"), entry("../evil")]]

        def fetch(url, destination, limit):
            page = int(url.split("page=")[-1])
            destination.write_text(json.dumps(pages[page - 1]))

        with mock.patch.object(UPDATER, "download", side_effect=fetch):
            self.assertEqual(UPDATER.release_version(channel="rc"), "1.0.0-rc.10")
            self.assertEqual(UPDATER.release_version(channel="beta"), "1.0.1-beta.1")
            pages[1].append(entry("1.0.0", False))
            self.assertEqual(UPDATER.release_version(channel="rc"), "1.0.0")
            pages[:] = [[]]
            with self.assertRaises(UPDATER.NoRelease):
                UPDATER.release_version(channel="beta")

    def test_signed_preview_install_and_commit(self):
        for channel, start, target in (("beta", "1.0.0-beta.1", "1.0.0-beta.2"),
                                       ("rc", "1.0.0-beta.2", "1.0.0-rc.1"),
                                       ("rc", "1.0.0-rc.1", "1.0.0-rc.2"),
                                       ("stable", "1.0.0-rc.2", "1.0.0")):
            self.filename = f"Cosmopod-OS-{target}-pi4.mender"
            self.index.write_text(f"{hashlib.sha256(self.payload).hexdigest()}  ./{self.filename}\n")
            subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(self.private),
                            "-out", str(self.signature), str(self.index)], check=True)
            self.os_release.write_text(f"ID=cosmopod\nVERSION_ID={start}\n")
            with mock.patch.object(UPDATER, "download", side_effect=self.fake_download), \
                 mock.patch.object(UPDATER, "run", side_effect=self.fake_run):
                UPDATER.install_release(target, "pi4", channel=channel)
                self.assertEqual(self.calls[-1][:2], (UPDATER.MENDER, "install"))
                self.boot.write_text(target)
                self.os_release.write_text(f"ID=cosmopod\nVERSION_ID={target}\n")
                UPDATER.finish_update("commit", "pi4")
                self.assertEqual(self.calls[-1], (UPDATER.MENDER, "commit"))

    def test_version_and_device_selection(self):
        for value in ("../evil", "1.0.0-dev", "01.0.0", "v1.0.0", "1.0.0?x"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                UPDATER.release_version(value)
        self.assertEqual(UPDATER.device_board(), "pi4")
        self.device.write_text("device_type=cosmopod-rpi5")
        self.assertEqual(UPDATER.device_board(), "pi5")
        self.device.unlink()
        with self.assertRaisesRegex(ValueError, "no Pi"):
            UPDATER.device_board()

    def test_latest_release_rejects_draft_and_prerelease(self):
        for draft, prerelease, tag in ((True, False, "v1.0.0"), (False, True, "v1.0.0"),
                                       (False, False, "v../evil")):
            def fetch(url, destination, limit):
                destination.write_text(json.dumps(dict(draft=draft, prerelease=prerelease, tag_name=tag)))
            with mock.patch.object(UPDATER, "download", side_effect=fetch), self.assertRaises(ValueError):
                UPDATER.release_version()

    def test_only_confirmed_empty_or_prerelease_index_means_no_stable(self):
        def curl(args, **kwargs):
            if args[-1].endswith("/latest"):
                return subprocess.CompletedProcess(args, 22, "404")
            self.assertTrue(args[-1].endswith("/releases?per_page=100"))
            Path(args[args.index("--output") + 1]).write_text(json.dumps(entries))
            return subprocess.CompletedProcess(args, 0, "200")

        with mock.patch.object(subprocess, "run", side_effect=curl):
            for entries in ([], [{"prerelease": True}]):
                with self.assertRaises(UPDATER.NoRelease):
                    UPDATER.release_version()
                with mock.patch("builtins.print") as output:
                    self.assertEqual(UPDATER.main(["check"]), 0)
                    self.assertIn("No stable release published", output.call_args.args[0])
            for entries in ({}, [None], [{"prerelease": False}], [{"prerelease": True}] * 100):
                with self.assertRaisesRegex(ValueError, "Could not confirm"):
                    UPDATER.release_version()

    def test_discovery_failures_are_not_no_update(self):
        for code, status in ((22, "403"), (22, "404"), (22, "503"), (28, "000"), (0, "302")):
            with self.subTest(status=status), mock.patch.object(
                subprocess, "run", return_value=subprocess.CompletedProcess([], code, status)
            ) as curl, mock.patch("builtins.print"):
                self.assertEqual(UPDATER.main(["check"]), 1)
                self.assertEqual(curl.call_count, 2 if status == "404" else 1)

    def test_rollback_calls_mender_before_clearing_record(self):
        UPDATER.save_pending({"board": "pi4"})
        with mock.patch.object(UPDATER, "run", side_effect=self.fake_run):
            UPDATER.finish_update("rollback", "pi4")
        self.assertEqual(self.calls[-1], (UPDATER.MENDER, "rollback"))
        self.assertFalse((self.state / "update.json").exists())

    def test_missing_or_overridden_signature_key_and_unmasked_daemon_rejected(self):
        config = self.base / "config.json"
        persistent = self.base / "persistent.json"
        units = self.base / "units"
        units.mkdir()
        for name in ("mender-updated.service", "mender-authd.service"):
            (units / name).symlink_to("/dev/null")
        config.write_text(json.dumps({"ArtifactVerifyKey": str(self.key)}))
        with mock.patch.multiple(UPDATER, CONFIG=config, PERSISTENT_CONFIG=persistent, UNITS=units):
            UPDATER.verify_configuration()
            persistent.write_text(json.dumps({"ArtifactVerifyKey": "/untrusted.pem"}))
            with self.assertRaisesRegex(ValueError, "signature"):
                UPDATER.verify_configuration()
            persistent.unlink()
            (units / "mender-updated.service").unlink()
            with self.assertRaisesRegex(ValueError, "masked"):
                UPDATER.verify_configuration()

    def test_download_requires_tls_for_initial_url_and_redirects(self):
        destination = self.base / "download"
        def fetch(args, **kwargs):
            self.assertEqual(args[:2], ["curl", "--disable"])
            self.assertIn("--proto", args)
            self.assertEqual(args[args.index("--proto") + 1], "=https")
            self.assertEqual(args[args.index("--proto-redir") + 1], "=https")
            destination.write_bytes(b"ok")
            return subprocess.CompletedProcess(args, 0, "200")
        with mock.patch.object(subprocess, "run", side_effect=fetch):
            UPDATER.download("https://github.com/example", destination, 3)
            with self.assertRaisesRegex(ValueError, "size limit"):
                UPDATER.download("https://github.com/example", destination, 1)

    def fallback_fixture(self, wrapper=True):
        self.orig = self.base / "orig-part"
        self.orig.write_text("orig_part_num=2\norig_part_num_hex=2\n")
        self.trial = dict(Version=2, PayloadTypes=["rootfs-image"], Failed=False, RolledBack=False,
                          ArtifactName="cosmopod-os-0.74.0-pi4", InState="Before_ArtifactCommit_Enter")
        self.store = {b"artifact-name": b"cosmopod-os-0.73.0-pi4"}
        self.env = dict(mender_boot_part="2", mender_boot_part_hex="2", mender_saveenv_canary="1",
                        upgrade_available="0", bootlimit="1", bootcount="2")
        self.root = "/dev/mmcblk0p2"

        def output(cmd, **kwargs):
            if cmd[0] == "fw_printenv":
                return "\n".join(f"{k}={v}" for k, v in self.env.items())
            if cmd[0] == "findmnt":
                return self.root
            self.assertEqual(cmd[0], "mdb_dump")
            store = self.store.copy()
            if self.trial is not None:
                store[b"standalone-state"] = json.dumps(self.trial).encode()
            rows = "".join(f" {k.hex()}\n {v.hex()}\n" for k, v in store.items())
            return f"format=bytevalue\nHEADER=END\n{rows}DATA=END\n"

        def rollback(*args):
            self.assertEqual(args, (UPDATER.MENDER, "rollback"))
            self.calls.append(args)
            self.trial = None
            self.orig.unlink()

        for p in (mock.patch.object(UPDATER, "ORIGINAL", self.orig),
                  mock.patch.object(UPDATER, "run", side_effect=rollback),
                  mock.patch.object(UPDATER.subprocess, "check_output", side_effect=output),
                  mock.patch.object(UPDATER.os, "sync")):
            p.start()
            self.addCleanup(p.stop)
        self.journal = self.state / "update.json"
        if wrapper:
            UPDATER.save_pending(dict(version="0.74.0", board="pi4", boot_id="old", state="awaiting-reboot"))

    def test_fallback_cleanup_is_idempotent(self):
        self.fallback_fixture()
        UPDATER.reconcile("pi4")
        UPDATER.reconcile("pi4")
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.journal.exists())

    def test_direct_mender_fallback_without_wrapper(self):
        self.fallback_fixture(wrapper=False)
        UPDATER.reconcile("pi4")
        self.assertEqual(len(self.calls), 1)

    def test_beta_slot_recovers_after_failed_rc(self):
        self.fallback_fixture()
        self.os_release.write_text("ID=cosmopod\nVERSION_ID=1.0.0-beta.10\n")
        self.store[b"artifact-name"] = b"cosmopod-os-1.0.0-beta.10-pi4"
        self.trial["ArtifactName"] = "cosmopod-os-1.0.0-rc.1-pi4"
        UPDATER.save_pending(dict(version="1.0.0-rc.1", board="pi4", boot_id="old", state="awaiting-reboot"))
        UPDATER.reconcile("pi4")
        self.assertEqual(self.calls, [(UPDATER.MENDER, "rollback")])
        self.assertFalse(self.journal.exists())

    def test_ordinary_and_trial_boot_leave_pending_untouched(self):
        self.fallback_fixture()
        for flag, count in (("1", "1"), ("1", "2"), ("0", "1")):
            self.env.update(upgrade_available=flag, bootcount=count)
            UPDATER.reconcile("pi4")
        self.assertEqual(self.calls, [])
        self.assertTrue(self.journal.exists())

    def test_inconsistent_fallback_evidence_blocks_mutations(self):
        self.fallback_fixture()
        for field, value in (("InState", "ArtifactInstall_Enter"), ("Failed", True),
                             ("ArtifactName", "cosmopod-os-0.74.0-pi5"), ("Version", 3),
                             ("ArtifactName", "cosmopod-os-0.75.0-pi4"), ("PayloadTypes", ["single-file"])):
            with mock.patch.dict(self.trial, {field: value}), self.assertRaises(ValueError):
                UPDATER.reconcile("pi4")
        self.root = "/dev/mmcblk0p3"
        with self.assertRaises(ValueError):
            UPDATER.reconcile("pi4")
        self.root = "/dev/mmcblk0p2"
        self.orig.write_text("orig_part_num=3\norig_part_num_hex=3\n")
        with self.assertRaises(ValueError):
            UPDATER.reconcile("pi4")
        self.assertEqual(self.calls, [])
        self.assertTrue(self.journal.exists())

    def test_recovery_retries_only_after_proven_fallback(self):
        self.fallback_fixture()
        with mock.patch.object(UPDATER, "run", side_effect=OSError), self.assertRaises(OSError):
            UPDATER.reconcile("pi4")
        self.assertEqual(json.loads(self.journal.read_text())["state"], "recovering")
        self.trial = None
        UPDATER.reconcile("pi4")
        self.assertFalse(self.journal.exists())
        self.assertEqual(self.calls, [])

    def test_publisher_rejects_unsafe_versions_without_running_gh(self):
        for version in ("../evil", "v1.0.0", "1.0.0-dev", "01.2.3", "1.0.0-rc.0", "1.0.0-rc.01",
                        "1.0.0-beta.0", "1.0.0-beta.01", "1.0.0-alpha.1"):
            result = subprocess.run(["bash", str(ROOT / "scripts/publish-release.sh"), version],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2, result.stderr)


if __name__ == "__main__":
    unittest.main()
