# MEx testing

Assets, tools and services for mocking and testing MEx packages.

[![cookiecutter](https://github.com/robert-koch-institut/mex-testing/actions/workflows/cookiecutter.yml/badge.svg)](https://github.com/robert-koch-institut/mex-template)
[![cve-scan](https://github.com/robert-koch-institut/mex-testing/actions/workflows/cve-scan.yml/badge.svg)](https://github.com/robert-koch-institut/mex-testing/actions/workflows/cve-scan.yml)
[![documentation](https://github.com/robert-koch-institut/mex-testing/actions/workflows/documentation.yml/badge.svg)](https://robert-koch-institut.github.io/mex-testing)
[![linting](https://github.com/robert-koch-institut/mex-testing/actions/workflows/linting.yml/badge.svg)](https://github.com/robert-koch-institut/mex-testing/actions/workflows/linting.yml)
[![opencode](https://github.com/robert-koch-institut/mex-testing/actions/workflows/opencode.yml/badge.svg)](https://gitlab.opencode.de/robert-koch-institut/mex/mex-testing)
[![testing](https://github.com/robert-koch-institut/mex-testing/actions/workflows/testing.yml/badge.svg)](https://github.com/robert-koch-institut/mex-testing/actions/workflows/testing.yml)

## Project

The Metadata Exchange (MEx) project is committed to improve the retrieval of RKI
research data and projects. How? By focusing on metadata: instead of providing the
actual research data directly, the MEx metadata catalog captures descriptive information
about research data and activities. On this basis, we want to make the data FAIR[^1] so
that it can be shared with others.

Via MEx, metadata will be made findable, accessible and shareable, as well as available
for further research. The goal is to get an overview of what research data is available,
understand its context, and know what needs to be considered for subsequent use.

RKI cooperated with D4L data4life gGmbH for a pilot phase where the vision of a
FAIR metadata catalog was explored and concepts and prototypes were developed.
The partnership has ended with the successful conclusion of the pilot phase.

After an internal launch, the metadata will also be made publicly available and thus be
available to external researchers as well as the interested (professional) public to
find research data from the RKI.

For further details, please consult our
[project page](https://www.rki.de/DE/Aktuelles/Publikationen/Forschungsdaten/MEx/metadata-exchange-plattform-mex-node.html).

[^1]: FAIR is referencing the so-called
[FAIR data principles](https://www.go-fair.org/fair-principles/) – guidelines to make
data Findable, Accessible, Interoperable and Reusable.

**Contact** \
For more information, please feel free to email us at [mex@rki.de](mailto:mex@rki.de).

### Publisher

**Robert Koch-Institut** \
Nordufer 20 \
13353 Berlin \
Germany

## Package

This package provides utilities, test data, and mock services for the MEx ecosystem
(mex-common, mex-backend, mex-editor, and related services). It helps with running
services without access to internal infrastructure as well as with implementing and
running integration tests.

## License

This package is licensed under the [MIT license](/LICENSE). All other software
components of the MEx project are open-sourced under the same license as well.

## Development

### Installation

- install python on your system
- on unix, run `make install`
- on windows, run `.\mex.bat install`

### Linting and testing

- run all linters with `make lint` or `.\mex.bat lint`
- run unit and integration tests with `make test` or `.\mex.bat test`
- run just the unit tests with `make unit` or `.\mex.bat unit`

### Updating dependencies

- update boilerplate files with `cruft update`
- update global requirements in `requirements.txt` manually
- update git hooks with `pre-commit autoupdate`
- update package dependencies using `uv sync --upgrade`
- update github actions in `.github/workflows/*.yml` manually

### Creating release

- run `mex release RULE` to release a new version where RULE determines which part of
  the version to update and is one of `major`, `minor`, `patch`.

### Container workflow

- build image with `make image`
- run directly using docker `make run`
- start with docker compose `make start`

### slapd image

`ghcr.io/robert-koch-institut/mex-testing/slapd` is an LDAP mock based on
`thoteam/slapd-server-mock`. On first start it renders the seed files in `/seed` (or
`MEX_LDAP_SEED_DIR`) to LDIF and loads them. Each file is optional:

- `persons.json`: list of `mex.common.seed.models.SeedPerson`, served as LDAP persons;
  `memberOf` becomes `department` and `departmentNumber`
- `contact-points.json`: list of `SeedContactPoint`, served as functional accounts
  under `OU=Funktion`
- `organizational-units.json`: list of `SeedOrganizationalUnit` (organigram format),
  served as `groupOfNames` under `ou=Units` with the member persons
- `config.ldif.TEMPLATE`: replaces the bundled server config

The bundled default seed lives in `assets/slapd/`. Mount your own directory over `/seed`
to replace it and run `uv run ldif <directory>` to preview the generated LDIF.

The LDAP-only attributes are derived from the seed items:

- `objectGUID` and `employeeID`: the seed `identifier` (`objectGUID` is derived from it
  if it is not a UUID4)
- `uid` and `sAMAccountName`: ASCII family name plus the first given name's initial,
  e.g. `ExampleE` for Eiður Example; for functional accounts the local part of the
  email; a number is appended if the name is taken, e.g. `MuellerM2`
- `userPassword`: lowercase ASCII family name plus `123`, e.g. `example123`

`LDAP_DOMAIN` (default `ldapmock.local`) and `LDAP_SECRET` (default `adminpass`) work as
in the base image, so the admin bind is `cn=admin,dc=ldapmock,dc=local:adminpass`.

`MEX_LDAP_TLS_DIR` (default `/etc/ldap/ssl`) is the directory slapd reads `ldap.crt` and
`ldap.key` from. The base image overwrites `/etc/ldap/ssl` with a self-signed pair and
runs `chown` on `/etc/ldap` at every start, so mount your own keypair somewhere else,
e.g. `--bind certs:/mex/ssl:ro --env MEX_LDAP_TLS_DIR=/mex/ssl` under Apptainer.

### LDAP pytest plugin

`mex.testing.ldap` provides LDAP fixtures that are built from the bundled seed with
the same rules as the slapd image, so they always match what the mock server serves.
Add `mex-testing` as a dev dependency and load the plugin in your `conftest.py`
instead of `mex.common.testing.mocked_ldap`:

```python
pytest_plugins = ("mex.common.testing.plugin", "mex.testing.ldap")
```

- `ldap_seed_persons`, `ldap_seed_functional_accounts` and named actors such as
  `ldap_roland_resolved`, `ldap_maxi_mueller` or `ldap_contact_point`
- extracted counterparts such as `roland_resolved` and `contact_point`; these need
  the project fixtures `mocked_units_by_identifier_in_primary_source` and
  `extracted_organization_rki`
- `mocked_ldap` runs each test against a patched `LDAPConnector` and, if
  `MEX_LDAP_SEARCH_BASE` is set, against the slapd service
- `mocked_backend_ldap` patches the LDAP lookups of `BackendApiConnector`

`ldap_seed_actors(directory)` builds the actors for a custom seed directory.

### Container verification

Images released to GHCR are signed using [cosign](https://github.com/sigstore/cosign).

To verify an image manually:
`cosign verify --certificate-identity-regexp "https://github.com/robert-koch-institut/mex-testing/.github/workflows/release.yml@refs/heads/main" --certificate-oidc-issuer "https://token.actions.githubusercontent.com" ghcr.io/robert-koch-institut/mex-testing:<tag>`

### Python release verification

Python release artifacts (source distributions and wheels) published to GitHub Releases are signed keyless using [sigstore](https://github.com/sigstore/sigstore-python).

To verify a release artifact manually, download the artifact (e.g. `mex_testing-<tag>-py3-none-any.whl`) and its Sigstore bundle (`mex_testing-<tag>-py3-none-any.whl.sigstore.json`), then run either:

**Using `sigstore`**:
```bash
sigstore verify identity \
  --bundle <path-to-bundle> \
  --cert-identity "https://github.com/robert-koch-institut/mex-testing/.github/workflows/release.yml@refs/heads/main" \
  --cert-oidc-issuer "https://token.actions.githubusercontent.com" \
  <path-to-artifact>
```

**Using `cosign`**:
```bash
cosign verify-blob \
  --bundle <path-to-bundle> \
  --certificate-identity "https://github.com/robert-koch-institut/mex-testing/.github/workflows/release.yml@refs/heads/main" \
  --certificate-oidc-issuer "https://token.actions.githubusercontent.com" \
  <path-to-artifact>
```

## Commands

- run `uv run {command} --help` to print instructions
- run `uv run {command} --debug` for interactive debugging

### ldif

- `ldif` renders a directory of mex-common seed files as LDIF

### testing

- `testing` starts the testing service
