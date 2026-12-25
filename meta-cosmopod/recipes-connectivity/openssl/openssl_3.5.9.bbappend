# Follow the signed LTS release while retaining the Wrynose packaging patches.
PV = "3.5.10"
SRC_URI:remove = "http://www.openssl.org/source/openssl-${PV}.tar.gz"
SRC_URI:prepend = "https://github.com/openssl/openssl/releases/download/openssl-${PV}/openssl-${PV}.tar.gz "
SRC_URI[sha256sum] = "809c73022dfbda5dc7c6c6908cb838d59cbbace61c02f4e6b5cbf0b3c456ca03"
