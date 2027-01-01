# OE-Core 11ae01ba0d705f5b7e450eef0e25ecccb71723f0 plus the intercept
# regression fixes and CVE-2026-150135 from d84f700f340b10da635f06bc29265bccdbb0dec0.
# Additional OE-Core fixes from 390f5eed75 and e8af79390f (in that order).
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"

SRC_URI:append = " \
    file://CVE-2026-82474-dependent_p1.patch \
    file://CVE-2026-82474-dependent_p2.patch \
    file://CVE-2026-82474.patch \
    file://CVE-2026-82474-regression_p1.patch \
    file://CVE-2026-82474-regression_p2.patch \
    file://CVE-2026-82474-regression_p3.patch \
    file://CVE-2026-82474-regression_p4.patch \
    file://CVE-2026-150135.patch \
    file://CVE-2026-149763-01.patch \
    file://CVE-2026-149763-02.patch \
    file://CVE-2026-155025.patch \
    file://CVE-2026-155918-01.patch \
    file://CVE-2026-155918-02.patch \
    file://CVE-2026-96512-pre1.patch \
    file://CVE-2026-96512.patch \
"
