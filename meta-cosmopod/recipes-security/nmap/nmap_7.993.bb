# Adapt the security update from meta-openembedded 0e2b2b0bf4c2b90db19db08fdb0604e1595c68a3.
# Retain Wrynose's package selection, install steps and NPSL license identifier.
require recipes-security/nmap/nmap_7.95.bb

FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI = "https://nmap.org/dist/${BP}.tar.bz2 \
           file://nmap-replace-shtool-mkdir-with-coreutils-mkdir-command.patch \
           file://0001-fix-racing-between-build-ncat-and-build-lua.patch"
SRC_URI[sha256sum] = "270e55f04915bfcecb5db8feb959d4c5ba86a48c094520a4f1c07571e1c79c59"

# As in the upstream recipe, build bundled libdnet.a before linking.
DISABLE_STATIC = ""
PARALLEL_MAKE = ""
