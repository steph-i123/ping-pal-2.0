import unittest
from unittest import mock
from urllib.parse import urlparse, parse_qs

from modules import work_actions
from modules.pingpal_tools import PingpalToolRegistry


def draft(provider, **kw):
    with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)) as launch:
        r = work_actions.draft_email(kw.get("to", "sam@example.com"), kw.get("subject", "Hello there"),
                                     kw.get("body", "Line one\nLine two & more"), provider)
    return r, (launch.call_args[0][0] if launch.called else None)


class EmailProviderTests(unittest.TestCase):
    def test_gmail_url(self):
        r, uri = draft("gmail")
        u = urlparse(uri)
        self.assertEqual((u.scheme, u.netloc, u.path), ("https", "mail.google.com", "/mail/"))
        q = parse_qs(u.query)
        self.assertEqual(q["to"], ["sam@example.com"])
        self.assertEqual(q["su"], ["Hello there"])
        self.assertEqual(q["body"], ["Line one\nLine two & more"])
        self.assertIn("Nothing has been sent", r["message"])
        self.assertEqual(r["provider"], "gmail")

    def test_yahoo_url(self):
        _, uri = draft("yahoo")
        u = urlparse(uri)
        self.assertEqual(u.netloc, "compose.mail.yahoo.com")
        self.assertEqual(parse_qs(u.query)["subject"], ["Hello there"])

    def test_outlook_web_and_live(self):
        _, a = draft("outlook_web")
        _, b = draft("hotmail")
        self.assertEqual(urlparse(a).netloc, "outlook.office.com")
        self.assertEqual(urlparse(b).netloc, "outlook.live.com")

    def test_outlook_desktop_uses_default_mail_app(self):
        _, uri = draft("outlook")
        self.assertTrue(uri.startswith("mailto:"))

    def test_unknown_provider_is_refused_and_nothing_opens(self):
        r, uri = draft("evil.example.com/phish")
        self.assertFalse(r["success"])
        self.assertIsNone(uri)

    def test_provider_cannot_change_host_via_values(self):
        _, uri = draft("gmail", subject="x&to=attacker@evil.com", body="#frag?x=1")
        q = parse_qs(urlparse(uri).query)
        self.assertEqual(q["to"], ["sam@example.com"])      # no parameter smuggling
        self.assertEqual(urlparse(uri).netloc, "mail.google.com")

    def test_address_injection_still_blocked_for_web_providers(self):
        r, uri = draft("gmail", to="a@b.com&bcc=evil@x.com")
        self.assertFalse(r["success"])
        self.assertIsNone(uri)

    def test_registry_passes_provider_and_schema_has_enum(self):
        reg = PingpalToolRegistry()
        schema = next(t for t in reg.openai_tools() if t["name"] == "draft_email")
        self.assertIn("gmail", schema["parameters"]["properties"]["provider"]["enum"])
        with mock.patch.object(work_actions, "_launch_uri", return_value=(True, None)) as launch:
            reg.execute("draft_email", {"to": "a@b.com", "subject": "s", "body": "b", "provider": "yahoo"})
        self.assertIn("compose.mail.yahoo.com", launch.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
