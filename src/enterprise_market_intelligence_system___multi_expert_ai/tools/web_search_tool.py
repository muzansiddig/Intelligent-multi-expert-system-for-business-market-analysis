"""Free web search tool requiring zero API keys (DuckDuckGo backend)."""

from __future__ import annotations

from typing import Dict, List, Type
from urllib.parse import parse_qs, unquote, urlparse

import requests
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

try:
    from crewai.tools import BaseTool
except ImportError:  # Lightweight serverless runtime without heavy CrewAI extras
    class BaseTool(BaseModel):  # type: ignore[no-redef]
        name: str = ""
        description: str = ""
        args_schema: Type[BaseModel] = BaseModel

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


class FreeWebSearchInput(BaseModel):
    """Input schema for FreeWebSearchTool."""

    query: str = Field(
        ...,
        description=(
            "Specific search query for market data, competitors, industry reports, "
            "pricing benchmarks, or enterprise prospects."
        ),
    )
    max_results: int = Field(
        default=6,
        ge=1,
        le=15,
        description="Maximum number of search results to return (1-15).",
    )


def _decode_ddg_href(raw_href: str) -> str:
    """Extract clean destination URL from DuckDuckGo redirect links."""
    if not raw_href:
        return ""
    if raw_href.startswith("//"):
        raw_href = f"https:{raw_href}"
    parsed = urlparse(raw_href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        uddg = parse_qs(parsed.query).get("uddg")
        if uddg:
            return unquote(uddg[0])
    return raw_href


def _search_via_ddgs_package(query: str, max_results: int) -> List[Dict[str, str]]:
    """Use optional ddgs / duckduckgo_search library when installed."""
    ddgs_cls = None
    try:
        from ddgs import DDGS  # type: ignore[import-not-found]

        ddgs_cls = DDGS
    except ImportError:
        try:
            from duckduckgo_search import DDGS  # type: ignore[import-not-found]

            ddgs_cls = DDGS
        except ImportError:
            return []

    results: List[Dict[str, str]] = []
    with ddgs_cls() as ddgs:
        for item in ddgs.text(query, max_results=max_results):
            title = str(item.get("title", "")).strip()
            href = str(item.get("href") or item.get("url") or "").strip()
            body = str(item.get("body") or item.get("snippet") or "").strip()
            if title or href:
                results.append({"title": title, "url": href, "snippet": body})
    return results


def _search_via_ddg_html(
    query: str, max_results: int, timeout: int = 12
) -> List[Dict[str, str]]:
    """Fallback free web search via DuckDuckGo HTML endpoint (no API key needed)."""
    response = requests.post(
        "https://html.duckduckgo.com/html/",
        data={"q": query},
        headers={"User-Agent": DEFAULT_USER_AGENT},
        timeout=timeout,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    results: List[Dict[str, str]] = []
    for block in soup.select(".result"):
        link = block.select_one("a.result__a")
        if not link:
            continue
        title = link.get_text(" ", strip=True)
        url = _decode_ddg_href(str(link.get("href", "")))
        snippet_el = block.select_one(".result__snippet")
        snippet = snippet_el.get_text(" ", strip=True) if snippet_el else ""
        if title and url:
            results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= max_results:
            break
    return results


def format_search_results(query: str, results: List[Dict[str, str]]) -> str:
    """Format search results cleanly as numbered Markdown items with URLs."""
    if not results:
        return (
            f"No live web search results were returned for query: '{query}'. "
            "Try refining the query with more specific industry terms."
        )
    lines = [f"Search results for: {query}", ""]
    for idx, item in enumerate(results, start=1):
        lines.append(f"{idx}. **{item['title']}**")
        lines.append(f"   - URL: {item['url']}")
        if item.get("snippet"):
            lines.append(f"   - Summary: {item['snippet']}")
    return "\n".join(lines)


class FreeWebSearchTool(BaseTool):
    """Search the public web for free using DuckDuckGo without any API key."""

    name: str = "free_web_search"
    description: str = (
        "Searches the public web for free (no API key required) to discover real "
        "market size reports, competitors, pricing pages, industry trends, and "
        "enterprise prospect websites. Always cite returned URLs in your report."
    )
    args_schema: Type[BaseModel] = FreeWebSearchInput
    default_max_results: int = 6
    timeout_seconds: int = 12

    def _run(self, query: str, max_results: int | None = None) -> str:
        limit = max_results or self.default_max_results
        errors: List[str] = []

        try:
            results = _search_via_ddgs_package(query, limit)
            if results:
                return format_search_results(query, results)
        except Exception as exc:
            errors.append(f"ddgs backend: {exc}")

        try:
            results = _search_via_ddg_html(query, limit, timeout=self.timeout_seconds)
            return format_search_results(query, results)
        except Exception as exc:
            errors.append(f"html backend: {exc}")

        return (
            f"Web search unavailable for query '{query}' ({'; '.join(errors)}). "
            "Proceed using transparent, explicitly labeled industry assumptions "
            "and clearly note that live search could not be reached."
        )
