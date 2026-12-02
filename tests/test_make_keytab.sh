#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright 2025 Gregor Koporec
# Sandbox tests for scripts/make-keytab with fake ktutil and kinit. No Kerberos server needed.
# shellcheck disable=SC2016
# (the t() helper evals single-quoted test expressions on purpose)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
fail=0
ok()  { echo "ok   - $1"; }
bad() { echo "FAIL - $1"; fail=1; }
t()   { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

W="$(mktemp -d)"; P="$W/project"; LOG="$W/log"; BIN="$W/bin"
mkdir -p "$P/scripts" "$P/data/conf" "$LOG" "$BIN"
cp "$HERE/../scripts/make-keytab" "$P/scripts/"
printf 'AD_USER=jdoe\n' >"$P/.env"
printf '[libdefaults]\n\tdefault_realm = CORP.TEST\n' >"$P/data/conf/krb5.conf"

# fake ktutil: logs its arguments and stdin, "writes" a keytab on wkt (appending, like the real one)
cat >"$BIN/ktutil" <<EOF
#!/usr/bin/env bash
echo "\$*" >>"$LOG/ktutil.args"
while IFS= read -r l; do
  echo "\$l" >>"$LOG/ktutil.stdin"
  case "\$l" in "wkt "*) echo KEY >>"\${l#wkt }" ;; esac
done
EOF
cat >"$BIN/kinit" <<EOF
#!/usr/bin/env bash
echo "\$*" >>"$LOG/kinit.args"
EOF
chmod +x "$BIN/ktutil" "$BIN/kinit"
export PATH="$BIN:$PATH"

SECRET="s3cret-$$"; printf '%s\n' "$SECRET" >"$W/pw"
run() { "$P/scripts/make-keytab" "$@" >"$LOG/out" 2>"$LOG/err"; }

run --password-file "$W/pw"; t "creates a keytab" '[[ $? -eq 0 && -s "$P/data/secrets/ad.keytab" ]]'
t "keytab has mode 0600" '[[ "$(stat -c %a "$P/data/secrets/ad.keytab")" == 600 ]]'
t "keys for user@REALM, aes256 and aes128" 'grep -q "addent -password -p jdoe@CORP.TEST -k 1 -e aes256-cts-hmac-sha1-96" "$LOG/ktutil.stdin" && grep -q "e aes128-cts-hmac-sha1-96" "$LOG/ktutil.stdin"'
t "password goes to ktutil on stdin" '[[ "$(grep -c "^$SECRET\$" "$LOG/ktutil.stdin")" -eq 2 ]]'
t "password never on a command line" '! grep -q "$SECRET" "$LOG/ktutil.args" "$LOG/kinit.args"'
t "password never written into the project" '! grep -rq "$SECRET" "$P"'
t "keytab is checked with kinit" 'grep -q "^-k -t data/secrets/ad.keytab jdoe@CORP.TEST$" "$LOG/kinit.args"'
t "no temporary files left behind" '[[ -z "$(find "$P/data/secrets" -name ".ad.keytab.*")" ]]'

run --password-file "$W/pw"; t "re-run replaces the keytab, no stale keys" '[[ "$(wc -l <"$P/data/secrets/ad.keytab")" -eq 1 ]]'

printf 'IMPORTED\n' >"$W/admin.keytab"
run --import "$W/admin.keytab" --no-verify
t "--import installs a given keytab" 'grep -q IMPORTED "$P/data/secrets/ad.keytab" && [[ "$(stat -c %a "$P/data/secrets/ad.keytab")" == 600 ]]'

printf 'AD_USER=your-ad-user\n' >"$P/.env"
run --password-file "$W/pw"; t "refuses the placeholder user" '[[ $? -eq 2 ]]'

rm -rf "$W"
exit $fail
