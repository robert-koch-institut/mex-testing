# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

### Changes

- new template https://github.com/robert-koch-institut/mex-template/releases/tag/2.5.0
- new template https://github.com/robert-koch-institut/mex-template/releases/tag/2.4.0
- new template https://github.com/robert-koch-institut/mex-template/releases/tag/2.3.1
- build sql-testing-seed image with uv instead of pip

### Deprecated

### Removed

### Fixed

### Security

## [2.2.0] - 2026-12-17

### Added

- mock wikidata SPARQL endpoint, serving `?item` bindings per `wd:{QID}` asset file
- add wikidata region entity Q64 and SPARQL bindings for federated states (Q1221156)
- add wikidata country entity Q954, completing the extractors' country list

### Fixed

- wikidata mock flags missing entities with `"missing": true` (`formatversion=2`)

## [2.1.1] - 2026-12-17

### Added

- slapd image: `MEX_LDAP_TLS_DIR` (default `/etc/ldap/ssl`) sets the directory slapd
  reads `ldap.crt` and `ldap.key` from

### Fixed

- slapd image: a custom TLS keypair can now be used, e.g. under Apptainer; the base
  image overwrites `/etc/ldap/ssl` and runs `chown` on `/etc/ldap` at every start, so
  a keypair mounted there was replaced or failed to start with a read-only mount

## [2.1.0] - 2026-12-16

### Added

- pytest plugin `mex.testing.ldap` with LDAP fixtures built from the default slapd
  seed, so projects no longer keep copies of it: `ldap_seed_persons`,
  `ldap_seed_functional_accounts`, named persons such as `ldap_roland_resolved` and
  their extracted counterparts such as `roland_resolved`, and `mocked_ldap` and
  `mocked_backend_ldap`, which replace the ones in `mex.common.testing.mocked_ldap`
- `ldif.build_entries` and `ldif.load_seed`, which the plugin and `render` share
- add support for python 3.11

### Changes

- kvis seed: rename field value lists `STRING` and `BOOL` to `KreisFV` and `SexFV`
  to match the updated kvis mapping in mex-extractors
- the patched `mocked_ldap` connector filters like slapd: `*` requires the attribute,
  wildcards ignore case, results come in slapd's order and an offset past the end
  raises
- CI runs the `mocked_ldap` tests against the slapd service as well

## [2.0.0] - 2026-12-14

### Added

- mock wikidata `wbgetentities` endpoint, serving one asset file per entity
- add wikidata location entities Q183 and Q679041
- add support for python 3.12, 3.13 and 3.15
- include `assets` folder in the python distribution as `mex/testing/assets`
- publish `ghcr.io/robert-koch-institut/mex-testing/slapd`, a `thoteam/slapd-server-mock`
  image that populates itself on startup from `SeedPerson`, `SeedContactPoint` and
  `SeedOrganizationalUnit` files mounted at `/seed`, and add it to compose and CI
- add `ldif` command that renders a seed directory as LDIF
- bundle a default LDAP seed in `assets/slapd/` with five persons, four functional
  accounts and four units, adapted from the LDIF files in mex-backend and
  mex-extractors; switching to it means migrating these values:
  - `employeeID` is the seed identifier (was e.g. `42` or `abc`)
  - `uid`/`sAMAccountName` are derived, e.g. `MuellerM`, `ExampleE`, `contactc`
  - `userPassword` is `<lowercase ascii family name>123`, e.g. `example123`
  - `department`/`departmentNumber` hold unit identifiers, e.g. `fg99` (was `FG99`)
  - units are `groupOfNames` entries under `ou=Units`, which replace the backend's
    `Abteilung_21` and `Fachgebiet_99` groups

### Changes

- new template https://github.com/robert-koch-institut/mex-template/releases/tag/2.2.0
- upgrade mex-model to 5.3
- reduce bundeslaender in ifsg disease seed to 01, 02, 03
- move runtime-used imports out of `TYPE_CHECKING` blocks for python <3.14 compat
- update mex-common to 5.0.0
- move the SQL seeds from `seeds/` to `assets/mssql/`; the `sql-testing-seed` image now
  reads them from `/app/assets/mssql`

### Removed

- removed datscha-web testdata and mocked login endpoint
- removed static wikidata `api.php.json` asset

### Fixed

- fixed formatting of endnote drop asset

## [1.2.0] - 2026-12-04

### Added

- add endnote and voxco dummy data to assets

## [1.1.0] - 2026-11-12

### Changes

- new template https://github.com/robert-koch-institut/mex-template/releases/tag/2.1.0

### Removed

- disable unused redoc api documentation, swagger ui at `/docs` stays

### Fixed

- serve files with or without extension

### Security

- set security headers (CSP, HSTS, nosniff, referrer policy, frame options,
  cache control) on all responses

## [1.0.0] - 2026-10-16

### Added

- wikidata api mock serving the RKI organization (`Q679041`)
- http test server prefers `{name}@{query}.{ext}` files for requests with a query string,
  falling back to `{name}.{ext}` (`@` replaces `?` like `wget --restrict-file-names=windows`)
- http test server answers `HEAD` requests for mock directories, e.g. connector base urls
- confluence-vvt, igs, open-data and seq-repo mocks

### Changes

- move datscha_web mock item 46 to unit `C1`, so it isn't dropped by the `FG99` filter

### Fixed

- include `assets` in the container image, so the http test server can serve mocks

## [0.2.1] - 2026-09-09

### Changes

- swapped curl for a requests-based healthcheck of the testing service
- new template https://github.com/robert-koch-institut/mex-template/releases/tag/2.0.1

## [0.2.0] - 2026-08-18

### Added

- added mssql test server with seeding for kvis, ifsg and grippeweb

### Changes

- new template https://github.com/robert-koch-institut/mex-template/releases/tag/1.5.0

### Removed

- BREAKING: remove support for python 3.11, 3.12, and 3.13

## [0.1.1] - 2026-07-31

### Fixed

- set default port in settings to 8050 as per dockerfile

## [0.1.0] - 2026-07-30

### Added

- moved http-test-server from mex-backend, with shorter url path and `MEX_TESTING_` envs
- test data from mex-extractors

### Changes

- new template https://github.com/robert-koch-institut/mex-template/releases/tag/1.3.0
- updated template to https://github.com/robert-koch-institut/mex-template/commit/944944
