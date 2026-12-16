"""Render mex-common seed files as LDIF for the slapd mock image.

Reads `persons.json`, `contact-points.json` and `organizational-units.json` (each
optional) from a directory. They must validate as lists of `SeedPerson`,
`SeedContactPoint` and `SeedOrganizationalUnit` from `mex.common.seed.models`.

LDAP-only attributes are derived from the seed items:

- `objectGUID`: the seed identifier if it is a UUID4, else a UUID4 derived from it
- `employeeID`: the seed identifier
- `sAMAccountName` and `uid`: ASCII family name plus the initial of the first given
  name, e.g. `ResolvedR`; for functional accounts the local part of the first email;
  a number is appended if that is taken, e.g. `MuellerM2`
- `userPassword`: lowercase ASCII family name plus `123`, e.g. `resolved123`

This module is copied into the `slapd` image, which runs Debian's system python, so it
MUST only use the standard library and stay compatible with Python 3.11.
"""

import argparse
import base64
import hashlib
import json
import logging
import re
import sys
import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

logger = logging.getLogger("mex.testing.ldif")

SeedItem = Mapping[str, Any]
Entry = tuple[str, dict[str, list[str]]]

SEED_FILE_NAMES = ("persons.json", "contact-points.json", "organizational-units.json")

# RFC 4514 characters that need escaping inside an attribute value of a DN
_DN_SPECIAL = re.compile(r'([,+"\\<>;=])')


def escape_dn_value(value: str) -> str:
    """Escape an attribute value for use inside a distinguished name."""
    escaped = _DN_SPECIAL.sub(r"\\\1", value)
    if escaped.startswith(("#", " ")):
        escaped = "\\" + escaped
    if escaped.endswith(" "):
        escaped = escaped[:-1] + "\\ "
    return escaped


def is_safe(value: str) -> bool:
    """Return whether a value can be written to LDIF without base64 encoding.

    That is RFC 2849's SAFE-STRING without `$`, because the image pipes the output
    through envsubst.
    """
    return (
        value.isascii()
        and value.isprintable()
        and value[0] not in " :<"
        and not value.endswith(" ")
        and "$" not in value
    )


def format_entry(dn: str, attributes: Mapping[str, Sequence[str]]) -> str:
    """Format an LDIF add record, base64 encoding values that are not safe."""
    pairs = [("dn", dn), *((n, v) for n, values in attributes.items() for v in values)]
    return "\n".join(
        f"{name}: {value}"
        if is_safe(value)
        else f"{name}:: {base64.b64encode(value.encode()).decode()}"
        for name, value in pairs
    )


def object_guid(identifier: str) -> str:
    """Return the identifier if it is a UUID4, otherwise derive a stable UUID4."""
    try:
        if uuid.UUID(identifier).version == 4:  # noqa: PLR2004
            return str(uuid.UUID(identifier))
    except ValueError:
        pass
    digest = hashlib.md5(identifier.encode(), usedforsecurity=False).digest()
    return str(uuid.UUID(bytes=digest, version=4))


def ascii_fold(value: str) -> str:
    """Reduce a name to ASCII letters and digits, e.g. `Felicitás` to `Felicitas`."""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(c for c in decomposed if c.isascii() and c.isalnum())


