"""Google News RSS and DuckDuckGo live search helpers."""

from __future__ import annotations

import html
import logging
import re
from urllib.parse import urlparse
from xml.etree import ElementTree

import httpx
from ddgs import DDGS

logger = logging.getLogger("flex_ai.search")

_FILLER_WORDS = {
    "aaj", "batao", "hai", "ka", "ke", "ki", "khabar", "kya", "mujhe",
    "taaja",
}
_GENERAL_NEWS_TERMS = {
    "aaj", "bharat", "general", "google", "india", "khabar", "latest", "news",
    "taaja", "taaza", "today", "trending", "update", "updates", "viral",
}


def _clean_markup(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", value))).strip()


def _clean_topic_query(query: str) -> str:
    words = re.findall(r"[\w'-]+", query.strip(), flags=re.UNICODE)
    meaningful = [word for word in words if word.casefold() not in _FILLER_WORDS]
    return " ".join(meaningful)[:300]


def _is_general_news_query(query: str, topic: str) -> bool:
    if not topic:
        return True
    words = re.findall(r"[\w'-]+", query.strip(), flags=re.UNICODE)
    return bool(words) and all(
        word.casefold() in _FILLER_WORDS | _GENERAL_NEWS_TERMS
        for word in words
    )


def fetch_google_news_rss(query: str, max_results: int = 5) -> list[dict]:
    """Fetch India-focused Google News RSS entries, using topic search when relevant."""
    topic = _clean_topic_query(query)
    if _is_general_news_query(query, topic):
        url = "https://news.google.com/rss?hl=hi&gl=IN&ceid=IN:hi"
        params = None
    else:
        url = "https://news.google.com/rss/search"
        params = {"q": topic, "hl": "hi", "gl": "IN", "ceid": "IN:hi"}

    try:
        response = httpx.get(
            url,
            params=params,
            timeout=10,
            follow_redirects=True,
        )
        response.raise_for_status()
        root = ElementTree.fromstring(response.content)
        items = []
        for item in root.findall(".//item")[:max(1, min(max_results, 5))]:
            title = _clean_markup(item.findtext("title", default=""))
            snippet = _clean_markup(item.findtext("description", default=""))
            source_node = item.find("source")
            source = _clean_markup(source_node.text or "") if source_node is not None else ""
            items.append(
                {
                    "title": title,
                    "snippet": snippet,
                    "source": source or "Google News",
                    "date": item.findtext("pubDate", default="").strip(),
                    "url": item.findtext("link", default="").strip(),
                    "provider": "Google News RSS",
                }
            )
        print(f"[LIVE NEWS DEBUG] Found {len(items)} headlines:")
        for item in items:
            print(f"[LIVE NEWS DEBUG] - {item['title']}")
        return items
    except Exception as exc:
        print(f"[LIVE NEWS DEBUG] Google News RSS error: {exc}")
        logger.warning("Google News RSS fetch failed: %s", exc)
        return []


def _fetch_ddgs_results(query: str, max_results: int = 5) -> list[dict]:
    topic = _clean_topic_query(query)
    search_query = (
        "latest India news today"
        if _is_general_news_query(query, topic)
        else topic
    )
    limit = max(1, min(max_results, 8))
    try:
        with DDGS(timeout=8) as search:
            try:
                results = list(search.news(
                    search_query,
                    region="in-en",
                    timelimit="d",
                    max_results=limit,
                ))
            except Exception as exc:
                logger.warning("DuckDuckGo news search failed; trying text search: %s", exc)
                results = []
            if not results:
                results = list(search.text(search_query, region="in-en", max_results=limit))
        normalized = []
        for item in results[:limit]:
            url = str(item.get("url") or item.get("href") or "").strip()
            normalized.append(
                {
                    "title": str(item.get("title") or "").strip(),
                    "snippet": str(item.get("body") or item.get("snippet") or "").strip(),
                    "source": str(item.get("source") or "").strip(),
                    "date": str(item.get("date") or "").strip(),
                    "url": url,
                    "provider": "DuckDuckGo",
                }
            )
        return normalized
    except Exception as exc:
        logger.warning("DuckDuckGo search failed: %s", exc)
        return []


def _format_items(items: list[dict]) -> str:
    sections = []
    for index, item in enumerate(items, start=1):
        title = item.get("title") or "Untitled result"
        snippet = item.get("snippet") or "No snippet provided."
        source = item.get("source")
        if not source and item.get("url"):
            source = urlparse(item["url"]).netloc
        details = [f"Source: {source or item.get('provider', 'Web search')}"]
        if item.get("date"):
            details.append(f"Date: {item['date']}")
        if item.get("url"):
            details.append(f"URL: {item['url']}")
        sections.append(
            f"{index}. {title}\nSnippet: {snippet}\n" + " | ".join(details)
        )
    return "\n\n".join(sections)


def web_search(query: str, max_results: int = 4) -> str:
    """Search DuckDuckGo news first, falling back to web results."""
    query = query.strip()[:500]
    if not query:
        return "No search query was provided."
    results = _fetch_ddgs_results(query, max_results)
    return _format_items(results) if results else "No live DuckDuckGo results were found."


def get_live_context(user_message: str) -> str:
    """Combine Google News RSS and DuckDuckGo snippets for the assistant prompt."""
    query = user_message.strip()[:500]
    if not query:
        return "No live search query was provided."

    google_results = fetch_google_news_rss(query, max_results=5)
    ddgs_results = _fetch_ddgs_results(query, max_results=5)
    combined = []
    seen = set()
    for item in [*google_results, *ddgs_results]:
        identity = (item.get("url") or item.get("title") or "").casefold()
        if identity and identity in seen:
            continue
        if identity:
            seen.add(identity)
        combined.append(item)

    print(f"[SEARCH DEBUG] Fetched {len(combined)} items")
    for item in combined[:5]:
        print(f"[SEARCH DEBUG] - {item.get('title') or 'Untitled result'}")

    if not combined:
        return "No live results were returned by Google News RSS or DuckDuckGo."
    return _format_items(combined)
