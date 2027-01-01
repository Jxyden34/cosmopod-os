# Wrynose recipe with the upstream Expat security release.
SUMMARY = "A stream-oriented XML parser library"
DESCRIPTION = "Expat is an XML parser library written in C. It is a stream-oriented parser in which an application registers handlers with the XML parser"
HOMEPAGE = "https://github.com/libexpat/libexpat"
SECTION = "libs"
LICENSE = "MIT"

LIC_FILES_CHKSUM = "file://COPYING;md5=f4fedd6116da0e171f7cb4d2923d7ac2"

VERSION_TAG = "${@d.getVar('PV').replace('.', '_')}"
# OE-Core 0c65fbc5e6ed1943f4cdf19d73bbe69cbb31c90c
GITHUB_BASE_URI = "https://github.com/libexpat/libexpat/releases/"
SRC_URI = "${GITHUB_BASE_URI}/download/R_${VERSION_TAG}/expat-${PV}.tar.bz2 \
           file://run-ptest \
           file://CVE-2026-137951.patch \
           file://CVE-2026-137992.patch \
           file://CVE-2026-139881-01.patch \
           file://CVE-2026-139881-02.patch \
           file://CVE-2026-141595-01.patch \
           file://CVE-2026-141595-02.patch \
           file://CVE-2026-141596-01.patch \
           file://CVE-2026-141596-02.patch \
           file://CVE-2026-141596-03.patch \
           "
SRC_URI[sha256sum] = "e4fad0deffe151dbb4ba23226211a4c607765bebfbe02772db3644a928482777"
UPSTREAM_CHECK_REGEX = "releases/tag/R_(?P<pver>.+)"

EXTRA_OECMAKE:class-native += "-DEXPAT_BUILD_DOCS=OFF"
RDEPENDS:${PN}-ptest += "bash"

inherit cmake lib_package ptest github-releases

do_install_ptest:class-target() {
    install -m 755 ${B}/tests/runtests* ${D}${PTEST_PATH}
    install -m 755 ${B}/tests/benchmark/benchmark ${D}${PTEST_PATH}
}

BBCLASSEXTEND += "native nativesdk"
CVE_PRODUCT = "expat libexpat"
