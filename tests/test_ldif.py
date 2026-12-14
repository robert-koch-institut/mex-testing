import base64
import json
import uuid
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr, TypeAdapter

from mex.common.ldap.connector import LDAPConnector
from mex.common.ldap.transform import transform_ldap_person_to_extracted_person
from mex.common.models import ExtractedOrganizationalUnit
from mex.common.seed.models import (
    SeedContactPoint,
    SeedOrganizationalUnit,
    SeedPerson,
)
from mex.common.types import (
    MergedOrganizationIdentifier,
    MergedPrimarySourceIdentifier,
    Text,
)
from mex.testing.ldif import (
    escape_dn_value,
    format_entry,
    is_safe,
    main,
    object_guid,
    render,
    render_entries,
)
from mex.testing.settings import TestingSettings

SEED_DIRECTORY = Path(__file__).parent.parent / "assets" / "slapd"


def parse_ldif(ldif: str) -> dict[str, dict[str, list[str]]]:
    """Parse the LDIF records produced by `render` into a dict keyed by DN."""
    entries: dict[str, dict[str, list[str]]] = {}
    for record in ldif.split("\n\n"):
        attributes: dict[str, list[str]] = {}
        for line in record.splitlines():
            if line.startswith("version:"):
                continue
            if ":: " in line:
                name, _, encoded = line.partition(":: ")
                value = base64.b64decode(encoded).decode("utf-8")
            else:
                name, _, value = line.partition(": ")
            attributes.setdefault(name, []).append(value)
        if dn := attributes.pop("dn", None):
            entries[dn[0]] = attributes
    return entries


def render_parsed(
    persons: list[dict[str, Any]] | None = None,
    contact_points: list[dict[str, Any]] | None = None,
    units: list[dict[str, Any]] | None = None,
    domain: str = "ldapmock.local",
) -> dict[str, dict[str, list[str]]]:
    records = render_entries(persons or [], contact_points or [], units or [], domain)
    return parse_ldif("\n\n".join(records))


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("MaxM", "MaxM"),
        ("Doe, Jane", r"Doe\, Jane"),
        ("a+b=c", r"a\+b\=c"),
        ("#hash", r"\#hash"),
        (" padded ", r"\ padded\ "),
    ],
)
def test_escape_dn_value(value: str, expected: str) -> None:
    assert escape_dn_value(value) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("plain value", True),
        ("Felicitás", False),
        ("costs $5", False),
        ("${LDAP_BASEDN}", False),
        (" leading space", False),
        (":leading colon", False),
        ("<leading angle", False),
        ("trailing space ", False),
        ("line\nbreak", False),
    ],
)
def test_is_safe(value: str, expected: bool) -> None:  # noqa: FBT001
    assert is_safe(value) is expected


def test_format_entry() -> None:
    encoded = base64.b64encode("Felicitás".encode()).decode()
    assert format_entry("uid=x", {"sn": ["Felicitás"], "mail": ["a@b.c", "d@e.f"]}) == (
        f"dn: uid=x\nsn:: {encoded}\nmail: a@b.c\nmail: d@e.f"
    )


def test_object_guid() -> None:
    uuid4 = "00000000-0000-4000-8000-000000000001"
    assert object_guid(uuid4) == uuid4
    derived = object_guid("not-a-uuid")
    assert uuid.UUID(derived).version == 4
    assert derived == object_guid("not-a-uuid")
    assert derived != object_guid("other")
    # valid uuid but not version 4
    uuid1 = "a8098c1a-f86e-11da-bd1a-00112444be1e"
    assert uuid.UUID(object_guid(uuid1)).version == 4


