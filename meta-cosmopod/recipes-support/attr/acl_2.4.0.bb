# Backport from OE-Core ac4adf69751680b1f1d33c61631c76e2cc446e42 (MIT).
SUMMARY = "Utilities for managing POSIX Access Control Lists"
DESCRIPTION = "ACL allows you to provide different levels of access to files \
and folders for different users."

HOMEPAGE = "http://savannah.nongnu.org/projects/acl/"
BUGTRACKER = "http://savannah.nongnu.org/bugs/?group=acl"

SECTION = "libs"

LICENSE = "LGPL-2.1-or-later & GPL-2.0-or-later"
LICENSE:${PN} = "GPL-2.0-or-later"
LICENSE:lib${BPN} = "LGPL-2.1-or-later"
LIC_FILES_CHKSUM = "file://doc/COPYING;md5=c781d70ed2b4d48995b790403217a249 \
                    file://doc/COPYING.LGPL;md5=9e9a206917f8af112da634ce3ab41764"

DEPENDS = "attr"

SRC_URI = "${SAVANNAH_GNU_MIRROR}/acl/${BP}.tar.gz \
           file://run-ptest \
           "
SRC_URI[sha256sum] = "73c853c3d44e1f693e5a96a986f1bd19d3d0dac2c7d453e796177774bc4e5f6a"

inherit autotools gettext ptest

EXTRA_OECONF += "--enable-largefile"

PACKAGES =+ "lib${BPN}"

FILES:lib${BPN} = "${libdir}/lib*${SOLIBS}"

do_compile_ptest() {
        oe_runmake libtestlookup.la libtestlookup_la_CFLAGS=-DBASEDIR=\\\"${PTEST_PATH}\\\"
}

do_install_ptest() {
        install -m755 ${S}/test/run ${S}/test/sort-getfacl-output ${D}${PTEST_PATH}/
        install -m644 ${S}/test/*.acl ${D}${PTEST_PATH}/

        # Filter by source path before flattening. The regular restore.run
        # must not collide with test/root/restore.run. NFS and the account
        # fixtures are unavailable on target (OE-Core ac4adf697516).
        for t in $(makefile-getvar ${B}/Makefile TESTS); do
                case "$t" in
                        test/nfs/*|test/root/*|test/misc.run) continue ;;
                esac
                install -m644 "${S}/$t" ${D}${PTEST_PATH}/
        done

        ${B}/libtool --mode=install install ${B}/libtestlookup.la ${D}${PTEST_PATH}/
        rm -f ${D}${PTEST_PATH}/*.la
        install -d ${D}${PTEST_PATH}/test
        install -m644 ${S}/test/test.passwd ${S}/test/test.group ${D}${PTEST_PATH}/test
}

RDEPENDS:${PN}-ptest = "acl \
                        coreutils \
                        perl \
                        perl-module-cwd \
                        perl-module-file-basename \
                        perl-module-file-path \
                        perl-module-filehandle \
                        perl-module-getopt-std \
                        perl-module-posix \
                       "

BBCLASSEXTEND = "native nativesdk"