def build_entries(
    persons: Sequence[SeedItem],
    contact_points: Sequence[SeedItem],
    units: Sequence[SeedItem],
    domain: str,
) -> list[Entry]:
    """Build the LDAP entries for the seed items in an order `ldapadd` can load.

    Each entry is a distinguished name and its attributes, without empty values.
    """
    base = ",".join(f"dc={part}" for part in domain.split("."))
    unit_ids = {unit["identifier"] for unit in units}
    taken: set[str] = set()

    def claim(name: str, identifier: str) -> str:
        """Return the name, or the name with the lowest free number appended."""
        candidate, number = name, 1
        while candidate.casefold() in taken:
            number += 1
            candidate = f"{name}{number}"
        if candidate != name:
            logger.warning("%s of %s is taken, using %s", name, identifier, candidate)
        taken.add(candidate.casefold())
        return candidate

    records: list[Entry] = [
        (f"{rdn},{base}", {"objectClass": ["top", "organizationalUnit"], "ou": [ou]})
        for rdn, ou in [("OU=Funktion", "Funktion"), ("ou=Units", "Units")]
    ]
    members: dict[str, list[str]] = {}
    for person in persons:
        identifier = person["identifier"]
        family = (person.get("familyName") or person["fullName"])[0]
        given = person.get("givenName", [])
        folded = ascii_fold(family)
        initial = ascii_fold(given[0])[:1] if given else ""
        account = claim(f"{folded}{initial}", identifier)
        dn = f"uid={account},{base}"
        departments = []
        for unit_id in person.get("memberOf", []):
            if unit_id in unit_ids:
                departments.append(unit_id)
                members.setdefault(unit_id, []).append(dn)
            else:
                logger.warning("%s is member of unknown unit %s", identifier, unit_id)
        attributes = {
            "objectClass": ["top", "person", "inetOrgPerson", "customPerson"],
            "objectCategory": ["Person"],
            "cn": [" ".join([*given[:1], family])],
            "sn": [family],
            "givenName": given,
            "displayName": person["fullName"][:1],
            "employeeID": [identifier],
            "sAMAccountName": [account],
            "objectGUID": [object_guid(identifier)],
            "department": departments[:1],
            "departmentNumber": departments[1:2],
            "mail": person.get("email", []),
            "userPassword": [f"{(folded or account).lower()}123"],
            "uid": [account],
        }
        records.append((dn, {k: v for k, v in attributes.items() if v}))
    for contact_point in contact_points:
        identifier = contact_point["identifier"]
        local_part = contact_point["email"][0].partition("@")[0]
        account = claim(ascii_fold(local_part), identifier)
        attributes = {
            "objectClass": ["top", "person", "inetOrgPerson", "customPerson"],
            "objectCategory": ["Person"],
            "cn": [local_part],
            "sn": [local_part],
            "ou": ["Funktion"],
            "objectGUID": [object_guid(identifier)],
            "mail": contact_point["email"],
            "sAMAccountName": [account],
            "uid": [account],
        }
        records.append((f"uid={account},OU=Funktion,{base}", attributes))
    for unit in units:
        identifier = unit["identifier"]
        attributes = {
            "objectClass": ["top", "groupOfNames"],
            "cn": [identifier],
            "description": [unit["name"][0]["value"]],
            # `member` is required by groupOfNames, fall back to the base DN
            "member": members.get(identifier, [base]),
        }
        dn = f"cn={escape_dn_value(identifier)},ou=Units,{base}"
        records.append((dn, attributes))
    logger.info(
        "rendered %s persons, %s contact points and %s units",
        len(persons),
        len(contact_points),
        len(units),
    )
    return records


def render_entries(
    persons: Sequence[SeedItem],
    contact_points: Sequence[SeedItem],
    units: Sequence[SeedItem],
    domain: str,
) -> list[str]:
    """Render seed items as LDIF records in an order that `ldapadd` can load."""
    return [
        format_entry(dn, attributes)
        for dn, attributes in build_entries(persons, contact_points, units, domain)
    ]


def load_seed(
    seed_directory: Path,
) -> tuple[list[SeedItem], list[SeedItem], list[SeedItem]]:
    """Load the persons, contact points and units of a seed directory.

    Each file is optional and missing ones yield an empty list.
    """

    def load(name: str) -> list[SeedItem]:
        path = seed_directory / name
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []

    persons, contact_points, units = (load(name) for name in SEED_FILE_NAMES)
    return persons, contact_points, units


def render(seed_directory: Path, domain: str = "ldapmock.local") -> str:
    """Render the seed files in a directory as one LDIF document."""
    records = render_entries(*load_seed(seed_directory), domain)
    return "version: 1\n\n" + "\n\n".join(records) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    """Render a seed directory as LDIF to stdout."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("seed_directory", type=Path, help="directory of seed files")
    parser.add_argument("--domain", default="ldapmock.local", help="LDAP domain")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.stdout.write(render(args.seed_directory, args.domain))


if __name__ == "__main__":  # pragma: no cover
    main()
