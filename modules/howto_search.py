"""
Find beginner how-to videos and articles for DIY fallback.

No API key required. If live search fails, we still return YouTube/web search links
so the user is never stuck with only a static checklist.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Dict, List
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import requests

logger = logging.getLogger(__name__)

_YOUTUBE_ID = re.compile(r"(?:v=|/embed/|/shorts/|youtu\.be/)([A-Za-z0-9_-]{11})")
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


def os_label(os_type: str) -> str:
    os_l = (os_type or "").lower()
    if "mac" in os_l or "darwin" in os_l:
        return "Mac"
    if "win" in os_l:
        return "Windows"
    if "linux" in os_l:
        return "Linux"
    return "computer"


def build_query(issue: str, os_type: str) -> str:
    issue = re.sub(r"\s+", " ", (issue or "").strip())[:80] or "computer problem"
    return f"how to fix {issue} {os_label(os_type)}"


def youtube_search_url(query: str) -> str:
    return "https://www.youtube.com/results?search_query=" + quote_plus(query)


def web_search_url(query: str) -> str:
    return "https://duckduckgo.com/?q=" + quote_plus(query)


def _unwrap_ddg(href: str) -> str:
    if not href:
        return ""
    parsed = urlparse(href)
    if "duckduckgo.com" in (parsed.netloc or "") and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        target = qs.get("uddg") or qs.get("u")
        if target:
            return unquote(target[0])
    return href


def _youtube_id(url: str) -> str:
    match = _YOUTUBE_ID.search(url or "")
    return match.group(1) if match else ""


def _fetch_video_title(video_id: str) -> str:
    url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
    try:
        resp = requests.get(url, timeout=4, headers={"User-Agent": _USER_AGENT})
        if resp.ok:
            title = (resp.json() or {}).get("title") or ""
            return str(title).strip()
    except Exception as exc:
        logger.debug("oEmbed failed for %s: %s", video_id, exc)
    return ""


def search_howto(issue: str, os_type: str, *, limit: int = 3) -> Dict[str, Any]:
    query = build_query(issue, os_type)
    videos: List[Dict[str, str]] = []
    seen = set()
    try:
        resp = requests.post(
            "https://html.duckduckgo.com/html/",
            data={"q": f"site:youtube.com {query}"},
            timeout=6,
            headers={"User-Agent": _USER_AGENT},
        )
        hrefs = re.findall(r'href="([^"]+)"', resp.text or "")
        for href in hrefs:
            url = _unwrap_ddg(href)
            vid = _youtube_id(url)
            if not vid or vid in seen:
                continue
            seen.add(vid)
            watch = f"https://www.youtube.com/watch?v={vid}"
            title = _fetch_video_title(vid) or f"YouTube: {query}"
            videos.append({"title": title, "url": watch, "video_id": vid})
            if len(videos) >= limit:
                break
    except Exception as exc:
        logger.info("How-to video search failed: %s", exc)

    return {
        "query": query,
        "videos": videos,
        "youtube_search": youtube_search_url(query),
        "web_search": web_search_url(query + " beginner steps"),
    }


def format_howto_section(issue: str, os_type: str) -> str:
    data = search_howto(issue, os_type)
    lines = ["", "### Watch someone do it", ""]
    if data.get("videos"):
        for item in data["videos"]:
            lines.append(f"- [{item['title']}]({item['url']})")
        lines.append("")
        lines.append(f"More videos: [YouTube search]({data['youtube_search']})")
    else:
        lines.append(
            "I couldn't pull specific video titles just now, but these searches match your issue:"
        )
        lines.append(f"- [YouTube how-to videos]({data['youtube_search']})")
        lines.append(f"- [Written beginner guides]({data['web_search']})")
    return "\n".join(lines)
