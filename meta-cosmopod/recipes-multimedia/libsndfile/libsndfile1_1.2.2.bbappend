# Match the Wrynose patch order at OE-Core 85c7220a16f59fa95e741509a02da084691b2e51.
FILESEXTRAPATHS:prepend := "${THISDIR}/libsndfile1:"
SRC_URI:append = " \
    file://CVE-2024-50613.patch \
    file://CVE-2025-52194.patch \
    file://CVE-2026-109828-01.patch \
    file://CVE-2026-109828-02.patch \
"
