#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
set -e

# The keytab is created on the host by ./scripts/make-keytab and mounted read-only; no password is read here.
KEYTAB="${KRB5_KTNAME:-/data/secrets/ad.keytab}"
KEYTAB="${KEYTAB#FILE:}"

if [ ! -s "$KEYTAB" ] || [ ! -r "$KEYTAB" ]; then
    echo "No readable keytab at $KEYTAB." >&2
    echo "Create it on the host with ./scripts/make-keytab (or ./scripts/setup), then restart the container." >&2
    exit 1
fi

# kinit
echo "***"
echo "Executing kinit with keytab $KEYTAB"
kinit -k -t "$KEYTAB" "$AD_USER"
klist
echo "***"
echo ""

# Run cron job to get a fresh TGT every 5 hours
echo "***"
echo "Starting cron jobs"
crond
echo "***"
echo ""

# Run cntlm
echo "***"
echo "Starting cntlm-gss"
echo "***"
echo ""
/usr/sbin/cntlm -v -f -a gss -c "${CNTLM_CONFIG:-/etc/cntlm.conf}"