# The pinned Wrynose recipe's backports are present in hostap_2_12_2.
# The five CVE-2026-58374 fixes have identical stable patch IDs on this
# release branch (e223bb77d, 8bbb97cda, 3962fb0a1, 256729e88, 02f061eec).
PV = "2.12.2"
SRC_URI = "https://w1.fi/releases/wpa_supplicant-${PV}.tar.gz \
           file://wpa-supplicant.sh \
           file://wpa_supplicant.conf \
           file://wpa_supplicant.conf-sane \
           file://99_wpa_supplicant \
           "
SRC_URI[sha256sum] = "69355cba5418b1beefbb0ab1dee8516ad863b19abab942b22535b6cd113012c5"

# Only the copyright end year in the README excerpt changed.
LIC_FILES_CHKSUM = "file://COPYING;md5=5ebcb90236d1ad640558c3d3cd3035df \
                    file://README;beginline=1;endline=56;md5=155e35cb3d6ab0d6a17524f48f4e761c \
                    file://wpa_supplicant/wpa_supplicant.c;beginline=1;endline=12;md5=f5ccd57ea91e04800edb88267bf8eae4"
