import tempfile
import unittest
from pathlib import Path
from unittest import mock

from modules import image_upload as iu
from modules.illustrations import ILLUSTRATIONS, show_illustration
from modules.pingpal_tools import PingpalToolRegistry
from modules.chat_handler import ChatHandler

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 32


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_accepts_real_images(self):
        for blob in (PNG, JPG, WEBP, b"GIF89a" + b"\x00" * 20):
            r = iu.save_image(blob, self.dir)
            self.assertTrue(r["success"], r)
            self.assertRegex(r["image_id"], r"^[0-9a-f]{32}$")

    def test_rejects_svg_html_and_disguised_files(self):
        for blob in (b"<svg onload=alert(1)></svg>", b"<html><script>x</script>", b"MZ\x90\x00 exe", b"%PDF-1.4"):
            self.assertFalse(iu.save_image(blob, self.dir)["success"])
        self.assertEqual(list(self.dir.iterdir()), [])

    def test_rejects_empty_and_oversized(self):
        self.assertFalse(iu.save_image(b"", self.dir)["success"])
        self.assertFalse(iu.save_image(PNG + b"\x00" * iu.MAX_BYTES, self.dir)["success"])

    def test_find_image_rejects_traversal_and_bad_ids(self):
        saved = iu.save_image(PNG, self.dir)
        for bad in ("../secret", "a" * 31, "A" * 32, saved["image_id"] + ".png", None, 5, "%2e%2e/x"):
            self.assertIsNone(iu.find_image(bad, self.dir), bad)
        self.assertIsNotNone(iu.find_image(saved["image_id"], self.dir))

    def test_model_block_is_base64_with_sniffed_type(self):
        saved = iu.save_image(JPG, self.dir)
        block = iu.load_for_model(saved["image_id"], self.dir)
        self.assertEqual(block["source"]["media_type"], "image/jpeg")
        self.assertEqual(block["type"], "image")

    def test_old_files_are_purged(self):
        old = iu.save_image(PNG, self.dir)
        path = iu.find_image(old["image_id"], self.dir)[0]
        import os, time
        os.utime(path, (time.time() - iu.MAX_AGE_SECONDS - 60,) * 2)
        iu.save_image(JPG, self.dir)
        self.assertIsNone(iu.find_image(old["image_id"], self.dir))


class IllustrationTests(unittest.TestCase):
    def test_every_catalog_file_exists_and_is_served_from_static(self):
        root = Path(__file__).resolve().parent.parent / "static" / "illustrations"
        for key, item in ILLUSTRATIONS.items():
            self.assertTrue((root / item["file"]).is_file(), key)
            self.assertTrue(show_illustration(key)["image_url"].startswith("/static/illustrations/"))

    def test_unknown_or_path_topics_are_refused(self):
        for bad in ("../../etc/passwd", "http://evil.example/x.png", "", None, "ETHERNET_CABLE "):
            r = show_illustration(bad)
            if str(bad).strip().lower() in ILLUSTRATIONS:
                continue
            self.assertFalse(r["success"], bad)

    def test_tool_is_read_only_no_approval_and_enum_matches_catalog(self):
        reg = PingpalToolRegistry()
        tool = next(t for t in reg.openai_tools() if t["name"] == "show_illustration")
        self.assertEqual(set(tool["parameters"]["properties"]["topic"]["enum"]), set(ILLUSTRATIONS))
        from modules.pingpal_tools import TOOL_CATALOG
        spec = next(t for t in TOOL_CATALOG if t["name"] == "show_illustration")
        self.assertTrue(spec["_meta"]["read_only"])
        self.assertFalse(spec["_meta"]["approval_required"])

    def test_picture_markdown_is_appended_only_for_successful_illustrations(self):
        ok = [{"name": "show_illustration", "result": show_illustration("ethernet_cable")}]
        md = ChatHandler._illustration_markdown(ok)
        self.assertIn("![", md)
        self.assertIn("/static/illustrations/ethernet_cable.svg", md)
        fake = [{"name": "x", "result": {"operation": "show_illustration", "success": True,
                                          "image_url": "https://evil.example/a.png"}}]
        self.assertEqual(ChatHandler._illustration_markdown(fake), "")
        self.assertEqual(ChatHandler._illustration_markdown([{"name": "show_illustration",
                                                              "result": show_illustration("nope")}]), "")


class VisionHandoffTests(unittest.TestCase):
    def _handler(self, vision):
        h = ChatHandler.__new__(ChatHandler)
        h._pending_images = {}
        h.provider = mock.Mock(supports_vision=vision)
        return h

    def test_vision_provider_gets_image_blocks(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(iu, "UPLOAD_DIR", Path(d)):
            sid = iu.save_image(PNG)["image_id"]
            h = self._handler(True)
            self.assertEqual(h.attach_images("s1", [sid, "../bad"]), 1)
            msgs = h._attach_images([{"role": "user", "content": "what is this?"}], "s1")
            self.assertEqual(msgs[-1]["content"][0]["type"], "image")
            self.assertEqual(msgs[-1]["content"][-1], {"type": "text", "text": "what is this?"})
            self.assertEqual(h._attach_images([{"role": "user", "content": "again"}], "s1")[-1]["content"], "again")

    def test_text_only_provider_is_told_it_cannot_see_images(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(iu, "UPLOAD_DIR", Path(d)):
            sid = iu.save_image(PNG)["image_id"]
            h = self._handler(False)
            h.attach_images("s1", [sid])
            msgs = h._attach_images([{"role": "user", "content": "look"}], "s1")
            self.assertIsInstance(msgs[-1]["content"], str)
            self.assertIn("cannot view images", msgs[-1]["content"])

    def test_anthropic_provider_declares_vision(self):
        from modules.ai.anthropic_provider import AnthropicProvider
        self.assertTrue(AnthropicProvider.supports_vision)


if __name__ == "__main__":
    unittest.main()
