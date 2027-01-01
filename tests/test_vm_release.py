"""Offline VM signing and draft staging with tiny synthetic media, never GitHub."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.0-rc.5"
STEM = f"Cosmopod-OS-{VERSION}-vm-x86_64"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(all(shutil.which(tool) for tool in ("git", "bash", "openssl", "xz")),
                     "requires release tools")
class VMReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.repo = self.base / "repo"
        scripts = self.repo / "scripts"
        scripts.mkdir(parents=True)
        for name in ("release-common.sh", "sign-vm-index.sh", "publish-release.sh"):
            shutil.copyfile(ROOT / "scripts" / name, scripts / name)
        (self.repo / "VERSION").write_text(VERSION + "\n")
        (self.repo / ".gitignore").write_text("out/\n")
        self.out = self.repo / "out" / VERSION
        self.vm = self.out / "vm-release"
        self.vm.mkdir(parents=True)
        self.index = self.vm / "SHA256SUMS"
        self.manifest = self.vm / "BUILD-MANIFEST.txt"
        self.sig = self.vm / "SHA256SUMS.sig"
        self.key = self.base / "artifact-signing-private.pem"
        self.public = self.repo / "meta-cosmopod/recipes-mender/mender/files/artifact-verify-key.pem"
        self.public.parent.mkdir(parents=True)
        self.env = dict(os.environ, COSMOPOD_KEY_DIR=str(self.base), TMPDIR=str(self.base),
                        PATH=str(self.base) + os.pathsep + os.environ["PATH"])
        self.call("openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                  "-out", self.key)
        self.key.chmod(0o600)
        self.call("openssl", "pkey", "-in", self.key, "-pubout", "-out", self.public)
        # Media validators run separately on real images. Here test the handoff
        # between successful validation and draft staging, including smoke/.
        (scripts / "validate-artifacts.sh").write_text(
            'set -eu\ntest "$3" = --channel && test "$4" = release || exit 1\n'
            'if [ "$1" = vm ]; then test -d "out/$2/vm-release/smoke"; fi\n')
        self.call("git", "init", "-q")
        self.call("git", "add", ".")
        self.call("git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                  "commit", "-qm", "fixture")
        self.commit = self.call("git", "rev-parse", "HEAD").stdout.strip()
        tree = self.call("git", "rev-parse", "HEAD^{tree}").stdout.strip()
        self.manifest.write_text(
            f"format=cosmopod-build-manifest-v1\nboard=vm\nmachine=genericx86-64\nversion={VERSION}\n"
            f"source_commit={self.commit}\nsource_tree={tree}\nverification_key_sha256={digest(self.public)}\n"
            "source_dirty=false\nenvironment_sanitized=true\ntask_network_isolation=true\n"
            "output_channel=release\nrelease_qualified=true\ncve_gate_decision=PASS\ncve_gate_denied=0\n")
        (self.vm / "BUILD-KAS-OVERLAY.yml").write_text("fixture")
        for suffix in ("cve-database.txt", "cve-gate.txt", "cve.json", "licenses.tar.xz",
                       "spdx.tar.zst", "x86_64.iso", "x86_64.iso.xz", "x86_64.qcow2"):
            (self.vm / f"Cosmopod-OS-{VERSION}-vm-{suffix}").write_text(suffix)
        self.reindex()

    def call(self, *args, check=True):
        return subprocess.run(args, cwd=self.repo, env=self.env, text=True, check=check,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def reindex(self):
        self.index.write_text("".join(f"{digest(p)}  ./{p.name}\n" for p in sorted(self.vm.iterdir())
                                      if p.is_file() and p != self.index))

    def sign(self, approved=None):
        return self.call("bash", "scripts/sign-vm-index.sh", "--approve-build-index-sha256",
                         approved or digest(self.index), check=False)

    def test_signature_matches_only_approved_index_and_no_overwrite(self):
        signed = self.sign()
        self.assertEqual(signed.returncode, 0, signed.stderr)
        verify = ("openssl", "dgst", "-sha256", "-verify", self.public, "-signature", self.sig, self.index)
        self.call(*verify)
        original = self.sig.read_bytes()
        self.assertNotEqual(self.sign().returncode, 0)
        self.assertEqual(original, self.sig.read_bytes())
        self.index.write_text(self.index.read_text() + "\n")
        self.assertNotEqual(self.call(*verify, check=False).returncode, 0)

    def test_rejects_unapproved_key_or_unqualified_inputs(self):
        self.assertNotEqual(self.sign("0" * 64).returncode, 0)
        original = self.manifest.read_text()
        for change in ("output_channel=development", "release_qualified=false",
                       "cve_gate_decision=FAIL", "cve_gate_denied=1", "source_dirty=true"):
            key = change.split("=")[0]
            self.manifest.write_text("".join(change + "\n" if line.startswith(key + "=") else line
                                             for line in original.splitlines(True)))
            self.reindex()
            self.assertNotEqual(self.sign().returncode, 0, change)
            self.assertFalse(self.sig.exists())
        self.manifest.write_text(original)
        self.reindex()
        self.index.write_text(self.index.read_text().replace(".iso.xz", ".unexpected"))
        self.assertNotEqual(self.sign().returncode, 0)
        self.reindex()
        self.key.chmod(0o644)
        self.assertNotEqual(self.sign().returncode, 0)
        self.key.chmod(0o600)
        self.call("openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                  "-out", self.key)
        self.assertNotEqual(self.sign().returncode, 0)
        self.assertFalse(self.sig.exists())

    def test_draft_keeps_evidence_local_and_requires_vm_signature(self):
        for board in ("pi4", "pi5"):
            out = self.out / f"{board}-release"
            out.mkdir()
            for name in ("SHA256SUMS", "SHA256SUMS.sig", f"Cosmopod-OS-{VERSION}-{board}.mender"):
                (out / name).write_text(board)
        (self.vm / "smoke").mkdir()
        (self.vm / "smoke/manifest.txt").write_text("local evidence")
        gh = self.base / "gh"
        gh.write_text("""#!/bin/bash
