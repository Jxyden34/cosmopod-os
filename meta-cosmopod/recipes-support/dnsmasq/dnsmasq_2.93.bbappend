# Backport from meta-openembedded 736c17ca0439dbbcf65e14d5e4dae7b761291cf1.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI:append = " file://CVE-2026-149676.patch"
