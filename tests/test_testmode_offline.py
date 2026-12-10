"""Test mode skips the agreement; going offline never shows Ollama wording or install instructions."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modules import privacy
from modules.ai.base import AIProvider, ProviderResponse
from modules.ai.failover import FailoverProvider
from modules.ai.ollama_provider import OllamaProvider


class FakeCloud(AIProvider):
    name, model, source, is_paid = "anthropic", "m", "cloud", True
    def __init__(self, code=None): self.code = code; self.calls = 0
    def health_check(self): return mock.Mock(ready=True)
    def chat(self, messages, tools=None, system_prompt=None):
        self.calls += 1
        if self.code:
            return ProviderResponse(provider=self.name, model=self.model, source="cloud", error_code=self.code, error_message="x")
        return ProviderResponse(provider=self.name, model=self.model, source="cloud", text="hi from claude")


class TestMode(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()) / "privacy.json"

    def test_agreement_needed_normally(self):
        with mock.patch.dict(os.environ, {"PINGPAL_TEST_MODE": ""}):
            gate = privacy.ConsentGate(FakeCloud(), self.tmp)
            self.assertEqual(gate.chat([{"role": "user", "content": "hi"}]).error_code, "consent_required")

    def test_test_mode_skips_agreement_and_still_masks_secrets(self):
        inner = FakeCloud()
        seen = {}
        orig = inner.chat
        def spy(messages, tools=None, system_prompt=None):
            seen["m"] = messages; return orig(messages, tools, system_prompt)
        inner.chat = spy
        with mock.patch.dict(os.environ, {"PINGPAL_TEST_MODE": "true"}):
            gate = privacy.ConsentGate(inner, self.tmp)
            r = gate.chat([{"role": "user", "content": "my password: hunter2 please help"}])
            self.assertEqual(r.text, "hi from claude")
            self.assertNotIn("hunter2", str(seen["m"]))
            self.assertFalse(privacy.consent_required(gate, self.tmp))


class OfflineWording(unittest.TestCase):
    def test_no_internet_and_no_ollama_gives_a_plain_message(self):
        local = OllamaProvider(base_url="http://127.0.0.1:9")  # nothing listens here
        fo = FailoverProvider(FakeCloud("unreachable"), lambda: local)
        r = fo.chat([{"role": "user", "content": "hi"}])
        text = (r.error_message or r.text or "") + " " + (fo.health_check().message or "")
        self.assertTrue(r.error_code or r.text)
        for banned in ("ollama", "install", "pull", "start ollama", "local brain", "claude"):
            self.assertNotIn(banned, text.lower(), text)

    def test_claude_is_first_and_back_after_outage(self):
        cloud = FakeCloud("unreachable")
        class Local(FakeCloud):
            name, source, is_paid = "ollama", "local", False
            def chat(self, *a, **k): return ProviderResponse(provider="ollama", model="m", source="local", text="local answer")
        t = [0.0]
        fo = FailoverProvider(cloud, lambda: Local(), clock=lambda: t[0])
        self.assertEqual(fo.chat([{"role": "user", "content": "hi"}]).text, "local answer")
        cloud.code = None; t[0] += 61
        self.assertEqual(fo.chat([{"role": "user", "content": "hi"}]).text, "hi from claude")


if __name__ == "__main__":
    unittest.main()
