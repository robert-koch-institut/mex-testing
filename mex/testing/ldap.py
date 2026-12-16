"""Pytest plugin with LDAP fixtures derived from the slapd seed.

The fixtures build mex-common LDAP models from the same seed files and with the same
rules as the `slapd` image (see `mex.testing.ldif`), so the in-memory actors always
match what the mock server serves. Load it in a `conftest.py` with:

    pytest_plugins = ("mex.common.testing.plugin", "mex.testing.ldap")

Do not load `mex.common.testing.mocked_ldap` next to it, because both define the same
fixture names.

The transformed fixtures, e.g. `roland_resolved`, request two fixtures that each
project defines itself: `mocked_units_by_identifier_in_primary_source` and
`extracted_organization_rki`.
"""

import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path
from typing import Final, TypeVar
from unittest.mock import MagicMock

import pytest

from mex.common.backend_api.connector import BackendApiConnector
from mex.common.ldap.connector import LDAPConnector
from mex.common.ldap.models import (
    AnyLDAPActor,
    LDAPActor,
    LDAPFunctionalAccount,
    LDAPPerson,
)
from mex.common.ldap.transform import (
    transform_ldap_functional_account_to_extracted_contact_point,
    transform_ldap_person_to_extracted_person,
)
from mex.common.models import (
    ExtractedContactPoint,
    ExtractedOrganization,
    ExtractedOrganizationalUnit,
    ExtractedPerson,
    PaginatedItemsContainer,
)
from mex.common.settings import BaseSettings
from mex.common.types import MergedPrimarySourceIdentifier
from mex.testing.ldif import build_entries, load_seed

DEFAULT_LDAP_DOMAIN: Final = "ldapmock.local"

# attributes the mex-common LDAP models hold as lists, all others are single values
_LIST_ATTRIBUTES: Final = frozenset({"givenName", "mail", "ou"})

# mapping from the `LDAPConnector` search kwargs to the LDAP attributes they filter on
_ATTRIBUTE_BY_KWARG: Final = {
    "display_name": "displayName",
    "employee_id": "employeeID",
    "given_name": "givenName",
    "mail": "mail",
    "object_guid": "objectGUID",
    "sam_account_name": "sAMAccountName",
    "surname": "sn",
}


def default_seed_directory() -> Path:
    """Return the directory of the default seed that the slapd image bundles.

    Installed packages carry it as `mex/testing/assets/slapd`, a source checkout
    keeps it in the repository's `assets/slapd`.
    """
    packaged = Path(__file__).parent / "assets" / "slapd"
    if packaged.is_dir():
        return packaged
    return Path(__file__).parents[2] / "assets" / "slapd"


def ldap_seed_actors(
    seed_directory: Path | None = None,
    domain: str = DEFAULT_LDAP_DOMAIN,
) -> list[AnyLDAPActor]:
    """Return the persons and functional accounts that slapd serves for a seed.

    The actors are in the order of the server, persons before functional accounts.
    Each call returns fresh copies, so tests may modify them.
    """
    seed_directory = seed_directory or default_seed_directory()
    return [
        actor.model_copy(deep=True)
        for actor in _load_actors(seed_directory.resolve(), domain)
    ]


@cache
def _load_actors(seed_directory: Path, domain: str) -> tuple[AnyLDAPActor, ...]:
    """Build the actors of a seed directory once per session."""
    entries = build_entries(*load_seed(seed_directory), domain)
    actors: list[AnyLDAPActor] = []
    for _, attributes in entries:
        if attributes.get("objectCategory") != ["Person"]:
            continue
        values = {
            name: value if name in _LIST_ATTRIBUTES else value[0]
            for name, value in attributes.items()
        }
        if attributes.get("ou") == ["Funktion"]:
            actors.append(LDAPFunctionalAccount.model_validate(values))
        else:
            actors.append(LDAPPerson.model_validate(values))
    return tuple(actors)


def _sanitize(value: str) -> str:
    """Sanitize a search value like the `LDAPConnector` does."""
    return LDAPConnector._sanitize(value)  # noqa: SLF001


