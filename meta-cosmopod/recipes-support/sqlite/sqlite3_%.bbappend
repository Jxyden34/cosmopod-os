# Update SQLite while retaining the existing recipe's feature configuration.
PV = "3.55.0"
# OE-Core cfe99210311d0f274923b2f2fa0470d1ec5dd15e (amalgamation patches)
FILESEXTRAPATHS:prepend := "${THISDIR}/sqlite3:"
SRC_URI = "https://www.sqlite.org/2026/sqlite-autoconf-${SQLITE_PV}.tar.gz \
           file://0001-Add-option-to-disable-zlib.patch \
           file://CVE-2026-152923.patch \
           file://CVE-2026-154741.patch \
           file://CVE-2026-154740_CVE-2026-154742.patch \
           file://CVE-2026-154739.patch \
           "
SRC_URI[sha256sum] = "1d9c4569215c99f8e8e1c4a8aa405a89105de45bb1ce010a6bfba9dfa74049e8"
