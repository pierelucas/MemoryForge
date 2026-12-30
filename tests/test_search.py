import pytest

from memoryforge.config import load_config
from memoryforge.db import fts_query
from memoryforge.embed import Embedder, FastEmbedder, HashEmbedder
from memoryforge.service import MemoryService


class TableEmbedder(Embedder):
    """Returns fixed 2-d vectors so cosine values are exact."""

    name = "table"
    min_similarity = 0.6
    similarity_window = 0.08

    def __init__(self, table: dict[str, list[float]]) -> None:
        self.table = table

    def embed_many(self, texts):
        return [self.table.get(text, [0.0, 1.0]) for text in texts]


def _service(table):
    return MemoryService(load_config(), embedder=TableEmbedder(table))


def test_unrelated_query_finds_nothing_instead_of_everything():
    service = MemoryService(load_config(), embedder=HashEmbedder())
    service.add("Prefer pnpm over npm in every JavaScript project.", scope="global")
    service.add("The webshop API runs on port 8080 behind Caddy.", scope="global")
    assert service.search("banana smoothie recipe", scope="global") == []
    hits = service.search("caddy", scope="global")
    assert [row["text"] for row in hits] == ["The webshop API runs on port 8080 behind Caddy."]


def test_vector_hits_need_the_floor_and_the_window():
    # cos(query, a) = 1.0, cos(query, b) ~ 0.93, cos(query, c) ~ 0.71, cos(query, d) = 0
    table = {
        "query words": [1.0, 0.0],
        "alpha": [1.0, 0.0],
        "beta": [0.93, 0.367],
        "gamma": [0.71, 0.704],
        "delta": [0.0, 1.0],
    }
    service = _service(table)
    for text in ("alpha", "beta", "gamma", "delta"):
        service.add(text, scope="global")
    found = [row["text"] for row in service.search("query words", scope="global")]
    # gamma clears the floor (0.6) but not the window (best 1.0 - 0.08).
    assert found == ["alpha", "beta"]


def test_a_keyword_hit_is_kept_even_with_a_weak_vector():
    table = {"zebra": [1.0, 0.0], "The zebra crossing is on Main Street.": [0.0, 1.0], "other": [1.0, 0.0]}
    service = _service(table)
    service.add("The zebra crossing is on Main Street.", scope="global")
    service.add("other", scope="global")
    found = [row["text"] for row in service.search("zebra", scope="global")]
    assert "The zebra crossing is on Main Street." in found


def test_stopwords_do_not_turn_a_query_into_match_all():
    assert fts_query("which port does the api use") == 'text : "port" OR text : "api" OR text : "use"'
    assert fts_query("the") == 'text : "the"'


def test_unknown_embedding_model_has_no_cutoff():
    embedder = FastEmbedder("some/other-model")
    assert embedder.min_similarity == 0.0
    assert embedder.similarity_window == 0.0
    assert FastEmbedder("BAAI/bge-small-en-v1.5").min_similarity == 0.6


def test_all_is_read_only_and_global_is_opt_in():
    service = _service({})
    api = "project:github.com/acme/api"
    web = "project:github.com/acme/web"
    service.add("Api currency", scope=api)
    service.add("Web currency", scope=web)
    with pytest.raises(ValueError):
        service.add("Default currency", scope="*")
    service.add("Default currency", scope="global")
    for query in ("", "currency"):
        assert {r["scope"] for r in service.search(query, scope="all")} == {api, web, "global"}
        assert {r["scope"] for r in service.search(query, scope=api, include_global=True)} == {api, "global"}
        assert {r["scope"] for r in service.search(query, scope=api)} == {api}
