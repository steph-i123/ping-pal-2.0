import unittest
from modules.ai.base import AIProvider, ProviderResponse, HealthStatus
from modules.ai.failover import FailoverProvider, text_only
from modules.ai.anthropic_provider import classify_error


class Fake(AIProvider):
    def __init__(self, name, code=None, text="ok", vision=False):
        self.name, self.model, self.source = name, name + "-m", "cloud" if name == "claude" else "local"
        self.is_paid = name == "claude"
        self.supports_vision = vision
        self.code, self.text, self.calls, self.seen = code, text, 0, None

    def chat(self, messages, tools=None, system_prompt=None):
        self.calls += 1
        self.seen = (messages, system_prompt)
        return ProviderResponse(provider=self.name, model=self.model, source=self.source,
                                text="" if self.code else self.text, error_code=self.code)

    def health_check(self):
        return HealthStatus(ok=not self.code, message="x") if "ok" in HealthStatus.__dataclass_fields__ else HealthStatus()


class Clock:
    t = 0.0
    def __call__(self): return self.t


class FailoverTests(unittest.TestCase):
    def make(self, code):
        self.p, self.f, self.c = Fake("claude", code), Fake("ollama", text="local"), Clock()
        return FailoverProvider(self.p, lambda: self.f, cooldown=60, clock=self.c)

    def test_healthy_uses_claude_only(self):
        fo = self.make(None)
        self.assertEqual(fo.chat([{"role": "user", "content": "hi"}]).text, "ok")
        self.assertEqual(self.f.calls, 0); self.assertFalse(fo.offline_mode)

    def test_network_error_falls_back_and_flags_offline(self):
        fo = self.make("unreachable")
        r = fo.chat([{"role": "user", "content": "hi"}], system_prompt="S")
        self.assertEqual((r.provider, r.text), ("ollama", "local"))
        self.assertTrue(fo.offline_mode); self.assertIn("Offline mode", self.f.seen[1])

    def test_cooldown_skips_claude_then_retries_and_recovers(self):
        fo = self.make("timeout")
        fo.chat([{"role": "user", "content": "a"}]); fo.chat([{"role": "user", "content": "b"}])
        self.assertEqual(self.p.calls, 1)           # second message did not wait on Claude
        self.c.t = 61; self.p.code = None            # internet is back
        r = fo.chat([{"role": "user", "content": "c"}])
        self.assertEqual(r.provider, "claude"); self.assertFalse(fo.offline_mode)

    def test_config_errors_do_not_fall_back(self):
        for code in ("auth_error", "paid_blocked"):
            fo = self.make(code)
            self.assertEqual(fo.chat([{"role": "user", "content": "x"}]).error_code, code)
            self.assertEqual(self.f.calls, 0)

    def test_images_stripped_for_local_brain(self):
        fo = self.make("unreachable")
        msg = [{"role": "user", "content": [{"type": "text", "text": "see"}, {"type": "image", "source": {}}]}]
        fo.chat(msg)
        sent = self.f.seen[0][0]["content"]
        self.assertIsInstance(sent, str); self.assertIn("cannot view pictures", sent)
        self.assertIn("see", text_only(msg)[0]["content"])

    def test_no_local_brain_returns_primary_error(self):
        p = Fake("claude", "unreachable")
        fo = FailoverProvider(p, lambda: None)
        self.assertEqual(fo.chat([{"role": "user", "content": "x"}]).error_code, "unreachable")

    def test_identity_is_primary(self):
        fo = self.make(None); self.assertEqual((fo.name, fo.model), ("claude", "claude-m"))


class Classify(unittest.TestCase):
    def test_codes(self):
        mk = lambda n, **k: type(n, (Exception,), k)("x")
        self.assertEqual(classify_error(mk("APIConnectionError"))[0], "unreachable")
        self.assertEqual(classify_error(mk("APITimeoutError"))[0], "timeout")
        self.assertEqual(classify_error(mk("AuthenticationError"))[0], "auth_error")
        self.assertEqual(classify_error(mk("RateLimitError"))[0], "rate_limited")
        self.assertEqual(classify_error(mk("APIStatusError", status_code=529))[0], "provider_error")
        self.assertEqual(classify_error(ValueError("secret"))[1].find("secret"), -1)


if __name__ == "__main__":
    unittest.main()
