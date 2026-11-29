"""Free, fault-tolerant website scraper requiring zero API keys with SSRF protection."""

from __future__ import annotations

import ipaddress
import re
import socket
from typing import Optional, Type
from urllib.parse import urlparse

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

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "metadata.google.internal",
    "169.254.169.254",
}


class SafeWebScraperInput(BaseModel):
    """Input schema for SafeWebScraperTool."""

    url: str = Field(
        ...,
        description="Full public http(s) URL of the webpage to fetch and extract text from.",
    )


def _is_unsafe_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str) -> Optional[str]:
    """Validate URL scheme and block private/loopback/metadata SSRF targets."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return f"Invalid URL '{url}'. Provide a valid http:// or https:// URL."

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname or hostname in BLOCKED_HOSTNAMES or hostname.endswith(".local"):
        return f"Blocked unsafe internal/local URL '{url}'."

    # Direct IP literal check
    try:
        ip = ipaddress.ip_address(hostname)
        if _is_unsafe_ip(str(ip)):
            return f"Blocked private/loopback IP URL '{url}'."
        return None
    except ValueError:
        pass

    # DNS resolution check (if DNS available, reject private/loopback resolutions)
    try:
        infos = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        for info in infos:
            addr = info[4][0]
            if _is_unsafe_ip(addr):
                return f"Blocked URL '{url}' resolving to private/internal address."
    except socket.gaierror:
        # Offline or unresolved host will be handled cleanly by requests
        pass
    return None


def extract_clean_text(html: str, max_chars: int = 8000) -> str:
    """Strip scripts/styles/boilerplate tags and normalize whitespace."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""

    for tag in soup(["script", "style", "noscript", "svg", "iframe", "footer", "nav"]):
        tag.decompose()

    text = soup.get_text(separator="\n")
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    non_empty = [line for line in lines if line]
    body = "\n".join(non_empty)

    if len(body) > max_chars:
        body = body[:max_chars].rstrip() + "\n...[truncated]"

    if title:
        return f"Page Title: {title}\n\n{body}"
    return body


class SafeWebScraperTool(BaseTool):
    """Fetches and extracts readable text from public web pages for free."""

    name: str = "safe_web_scraper"
    description: str = (
        "Fetches a public webpage URL and extracts clean readable text for competitor "
        "analysis, pricing research, company profiles, and technology stack discovery. "
        "Requires no API keys and blocks private/internal SSRF addresses."
    )
    args_schema: Type[BaseModel] = SafeWebScraperInput
    timeout_seconds: int = 15
    max_chars: int = 8000

    def _run(self, url: str) -> str:
        err = validate_public_url(url)
        if err:
            return err

        try:
            response = requests.get(
                url.strip(),
                headers={"User-Agent": DEFAULT_USER_AGENT},
                timeout=self.timeout_seconds,
                allow_redirects=False,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            return (
                f"Could not scrape '{url}' ({exc}). "
                "Use another URL from search results or summarize available snippet data."
            )

        content_type = response.headers.get("Content-Type", "").lower()
        if "text/html" not in content_type and "text/plain" not in content_type:
            return (
                f"Skipped non-text resource at '{url}' (Content-Type: {content_type})."
            )

        cleaned = extract_clean_text(response.text, max_chars=self.max_chars)
        return f"Source URL: {url}\n{cleaned}"
