"""
Printer-specific diagnostics and fix commands for PingPal.
"""
import re
import logging
from typing import Dict, List, Optional

from modules.knowledge_base import KnowledgeBase

logger = logging.getLogger(__name__)

PRINTER_KEYWORDS = re.compile(
    r'\b(print|printer|printing|spooler|cups|inkjet|laserjet|hp\s|canon|epson|brother|'
    r'paper jam|toner|cartridge|print queue|won\'t print|not printing|offline printer)\b',
    re.IGNORECASE,
)


class PrinterDiagnostics:
    """Detect printer issues and return OS-specific diagnostic/fix commands."""

    @staticmethod
    def is_printer_issue(message: str) -> bool:
        return bool(message and PRINTER_KEYWORDS.search(message))

    @staticmethod
    def _os_key(os_type: str) -> str:
        os_lower = (os_type or '').lower()
        if 'mac' in os_lower or 'darwin' in os_lower:
            return 'darwin'
        if 'linux' in os_lower:
            return 'linux'
        return 'windows'

    @staticmethod
    def classify_printer_issue(message: str) -> str:
        msg = message.lower()
        if any(w in msg for w in ['jam', 'stuck', 'paper']):
            return 'paper jams'
        if any(w in msg for w in ['queue', 'stuck job', 'pending']):
            return 'printer not printing'
        if any(w in msg for w in ['offline', 'not found', 'not detected']):
            return 'printer not printing'
        return 'printer not printing'

    @staticmethod
    def get_diagnostic_commands(os_type: str) -> List[Dict]:
        os_key = PrinterDiagnostics._os_key(os_type)
        info = KnowledgeBase.get_issue_info('printer not printing')
        if not info:
            return []
        return info.get('diagnostic_commands', {}).get(os_key, [])

    @staticmethod
    def get_fix_commands(message: str, os_type: str) -> List[Dict]:
        issue_key = PrinterDiagnostics.classify_printer_issue(message)
        cmds = KnowledgeBase.get_commands_for_issue(issue_key, os_type, 'fix')
        # Skip placeholder commands that need a printer name
        return [c for c in cmds if '[printer-name]' not in c.get('command', '')]

    @staticmethod
    def build_printer_context(message: str, os_type: str) -> Dict:
        issue_key = PrinterDiagnostics.classify_printer_issue(message)
        info = KnowledgeBase.get_issue_info(issue_key) or {}
        return {
            'is_printer_issue': True,
            'issue_key': issue_key,
            'category': 'printer',
            'explanation': info.get('simple_explanation', 'There may be a communication problem with your printer.'),
            'likely_causes': info.get('causes', ['Print spooler issue', 'Printer offline']),
            'diagnostic_commands': PrinterDiagnostics.get_diagnostic_commands(os_type),
            'fix_commands': PrinterDiagnostics.get_fix_commands(message, os_type),
            'diy_tips': [
                'Check that the printer is powered on and connected (USB cable or Wi-Fi).',
                'Open the printer panel and clear any paper jams or low-ink warnings.',
                'On the printer, print a test page from its own menu if available.',
                'Remove and re-add the printer in System Settings → Printers & Scanners.',
            ],
        }
