#!/bin/bash
# Render the mex-common seed files into a bootstrap directory, then hand over to
# the base image's /run.sh, which loads it on first start.
set -euo pipefail

SEED_DIR="${MEX_LDAP_SEED_DIR:-/seed}"
BOOTSTRAP_DIR=/tmp/bootstrap
export MEX_LDAP_TLS_DIR="${MEX_LDAP_TLS_DIR:-/etc/ldap/ssl}"
mkdir -p "${BOOTSTRAP_DIR}"

if [ -f "${SEED_DIR}/config.ldif.TEMPLATE" ]; then
    cp "${SEED_DIR}/config.ldif.TEMPLATE" "${BOOTSTRAP_DIR}/config.ldif.TEMPLATE"
else
    cp /opt/mex/config.ldif.TEMPLATE "${BOOTSTRAP_DIR}/config.ldif.TEMPLATE"
fi

python3 /opt/mex/ldif.py "${SEED_DIR}" --domain "${LDAP_DOMAIN:-ldapmock.local}" \
    > "${BOOTSTRAP_DIR}/data.ldif.TEMPLATE"

export BOOTSTRAP_DIR
exec /bin/bash /run.sh
