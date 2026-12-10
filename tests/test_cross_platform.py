import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.os_command_catalog import (
    get_command_for_os,
    get_quick_actions,
    normalize_os_key,
)
from modules.os_profile import get_os_profile
from modules.command_translator import CommandTranslator
from modules.fix_planner import FixPlanner
from modules.system_commands import SystemCommands


class TestOSCommandCatalog(unittest.TestCase):
    def test_normalize_os_key(self):
        self.assertEqual(normalize_os_key('Windows'), 'windows')
        self.assertEqual(normalize_os_key('macOS'), 'macos')
        self.assertEqual(normalize_os_key('darwin'), 'macos')
        self.assertEqual(normalize_os_key('Linux'), 'linux')

    def test_windows_commands_differ_from_macos(self):
        win_ping = get_command_for_os('ping_test', 'windows')
        mac_ping = get_command_for_os('ping_test', 'macos')
        self.assertIn('-n', win_ping)
        self.assertIn('-c', mac_ping)

    def test_quick_actions_per_os(self):
        win_actions = get_quick_actions('windows')
        mac_actions = get_quick_actions('macos')
        self.assertTrue(len(win_actions) >= 5)
        self.assertTrue(len(mac_actions) >= 5)
        win_cmds = {a['command'] for a in win_actions}
        mac_cmds = {a['command'] for a in mac_actions}
        self.assertNotEqual(win_cmds, mac_cmds)


class TestCommandTranslator(unittest.TestCase):
    def setUp(self):
        self.sc = SystemCommands()
        self.translator = CommandTranslator(system_commands=self.sc)

    def test_translate_windows_command_on_mac(self):
        if self.translator.catalog_key != 'macos':
            self.skipTest('Host is not macOS')
        result = self.translator.translate('ipconfig')
        self.assertTrue(result['valid'])
        self.assertIn('ifconfig', result['translated'].lower())

    def test_translate_fix_id(self):
        result = self.translator.translate('fix:ping_test')
        self.assertTrue(result['valid'])
        self.assertIn('ping', result['translated'].lower())

    def test_translate_commands_list(self):
        if self.translator.catalog_key == 'windows':
            cmds = [{'command': 'systeminfo', 'description': 'Info'}]
            expected = 'systeminfo'
        else:
            cmds = [{'command': 'tasklist', 'description': 'Processes'}]
            expected = 'ps'
        translated = self.translator.translate_commands(cmds)
        self.assertEqual(len(translated), 1)
        self.assertIn(expected, translated[0]['command'].lower())


class TestOSProfile(unittest.TestCase):
    def test_profile_has_quick_actions(self):
        profile = get_os_profile()
        self.assertIn('os_type', profile)
        self.assertIn('quick_actions', profile)
        self.assertTrue(len(profile['quick_actions']) >= 5)
        self.assertIn('prompt_examples', profile)


class TestFixPlanner(unittest.TestCase):
    def test_plan_network_issue(self):
        planner = FixPlanner(system_commands=SystemCommands())
        os_type = get_os_profile()['os_type']
        plan = planner.plan_fix('my internet is not working', os_type, intent_type='fix')
        self.assertIn('commands', plan)
        self.assertIn('issue_category', plan)
        if plan['commands']:
            for cmd in plan['commands']:
                self.assertIn('command', cmd)


if __name__ == '__main__':
    unittest.main()