def _attribute_matches(actor: LDAPActor, attribute: str, pattern: str) -> bool:
    """Check an attribute like an LDAP equality filter with `*` wildcards.

    As with LDAP, `*` alone only requires the attribute to be present and the
    comparison ignores case.
    """
    value = getattr(actor, attribute, None)
    if value is None:
        values = []
    elif isinstance(value, list):
        values = [str(v) for v in value if v]
    else:
        values = [str(value)]
    if pattern == "*":
        return bool(values)
    return any(fnmatchcase(v.lower(), pattern.lower()) for v in values)


ItemT = TypeVar("ItemT")
ActorT = TypeVar("ActorT", bound=LDAPActor)


def _paginate(
    matched: Sequence[ItemT], offset: int, limit: int
) -> PaginatedItemsContainer[ItemT]:
    """Return one page of items, raising like the `LDAPConnector` does."""
    if offset < 0 or limit < 0:
        msg = f"offset (value: {offset}) and limit (value:{limit}) must be >= 0"
        raise ValueError(msg)
    if matched and offset >= len(matched):
        msg = "offset exceeds the total number of elements"
        raise ValueError(msg)
    return PaginatedItemsContainer[ItemT](
        items=list(matched[offset : offset + limit]), total=len(matched)
    )


def _match_persons(actors: Iterable[ActorT], **kwargs: str) -> list[ActorT]:
    """Filter actors like `LDAPConnector.get_persons`."""
    filters = {_ATTRIBUTE_BY_KWARG[k]: _sanitize(v) for k, v in kwargs.items()}
    for attribute in _ATTRIBUTE_BY_KWARG.values():
        filters.setdefault(attribute, "*")
    return [
        actor
        for actor in actors
        if isinstance(actor, LDAPPerson)
        and all(_attribute_matches(actor, a, p) for a, p in filters.items())
    ]


def _match_functional_accounts(
    actors: Iterable[ActorT], mail: str = "*"
) -> list[ActorT]:
    """Filter actors like `LDAPConnector.get_functional_accounts`."""
    return [
        actor
        for actor in actors
        if isinstance(actor, LDAPFunctionalAccount)
        and _attribute_matches(actor, "mail", _sanitize(mail))
    ]


def _match_query(actors: Iterable[ActorT], query: str = "*") -> list[ActorT]:
    """Filter actors like `LDAPConnector.get_persons_or_functional_accounts`."""
    pattern = _sanitize(query)
    return [
        actor
        for actor in actors
        if (
            isinstance(actor, LDAPPerson)
            and _attribute_matches(actor, "sAMAccountName", "*")
            and _attribute_matches(actor, "employeeID", "*")
            and _attribute_matches(actor, "displayName", pattern)
        )
        or (
            isinstance(actor, LDAPFunctionalAccount)
            and _attribute_matches(actor, "mail", pattern)
        )
    ]


def ldap_mock_searcher(
    actors: Sequence[AnyLDAPActor],
    match: Callable[..., list[AnyLDAPActor]],
) -> Callable[..., PaginatedItemsContainer[AnyLDAPActor]]:
    """Create a mocked `LDAPConnector` search method over the given actors.

    Like slapd, it returns the matches in reverse order of the given actors.
    """

    def mock_search(
        _self: LDAPConnector,
        *,
        limit: int = 10,
        offset: int = 0,
        **kwargs: str,
    ) -> PaginatedItemsContainer[AnyLDAPActor]:
        return _paginate(match(actors[::-1], **kwargs), offset, limit)

    return mock_search


