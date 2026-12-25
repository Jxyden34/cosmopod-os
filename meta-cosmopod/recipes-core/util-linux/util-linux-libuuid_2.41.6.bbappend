# This split recipe builds libuuid only, from the same fixed 2.41.6 source.
# https://github.com/util-linux/util-linux/security/advisories/GHSA-8gj5-72r3-428g
CVE_STATUS[CVE-2026-53613] = "fixed-version: shared util-linux source includes the 2.41.5 fix"
