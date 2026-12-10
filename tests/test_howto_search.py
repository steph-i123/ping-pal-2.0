#!/usr/bin/env python3
"""How-to video helper tests (no live network)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.howto_search import build_query, format_howto_section, youtube_search_url


class TestHowtoSearch(unittest.TestCase):
    def test_query_and_search_url(self):
        query = build_query("Chrome is frozen", "darwin")
        self.assertIn("chrome", query.lower())
        self.assertIn("Mac", query)
        self.assertIn("youtube.com", youtube_search_url(query))

    def test_format_uses_found_videos(self):
        fake = {
            "query": "how to fix Chrome is frozen Mac",
            "videos": [
                {
                    "title": "How to force quit Chrome",
                    "url": "https://www.youtube.com/watch?v=abcdefghijk",
                    "video_id": "abcdefghijk",
                }
            ],
            "youtube_search": "https://www.youtube.com/results?search_query=how+to+fix",
            "web_search": "https://duckduckgo.com/?q=how+to+fix",
        }
        with patch("modules.howto_search.search_howto", return_value=fake):
            text = format_howto_section("Chrome is frozen", "darwin")
        self.assertIn("How to force quit Chrome", text)
        self.assertIn("watch?v=abcdefghijk", text)

    def test_format_falls_back_to_search_links(self):
        fake = {
            "query": "how to fix printer Mac",
            "videos": [],
            "youtube_search": "https://www.youtube.com/results?search_query=printer",
            "web_search": "https://duckduckgo.com/?q=printer",
        }
        with patch("modules.howto_search.search_howto", return_value=fake):
            text = format_howto_section("printer offline", "darwin")
        self.assertIn("YouTube how-to videos", text)
        self.assertIn("Written beginner guides", text)


if __name__ == "__main__":
    unittest.main()