def test_render_entries_persons(caplog: pytest.LogCaptureFixture) -> None:
    entries = render_parsed(
        persons=[
            {
                "identifier": "p1",
                "familyName": ["Doe"],
                "givenName": ["Jane"],
                "fullName": ["Doe, Jane"],
                "email": ["jane@example.com"],
                "memberOf": ["fg99", "unknown", "parent"],
            },
            {
                "identifier": "p2",
                "familyName": ["Guðrúnardóttir"],
                "givenName": ["Eiður"],
                "fullName": ["Eiður Guðrúnardóttir"],
                "email": ["a@b.c", "d@e.f"],
            },
            {"identifier": "p3", "fullName": ["Mononym"]},
        ],
        units=[
            {"identifier": "fg99", "name": [{"value": "FG 99"}]},
            {"identifier": "parent", "name": [{"value": "Parent"}]},
        ],
        domain="example.org",
    )

    jane = entries["uid=DoeJ,dc=example,dc=org"]
    assert jane["sn"] == ["Doe"]
    assert jane["givenName"] == ["Jane"]
    assert jane["cn"] == ["Jane Doe"]
    assert jane["displayName"] == ["Doe, Jane"]
    assert jane["employeeID"] == ["p1"]
    assert jane["sAMAccountName"] == jane["uid"] == ["DoeJ"]
    assert jane["userPassword"] == ["doe123"]
    assert jane["department"] == ["fg99"]
    assert jane["departmentNumber"] == ["parent"]
    assert jane["objectGUID"] == [object_guid("p1")]
    assert "p1 is member of unknown unit unknown" in caplog.text

    eidur = entries["uid=GurunardottirE,dc=example,dc=org"]
    assert eidur["sn"] == ["Guðrúnardóttir"]
    assert eidur["userPassword"] == ["gurunardottir123"]
    assert eidur["mail"] == ["a@b.c", "d@e.f"]
    assert "department" not in eidur

    mononym = entries["uid=Mononym,dc=example,dc=org"]
    assert mononym["sn"] == mononym["cn"] == ["Mononym"]
    assert "givenName" not in mononym
    assert "mail" not in mononym

    for unit in ("fg99", "parent"):
        assert entries[f"cn={unit},ou=Units,dc=example,dc=org"]["member"] == [
            "uid=DoeJ,dc=example,dc=org"
        ]


def test_render_entries_contact_point_and_empty_unit() -> None:
    entries = render_parsed(
        contact_points=[{"identifier": "c1", "email": ["help@example.com"]}],
        units=[{"identifier": "a,b", "name": [{"value": "Lonely Unit"}]}],
    )
    account = entries["uid=help,OU=Funktion,dc=ldapmock,dc=local"]
    assert account["ou"] == ["Funktion"]
    assert account["mail"] == ["help@example.com"]
    assert account["sn"] == account["cn"] == ["help"]
    assert account["sAMAccountName"] == ["help"]
    assert "userPassword" not in account
    unit = entries[r"cn=a\,b,ou=Units,dc=ldapmock,dc=local"]
    assert unit["member"] == ["dc=ldapmock,dc=local"]
    assert unit["description"] == ["Lonely Unit"]


def test_render_entries_numbers_taken_accounts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    entries = render_parsed(
        persons=[
            {"identifier": "p1", "familyName": ["Mueller"], "givenName": ["Max"], "fullName": ["Max Mueller"]},
            {"identifier": "p2", "familyName": ["Mueller"], "givenName": ["Moritz"], "fullName": ["Moritz Mueller"]},
            {"identifier": "p3", "familyName": ["Müller"], "givenName": ["Mia"], "fullName": ["Mia Müller"]},
        ],
        contact_points=[{"identifier": "c1", "email": ["MuellerM@example.com"]}],
    )  # fmt: skip
    assert entries["uid=MuellerM,dc=ldapmock,dc=local"]["employeeID"] == ["p1"]
    assert entries["uid=MuellerM2,dc=ldapmock,dc=local"]["employeeID"] == ["p2"]
    assert entries["uid=MullerM,dc=ldapmock,dc=local"]["employeeID"] == ["p3"]
    assert "uid=MuellerM3,OU=Funktion,dc=ldapmock,dc=local" in entries
    assert "MuellerM of p2 is taken, using MuellerM2" in caplog.text


def test_render_empty_directory(tmp_path: Path) -> None:
    ldif = render(tmp_path)
    assert ldif.startswith("version: 1\n\n")
    assert list(parse_ldif(ldif)) == [
        "OU=Funktion,dc=ldapmock,dc=local",
        "ou=Units,dc=ldapmock,dc=local",
    ]


