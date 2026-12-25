# GNU tar 1.35's private function names collide with ACL 2.4.0.
# OE-Core backport of GNU tar 08c3fc2e9337094aff01a511170fd35fdb8f1ee3.
SRC_URI:append = " https://raw.githubusercontent.com/openembedded/openembedded-core/2830d1319eec866947f4fa4a1ac16e2ea6584be5/meta/recipes-extended/tar/tar/0001-Avoid-acl_-prefix-for-functions.patch;name=aclcompat"
SRC_URI[aclcompat.sha256sum] = "dbded8011d9aa418d100f4ad25d3bc3f5ecc14a5012f8f1f544722e6e790a3f8"
