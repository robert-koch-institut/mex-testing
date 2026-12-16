from pathlib import Path

import pytest

from mex.common.backend_api.connector import BackendApiConnector
from mex.common.exceptions import EmptySearchResultError, FoundMoreThanOneError
from mex.common.ldap.connector import LDAPConnector
from mex.common.ldap.models import LDAPFunctionalAccount, LDAPPerson
from mex.common.models import (
    ExtractedContactPoint,
    ExtractedOrganization,
    ExtractedOrganizationalUnit,
    ExtractedPerson,
)
from mex.common.types import MergedPrimarySourceIdentifier, Text
from mex.testing.ldap import default_seed_directory, ldap_seed_actors
from mex.testing.ldif import build_entries, load_seed

SEED_DIRECTORY = Path(__file__).parent.parent / "assets" / "slapd"
PERSON_ACCOUNTS = ["ResolvedR", "FelicitasJ", "FictitiousF", "MuellerM", "ExampleE"]
FUNCTIONAL_ACCOUNTS = ["contactc", "opendata", "help", "info"]


@pytest.fixture
def mocked_units_by_identifier_in_primary_source() -> dict[
    str, ExtractedOrganizationalUnit
]:
    _, _, units = load_seed(SEED_DIRECTORY)
    return {
        unit["identifier"].lower(): ExtractedOrganizationalUnit(
            identifierInPrimarySource=unit["identifier"].lower(),
            hadPrimarySource=MergedPrimarySourceIdentifier.generate(seed=1),
            name=[Text.model_validate(name) for name in unit["name"]],
        )
        for unit in units
    }


@pytest.fixture
def extracted_primary_source_ids() -> dict[str, MergedPrimarySourceIdentifier]:
    # mex-testing has no primary sources asset, consumers get these from mex-common
    return {"ldap": MergedPrimarySourceIdentifier.generate(seed=3)}


@pytest.fixture
def extracted_organization_rki() -> ExtractedOrganization:
    return ExtractedOrganization(
        identifierInPrimarySource="rki",
        hadPrimarySource=MergedPrimarySourceIdentifier.generate(seed=2),
        officialName=[Text(value="Robert Koch-Institut")],
    )


def test_default_seed_directory() -> None:
    assert default_seed_directory().resolve() == SEED_DIRECTORY.resolve()


def test_ldap_seed_actors_match_ldif_entries() -> None:
    entries = dict(build_entries(*load_seed(SEED_DIRECTORY), "ldapmock.local"))
    actors = ldap_seed_actors()

    assert [a.sAMAccountName for a in actors] == PERSON_ACCOUNTS + FUNCTIONAL_ACCOUNTS
    for actor in actors:
        entry = entries[
            f"uid={actor.sAMAccountName},OU=Funktion,dc=ldapmock,dc=local"
            if isinstance(actor, LDAPFunctionalAccount)
            else f"uid={actor.sAMAccountName},dc=ldapmock,dc=local"
        ]
        assert str(actor.objectGUID) == entry["objectGUID"][0]
        assert actor.mail == entry["mail"]
        if isinstance(actor, LDAPPerson):
            assert actor.employeeID == entry["employeeID"][0]
            assert actor.sn == entry["sn"][0]
            assert actor.givenName == entry["givenName"]
            assert actor.displayName == entry["displayName"][0]
            assert actor.department == entry["department"][0]
            assert actor.departmentNumber == entry.get("departmentNumber", [None])[0]


def test_ldap_seed_actors_returns_copies() -> None:
    first = ldap_seed_actors()
    first[0].mail.append("changed@example.com")
    assert "changed@example.com" not in ldap_seed_actors()[0].mail


def test_ldap_seed_actors_with_custom_seed(tmp_path: Path) -> None:
    (tmp_path / "persons.json").write_text(
        '[{"identifier": "p1", "familyName": ["Doe"], "givenName": ["Jane"],'
        ' "fullName": ["Doe, Jane"], "email": ["doej@example.com"]}]',
        encoding="utf-8",
    )
    (actor,) = ldap_seed_actors(tmp_path, "example.org")
    assert isinstance(actor, LDAPPerson)
    assert actor.sAMAccountName == "DoeJ"
    assert actor.employeeID == "p1"


def test_named_fixtures(  # noqa: PLR0913, PLR0917
    ldap_roland_resolved: LDAPPerson,
    ldap_juturna_felicitas: LDAPPerson,
    ldap_frieda_fictitious: LDAPPerson,
    ldap_maxi_mueller: LDAPPerson,
    ldap_eidur_example: LDAPPerson,
    ldap_contact_point: LDAPFunctionalAccount,
    ldap_seed_persons: list[LDAPPerson],
    ldap_seed_functional_accounts: list[LDAPFunctionalAccount],
) -> None:
    assert [
        ldap_roland_resolved.sAMAccountName,
        ldap_juturna_felicitas.sAMAccountName,
        ldap_frieda_fictitious.sAMAccountName,
        ldap_maxi_mueller.sAMAccountName,
        ldap_eidur_example.sAMAccountName,
    ] == [p.sAMAccountName for p in ldap_seed_persons]
    assert ldap_contact_point.mail == ["contactc@rki.de"]
    assert [a.sAMAccountName for a in ldap_seed_functional_accounts] == (
        FUNCTIONAL_ACCOUNTS
    )


