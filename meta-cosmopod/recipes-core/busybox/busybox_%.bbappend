FILESEXTRAPATHS:prepend := "${THISDIR}/busybox:"

# Align BusyBox with the current upstream security maintenance release.
PV = "1.38.0"
SRC_URI[tarball.sha256sum] = "34f9ea6ff8636f2c9241153b9114eefa9e65674a45318ae1ef95bb5f31c53bb2"

# These patches are incorporated by the 1.38.0 source release or superseded
# by the retained upstream backport below.
SRC_URI:remove = " \
    file://0001-cut-Fix-s-flag-to-omit-blank-lines.patch \
    file://0001-archival-disallow-path-traversals-CVE-2023-39810.patch \
    file://CVE-2025-46394-01.patch \
    file://CVE-2025-46394-02.patch \
    file://0001-tar-strip-unsafe-hardlink-components-GNU-tar-does-th.patch \
    file://0002-tar-only-strip-unsafe-components-from-hardlinks-not-.patch \
    file://CVE-2026-29004-01.patch \
    file://CVE-2026-29004-02.patch \
    "

# The pinned Wrynose recipe already lists CVE-2026-38754.patch. Keep our
# backport in FILESEXTRAPATHS, but do not append and apply it a second time.

# Security series in OE-Core's BusyBox 1.38.0 recipe at d84f700f340b10da635f06bc29265bccdbb0dec0.
SRC_URI:append = " \
    file://CVE-2026-38752.patch \
    file://CVE-2026-38755.patch \
    file://CVE-2026-136411.patch \
    file://CVE-2026-88830.patch \
    file://CVE-2026-88832.patch \
    file://CVE-2026-88839.patch \
    file://CVE-2026-108119-01.patch \
    file://CVE-2026-108119-02.patch \
    file://CVE-2026-88831.patch \
    file://CVE-2026-88840.patch \
    file://CVE-2026-124742.patch \
    file://CVE-2026-88834.patch \
    "

# GNU awk is installed in both the system and live initramfs. Removing
# the alternative alone would still leave "busybox awk" callable.
CVE_STATUS[CVE-2026-38753] = "not-applicable-config: BusyBox awk is compiled out; images use GNU awk"
CVE_STATUS[CVE-2026-157324] = "not-applicable-config: BusyBox httpd and CGI are compiled out"

# Avoid collisions with procps and util-linux, too.
do_configure:append () {
    sed -i -E 's/^CONFIG_(AWK|HTTPD|FEATURE_HTTPD_CGI)=y/# CONFIG_\1 is not set/' ${S}/.config
    sed -i -e 's/^CONFIG_VMSTAT=y/# CONFIG_VMSTAT is not set/' ${S}/.config
    sed -i -e 's/^CONFIG_LSBLK=y/# CONFIG_LSBLK is not set/' ${S}/.config
    yes '' | oe_runmake oldconfig
    cp ${S}/.config ${S}/.config.orig
    cp ${S}/include/autoconf.h ${S}/include/autoconf.h.orig
}

do_compile:prepend () {
    for applet in AWK HTTPD FEATURE_HTTPD_CGI; do
        grep -Fxq "# CONFIG_${applet} is not set" ${S}/.config ||
            bbfatal "BusyBox $applet must remain disabled; review CVE_STATUS before enabling"
    done
}
