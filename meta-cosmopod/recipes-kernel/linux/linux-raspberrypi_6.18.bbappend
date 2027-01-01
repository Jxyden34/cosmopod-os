# Pin the Raspberry Pi 6.18.y security update. Keep the metadata branch
# aligned with the 6.18 kernel series used by meta-raspberrypi.
require recipes-kernel/linux/cosmopod-tty.inc

SRCREV_machine = "664804e82bca22c2e318d8b626e5d2b235e73466"
SRCREV_meta = "5978c5f530b91cfb62213506ee6f157897432ba3"
LINUX_VERSION = "6.18.71"

# linux-raspberrypi loads linux-yocto.inc, but not the 6.18 recipe's
# reviewed upstream kernel CVE dispositions. All fixed-version entries in
# the pinned OE-Core file are at or below our 6.18 kernel version.
require recipes-kernel/linux/cve-exclusion.inc
