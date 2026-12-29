# Follow OE-Core 2e018c8d7b's upstream source layout. This tag includes
# 9.2.1608 (modeline key-code fix) and supersedes the 9.2.0340 backports.
PV = "9.2.1629"
SRCREV = "468db426c917990fe5a0063931a739c6b14c319f"
SRC_URI = "git://github.com/vim/vim.git;branch=master;protocol=https;tag=v${PV} \
           file://disable_acl_header_check.patch \
           file://0001-src-Makefile-improve-reproducibility.patch \
           file://no-path-adjust.patch \
           "
