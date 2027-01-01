# Wrynose's polkit recipe identifies this kernel default as the mitigation
# for CVE-2016-2568. Fail if the BSP overrides the requested configuration.
FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI:append = " file://cosmopod-tty.cfg"

do_compile:prepend() {
    grep -Fxq '# CONFIG_LEGACY_TIOCSTI is not set' "${B}/.config" || \
        bbfatal "Cosmopod requires legacy TIOCSTI to be disabled"
}
