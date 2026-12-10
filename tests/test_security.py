import unittest
from flask import Flask, jsonify

from modules.local_guard import (install_security, resolve_secret_key, host_is_allowed,
                              origin_is_allowed, allowed_origins)


def make_app():
    app = Flask(__name__)
    install_security(app, port=5000)

    @app.route("/ping")
    def ping():
        return jsonify(ok=True)

    @app.route("/api/act", methods=["POST"])
    def act():
        return jsonify(ok=True)
    return app


class SecurityGuardTests(unittest.TestCase):
    def setUp(self):
        self.c = make_app().test_client()
        self.h = {"Host": "127.0.0.1:5000"}

    def test_localhost_get_allowed(self):
        self.assertEqual(self.c.get("/ping", headers=self.h).status_code, 200)

    def test_rebinding_host_blocked(self):
        r = self.c.get("/ping", headers={"Host": "evil.example.com:5000"})
        self.assertEqual(r.status_code, 403)

    def test_lan_ip_host_blocked(self):
        r = self.c.get("/ping", headers={"Host": "192.168.1.20:5000"})
        self.assertEqual(r.status_code, 403)

    def test_foreign_origin_post_blocked(self):
        r = self.c.post("/api/act", headers={**self.h, "Origin": "https://evil.example.com"})
        self.assertEqual(r.status_code, 403)

    def test_own_origin_post_allowed(self):
        r = self.c.post("/api/act", headers={**self.h, "Origin": "http://localhost:5000"})
        self.assertEqual(r.status_code, 200)

    def test_no_origin_post_allowed_for_non_browser_clients(self):
        self.assertEqual(self.c.post("/api/act", headers=self.h).status_code, 200)

    def test_foreign_referer_blocked(self):
        r = self.c.post("/api/act", headers={**self.h, "Referer": "https://evil.example.com/x"})
        self.assertEqual(r.status_code, 403)

    def test_cross_site_fetch_metadata_blocked(self):
        r = self.c.post("/api/act", headers={**self.h, "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(r.status_code, 403)

    def test_same_origin_fetch_metadata_allowed(self):
        r = self.c.post("/api/act", headers={**self.h, "Sec-Fetch-Site": "same-origin"})
        self.assertEqual(r.status_code, 200)

    def test_headers_present(self):
        r = self.c.get("/ping", headers=self.h)
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])

    def test_api_not_cached(self):
        r = self.c.post("/api/act", headers=self.h)
        self.assertEqual(r.headers["Cache-Control"], "no-store")


class HelperTests(unittest.TestCase):
    def test_placeholder_secret_replaced(self):
        a = resolve_secret_key("your-secret-key-change-this-in-production")
        b = resolve_secret_key(None)
        self.assertNotEqual(a, "your-secret-key-change-this-in-production")
        self.assertNotEqual(a, b)
        self.assertGreaterEqual(len(a), 32)

    def test_template_secret_replaced(self):
        self.assertNotEqual(resolve_secret_key("change-me-in-production"), "change-me-in-production")

    def test_short_secret_replaced(self):
        self.assertNotEqual(resolve_secret_key("abc"), "abc")

    def test_real_secret_kept(self):
        self.assertEqual(resolve_secret_key("x" * 40), "x" * 40)

    def test_socket_origins_are_local_only(self):
        o = allowed_origins(5000)
        self.assertNotIn("*", o)
        self.assertTrue(all("127.0.0.1" in x or "localhost" in x or "[::1]" in x for x in o))

    def test_origin_and_host_helpers(self):
        self.assertFalse(origin_is_allowed(None, 5000))
        self.assertFalse(host_is_allowed("", 5000))
        self.assertTrue(host_is_allowed("LOCALHOST:5000", 5000))


if __name__ == "__main__":
    unittest.main()