def test_transformed_fixtures(  # noqa: PLR0913, PLR0917
    roland_resolved: ExtractedPerson,
    juturna_felicitas: ExtractedPerson,
    frieda_fictitious: ExtractedPerson,
    maxi_mueller: ExtractedPerson,
    eidur_example: ExtractedPerson,
    contact_point: ExtractedContactPoint,
    mocked_units_by_identifier_in_primary_source: dict[
        str, ExtractedOrganizationalUnit
    ],
) -> None:
    units = mocked_units_by_identifier_in_primary_source
    assert roland_resolved.memberOf == [
        units["parent-unit"].stableTargetId,
        units["fg99"].stableTargetId,
    ]
    assert juturna_felicitas.familyName == ["Felicitás"]
    assert frieda_fictitious.fullName == ["Fictitious, Frieda, Dr."]
    assert maxi_mueller.memberOf == [
        units["fg99"].stableTargetId,
        units["abteilung_21"].stableTargetId,
    ]
    assert eidur_example.givenName == ["Eiður"]
    assert contact_point.email == ["contactc@rki.de"]


@pytest.mark.usefixtures("mocked_ldap")
def test_mocked_ldap_get_persons() -> None:
    connector = LDAPConnector.get()

    # slapd returns the entries in reverse order of the seed
    everyone = connector.get_persons(limit=100)
    assert [p.sAMAccountName for p in everyone.items] == PERSON_ACCOUNTS[::-1]

    muellers = connector.get_persons(surname="mueller")
    assert [p.sAMAccountName for p in muellers.items] == ["MuellerM"]

    wildcard = connector.get_persons(display_name="F*")
    assert [p.sAMAccountName for p in wildcard.items] == ["FictitiousF", "FelicitasJ"]

    by_mail = connector.get_persons(mail="*e@rki.de")
    assert [p.sAMAccountName for p in by_mail.items] == ["ExampleE"]

    page = connector.get_persons(offset=1, limit=2)
    assert page.total == len(PERSON_ACCOUNTS)
    assert page.items == everyone.items[1:3]

    with pytest.raises(ValueError, match="offset exceeds"):
        connector.get_persons(offset=len(PERSON_ACCOUNTS))

    assert connector.get_persons(surname="nobody").total == 0


@pytest.mark.usefixtures("mocked_ldap")
def test_mocked_ldap_get_person() -> None:
    connector = LDAPConnector.get()

    person = connector.get_person(employee_id="00000000-0000-4000-8000-000000000003")
    assert person.sAMAccountName == "FictitiousF"

    with pytest.raises(EmptySearchResultError):
        connector.get_person(surname="nobody")

    with pytest.raises(FoundMoreThanOneError):
        connector.get_person()


@pytest.mark.usefixtures("mocked_ldap")
def test_mocked_ldap_get_functional_accounts() -> None:
    connector = LDAPConnector.get()

    everyone = connector.get_functional_accounts(limit=100)
    assert [a.sAMAccountName for a in everyone.items] == FUNCTIONAL_ACCOUNTS[::-1]

    help_account = connector.get_functional_account(mail="HELP@account.test")
    assert help_account.mail == ["help@account.test"]

    assert connector.get_functional_accounts(mail="nobody@rki.de").total == 0


@pytest.mark.usefixtures("mocked_ldap")
def test_mocked_ldap_get_persons_or_functional_accounts() -> None:
    connector = LDAPConnector.get()

    everyone = connector.get_persons_or_functional_accounts(limit=100)
    assert [a.sAMAccountName for a in everyone.items] == (
        PERSON_ACCOUNTS + FUNCTIONAL_ACCOUNTS
    )[::-1]

    frieda = connector.get_persons_or_functional_accounts(
        query="Fictitious, Frieda, Dr."
    )
    assert [a.sAMAccountName for a in frieda.items] == ["FictitiousF"]

    contact = connector.get_persons_or_functional_accounts(query="contactc@rki.de")
    assert [a.sAMAccountName for a in contact.items] == ["contactc"]


@pytest.mark.usefixtures("mocked_backend_ldap")
def test_mocked_backend_ldap(
    frieda_fictitious: ExtractedPerson, contact_point: ExtractedContactPoint
) -> None:
    connector = BackendApiConnector.get()

    assert connector.get_persons(limit=100).total == len(PERSON_ACCOUNTS)
    assert (
        connector.get_person(employee_id="00000000-0000-4000-8000-000000000003")
        == frieda_fictitious
    )
    assert connector.get_functional_account(mail="contactc@rki.de") == contact_point
    with pytest.raises(EmptySearchResultError):
        connector.get_person(surname="nobody")
