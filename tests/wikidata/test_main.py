from fastapi.testclient import TestClient
from starlette import status


def test_get_wikidata_entities_single(client: TestClient) -> None:
    response = client.get(
        "/v0/wikidata/w/api.php",
        params={"action": "wbgetentities", "format": "json", "ids": "Q42"},
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    assert response.json() == {
        "entities": {
            "Q42": {
                "id": "Q42",
                "labels": {"en": {"language": "en", "value": "Robert Koch"}},
            }
        }
    }


def test_get_wikidata_entities_batch_with_missing(client: TestClient) -> None:
    response = client.get("/v0/wikidata/w/api.php", params={"ids": "Q42|Q1|../Q42"})
    assert response.status_code == status.HTTP_200_OK, response.text
    entities = response.json()["entities"]
    assert list(entities) == ["Q42", "Q1", "../Q42"]
    assert entities["Q1"] == {"id": "Q1", "missing": True}
    assert entities["../Q42"] == {"id": "../Q42", "missing": True}


def test_get_wikidata_entities_without_ids(client: TestClient) -> None:
    response = client.get(
        "/v0/wikidata/w/api.php", params={"action": "wbgetentities", "format": "json"}
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    assert response.json() == {"entities": {}}


def test_get_wikidata_sparql(client: TestClient) -> None:
    query = "SELECT ?item WHERE { ?item wdt:P31/wdt:P279* wd:Q5 . ?item wdt:P27 wd:Q1 }"
    response = client.get(
        "/v0/wikidata/sparql", params={"query": query, "format": "json"}
    )
    assert response.status_code == status.HTTP_200_OK, response.text
    assert response.json() == {
        "head": {"vars": ["item"]},
        "results": {
            "bindings": [
                {
                    "item": {
                        "type": "uri",
                        "value": "http://www.wikidata.org/entity/Q42",
                    }
                },
                {"item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q1"}},
            ]
        },
    }


def test_get_wikidata_sparql_without_query(client: TestClient) -> None:
    response = client.get("/v0/wikidata/sparql")
    assert response.status_code == status.HTTP_200_OK, response.text
    assert response.json()["results"] == {"bindings": []}
