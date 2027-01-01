# Matched Linux and kernel-cache revisions from OE-Core 44226c051b52662131a55dd44d2472f57f9169e9.
# Preserve the shared Hyper-V fragment in linux-yocto_%.bbappend.
require recipes-kernel/linux/cosmopod-tty.inc

SRCREV_machine:genericx86-64 = "ff53f64fb1121a108c81bb88d47300c9cc933f48"
SRCREV_meta:genericx86-64 = "b543d50d558c92a177e8c018d284711690a49d5a"

# Keep the Yocto driver/config baseline and apply kernel.org's stable deltas.
# Give the decompressed files a .patch suffix for kern-tools' SCC queue.
SRC_URI:append:genericx86-64 = " \
    https://cdn.kernel.org/pub/linux/kernel/v6.x/incr/patch-6.18.67-68.xz;name=stable68;downloadfilename=linux-6.18.67-68.patch.xz \
    https://cdn.kernel.org/pub/linux/kernel/v6.x/incr/patch-6.18.68-69.xz;name=stable69;downloadfilename=linux-6.18.68-69.patch.xz \
    https://cdn.kernel.org/pub/linux/kernel/v6.x/incr/patch-6.18.69-70.xz;name=stable70;downloadfilename=linux-6.18.69-70.patch.xz \
    https://cdn.kernel.org/pub/linux/kernel/v6.x/incr/patch-6.18.70-71.xz;name=stable71;downloadfilename=linux-6.18.70-71.patch.xz \
"
SRC_URI[stable68.sha256sum] = "bad4d6e60f8e917bf926eb3fd7ac720c740a46d95634967d736b6c68f2a45209"
SRC_URI[stable69.sha256sum] = "55f92a18b91ab5b761933b4333f2ea955336188aa43ea70e89b006c4cf48392b"
SRC_URI[stable70.sha256sum] = "4e651b8875c0a63f60965c84bf584540dabccbe3a58723ddd288a37dd3ac2822"
SRC_URI[stable71.sha256sum] = "e8a7e4230333549fee1a9b1ff4c91cbb7d70f7199d8ac3d28b97ea48586ff109"
LINUX_VERSION:genericx86-64 = "6.18.71"

# kernel.org publishes raw diffs without mail headers. Record provenance in
# the unpacked copies for OE patch QA; leave the hashed downloads untouched.
python do_unpack:append:genericx86-64() {
    from pathlib import Path
    for start in range(67, 71):
        span = "6.18.%d-%d" % (start, start + 1)
        path = Path(d.getVar("UNPACKDIR")) / ("linux-%s.patch" % span)
        header = ("Subject: Linux stable %s\n\n"
                  "Upstream-Status: Backport [https://cdn.kernel.org/pub/linux/kernel/v6.x/incr/patch-%s.xz]\n\n")
        path.write_bytes((header % (span, span)).encode("ascii") + path.read_bytes())
}

# The Makefile only reaches 6.18.71 after the final patch. Order the
# version check after it instead of racing it against do_patch.
addtask kernel_version_sanity_check after do_patch

# Expected tree: merge of the machine revision above and upstream v6.18.71
# (68322516d3972657bbf338e17fd1dcad276aa2ad). Reject partial application.
do_patch:append:genericx86-64() {
    test "$(git -C "${S}" show -s --format=%T HEAD)" = "44aef6c42387cb0c9b114094f18b4fe20f3e19e4" || \
        bbfatal "Unexpected linux-yocto 6.18.71 source tree"
}
