# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183

FROM thoteam/slapd-server-mock@sha256:f1f976cab47facefc1128d7ebd6b26e20c725fbb990b07e40e79801ec8b77b1f

LABEL org.opencontainers.image.authors="mex@rki.de"
LABEL org.opencontainers.image.description="LDAP mock server that populates itself from MEx seed files on startup."
LABEL org.opencontainers.image.licenses="MIT"
LABEL org.opencontainers.image.url="https://github.com/robert-koch-institut/mex-testing"
LABEL org.opencontainers.image.vendor="robert-koch-institut"

ENV MEX_LDAP_SEED_DIR=/seed

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 \
    && rm -rf /var/lib/apt/lists/*

COPY mex/testing/ldif.py /opt/mex/ldif.py
COPY assets/slapd/config.ldif.TEMPLATE /opt/mex/config.ldif.TEMPLATE
COPY assets/slapd/ /seed/
COPY slapd-entrypoint.sh /opt/mex/entrypoint.sh

EXPOSE 389 636

ENTRYPOINT [ "/bin/bash", "/opt/mex/entrypoint.sh" ]
