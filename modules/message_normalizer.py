"""
Normalize casual wording and typos for classification only.
The original user message stays unchanged in the UI and history.
"""
import re


class MessageNormalizer:
    """Lightweight slang/typo normalization for intent detection."""

    REPLACEMENTS = [
        (r'\bu\b', 'you'),
        (r'\bur\b', 'your'),
        (r'\bu\'?re\b', 'you are'),
        (r'\bim\b', "i'm"),
        (r'\bi\'?m\b', "i'm"),
        (r'\bpc\b', 'computer'),
        (r'\blappy\b', 'laptop'),
        (r'\bwifi\b', 'wi-fi'),
        (r'\bwont\b', "won't"),
        (r'\bcant\b', "can't"),
        (r'\bdont\b', "don't"),
        (r'\bdidn\'?t\b', "didn't"),
        (r'\bisnt\b', "isn't"),
        (r'\barent\b', "aren't"),
        (r'\bidk\b', "i don't know"),
        (r'\bpls\b', 'please'),
        (r'\bplz\b', 'please'),
        (r'\bmsg\b', 'message'),
        (r'\btemp files?\b', 'temporary files'),
        (r'\bjunk files?\b', 'temporary files'),
        (r'\bmad slow\b', 'very slow'),
        (r'\bhella slow\b', 'very slow'),
        (r'\bactin[g]? weird\b', 'acting weird'),
        (r'\bwats\b', "what's"),
        (r'\bwhats\b', "what's"),
        (r'\btho\b', 'though'),
        (r'\bnvm\b', 'never mind'),
        (r'\bthx\b', 'thanks'),
        (r'\bty\b', 'thanks'),
        (r'\brn\b', 'right now'),
        (r'\bhow i\b', 'how do i'),
        (r'\bput it together\b', 'set up and assemble'),
        (r'\bput together\b', 'assemble'),
    ]

    @classmethod
    def normalize(cls, text: str) -> str:
        if not text:
            return ''
        normalized = text.strip()
        # Collapse repeated punctuation / whitespace
        normalized = re.sub(r'[!]{2,}', '!', normalized)
        normalized = re.sub(r'[?]{2,}', '?', normalized)
        normalized = re.sub(r'\s+', ' ', normalized)
        lower = normalized.lower()
        for pattern, replacement in cls.REPLACEMENTS:
            lower = re.sub(pattern, replacement, lower, flags=re.I)
        return lower.strip()
