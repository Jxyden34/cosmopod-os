# Backport curl 8.24.0 while Wrynose still carries the 8.19.0 recipe.
# The base recipe's CVE patches are included in this upstream release.
PV = "8.24.0"
SRC_URI = "https://curl.se/download/${BP}.tar.xz \
           file://run-ptest \
           file://disable-tests \
           "
SRC_URI[sha256sum] = "fc2186817a3966cc99567da5d7284bcd5ed0538d654a634f666ebeeeebe4b174"

# curl removed librtmp in 8.21 and SMB in 8.23.
EXTRA_OECONF:remove = "--without-librtmp"
PACKAGECONFIG[rtmpdump] = ",,,"
PACKAGECONFIG[smb] = ",,,"