set -eu
[[ $1 == release && $2 == create ]] || exit 1
[[ " $* " == *" --draft "* && " $* " == *" --prerelease "* ]]
for asset in "$@"; do
    if [[ -f "$asset" ]]; then cp -- "$asset" "$TMPDIR/upload/"; fi
done
""")
        gh.chmod(0o755)
        uploaded = self.base / "upload"
        uploaded.mkdir()
        publish = ("bash", "-c", 'gh() { bash "$TMPDIR/gh" "$@"; }; source scripts/publish-release.sh',
                   "test", VERSION)
        self.assertNotEqual(self.call(*publish, check=False).returncode, 0)
        self.assertFalse(list(uploaded.iterdir()))
        self.assertEqual(self.sign().returncode, 0)
        self.call(*publish)
        self.assertEqual((uploaded / "SHA256SUMS-vm.sig").read_bytes(), self.sig.read_bytes())
        self.assertEqual((uploaded / "SHA256SUMS-vm").read_bytes(), self.index.read_bytes())
        self.assertFalse((uploaded / "manifest.txt").exists())
        self.assertFalse((uploaded / f"{STEM}.iso").exists())
        self.assertTrue((uploaded / f"{STEM}.iso.xz").exists())
        self.assertEqual(self.call("xz", "-dc", uploaded / f"{STEM}.qcow2.xz").stdout, "x86_64.qcow2")

    def test_smoke_checks_require_complete_evidence_for_these_media(self):
        smoke = self.vm / "smoke"
        smoke.mkdir()
        for name in ("iso", "qcow2.boot1", "qcow2.boot2"):
            for ext in ("qemu.log", "screen.ppm", "serial.log", "serial.raw.log", "ssh-hostkeys", "weston.log"):
                (smoke / f"{name}.{ext}").write_text("sample")
        (smoke / "results.tap").write_text("TAP version 13\n1..2\nok 1 - iso\nok 2 - qcow2\n")
        (smoke / "manifest.txt").write_text(
            f"source_commit={self.commit}\nsource_dirty=false\nmedia=all\nchannel=release\n" +
            "".join(f"{digest(p)}  {p}\n" for p in (self.vm / f"{STEM}.iso", self.vm / f"{STEM}.qcow2")))
        check = ("bash", "-ec", 'source scripts/release-common.sh; validate_vm_smoke_evidence "$@"',
                 "test", smoke.parent, VERSION, "release", self.commit)
        checksums = "".join(f"{digest(p)}  {p}\n" for p in smoke.iterdir())
        (smoke / "SHA256SUMS").write_text(checksums)
        self.call(*check)
        (smoke / "SHA256SUMS").write_text(checksums.split("\n", 1)[1])
        self.assertNotEqual(self.call(*check, check=False).returncode, 0)
        (smoke / "SHA256SUMS").write_text(checksums)
        (self.vm / f"{STEM}.iso").write_text("replacement")
        self.reindex()
        self.assertNotEqual(self.call(*check, check=False).returncode, 0)
