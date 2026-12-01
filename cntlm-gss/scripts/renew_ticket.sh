#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later

# A fresh ticket from the keytab (kinit -R would stop working at the end of the renewable lifetime).
KEYTAB="${KRB5_KTNAME:-/data/secrets/ad.keytab}"
kinit -k -t "${KEYTAB#FILE:}" "$AD_USER"