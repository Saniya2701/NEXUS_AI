from typing import Any

from ddgs import DDGS
from ddgs.exceptions import DDGSException, RatelimitException, TimeoutException

from mcp_server.tools.errors import ToolInputError

MAX_QUERY_LENGTH = 300
MAX_RESULTS = 10
SEARCH_TIMEOUT_SECONDS = 10
NO_RESULTS_MESSAGE = "No results found."


def _clean_results(raw_results: list[dict[str, Any]]) -> list[dict[str, str]]:
    cleaned = []
    for item in raw_results:
        url = str(item.get("href") or item.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        cleaned.append(
            {
                "title": str(item.get("title") or url),
                "url": url,
                "description": str(item.get("body") or item.get("description") or ""),
            }
        )
    return cleaned


def search_web(query: str, max_results: int = 5) -> dict[str, Any]:
    text = query.strip()
    if not text:
        raise ToolInputError("The search query is empty.")
    if len(text) > MAX_QUERY_LENGTH:
        raise ToolInputError(f"The search query is longer than {MAX_QUERY_LENGTH} characters.")
    limit = max(1, min(max_results, MAX_RESULTS))
    try:
        raw_results = DDGS(timeout=SEARCH_TIMEOUT_SECONDS).text(text, max_results=limit)
    except RatelimitException as error:
        raise ToolInputError("The search service is rate limiting requests. Wait a minute and retry.") from error
    except TimeoutException as error:
        raise ToolInputError("The web search timed out. Check the internet connection.") from error
    except DDGSException as error:
        if str(error) != NO_RESULTS_MESSAGE:
            raise ToolInputError("The web search failed because the search service could not be reached.") from error
        raw_results = []
    except Exception as error:
        raise ToolInputError("The web search failed unexpectedly.") from error
    results = _clean_results(raw_results or [])[:limit]
    return {"query": text, "result_count": len(results), "results": results}
