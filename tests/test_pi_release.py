"""Exercise the metadata gate shared by the Pi signer and artifact validator."""

import os
from pathlib import Path
import shutil
import subprocess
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