def test_main(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "contact-points.json").write_text(
        json.dumps([{"identifier": "c", "email": ["x@y.z"]}]), encoding="utf-8"
    )
    main([str(tmp_path), "--domain", "example.org"])
    assert "uid=x,OU=Funktion,dc=example,dc=org" in parse_ldif(capsys.readouterr().out)


def load_seed(name: str) -> Any:  # noqa: ANN401
    return json.loads((SEED_DIRECTORY / name).read_text(encoding="utf-8"))


def test_default_seed_is_valid() -> None:
    persons = TypeAdapter(list[SeedPerson]).validate_python(load_seed("persons.json"))
    contact_points = TypeAdapter(list[SeedContactPoint]).validate_python(
        load_seed("contact-points.json")
    )
    units = TypeAdapter(list[SeedOrganizationalUnit]).validate_python(
        load_seed("organizational-units.json")
    )
    unit_ids = {u.identifier for u in units}
    all_ids = [
        *(p.identifier for p in persons),
        *(c.identifier for c in contact_points),
        *unit_ids,
    ]
    assert len(all_ids) == len(set(all_ids))
    assert {m for p in persons for m in p.memberOf} <= unit_ids
    assert {u.parentUnit for u in units if u.parentUnit} <= unit_ids


def test_default_seed_renders() -> None:
    entries = parse_ldif(render(SEED_DIRECTORY))
    people = [e for e in entries.values() if e.get("objectCategory") == ["Person"]]
    assert len(people) == 9
    eidur = entries["uid=ExampleE,dc=ldapmock,dc=local"]
    assert eidur["givenName"] == ["Eiður"]
    assert eidur["displayName"] == ["Eiður Example"]
    felicitas = entries["uid=FelicitasJ,dc=ldapmock,dc=local"]
    assert felicitas["sn"] == ["Felicitás"]
    assert felicitas["userPassword"] == ["felicitas123"]


@pytest.fixture
def ldap_connector(settings: TestingSettings) -> Generator[LDAPConnector, None, None]:
    settings.ldap_url = SecretStr(
        "ldap://cn=admin,dc=ldapmock,dc=local:adminpass@localhost:636"
    )
    settings.ldap_search_base = "dc=ldapmock,dc=local"
    settings.verify_session = False
    connector = LDAPConnector()
    yield connector
    connector.close()


@pytest.mark.integration
def test_slapd_serves_default_seed(ldap_connector: LDAPConnector) -> None:
    seed_persons = {p["identifier"]: p for p in load_seed("persons.json")}
    seed_contact_points = {c["identifier"]: c for c in load_seed("contact-points.json")}
    units = [
        ExtractedOrganizationalUnit(
            identifierInPrimarySource=u["identifier"].lower(),
            hadPrimarySource=MergedPrimarySourceIdentifier.generate(seed=1),
            name=[Text.model_validate(n) for n in u["name"]],
        )
        for u in load_seed("organizational-units.json")
    ]
    units_by_identifier = {u.identifierInPrimarySource: u for u in units}

    persons = ldap_connector.get_persons(limit=100)
    assert persons.total == len(seed_persons)
    for person in persons.items:
        seed = seed_persons[str(person.objectGUID)]
        assert person.mail == seed["email"]
        assert person.sn == seed["familyName"][0]
        assert person.givenName == seed["givenName"]
        assert person.displayName == seed["fullName"][0]
        extracted = transform_ldap_person_to_extracted_person(
            person,
            MergedPrimarySourceIdentifier.generate(seed=2),
            units_by_identifier,
            MergedOrganizationIdentifier.generate(seed=3),
        )
        assert extracted.memberOf == [
            units_by_identifier[m.lower()].stableTargetId for m in seed["memberOf"]
        ]

    accounts = ldap_connector.get_functional_accounts(limit=100)
    assert accounts.total == len(seed_contact_points)
    for account in accounts.items:
        assert account.mail == seed_contact_points[str(account.objectGUID)]["email"]