def backend_mock_searcher(
    pairs: Sequence[tuple[AnyLDAPActor, ExtractedPerson | ExtractedContactPoint]],
    match: Callable[..., list[AnyLDAPActor]],
) -> Callable[..., PaginatedItemsContainer[ExtractedPerson | ExtractedContactPoint]]:
    """Create a mocked `BackendApiConnector` search method over the given pairs.

    Filters the raw LDAP actors like the LDAP connector, in the same order, but
    returns the extracted items, like the backend's `/ldap/_search` endpoint.
    """
    extracted_by_actor = {id(actor): extracted for actor, extracted in pairs}

    def mock_search(
        _self: BackendApiConnector,
        *,
        limit: int = 10,
        offset: int = 0,
        **kwargs: str,
    ) -> PaginatedItemsContainer[ExtractedPerson | ExtractedContactPoint]:
        matched = match([actor for actor, _ in pairs][::-1], **kwargs)
        return _paginate(
            [extracted_by_actor[id(actor)] for actor in matched], offset, limit
        )

    return mock_search


@pytest.fixture
def ldap_seed_persons() -> list[LDAPPerson]:
    """Return the LDAP persons of the default seed."""
    return [a for a in ldap_seed_actors() if isinstance(a, LDAPPerson)]


@pytest.fixture
def ldap_seed_functional_accounts() -> list[LDAPFunctionalAccount]:
    """Return the LDAP functional accounts of the default seed."""
    return [a for a in ldap_seed_actors() if isinstance(a, LDAPFunctionalAccount)]


def _seed_actor(sam_account_name: str) -> AnyLDAPActor:
    """Return the actor of the default seed with the given account name."""
    return next(
        actor
        for actor in ldap_seed_actors()
        if actor.sAMAccountName == sam_account_name
    )


def _seed_person(sam_account_name: str) -> LDAPPerson:
    actor = _seed_actor(sam_account_name)
    assert isinstance(actor, LDAPPerson)  # noqa: S101
    return actor


@pytest.fixture
def ldap_roland_resolved() -> LDAPPerson:
    """Return the LDAP person Roland Resolved, member of two units."""
    return _seed_person("ResolvedR")


@pytest.fixture
def ldap_juturna_felicitas() -> LDAPPerson:
    """Return the LDAP person Juturna Felicitás, with non-ASCII names."""
    return _seed_person("FelicitasJ")


@pytest.fixture
def ldap_frieda_fictitious() -> LDAPPerson:
    """Return the LDAP person Frieda Fictitious, with a title in her name."""
    return _seed_person("FictitiousF")


@pytest.fixture
def ldap_maxi_mueller() -> LDAPPerson:
    """Return the LDAP person Maxi Mueller, member of the group `Abteilung_21`."""
    return _seed_person("MuellerM")


@pytest.fixture
def ldap_eidur_example() -> LDAPPerson:
    """Return the LDAP person Eiður Example, member of the group `Fachgebiet_99`."""
    return _seed_person("ExampleE")


@pytest.fixture
def ldap_contact_point() -> LDAPFunctionalAccount:
    """Return the LDAP functional account `contactc@rki.de`."""
    actor = _seed_actor("contactc")
    assert isinstance(actor, LDAPFunctionalAccount)  # noqa: S101
    return actor


@pytest.fixture
def transform_ldap_actor(
    mocked_units_by_identifier_in_primary_source: Mapping[
        str, ExtractedOrganizationalUnit
    ],
    extracted_organization_rki: ExtractedOrganization,
    extracted_primary_source_ids: Mapping[str, MergedPrimarySourceIdentifier],
) -> Callable[[AnyLDAPActor], ExtractedPerson | ExtractedContactPoint]:
    """Return a function that transforms an LDAP actor into an extracted item."""

    def transform(actor: AnyLDAPActor) -> ExtractedPerson | ExtractedContactPoint:
        if isinstance(actor, LDAPPerson):
            return transform_ldap_person_to_extracted_person(
                actor,
                extracted_primary_source_ids["ldap"],
                dict(mocked_units_by_identifier_in_primary_source),
                extracted_organization_rki.stableTargetId,
            )
        return transform_ldap_functional_account_to_extracted_contact_point(
            actor, extracted_primary_source_ids["ldap"]
        )

    return transform


def _transformed_person(
    transform: Callable[[AnyLDAPActor], ExtractedPerson | ExtractedContactPoint],
    actor: LDAPPerson,
) -> ExtractedPerson:
    extracted = transform(actor)
    assert isinstance(extracted, ExtractedPerson)  # noqa: S101
    return extracted


