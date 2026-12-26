# Update SQLite while retaining the existing recipe's feature configuration.
PV = "3.55.0"
SRC_URI = "https://www.sqlite.org/2026/sqlite-autoconf-${SQLITE_PV}.tar.gz \
           file://0001-Add-option-to-disable-zlib.patch \
           "
SRC_URI[sha256sum] = "1d9c4569215c99f8e8e1c4a8aa405a89105de45bb1ce010a6bfba9dfa74049e8"
