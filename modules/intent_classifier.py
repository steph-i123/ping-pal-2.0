"""
Intent classification for Pingpal chat messages.
"""
import re
import logging

from modules.message_normalizer import MessageNormalizer

logger = logging.getLogger(__name__)


class IntentClassifier:
    """
    Classifies user intent into conversation-friendly categories:
    greeting, casual, informational, setup, troubleshooting, diagnostic,
    fix, follow_up, unclear, non_it
    """

    GREETING_PATTERNS = [
        r'^(hi|hello|hey|hiya|yo|good (morning|afternoon|evening)|howdy)\b',
        r'^(hi|hello|hey)[,!.\s]*$',
    ]

    CASUAL_PATTERNS = [
        r'^(thanks|thank you|thx|ty|appreciate it)\b',
        r'^(ok|okay|cool|great|awesome|perfect|got it|sounds good)\b',
        r'^(bye|goodbye|see you|later)\b',
        r'^(lol|haha|nice|sweet)\b',
    ]

    SETUP_PATTERNS = [
        r'\b(set ?up|setup|assemble|put .+ together|install|connect|hook up|plug in)\b',
        r'\bnew (computer|pc|laptop|desktop|monitor)\b',
        r'\bhow (do|can|to|should).*(connect|set ?up|install|assemble|pair)\b',
        r'\bshow me how\b',
        r'\bwalk me through\b',
        r'\bteach me how\b',
    ]

    INFORMATIONAL_PATTERNS = [
        r'\bwhat (is|are|does|do)\b',
        r'\bexplain\b',
        r'\bdefine\b',
        r'\bwhat does .+ mean\b',
        r'\btell me about\b',
        r'\bdifference between\b',
    ]

    TROUBLESHOOTING_PATTERNS = [
        r'\b(won\'?t|will not|not|isn\'?t|doesn\'?t|cant|can\'?t)\b.+\b(print|work|open|start|boot|connect)\b',
        r'\b(broken|issue|problem|error|weird|acting up|keeps|cutting out|froze|freezing)\b',
        r'\b(slow|laggy|black screen|blank screen|no signal|overheat)\b',
        r'\bwhat\'?s wrong\b',
        r'\bwifi not working\b',
        r'\binternet (is )?(down|not working|keeps)\b',
        r'\bprinter (won\'?t|wont|not)\b',
        r'\bmouse acting\b',
        r'\bscreen black\b',
    ]

    DIAGNOSTIC_PATTERNS = [
        r'\b(check|test|verify|diagnose|inspect|look at|show me)\b.+\b(disk|storage|memory|cpu|network|dns|wifi|wi-fi|process)\b',
        r'\bcheck (my |the )?(storage|disk|memory|cpu|network|internet|dns)\b',
        r'\brun (a )?diagnostic\b',
        r'\bwhy is (my )?(internet|computer|wifi|wi-fi|pc)\b',
    ]

    FIX_PATTERNS = [
        r'\b(clear|flush|restart|reset|fix|repair)\b.+\b(temp|temporary|cache|dns|spooler|print service|wifi|wi-fi)\b',
        r'\bclear (my |the )?(temp|temporary|junk|cache)\b',
        r'\bflush (my |the )?dns\b',
        r'\bfix (my |the |this )?(printer|internet|wifi|wi-fi|computer)\b',
    ]

    UNCLEAR_ACTION_PATTERNS = [
        r'^(can you|can u|please )?fix( this| it)?\??$',
        r'^(help|help me)\??$',
        r'^(do something|make it work)\??$',
    ]

    NON_IT_PATTERNS = [
        r'\b(recipe|weather|joke|movie|sports|homework|math problem)\b',
        r'\bwrite (me )?(a )?poem\b',
    ]

    @staticmethod
    def classify_intent(user_message: str, conversation_history=None) -> dict:
        """Classify user intent from their message (and optional history)."""
        original = (user_message or '').strip()
        if not original:
            return IntentClassifier._result('unclear', 'low', 'Empty message', original, '')

        normalized = MessageNormalizer.normalize(original)
        history = conversation_history or []

        # Follow-up short answers while an issue is active
        if IntentClassifier._is_follow_up(normalized, history):
            return IntentClassifier._result(
                'follow_up', 'high', 'Short contextual answer to prior question', original, normalized
            )

        for pattern in IntentClassifier.GREETING_PATTERNS:
            if re.search(pattern, normalized, re.I):
                return IntentClassifier._result('greeting', 'high', f'greeting:{pattern}', original, normalized)

        for pattern in IntentClassifier.CASUAL_PATTERNS:
            if re.search(pattern, normalized, re.I):
                return IntentClassifier._result('casual', 'high', f'casual:{pattern}', original, normalized)

        for pattern in IntentClassifier.NON_IT_PATTERNS:
            if re.search(pattern, normalized, re.I):
                return IntentClassifier._result('non_it', 'medium', f'non_it:{pattern}', original, normalized)

        for pattern in IntentClassifier.UNCLEAR_ACTION_PATTERNS:
            if re.search(pattern, normalized, re.I):
                return IntentClassifier._result(
                    'unclear', 'medium', 'Vague action request without problem details', original, normalized
                )

        scores = {
            'setup': IntentClassifier._pattern_score(normalized, IntentClassifier.SETUP_PATTERNS),
            'informational': IntentClassifier._pattern_score(normalized, IntentClassifier.INFORMATIONAL_PATTERNS),
            'troubleshooting': IntentClassifier._pattern_score(normalized, IntentClassifier.TROUBLESHOOTING_PATTERNS),
            'diagnostic': IntentClassifier._pattern_score(normalized, IntentClassifier.DIAGNOSTIC_PATTERNS),
            'fix': IntentClassifier._pattern_score(normalized, IntentClassifier.FIX_PATTERNS),
        }

        # Boosts for common phrases
        if re.search(r'\b(new computer|put .+ together|assemble|set ?up)\b', normalized):
            scores['setup'] += 3
        if re.search(r'\bwhat (is|are|does)\b', normalized):
            scores['informational'] += 2
        if re.search(r'\b(very )?slow\b|\bmad slow\b|\bfreeze|froze\b', normalized):
            scores['troubleshooting'] += 2
        if re.search(r'\bcheck (my )?storage\b|\bdisk space\b', normalized):
            scores['diagnostic'] += 3
        if re.search(r'\bclear .*(temp|temporary|junk|cache)\b', normalized):
            scores['fix'] += 3

        best_type = max(scores, key=scores.get)
        best_score = scores[best_type]

        if best_score <= 0:
            intent_type = 'unclear'
            confidence = 'low'
        else:
            intent_type = best_type
            second = sorted(scores.values(), reverse=True)[1]
            confidence = 'high' if best_score >= 2 and best_score > second else 'medium'

        # Map legacy aliases used elsewhere
        legacy = {
            'informational': 'informational',
            'setup': 'informational',  # handled as instructional answer path
            'troubleshooting': 'fix',
            'diagnostic': 'diagnostic',
            'fix': 'fix',
        }

        result = IntentClassifier._result(
            intent_type, confidence, f'scores={scores}', original, normalized
        )
        result['legacy_intent'] = legacy.get(intent_type, 'unclear')
        result['conversation_intent'] = intent_type
        logger.info(
            "Intent classified as %s (legacy=%s, %s): %s | normalized=%r",
            intent_type,
            result['legacy_intent'],
            confidence,
            result['reasoning'],
            normalized[:120],
        )
        return result

    @staticmethod
    def _is_follow_up(normalized: str, history: list) -> bool:
        if not history:
            return False
        words = normalized.split()
        if len(words) > 8:
            return False
        # Very short replies that answer a prior bot question
        last_bot = (history[-1].get('bot_response') or '') if history else ''
        if '?' not in last_bot:
            return False
        short_answers = {
            'wifi', 'wi-fi', 'usb', 'ethernet', 'wired', 'wireless', 'yes', 'no',
            'desktop', 'laptop', 'mac', 'windows', 'both', 'one app', 'everything',
            'suddenly', 'recently', 'always', 'network',
        }
        if normalized in short_answers:
            return True
        if len(words) <= 4 and not re.search(
            r'\b(hello|thanks|what is|how do|check|clear|fix)\b', normalized
        ):
            # Likely answering a clarifying question
            if re.search(r'\b(usb|wi-?fi|ethernet|desktop|laptop|error|offline|yes|no)\b', normalized):
                return True
        return False

    @staticmethod
    def _pattern_score(text: str, patterns: list) -> int:
        score = 0
        for pattern in patterns:
            if re.search(pattern, text, re.I):
                score += 1
        return score

    @staticmethod
    def _result(intent_type, confidence, reasoning, original, normalized):
        return {
            'intent_type': intent_type,
            'confidence': confidence,
            'reasoning': reasoning,
            'original_message': original,
            'normalized_message': normalized,
            # Compatibility with older diagnostic/fix branching
            'informational_score': 1 if intent_type in ('informational', 'setup') else 0,
            'diagnostic_score': 1 if intent_type == 'diagnostic' else 0,
            'fix_score': 1 if intent_type in ('fix', 'troubleshooting') else 0,
        }
