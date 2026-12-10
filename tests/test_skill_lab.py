import os, tempfile, unittest
from unittest import mock

os.environ.setdefault("PINGPAL_NO_NOTIFY", "1")
from modules import skill_lab
from modules.ai.base import ProviderResponse


class Fake:
    def __init__(self, text): self.text = text
    def chat(self, messages, tools=None, system_prompt=None): return ProviderResponse(text=self.text)


class SkillLabTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        p = mock.patch.object(skill_lab, "DB_PATH", skill_lab.Path(self.tmp) / "lab.db")
        p.start(); self.addCleanup(p.stop)

    def test_failure_then_idea_then_success_says_can_do_now(self):
        skill_lab.record_failure("Add Calendar Event", "add dentist to my calendar", "syntax error")
        found = skill_lab.research_pass(Fake('{"language":"applescript","script":"tell application \\"Calendar\\" to activate"}'))
        self.assertEqual(found, 1)
        self.assertIn("Untested idea", skill_lab.prompt_context())
        self.assertTrue(skill_lab.record_success("add calendar event", "applescript", "tell application \"Calendar\" to activate"))
        ctx = skill_lab.prompt_context()
        self.assertIn("Worked before", ctx); self.assertNotIn("Untested idea", ctx)

    def test_permission_failures_are_not_researched(self):
        skill_lab.record_failure("add calendar event", "x", "Not authorized to send Apple events (-1743)")
        self.assertEqual(skill_lab.research_pass(Fake('{"language":"applescript","script":"x"}')), 0)
        self.assertIn("Automation", skill_lab.prompt_context())

    def test_gives_up_quietly_after_max_tries(self):
        skill_lab.record_failure("odd task", "do odd thing", "nope")
        for _ in range(skill_lab.MAX_TRIES):
            skill_lab.research_pass(Fake("no json here"))
        skill_lab.forget_stale()
        self.assertEqual(skill_lab.summary()["unfinished"], [])

    def test_daily_cap(self):
        for i in range(skill_lab.MAX_RESEARCH_PER_DAY + 3):
            skill_lab.record_failure(f"task {i}", "r", "bad")
        total = sum(skill_lab.research_pass(Fake('{"language":"applescript","script":"s"}')) for _ in range(8))
        self.assertLessEqual(total, skill_lab.MAX_RESEARCH_PER_DAY)
