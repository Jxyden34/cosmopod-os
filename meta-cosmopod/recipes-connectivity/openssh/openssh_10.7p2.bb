# Backport the upstream security release while Wrynose still ships 10.3p1.
# Reuse Wrynose packaging and configuration until its recipe catches up.
require recipes-connectivity/openssh/openssh_10.3p1.bb

FILESEXTRAPATHS:prepend := "${COREBASE}/meta/recipes-connectivity/openssh/openssh:"

# The 10.7p1 and 10.7p2 archives are identical. The binary identifies as
# 10.7p2 but the unpacked directory is p1 (openssh.org/txt/release-10.7).
S = "${UNPACKDIR}/openssh-10.7p1"

# 10.7 renamed the option inherited from 10.3. Keep LDNS disabled.
PACKAGECONFIG[ldns] = "--with-experimental-ldns,--without-experimental-ldns,ldns"
PACKAGECONFIG:remove = "ldns"

# These fixes were incorporated into OpenSSH before 10.6p1.
SRC_URI:remove = "file://CVE-2026-59999.patch file://CVE-2026-59997.patch file://CVE-2026-59996.patch file://CVE-2026-59995.patch file://CVE-2026-60001.patch file://CVE-2026-60002.patch file://CVE-2026-60000.patch file://CVE-2026-73283.patch file://CVE-2026-73282.patch file://CVE-2026-73281.patch"
SRC_URI[sha256sum] = "16f91007ae0b9730bafaa2d5f2ecf085e03e815d2c4283c325b4bfbb20d12460"