@pytest.fixture
def roland_resolved(
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
    ldap_roland_resolved: LDAPPerson,
) -> ExtractedPerson:
    """Return the extracted person Roland Resolved."""
    return _transformed_person(transform_ldap_actor, ldap_roland_resolved)


@pytest.fixture
def juturna_felicitas(
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
    ldap_juturna_felicitas: LDAPPerson,
) -> ExtractedPerson:
    """Return the extracted person Juturna Felicitás."""
    return _transformed_person(transform_ldap_actor, ldap_juturna_felicitas)


@pytest.fixture
def frieda_fictitious(
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
    ldap_frieda_fictitious: LDAPPerson,
) -> ExtractedPerson:
    """Return the extracted person Frieda Fictitious."""
    return _transformed_person(transform_ldap_actor, ldap_frieda_fictitious)


@pytest.fixture
def maxi_mueller(
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
    ldap_maxi_mueller: LDAPPerson,
) -> ExtractedPerson:
    """Return the extracted person Maxi Mueller."""
    return _transformed_person(transform_ldap_actor, ldap_maxi_mueller)


@pytest.fixture
def eidur_example(
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
    ldap_eidur_example: LDAPPerson,
) -> ExtractedPerson:
    """Return the extracted person Eiður Example."""
    return _transformed_person(transform_ldap_actor, ldap_eidur_example)


@pytest.fixture
def contact_point(
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
    ldap_contact_point: LDAPFunctionalAccount,
) -> ExtractedContactPoint:
    """Return the extracted contact point `contactc@rki.de`."""
    extracted = transform_ldap_actor(ldap_contact_point)
    assert isinstance(extracted, ExtractedContactPoint)  # noqa: S101
    return extracted


@pytest.fixture
def mocked_backend_ldap(
    monkeypatch: pytest.MonkeyPatch,
    transform_ldap_actor: Callable[..., ExtractedPerson | ExtractedContactPoint],
) -> None:
    """Mock the LDAP lookups of `BackendApiConnector` with the default seed.

    Patches `get_persons` and `get_functional_accounts` to search the seed actors,
    returning extracted items like the backend does. `get_person` and
    `get_functional_account` stay unpatched and call through to the patched methods.
    """
    pairs = [(actor, transform_ldap_actor(actor)) for actor in ldap_seed_actors()]
    monkeypatch.setattr(
        BackendApiConnector,
        "__init__",
        lambda self: setattr(self, "session", MagicMock()),
    )
    monkeypatch.setattr(
        BackendApiConnector,
        "get_persons",
        backend_mock_searcher(pairs, _match_persons),
    )
    monkeypatch.setattr(
        BackendApiConnector,
        "get_functional_accounts",
        backend_mock_searcher(pairs, _match_functional_accounts),
    )


@pytest.fixture(params=["ldap_patched_connector", "ldap_mock_server"])
def mocked_ldap(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run each test against a patched connector and against the mock server.

    The patched connector searches the default seed in memory. The mock server
    variant runs only if `MEX_LDAP_SEARCH_BASE` is set, e.g. against the slapd image
    from `compose.yaml`, and skips TLS verification for its self-signed certificate.
    """
    if request.param == "ldap_patched_connector":
        actors = ldap_seed_actors()
        monkeypatch.setattr(
            LDAPConnector,
            "__init__",
            lambda self: setattr(self, "_connection", MagicMock()),
        )
        for method, match in (
            ("get_persons", _match_persons),
            ("get_functional_accounts", _match_functional_accounts),
            ("get_persons_or_functional_accounts", _match_query),
        ):
            monkeypatch.setattr(
                LDAPConnector, method, ldap_mock_searcher(actors, match)
            )
    elif "MEX_LDAP_SEARCH_BASE" not in os.environ:
        pytest.skip("LDAP mock server not configured")
    else:
        monkeypatch.setattr(BaseSettings.get(), "verify_session", False)
