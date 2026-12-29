"""Exercise Pi artifact identity and factory boot partition checks."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
NAME = "  Name: cosmopod-os-0.80.0-pi4"
DEVICE = "  Compatible types: [cosmopod-rpi4-64]"


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires Bash")
class PiReleaseTests(unittest.TestCase):
    def check_identity(self, metadata):
        return subprocess.run(
            ["bash", "-euc", 'source scripts/release-common.sh; '
             'validate_pi_identity "$1" cosmopod-os-0.80.0-pi4 cosmopod-rpi4-64',
             "identity", metadata],
            cwd=ROOT, capture_output=True, text=True,
        )

    def test_accepts_exact_device_with_either_label(self):
        for label in ("types", "devices"):
            with self.subTest(label=label):
                result = self.check_identity(NAME + "\n" + DEVICE.replace("types", label))
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_missing_wrong_or_ambiguous_identity(self):
        for metadata in (
            NAME, DEVICE, NAME + "-old\n" + DEVICE,
            NAME + "\n  Compatible types: [cosmopod-rpi5]",
            NAME + "\n  Compatible types: [cosmopod-rpi4-64 cosmopod-rpi5]",
            NAME + "\n" + DEVICE + "\n  Compatible devices: [cosmopod-rpi5]",
            NAME + "\n" + NAME + "\n" + DEVICE,
        ):
            with self.subTest(metadata=metadata):
                result = self.check_identity(metadata)
                self.assertEqual(result.returncode, 1)
                self.assertIn("Unexpected or ambiguous", result.stderr)


@unittest.skipUnless(all(shutil.which(tool) for tool in ("bash", "mkfs.ext4", "debugfs")),
                     "requires Bash and e2fsprogs")
class PiRecoveryTests(unittest.TestCase):
    def test_recovery_needs_matching_enabled_unit_and_executables(self):
        unit = "cosmopod-reconcile.service"
        expected = ROOT / "meta-cosmopod/recipes-core/cosmopod-pi-config/files" / unit
        with tempfile.TemporaryDirectory() as scratch:
            image = Path(scratch) / "rootfs.img"
            subprocess.run(["mkfs.ext4", "-q", "-F", str(image), "16M"], check=True, capture_output=True)

            def edit(command):
                subprocess.run(["debugfs", "-w", "-R", command, str(image)],
                               check=True, cwd=expected.parent, capture_output=True)

            def validate(error=None):
                result = subprocess.run(
                    ["bash", "-euo", "pipefail", "-c",
                     'source scripts/release-common.sh; validate_pi_recovery "$@"',
                     "validator", str(image), str(expected)],
                    cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 1 if error else 0, result.stderr)
                if error:
                    self.assertIn(error, result.stderr)

            for directory in ("/usr", "/usr/bin", "/usr/lib", "/usr/lib/systemd", "/usr/lib/systemd/system",
                              "/etc", "/etc/systemd", "/etc/systemd/system",
                              "/etc/systemd/system/multi-user.target.wants"):
                edit(f"mkdir {directory}")
            validate("Missing or changed")
            path = "/usr/lib/systemd/system/" + unit
            edit(f"write {unit} {path}")
            validate("not enabled")
            edit(f"symlink /etc/systemd/system/multi-user.target.wants/{unit} {path}")
            for tool in ("cosmopod-update", "mender-update", "mdb_dump", "fw_printenv", "findmnt"):
                validate("invalid Pi recovery executable: " + tool)
                edit(f"write {unit} /usr/bin/{tool}")
                edit(f"set_inode_field /usr/bin/{tool} uid 0")
                edit(f"set_inode_field /usr/bin/{tool} mode 0100755")
            validate()
            edit("set_inode_field /usr/bin/mdb_dump mode 0100644")
            validate("invalid Pi recovery executable: mdb_dump")


@unittest.skipUnless(
    os.name == "posix" and all(shutil.which(tool) for tool in
                              ("bash", "sfdisk", "partx", "mformat", "mcopy", "mdir", "mtype")),
    "requires util-linux and mtools",
)
class PiBootTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.image = Path(scratch.name) / "factory.img"
        with self.image.open("xb") as stream:
            stream.truncate(9 * 1024 * 1024)
        subprocess.run(["sfdisk", "--quiet", str(self.image)], check=True,
                       input=b"label: dos\nstart=2048, size=16384, type=6\n")
        self.fat = f"{self.image}@@1048576"
        subprocess.run(["mformat", "-i", self.fat, "-T", "16384", "::"], check=True)
        self.template = ROOT / "meta-cosmopod/recipes-core/cosmopod-config/files/cosmopod.conf.example"
        self.put("config.txt", b"dtoverlay=vc4-kms-v3d,cma-256\r\n")
        for name in ("cmdline.txt", "boot.scr"):
            self.put(name)

    def put(self, name, contents=b"test"):
        subprocess.run(["mcopy", "-o", "-i", self.fat, "-", "::/" + name],
                       input=contents, check=True)

    def validate(self, board, expected_error=None):
        result = subprocess.run(
            ["bash", "-euo", "pipefail", "-c",
             'source scripts/release-common.sh; validate_pi_boot "$@"',
             "validator", str(self.image), board, str(self.template)],
            cwd=ROOT, capture_output=True, text=True,
        )
        if expected_error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(expected_error, result.stderr)

    def test_template_required_and_live_configuration_forbidden(self):
        for name in ("kernel8.img", "bcm2711-rpi-4-b.dtb", "start4.elf", "fixup4.dat"):
            self.put(name)
        self.validate("pi4", "provisioning template")
        self.put("cosmopod.conf.example", b"changed")
        self.validate("pi4", "provisioning template")
        self.put("cosmopod.conf.example", self.template.read_bytes())
        self.validate("pi4")
        self.validate("pi5", "kernel_2712.img")
        self.put("COSMOPOD.CONF")
        self.validate("pi4", "live provisioning file")

    def test_pi4_requires_one_bounded_graphics_reservation(self):
        self.put("cosmopod.conf.example", self.template.read_bytes())
        for name in ("kernel8.img", "bcm2711-rpi-4-b.dtb", "start4.elf", "fixup4.dat"):
            self.put(name)
        for config in (b"dtoverlay=vc4-kms-v3d", b"#dtoverlay=vc4-kms-v3d,cma-256",
                       b"dtoverlay=vc4-kms-v3d,cma-256\ndtoverlay=vc4-kms-v3d,cma-512"):
            with self.subTest(config=config):
                self.put("config.txt", config)
                self.validate("pi4", "cma-256")

    def test_board_specific_files_must_be_present_and_nonempty(self):
        self.put("config.txt", b"dtoverlay=vc4-kms-v3d\n")
        self.put("cosmopod.conf.example", self.template.read_bytes())
        self.put("kernel_2712.img")
        self.validate("pi5", "bcm2712-rpi-5-b.dtb")
        self.put("bcm2712-rpi-5-b.dtb", b"")
        self.validate("pi5", "bcm2712-rpi-5-b.dtb")
        self.put("bcm2712-rpi-5-b.dtb")
        self.validate("pi5")
        self.validate("pi4", "kernel8.img")
