import json
import re
from typing import Annotated, Any, cast

from fastapi import APIRouter, Query

from mex.testing.settings import TestingSettings

router = APIRouter()

_WIKIDATA_QID_PATTERN = re.compile(r"Q[1-9][0-9]*")
_SPARQL_ENTITY_PATTERN = re.compile(r"\bwd:(Q[1-9][0-9]*)\b")
_WIKIDATA_ENTITY_URL = "http://www.wikidata.org/entity/{qid}"


def _load_entity(qid: str) -> dict[str, Any]:
    """Load one mocked entity, or return a wikidata-style `missing` marker.

    The marker follows `formatversion=2`, where wikidata flags absent entities with
    `"missing": true`, matching the format version clients request.
    """
    settings = TestingSettings.get()
    entity_file = (
        settings.http_server_test_data_directory / "wikidata" / "entities" / qid
    ).with_suffix(".json")
    # only well-formed QIDs may touch the file system, guarding against traversal
    if _WIKIDATA_QID_PATTERN.fullmatch(qid) and entity_file.is_file():
        return cast("dict[str, Any]", json.loads(entity_file.read_text("utf-8")))
    return {"id": qid, "missing": True}


@router.get("/wikidata/w/api.php", tags=["wikidata"])
def get_wikidata_entities(
    ids: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Mock the wikidata `wbgetentities` action, one asset file per entity.

    The `ids` parameter holds one or more `|`-separated QIDs, each served from
    `wikidata/entities/{QID}.json`. All other parameters are ignored.
    """
    if not ids:
        return {"entities": {}}
    return {"entities": {qid: _load_entity(qid) for qid in ids.split("|")}}


def _load_sparql_item_ids(qid: str) -> list[str]:
    """Load the item QIDs mocked for one entity referenced in a SPARQL query."""
    settings = TestingSettings.get()
    sparql_file = (
        settings.http_server_test_data_directory / "wikidata" / "sparql" / qid
    ).with_suffix(".json")
    if sparql_file.is_file():
        return cast("list[str]", json.loads(sparql_file.read_text("utf-8")))
    return []


@router.get("/wikidata/sparql", tags=["wikidata"])
def get_wikidata_sparql(
    query: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    """Mock the wikidata SPARQL endpoint, returning `?item` bindings.

    The query is not evaluated. Instead, every entity referenced as `wd:{QID}` in
    the query is looked up in `wikidata/sparql/{QID}.json`, a list of item QIDs.
    The union of those items is returned in SPARQL JSON results format.
    All other parameters are ignored.
    """
    item_ids: dict[str, None] = {}  # ordered set
    for qid in _SPARQL_ENTITY_PATTERN.findall(query or ""):
        item_ids.update(dict.fromkeys(_load_sparql_item_ids(qid)))
    return {
        "head": {"vars": ["item"]},
        "results": {
            "bindings": [
                {"item": {"type": "uri", "value": _WIKIDATA_ENTITY_URL.format(qid=qid)}}
                for qid in item_ids
            ]
        },
    }
