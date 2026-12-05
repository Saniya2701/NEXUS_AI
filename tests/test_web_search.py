import pytest
from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException

from mcp_server.tools import web_search
from mcp_server.tools.errors import ToolInputError


def install_fake(monkeypatch, outcome):
    class FakeDDGS:
        def __init__(self, **options):
            pass

        def text(self, query, max_results):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    monkeypatch.setattr(web_search, "DDGS", FakeDDGS)


def test_results_are_normalized(monkeypatch):
    install_fake(monkeypatch, [{"title": "A", "href": "https://a.example", "body": "text"},
                               {"title": "bad", "href": "javascript:alert(1)", "body": ""}])
    result = web_search.search_web("agents")
    assert result["results"] == [{"title": "A", "url": "https://a.example", "description": "text"}]


def test_empty_results(monkeypatch):
    install_fake(monkeypatch, DDGSException("No results found."))
    assert web_search.search_web("nothing") == {"query": "nothing", "result_count": 0, "results": []}


@pytest.mark.parametrize(
    ("error", "message"),
    [(DDGSException("RequestError"), "could not be reached"), (TimeoutException("t"), "timed out"),
     (RatelimitException("r"), "rate limiting"), (RuntimeError("x"), "unexpectedly")],
)
def test_failures_are_reported(monkeypatch, error, message):
    install_fake(monkeypatch, error)
    with pytest.raises(ToolInputError, match=message):
        web_search.search_web("agents")


def test_blank_query():
    with pytest.raises(ToolInputError):
        web_search.search_web("  ")


@pytest.mark.live
def test_live_search_against_the_internet():
    try:
        result = web_search.search_web("Python programming language", 3)
    except ToolInputError as error:
        pytest.skip(f"Internet search unavailable here, so live search is NOT verified: {error}")
    assert result["result_count"] > 0
    assert all(item["url"].startswith("http") for item in result["results"])
