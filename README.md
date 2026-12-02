# proxy-gateway

[![CI](https://github.com/8greg8/proxy-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/8greg8/proxy-gateway/actions/workflows/ci.yml)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docs.docker.com/compose/)
[![License](https://img.shields.io/badge/License-Apache%202.0%20%2F%20GPL--2.0--or--later-blue.svg)](#license)

A local proxy for machines and containers behind a corporate NTLM or Kerberos proxy, packaged for Docker, with one
file that keeps every proxy setting on the host in sync.

Sign in once with your Active Directory account. `git`, `apt`, `pip`, `npm`, `curl` and Docker image pulls then work
through the corporate proxy without a password in any of them.

> **Note:** Use at your own risk, see [Disclaimer and responsibility](#disclaimer-and-responsibility). This is an independent, community-maintained packaging of [Cntlm](http://cntlm.sourceforge.net) with
> Kerberos support. It is not affiliated with or endorsed by the Cntlm project or any proxy vendor.

---

## Why proxy-gateway?

### Without it

- ❌ Most developer tools cannot sign in to NTLM or Kerberos proxies and fail with `407 Proxy Authentication Required`.
- ❌ Passwords end up in `~/.gitconfig`, shell profiles, `apt` configuration and Docker daemon files, and go stale after every password change.
- ❌ The same proxy address and bypass list is copied by hand into five or more places, and they drift apart.
- ❌ Upstream Cntlm has no Kerberos support: the patch exists only as an attachment in a discussion thread, and there is no ready-made container build.
- ❌ Behind a TLS-inspecting proxy, image builds fail with `certificate verify failed` and there is no guided way to trust the company root CA.
- ❌ A shared, always-on proxy for several machines or containers means hand-writing compose files, networks and ticket renewal.

### With it

- ✅ One local proxy (`http://localhost:3128`) that signs in for your tools using a Kerberos ticket, refreshed automatically every five hours.
- ✅ No password is stored anywhere: it is typed once and turned into a Kerberos keytab, `data/secrets/ad.keytab` (mode `0600`), mounted read-only into one container. No tool ever sees it.
- ✅ One file, `/etc/proxy.conf`, is the single source of truth. `update-proxy` derives shell, `apt`, Docker daemon and `git` settings from it, with `--dry-run`, `--check` and `--off`.
- ✅ Kerberos out of the box: Cntlm 0.92.3 with the GSSAPI patch, built from source in a small Alpine image.
- ✅ `./scripts/setup` asks three groups of questions (account, proxy, root CA) and fetches and verifies the root certificate for you.
- ✅ Prebuilt, multi-arch release images (amd64, arm64) with checksums, or build from source: your choice.
- ✅ Safe defaults: the port is bound to `127.0.0.1`, per-host files are git-ignored, and CI scans the whole history for secrets.
- ✅ Containers on the `cntlm-net` network reach the same proxy by name.

---

## Overview

proxy-gateway combines a Docker build of Cntlm with Kerberos support and a small set of shell scripts. The container
listens on the local machine, signs in to the corporate proxy with a Kerberos ticket for your account, and forwards
requests from tools that cannot authenticate themselves. The scripts create all per-host configuration from templates
and keep the machine's proxy settings consistent.

```text
 your tools and containers  -->  proxy-gateway (Cntlm, Docker)  -->  corporate proxy  -->  internet
   plain http://localhost:3128      Kerberos sign-in with your account      authenticated
```

---

## Functionalities

### Proxy container

| Feature | Detail |
|---|---|
| Authentication | Kerberos (GSSAPI); the container gets a ticket from the keytab `data/secrets/ad.keytab` and a fresh one every five hours |
| Network | Port bound to `127.0.0.1`; other containers join the `cntlm-net` network and use `http://cntlm:3128` |
| Configuration | `data/conf/cntlm.conf` (parent proxies, bypass list), `data/conf/krb5.conf` (realm), all read-only |
| TLS inspection | Corporate root certificates in `cntlm-gss/certs/` are trusted during the image build |

### Guided setup: `./scripts/setup`

| Step | Does |
|---|---|
| 1. Account | Active Directory user, Kerberos realm, hidden password prompt that creates a keytab (the password is not stored) |
| 2. Proxy | Corporate proxy, bypass list and, if needed, a proxy for the image build, then writes and applies `/etc/proxy.conf` |
| 3. Root CA | Fetches a certificate chain with `openssl`, shows fingerprints, saves the root after your confirmation |

### Host settings: `./scripts/update-proxy`

Writes `/etc/profile.d/proxy.sh`, a managed block in `/etc/environment`, the `apt` configuration, a Docker daemon
drop-in and `/etc/gitconfig` from `/etc/proxy.conf`. It never reads the keytab and never touches
`~/.docker/config.json`. Details are in [Host settings](#host-settings-etcproxyconf-and-update-proxy).

---

## Repository structure

```text
proxy-gateway/
├── compose.yml, .env.example        # proxy container, bound to 127.0.0.1          (Apache-2.0)
├── scripts/
│   ├── setup, init                  # guided setup and per-host templates          (Apache-2.0)
│   └── update-proxy                 # host settings from /etc/proxy.conf           (Apache-2.0)
├── config/, etc/, systemd/          # templates and the boot-time unit             (Apache-2.0)
├── tests/                           # sandbox tests for update-proxy               (Apache-2.0)
├── data/                            # per-host files, git-ignored                  (n/a)
└── cntlm-gss/                       # Cntlm fork with Kerberos and its Docker build (GPL-2.0-or-later)
```

## Tech stack

- **Runtime:** Docker, Docker Compose, Alpine Linux
- **Proxy:** Cntlm 0.92.3 with the Kerberos (GSSAPI) patch, MIT Kerberos client
- **Tooling:** `bash`, `openssl`, `systemd`
- **Quality:** ShellCheck, sandbox tests, betterleaks secret scan, GitHub Actions

---

## Installation

Two ways, like most projects: install a **release** (a prebuilt image, nothing to compile), or build **from source**.
Both use the same `./scripts/setup` and the same configuration.

**You need:** Linux with Docker and Docker Compose, `bash`, `openssl`, `sudo`, the Kerberos client tools (`ktutil`, `kinit`:
package `krb5-user`, `krb5-workstation` or `krb5`), and your Active Directory account name and password. Replace `0.1.0` below with the release you want ([releases](https://github.com/8greg8/proxy-gateway/releases)).

### Option 1: Release install (recommended)

The release image is built by CI from a tagged commit for `linux/amd64` and `linux/arm64`. It contains no passwords, no
certificates and no company names; your settings are mounted from `data/`.

```bash
git clone --depth 1 --branch v0.1.0 https://github.com/8greg8/proxy-gateway.git
cd proxy-gateway
./scripts/setup                  # answer steps 1 and 2; press Enter at step 3 (root CA) and at the build proxy question
docker compose pull              # get the prebuilt image from ghcr.io
docker compose up -d --no-build
curl -sI -x http://localhost:3128 https://example.com | head -1     # any HTTP status line means it works
```

**Docker cannot reach `ghcr.io`?** On a network without direct access, `docker compose pull` fails for the same reason
a build would (see [Bootstrap](#bootstrap-the-first-image-on-a-restricted-network)). Use the image file instead. Download
`proxy-gateway-image-0.1.0-amd64.tar.gz` (or `-arm64`) and `SHA256SUMS` from the release page in your browser, then:

```bash
sha256sum -c --ignore-missing SHA256SUMS
gunzip -c proxy-gateway-image-0.1.0-amd64.tar.gz | docker load
docker compose up -d --no-build
```

### Option 2: Install from source

Build the image yourself, for example to review the code, to change it, or when no release matches.

```bash
git clone https://github.com/8greg8/proxy-gateway.git
cd proxy-gateway
./scripts/setup                  # all three steps; step 3 fetches your root CA if the network inspects TLS
docker compose up -d --build     # builds the image from cntlm-gss/ and starts it
curl -sI -x http://localhost:3128 https://example.com | head -1
```

The build downloads Alpine and packages, so it needs internet access: see [Bootstrap](#bootstrap-the-first-image-on-a-restricted-network)
if it fails with `DNS: transient error` or `certificate verify failed`.

### After the install

The tools on this machine now use the proxy (`./scripts/setup` configured them). To use it from a container, attach the
container to the `cntlm-net` network and set `HTTPS_PROXY=http://cntlm:3128` (compose service name `cntlm`).
To update, check out the new tag and run `docker compose pull && docker compose up -d --no-build` (or `--build`).

### What `./scripts/setup` asks

| Step | Question | What the script does with it |
|---|---|---|
| **1. Account** | Active Directory user name, Kerberos realm (for example `EXAMPLE.COM`), password (typed hidden) | Writes `.env`, `data/conf/krb5.conf` (domain controllers found through DNS) and the keytab `data/secrets/ad.keytab` (mode `0600`, through `./scripts/make-keytab`) |
| **2. Proxy** | Corporate proxy `host:port` (several: comma separated), hosts that bypass the proxy (one list: names, `.domain` suffixes, IPs and CIDR ranges; it is translated to Cntlm wildcards for you) | Writes `data/conf/cntlm.conf`, then `/etc/proxy.conf`, then applies it to this machine with `sudo ./scripts/update-proxy` |
| **3. Root CA** | Any HTTPS site you reach through the proxy (empty = skip) | Fetches its certificate chain with `openssl s_client`, shows subject, issuer and SHA-256 of each certificate, and after your confirmation saves the root to `cntlm-gss/certs/<site>.crt` |

Notes:

- Step 3 is only needed when your network inspects TLS, which shows up as `certificate verify failed` during the image
  build. The fetch trusts whatever the network presents the first time: compare the fingerprint with the one your IT
  department publishes. If the proxy does not send the root, the script takes it from this machine's trust store.
- Re-run `./scripts/setup` any time. It offers the current values as defaults and asks before replacing the keytab.
- The password is never written to disk. `./scripts/make-keytab` hands it to `ktutil`, which stores only the derived
  Kerberos keys in `data/secrets/ad.keytab`. The keytab is mounted read-only into the container, which gets a ticket
  from it and a fresh one every five hours. Treat the keytab like a password: whoever reads it can get tickets as you.
- Without `ktutil` on the host, `./scripts/make-keytab` uses the proxy image instead: pull or build it, then run
  `./scripts/make-keytab`. A keytab from your AD admin (`ktpass`) is installed with `./scripts/make-keytab --import FILE`.
- Upgrading from a version that stored `data/secrets/ad_pass`: run `./scripts/setup` once. It converts the password file
  into a keytab and deletes it.

### `./scripts/setup` options

| Option or variable | Effect |
|---|---|
| `--yes` | No prompts: use the current values, or the `SETUP_*` variables below |
| `--skip-host` | Do not write `/etc/proxy.conf` (no `sudo` needed) |
| `--skip-ca` | Do not fetch a certificate |
| `SETUP_AD_USER`, `SETUP_REALM`, `SETUP_PARENT_PROXY`, `SETUP_NO_PROXY_LIST`, `SETUP_CA_HOST`, `SETUP_CA_YES=1` | Answers for unattended runs |
| `SETUP_PASSWORD_FILE` | A file with the password; it is turned into the keytab and not copied |
| `SETUP_KEYTAB` | An existing keytab to install as `data/secrets/ad.keytab` |
| `./scripts/make-keytab` | Only (re)creates the keytab; options `--password-file FILE`, `--import FILE`, `--no-verify` |
| `./scripts/init` | Only creates the per-host files from the templates; `setup` calls it for you |

---

## Bootstrap: the first image on a restricted network

proxy-gateway exists to give a machine access through the corporate proxy, but the first image has to arrive before that
proxy exists: `docker compose pull` needs `ghcr.io`, and `docker compose build` needs Alpine and its packages. This is the
chicken-and-egg problem of every proxy tool on a network that blocks direct access.

```text
 pull or build the image  -->  needs internet
        ^                              |
        |                              v
 proxy-gateway running  <--  needs the image   (blocked: no proxy yet)
```

The release install gets you furthest: the **image file** from the release page needs only a browser, which already has
corporate access, and no build at all. Building from source has two separate blockers:

| Blocker | Typical error | Fix |
|---|---|---|
| **TLS inspection** (the proxy re-signs HTTPS with a company root CA) | `certificate verify failed` | Step 3 of `./scripts/setup` fetches the root CA into `cntlm-gss/certs/`, and the Dockerfile trusts it during the build |
| **No network path** (direct DNS and internet are blocked for containers) | `DNS: transient error`, `could not connect to server`, `temporary error` | One of the mitigations below. A certificate does not help here |

### Mitigations, best first

| # | Mitigation | How |
|---|---|---|
| 0 | **Load the release image file** (best) | Download the tarball and `SHA256SUMS` from the release page in a browser, verify with `sha256sum -c --ignore-missing SHA256SUMS`, `gunzip -c <file> \| docker load`, then `docker compose up -d --no-build`. No pull, no build |
| 1 | **Use a proxy that already works for Docker** (another running Cntlm, a colleague's gateway, a package mirror) | Answer "Proxy for building the image" in `./scripts/setup`, or set `BUILD_PROXY=http://host:port` in `.env`. If that proxy runs on this machine also `BUILD_NETWORK=host`. With a `docker-container` builder (`docker buildx ls`) use `BUILDX_BUILDER=default docker compose build` |
| 2 | **Fix container DNS** when only name resolution fails | Docker may fall back to public DNS servers that your network blocks. Set your company DNS server in `/etc/docker/daemon.json` as `{"dns": ["<company-dns-ip>"]}`, then `sudo systemctl restart docker` |
| 3 | **Build on another network and copy the image** | Only if no release matches: on a machine or network with direct access (home, phone hotspot, a build server) run `docker compose build && docker save ghcr.io/8greg8/proxy-gateway:0.1.0 \| gzip > proxy-gateway-image.tgz`. Copy the file over, then `docker load < proxy-gateway-image.tgz && docker compose up -d --no-build`. The image contains no passwords, no certificates and no company names |
| 4 | **Bootstrap through a temporary direct route** | Run the build once while connected without the corporate restriction (VPN off, guest network), where your policy allows it |

After the first start, the container is the proxy and every later build can use it. For any image (this one or your
own projects) create a BuildKit builder that sits on the `cntlm-net` network:

```bash
./scripts/create-builder                      # builder "proxy-gateway", proxies taken from /etc/proxy.conf
docker buildx build --builder proxy-gateway --allow network.host --network host \
  --build-arg HTTP_PROXY=http://cntlm:3128 --build-arg HTTPS_PROXY=http://cntlm:3128 .
```

`--network host` is needed because the build steps run in a nested network without Docker's name resolution; inside the
builder container, host networking is `cntlm-net`, so `cntlm` resolves. If your network inspects TLS, the image you build
must also trust the company root CA (this repo's Dockerfile does that with `cntlm-gss/certs/`).

**Why not ship a builder image with the company certificate inside?** The certificate only solves TLS inspection, not the
missing network path, and a company root CA must not be baked into an image that anyone can download. The local build
already includes your certificate from `cntlm-gss/certs/` (git-ignored), and the image you build stays on your machine.

---

## Host settings: `/etc/proxy.conf` and `update-proxy`

`./scripts/setup` already created and applied `/etc/proxy.conf`. This section is for changing it later. The file is the
single source of truth for the proxy settings of this machine; `update-proxy` derives everything else from it, so you
never edit the generated files.

```ini
# false removes all derived settings
PROXY_ENABLED=true
# where the proxy container listens on this host, and the port
PROXY_HOST=127.0.0.1
PROXY_PORT=3128
# name under which containers on cntlm-net reach it
DOCKER_PROXY_HOST=cntlm
# hosts that bypass the proxy
NO_PROXY=localhost,127.0.0.1,.example.com
```

One `KEY=value` per line, no spaces, quotes or `$` in values, comments on their own lines: the file is parsed, never executed.

| `update-proxy` writes | Effect |
|---|---|
| `/etc/profile.d/proxy.sh` and a managed block in `/etc/environment` | `http_proxy`, `https_proxy`, `no_proxy` for shells and sessions |
| `/etc/apt/apt.conf.d/95proxy` | `apt` uses the proxy |
| `/etc/systemd/system/docker.service.d/http-proxy.conf` | The Docker daemon pulls images through the proxy |
| `/etc/gitconfig` | `git` uses the proxy (`http.proxy`, `https.proxy`) |

It never reads the keytab and never touches `~/.docker/config.json` (your registry logins). Before it first edits
`/etc/environment` or `/etc/gitconfig` it saves a copy next to the file as `*.update-proxy.bak`. Note that it removes
`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY` and `DOCKER_PROXY` lines from `/etc/environment`, also ones you wrote by hand.

| Command | Effect |
|---|---|
| `sudoedit /etc/proxy.conf && sudo ./scripts/update-proxy` | Change a setting and apply it |
| `./scripts/update-proxy --dry-run` | Show what would change, change nothing |
| `./scripts/update-proxy --check` | Exit 1 if the machine differs from `/etc/proxy.conf` |
| `sudo ./scripts/update-proxy --off` | Remove all derived settings (for example when leaving the corporate network) |
| `sudo ./scripts/update-proxy --apply-services` | Also reload systemd and restart Docker if its drop-in changed (running containers restart) |

To apply the file at every boot, before Docker starts:

```bash
sudo install -m 0755 ./scripts/update-proxy /usr/local/sbin/update-proxy
sudo install -m 0644 systemd/update-proxy.service /etc/systemd/system/
sudo systemctl enable update-proxy
```

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Image build: `certificate verify failed` | The network inspects TLS. Run `./scripts/setup` and answer step 3 (or copy the root certificate as `.crt` into `cntlm-gss/certs/`), then `docker compose build --no-cache` |
| `docker compose pull` or the image build: `DNS: transient error`, `could not connect to server` or `temporary error` | No network path to the internet yet. See [Bootstrap](#bootstrap-the-first-image-on-a-restricted-network); the release image file avoids it |
| Image build only works over plain HTTP | Last resort for broken TLS: `APK_USE_HTTP=1` in `.env`. Prefer fixing step 3 |
| Container exits at start, `kinit` fails | Missing keytab, or wrong user, realm or password. Check `.env` and `data/conf/krb5.conf`, then run `./scripts/make-keytab`; `docker compose logs cntlm` shows the error. Realm names are upper case |
| `407 Proxy Authentication Required` through the proxy | The ticket is missing or expired, or the parent proxy needs another method. Restart (`docker compose restart cntlm`), then check `Proxy` in `data/conf/cntlm.conf` |
| Password changed | The keytab is no longer valid: run `./scripts/make-keytab`, then `docker compose restart cntlm` |
| Port 3128 already in use | Set `PROXY_PORT` in `.env` and `PROXY_PORT` in `/etc/proxy.conf` to the same value, then `docker compose up -d` and `sudo ./scripts/update-proxy` |
| Docker pulls ignore the proxy | Run `sudo ./scripts/update-proxy --apply-services` once so the daemon picks up its drop-in |
| A site must not use the proxy | Add it to the bypass list in `data/conf/cntlm.conf` (`NoProxy`) and to `NO_PROXY` in `/etc/proxy.conf`, then restart and re-apply |
| Reporting a problem | Remove credentials, host names and IP addresses from logs first, see [CONTRIBUTING.md](CONTRIBUTING.md) |

Developers: checks, tests and conventions are in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Known issues

| Issue | Status |
|---|---|
| **Alpine 3.23 and newer: Cntlm crashes under concurrent Kerberos requests.** Cntlm exits with `SIGSEGV` (exit code 139) and the container restarts, for example during `docker pull`. Alpine 3.23 builds `krb5` without its thread-safe `gethostbyname_r` (GCC 15 / C23), so worker threads race on musl's `gethostbyname` and corrupt the heap. Upstream: [alpine/aports#18185](https://gitlab.alpinelinux.org/alpine/aports/-/issues/18185). | Worked around in 0.1.1: the image is built on Alpine **3.22**. **Do not set `ALPINE_VERSION` to 3.23 or newer** until Alpine fixes `krb5`. Release 0.1.0 is built on 3.23 and is affected; upgrade to 0.1.1. |
| Alpine 3.22 reaches end of life on a fixed date, so the pin is a stopgap. | Check the date at <https://alpinelinux.org/releases/>. Move on as soon as the `krb5` fix is released and `tests/test_cntlm.sh --mode cold` passes on the newer release. |
| Other crash causes are not ruled out. In the field about 19% of crashes followed other log lines. | Watch the restart count (`docker inspect -f '{{.RestartCount}}' <container>`). If it keeps climbing on 3.22, open an issue with the container logs, without credentials or host names. |

Evidence for the fix: a cold-ticket test with concurrent requests against a local KDC. On Alpine 3.23 it crashed in 4 of 12 runs.
On Alpine 3.22 it passed 12 of 12, with about 18,000 requests per run and no errors. The crash is intermittent, so a pass is strong evidence, not a guarantee.

---

## Acknowledgments and derivations

This project stands on the work of others. Everything under `cntlm-gss/` is derived from the following, in this order:

1. **Cntlm**, by **David Kubicek** and contributors: the authenticating HTTP proxy this repo is built around
   (<http://cntlm.sourceforge.net>, version 0.92.3, Copyright 2007-2010 David Kubicek, GPL-2.0-or-later). The
   authors named in each source file and in `cntlm-gss/cntlm-0.92.3/COPYRIGHT` keep their copyright.
2. **The Kerberos (GSSAPI) authentication patch** `201211-cntlm-kerberos-authentication.patch`, published as an attachment
   in the Cntlm project's feature-request discussion on SourceForge (a source header credits "luca"). It adds
   `kerberos.c`/`kerberos.h`; parts of that code derive from sample code by **OpenVision Technologies** (1994, permissive
   notice kept in the file). The `debian/` packaging files inside the Cntlm tree carry the Debian maintainers' work.
3. **Manish Kukreja**, who combined Cntlm 0.92.3 and the patch in a Docker build:
   <https://github.com/maksteel/cntlm-gss-docker> (GPLv2, November 2019). The first nine commits of the `cntlm-gss/`
   history are his, and his authorship stays in the git history.
4. **This repository**: the changes listed below and in `cntlm-gss/MODIFICATIONS.md`, and the deployment layer at the root.

If you believe someone is missing from this list, please open an issue.

### GPL-2.0-or-later compliance

- The license texts are in `LICENSES/` and `cntlm-gss/LICENSE`; the full corresponding source is this repository. No binaries
  or container images are distributed.
- Modified files under `cntlm-gss/` carry a notice "Modified by Gregor Koporec" with the years, as GPLv2 section 2(a)
  requires, and `cntlm-gss/MODIFICATIONS.md` lists every change against Manish Kukreja's repository.
- The program comes with **no warranty**, as stated in the license.
- Files under the root (compose, scripts, tests, docs) are separate works under Apache-2.0 and are shipped next to, not
  linked into, the GPL code.

### What I changed

Against <https://github.com/maksteel/cntlm-gss-docker> (details and dates in `cntlm-gss/MODIFICATIONS.md`):

- `Dockerfile` rewritten: small Alpine image, Cntlm built with Kerberos, keytab creation and ticket renewal, a build option
  for HTTP package repositories that is **off** by default.
- New: `scripts/docker-entrypoint.sh` and `scripts/renew_ticket.sh` (inside `cntlm-gss/`), and `tools/{build,export,install}.sh`.
- `cntlm-0.92.3/Makefile` and `configure`: build the Kerberos objects when enabled, a default `all` target, and a message.
- `cntlm-0.92.3/README.md`, `.gitignore`, README: added or adapted.
- Repository move into this monorepo: example IP addresses in the upstream docs were replaced with example host names and
  documentation addresses, leftover patch backups (`*.orig`) and editor files were removed.
- Everything at the root is new: compose file, `update-proxy`, `./scripts/init`, config templates, tests, CI and the docs.

---

## Roadmap

Planned, in this order. Ideas and requests are welcome as issues or discussions.

1. **Move off the Alpine 3.22 pin.** Needs a fixed `krb5` in a newer Alpine release and a passing cold-ticket test
   (`tests/test_cntlm.sh --mode cold`) on that release. The end of life of Alpine 3.22 sets the deadline.
2. **Cntlm 0.94 (versat/cntlm 0.94.1) as an alternative build.** Developed on the side branch `test/versat-0.94.1`, which carries the
   cold-ticket crash test and a versat build. On Alpine 3.22 the versat build passed the same test (6 of 6 runs). It is **not** part of any
   release yet. It joins the next release after it is implemented in `cntlm-gss/`, tested against a real Kerberos setup, and its
   GPL and attribution notes are written.
3. **A CI check** that fails when the default `ALPINE_VERSION` moves past the tested release without a passing cold-ticket test.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). By taking part you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).

---

## Security

Please report vulnerabilities privately, see [SECURITY.md](SECURITY.md). Never put real credentials, host names or IP
addresses in issues or pull requests.

---

---

## Disclaimer and responsibility

This project is provided **"as is"**, without warranty of any kind, express or implied, as stated in the licenses
(Apache-2.0 sections 7 and 8; GPL-2.0 sections 11 and 12).

To the extent permitted by applicable law, the author and contributors are **not liable and not responsible** for the use of
this repository, its scripts, the container image or the documentation, or for any damage, data loss, credential
exposure, security breach, vulnerability, service disruption, policy violation or other issue that arises from them. This
includes issues in the third-party software it builds on (Cntlm, the Kerberos patch, Alpine Linux, Docker).

**You, the end user, are solely responsible** for how you use it: for reviewing the code before you run scripts with
`sudo` or give the container your password, for securing your systems, accounts and backups, for checking that running a
proxy gateway and storing credentials this way is permitted by your organisation's policies and by applicable law, and for
keeping the software and the base image up to date. Nothing here is legal, security or compliance advice.

## License

- Root files, `scripts/`, `tests/`, `compose.yml`, docs: **Apache-2.0**, see [LICENSE](LICENSE).
- `cntlm-gss/`: **GPL-2.0-or-later**, see [cntlm-gss/LICENSE](cntlm-gss/LICENSE) and `NOTICE`.
