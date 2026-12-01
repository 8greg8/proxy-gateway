# data/secrets/

`ad.keytab` holds the Kerberos keys of the user named in `.env` (`AD_USER`). No plain text password is stored.

- Create or replace it with `./scripts/make-keytab` (or `./scripts/setup`). The password is typed at a hidden prompt,
  handed to `ktutil` on stdin and never written to disk. A keytab made by your AD admin (`ktpass`) can be installed with
  `./scripts/make-keytab --import FILE`.
- After a password change the keytab stops working: run `./scripts/make-keytab` again and `docker compose restart cntlm`.
- Mode `0600`, owned by the user who runs `docker compose`. It cannot be turned back into the password, but it lets
  anyone who reads it get tickets as you until the password changes: protect it like a password.
- The directory is mounted **read-only** into the container; the entrypoint runs `kinit` with the keytab and a cron job
  gets a fresh ticket from it every five hours.
- Never commit it. `.gitignore` excludes `*.keytab`, and CI runs a secret scan on every push.
- `update-proxy` and `/etc/proxy.conf` never read this file.
- `ad_pass` (the clear text password file of older versions) is no longer used. `./scripts/setup` converts it into a
  keytab and deletes it.