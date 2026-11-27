# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Gregor Koporec
ARG BASELINE_IMAGE=ghcr.io/8greg8/proxy-gateway:0.1.0
FROM ${BASELINE_IMAGE} AS baseline

FROM baseline
COPY cntlm-gss/certs/ /usr/local/share/ca-certificates/
RUN set -eu; \
    for cert in /usr/local/share/ca-certificates/*.crt; do \
        if [ -f "$cert" ]; then cat "$cert" >> /etc/ssl/certs/ca-certificates.crt; fi; \
    done; \
    apk add --no-cache build-base krb5-dev krb5-server krb5 python3 gdb shellcheck curl
COPY --from=baseline /cntlm/ /baseline/
COPY cntlm-gss/cntlm-0.92.3/ /candidate/
COPY tests/cntlm/ /tests/
RUN chmod +x /baseline/configure /candidate/configure && \
    cd /baseline && ./configure --enable-kerberos && \
    make FLAGS="-g -fno-omit-frame-pointer -fstack-usage" && \
    cd /candidate && ./configure --enable-kerberos && \
    make FLAGS="-g -fno-omit-frame-pointer -fstack-usage"
# versat/cntlm 0.94.1, unmodified, pinned by commit and checked by checksum.
# versat's main.c uses u_char without including <sys/types.h>, which musl needs; fixed by flags only.
ARG VERSAT_COMMIT=8612658b0bd1facae7dfe6362e35649eb19992f8
ARG VERSAT_SHA256=96fd84ffbc51ed912f0b766bd0ca36c92a2da57bc457e2216cd79e98e97c62c9
RUN set -eu; \
    curl -fsSL -o /tmp/versat.tgz "https://github.com/versat/cntlm/archive/${VERSAT_COMMIT}.tar.gz"; \
    echo "${VERSAT_SHA256}  /tmp/versat.tgz" | sha256sum -c -; \
    mkdir /versat; tar xzf /tmp/versat.tgz -C /versat --strip-components=1; rm /tmp/versat.tgz; \
    cd /versat; CFLAGS="-g -fno-omit-frame-pointer -fstack-usage -D_GNU_SOURCE -include sys/types.h" make; \
    grep -q "config_gss 1" config/config.h || { echo "versat built without GSS" >&2; exit 1; }
RUN for source in baseline candidate; do \
      cd /$source; \
      gcc -g -O0 -ftrivial-auto-var-init=pattern -ffunction-sections -fdata-sections \
        -include sys/socket.h -include netinet/in.h -include config/config.h \
        -I. /tests/test_gss.c kerberos.c utils.c -Wl,--gc-sections \
        -Wl,--wrap=gss_import_name -Wl,--wrap=gss_release_name \
        -Wl,--wrap=gss_display_status -Wl,--wrap=gss_init_sec_context \
        -Wl,--wrap=gss_release_buffer -Wl,--wrap=gss_delete_sec_context \
        -lgssapi_krb5 -o test_gss; \
    done
RUN cd /versat && gcc -g -O0 -DVERSAT -D_GNU_SOURCE -include sys/types.h -ftrivial-auto-var-init=pattern \
      -include sys/socket.h -include netinet/in.h -include config/config.h \
      -I. /tests/test_gss.c kerberos.c utils.c socket.c -Wl,--gc-sections \
      -Wl,--wrap=gss_import_name -Wl,--wrap=gss_release_name \
      -Wl,--wrap=gss_display_status -Wl,--wrap=gss_init_sec_context \
      -Wl,--wrap=gss_release_buffer -Wl,--wrap=gss_delete_sec_context \
      -lgssapi_krb5 -o test_gss
RUN gcc -shared -fPIC -O2 -o /tests/gethostbyname2_tls.so /tests/gethostbyname2_tls.c
ENTRYPOINT ["python3", "/tests/run.py"]
