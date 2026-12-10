"""
Conversation coach for Pingpal's technician personality.
Decides whether to ask, answer, diagnose, or fix — and tracks session context.
"""
import re
import logging
from typing import Dict, List

from modules.message_normalizer import MessageNormalizer

logger = logging.getLogger(__name__)


class ConversationCoach:
    """Helps Pingpal behave like a human IT technician in conversation."""

    # Topic-specific questions — NEVER use a one-size-fits-all checklist for every message.
    ISSUE_FOLLOW_UPS = {
        'printer': [
            'When you try to print, does the job stay in the queue, or does nothing appear at all?',
            'Is the printer connected by USB or Wi‑Fi?',
        ],
        'internet': [
            'Are other devices able to get online right now?',
            'Are you on Wi‑Fi or Ethernet?',
        ],
        'wifi': [
            'Can other devices join this same Wi‑Fi network?',
            'Does your computer connect to Wi‑Fi but still have no internet, or can it not join at all?',
        ],
        'slow': [
            'Is the whole computer slow, or mainly one application?',
            'Did this start recently, or has it felt this way for a while?',
        ],
        'password': [
            'Is this for signing into the computer itself, Wi‑Fi, email, or an app?',
        ],
        'email': [
            'Can you open the email app but not send or receive, or can you not sign in at all?',
            'Which email service is this (Gmail, Outlook, iCloud, work)?',
        ],
        'disk': [
            'Are you seeing a low-storage warning, or is something failing to install?',
        ],
        'startup': [
            'Does the computer power on at all — lights, fans, or screen activity?',
            'Is this a laptop or a desktop?',
        ],
        'display': [
            'Is this a laptop screen, or an external monitor?',
            'Do you see any power light on the monitor, and which cable are you using (HDMI or DisplayPort)?',
        ],
        'mouse': [
            'Is the mouse wired, Bluetooth, or using a USB receiver?',
            'Does the pointer move at all, or is it jumpy / lagging?',
        ],
        'keyboard': [
            'Is the keyboard wired, Bluetooth, or using a USB receiver?',
            'Do any keys work at all?',
        ],
    }

    VAGUE_ISSUE_PATTERNS = {
        'printer': [r'\bprinter\b', r'\bwon\'?t print\b', r'\bnot printing\b'],
        'internet': [
            r'\binternet\b', r'\bno (wifi|wi-?fi|connection)\b', r'\boffline\b',
            r'\bcan\'?t connect\b', r'\bcannot connect\b',
            r'\bcutting out\b',
        ],
        'wifi': [r'\bwi-?fi\b', r'\bwifi\b', r'\bwireless\b'],
        'slow': [r'\bslow\b', r'\blaggy\b', r'\bfreez', r'\bhanging\b', r'\bperformance\b'],
        'password': [r'\bpassword\b', r'\blogin\b', r'\bsign.?in\b', r'\blocked out\b'],
        'email': [r'\bemail\b', r'\boutlook\b', r'\bgmail\b'],
        'disk': [r'\bdisk (full|space)\b', r'\bstorage\b', r'\bout of space\b'],
        'startup': [r'\bwon\'?t (turn on|start|boot)\b', r'\bno power\b'],
        'display': [
            r'\bblack screen\b', r'\bblank screen\b', r'\bno signal\b',
            r'\bscreen black\b', r'\bmonitor\b.*\b(blank|black|no signal)\b',
        ],
        'mouse': [r'\bmouse\b'],
        'keyboard': [r'\bkeyboard\b'],
    }

    DETAIL_HINTS = [
        r'\berror\b', r'\bmessage\b', r'\busb\b', r'\bwi-?fi\b', r'\bethernet\b',
        r'\bafter .{0,40}(updat|install|reboot|restart)', r'\bsuddenly\b', r'\balways\b',
        r'\brecently\b', r'\bone (app|program)\b', r'\boffline\b', r'\bonline\b',
        r'\byears? old\b', r'\bother devices?\b', r'\bworks on\b',
        r'\bnetwork printer\b', r'\bwired\b', r'\bwireless\b', r'\bblank\b',
        r'\bwindows update\b', r'\bmacos update\b', r'\bupdated (windows|macos|mac)\b',
        r'\b(phone|tablet|iphone|android).{0,40}work',
        r'\bon wi-?fi\b', r'\bon ethernet\b',
        r'\bit happened\b', r'\bafter that\b', r'\bstill (broken|not working|happening)\b',
        r'\bsame (issue|problem)\b', r'\bdesktop\b', r'\blaptop\b',
        r'\bqueue\b', r'\bnothing (happens|appears)\b',
    ]

    CONTINUATION_PATTERNS = [
        r'\bit happened\b', r'\bafter (that|the|an? |i )\b', r'\bstill\b',
        r'\bsame (issue|problem)\b', r'\balso\b', r'\band then\b',
        r'\bi (tried|checked|noticed)\b', r'^(yes|no)\b',
        r'\bother devices?\b', r'^(wi-?fi|usb|ethernet|wired|wireless|desktop|laptop)\b',
    ]

    EXPLICIT_ACTION_PATTERNS = [
        r'\bclear (my |the )?(temp|temporary|cache|junk)',
        r'\bflush (my |the )?dns\b',
        r'\brestart (the |my )?(print|spooler|computer|wifi)',
        r'\brun (the )?(diagnostic|test|scan|cleanup)',
        r'\bgo ahead\b', r'\byes,? (please|do it|run it)\b',
        r'\bplease (fix|clear|flush|restart|run)\b',
        r'\bcheck (my )?(storage|disk|memory|cpu)\b',
    ]

    SETUP_PATTERNS = [
        r'\b(set ?up|setup|assemble|put .+ together|show me how|walk me through|teach me)\b',
        r'\bnew (computer|pc|laptop|desktop)\b',
        r'\bhow (do|can|to).*(connect|install|set ?up|assemble)\b',
    ]

    GREETING_PATTERNS = [
        r'^(hi|hello|hey|hiya|yo|good (morning|afternoon|evening))\b',
    ]

    CASUAL_PATTERNS = [
        r'^(thanks|thank you|thx|ty|ok|okay|cool|great|bye|goodbye)\b',
    ]

    @classmethod
    def detect_issue_category(cls, text: str) -> str:
        lower = MessageNormalizer.normalize(text or '')
        scores = {}
        for category, patterns in cls.VAGUE_ISSUE_PATTERNS.items():
            score = sum(1 for pattern in patterns if re.search(pattern, lower, re.I))
            if score:
                scores[category] = score
        if not scores:
            return 'none'
        return max(scores, key=scores.get)

    @classmethod
    def build_memory(
        cls,
        conversation_history: List[Dict],
        current_message: str,
        os_type: str,
        conversation_intent: str = None,
    ) -> Dict:
        """Build a compact conversation memory for prompts and local decisions."""
        history = conversation_history or []
        normalized = MessageNormalizer.normalize(current_message)
        combined_user = ' '.join((item.get('user_message') or '') for item in history)
        combined_bot = ' '.join((item.get('bot_response') or '') for item in history)
        user_side = f'{combined_user} {current_message}'.strip()

        category = cls.detect_issue_category(user_side)
        prior_category = cls.detect_issue_category(combined_user)
        current_category = cls.detect_issue_category(current_message)
        turn_count = len(history)

        is_continuation = any(
            re.search(pattern, normalized, re.I) for pattern in cls.CONTINUATION_PATTERNS
        )
        is_new_issue = (
            current_category not in ('none',)
            and prior_category not in ('none',)
            and current_category != prior_category
            and not is_continuation
            and turn_count > 0
            and len(normalized.split()) > 4
        )

        if is_continuation and prior_category != 'none':
            category = prior_category
        elif not is_new_issue and turn_count > 0 and prior_category != 'none' and current_category == 'none':
            category = prior_category
        elif is_new_issue:
            category = current_category

        known_facts = cls._extract_known_facts(user_side, os_type)
        # Apply short follow-up answers to structured state
        if is_continuation or conversation_intent == 'follow_up':
            known_facts.update(cls._facts_from_short_answer(normalized, combined_bot, category))

        asked_questions = cls._extract_asked_questions(combined_bot)
        detail_count = sum(1 for pattern in cls.DETAIL_HINTS if re.search(pattern, MessageNormalizer.normalize(user_side), re.I))
        explicit_action = any(re.search(pattern, normalized, re.I) for pattern in cls.EXPLICIT_ACTION_PATTERNS)

        mode = cls.decide_mode(
            current_message=current_message,
            normalized=normalized,
            category=category,
            known_facts=known_facts,
            detail_count=detail_count,
            turn_count=turn_count,
            explicit_action=explicit_action,
            is_continuation=is_continuation,
            conversation_intent=conversation_intent,
        )

        follow_ups = cls.suggest_follow_ups(category, asked_questions, known_facts) if mode == 'ask' else []

        memory = {
            'issue_category': category,
            'known_facts': known_facts,
            'asked_questions': asked_questions,
            'follow_ups': follow_ups,
            'mode': mode,
            'detail_count': detail_count,
            'turn_count': turn_count,
            'explicit_action': explicit_action,
            'is_continuation': is_continuation,
            'is_new_issue': is_new_issue,
            'normalized_message': normalized,
            'conversation_intent': conversation_intent,
            'summary': cls._build_summary(category, known_facts, turn_count, os_type),
            'structured_issue': {
                'current_issue': category if category != 'none' else None,
                'device_type': known_facts.get('device_type'),
                'operating_system': os_type,
                'connection_type': known_facts.get('connection') or known_facts.get('network_type'),
                'symptoms': known_facts.get('status') or known_facts.get('scope'),
                'error_messages': known_facts.get('has_error'),
                'trigger': known_facts.get('trigger'),
                'resolved': False,
            },
        }
        logger.info(
            "Conversation memory mode=%s intent=%s category=%s continuation=%s new_issue=%s facts=%s",
            mode,
            conversation_intent,
            category,
            is_continuation,
            is_new_issue,
            list(known_facts.keys()),
        )
        return memory

    @classmethod
    def decide_mode(
        cls,
        current_message: str,
        normalized: str,
        category: str,
        known_facts: Dict,
        detail_count: int,
        turn_count: int,
        explicit_action: bool,
        is_continuation: bool = False,
        conversation_intent: str = None,
    ) -> str:
        intent = conversation_intent or ''

        if intent in ('greeting', 'casual'):
            return 'chat'
        if intent == 'non_it':
            return 'chat'
        if intent in ('informational', 'setup') or any(re.search(p, normalized, re.I) for p in cls.SETUP_PATTERNS):
            return 'answer'
        if intent == 'unclear' and not is_continuation:
            return 'clarify'
        if any(re.search(p, normalized, re.I) for p in cls.GREETING_PATTERNS):
            return 'chat'
        if any(re.search(p, normalized, re.I) for p in cls.CASUAL_PATTERNS):
            return 'chat'
        if re.search(r'\b(what is|what are|what does|explain|define)\b', normalized):
            return 'answer'

        if explicit_action or intent == 'fix':
            if re.search(r'\bcheck (my )?(storage|disk|memory|cpu|network|dns)\b', normalized) or intent == 'diagnostic':
                return 'diagnose'
            return 'fix'
        if intent == 'diagnostic':
            return 'diagnose'

        if intent == 'follow_up' or is_continuation:
            if detail_count >= 1 or len(known_facts) >= 2:
                return 'diagnose'
            return 'ask' if category != 'none' else 'clarify'

        # Real troubleshooting with missing details → ask 1–2 relevant questions
        if intent == 'troubleshooting' or (
            category != 'none'
            and re.search(r'\b(won\'?t|not working|broken|slow|error|problem|issue|black screen|froze)\b', normalized)
        ):
            if detail_count < 1 and not explicit_action:
                return 'ask'
            return 'diagnose'

        if category != 'none' and detail_count < 1 and turn_count == 0 and intent not in (
            'setup', 'informational', 'greeting', 'casual', 'diagnostic', 'fix'
        ):
            return 'ask'

        return 'answer' if intent in ('setup', 'informational') else 'chat'

    @classmethod
    def suggest_follow_ups(cls, category: str, asked_questions: List[str], known_facts: Dict) -> List[str]:
        if category in ('none', 'generic'):
            return []
        candidates = list(cls.ISSUE_FOLLOW_UPS.get(category, []))
        asked_blob = ' '.join(asked_questions).lower()
        filtered = []
        for question in candidates:
            q_lower = question.lower()
            already_asked = any(key in asked_blob for key in cls._question_keys(q_lower))
            contradicted = cls._question_answered_by_facts(q_lower, known_facts)
            if not already_asked and not contradicted:
                filtered.append(question)
        return filtered[:2]

    @classmethod
    def build_ask_response(cls, memory: Dict, user_message: str, os_type: str) -> str:
        """Natural clarifying response for a real troubleshooting topic — never a generic checklist."""
        category = memory.get('issue_category', 'none')
        follow_ups = memory.get('follow_ups') or cls.suggest_follow_ups(
            category, memory.get('asked_questions') or [], memory.get('known_facts') or {}
        )

        if memory.get('mode') == 'clarify' or category in ('none', 'generic') or not follow_ups:
            return (
                "What would you like me to fix? Tell me what the computer is doing, "
                "or send me the error message you see."
            )

        openings = {
            'printer': "I can help with that.",
            'internet': "Let's narrow down the connection problem.",
            'wifi': "Let's sort out the Wi‑Fi issue.",
            'slow': "Got it — slow computers are frustrating.",
            'email': "Let's figure out what's going on with email.",
            'password': "I can help with the sign-in problem.",
            'disk': "Let's look at the storage issue.",
            'startup': "Okay, let's figure out why it isn't starting normally.",
            'display': "A black screen with the computer on usually points to the display path.",
            'mouse': "I can help with the mouse.",
            'keyboard': "I can help with the keyboard.",
        }
        opening = openings.get(category, "Sure, let's take a look.")
        lines = [opening, '']
        if len(follow_ups) == 1:
            lines.append(follow_ups[0])
        else:
            lines.append(f"{follow_ups[0]} Also, {follow_ups[1][0].lower() + follow_ups[1][1:]}")
        return '\n'.join(lines)

    @classmethod
    def build_chat_response(cls, intent: str, user_message: str, os_type: str) -> str:
        os_label = os_type or "your computer"
        if "mac" in os_label.lower() or "darwin" in os_label.lower():
            os_label = "Mac"
        elif "win" in os_label.lower():
            os_label = "Windows"
        elif "linux" in os_label.lower():
            os_label = "Linux"

        if intent == 'greeting':
            return (
                f"Hey — I'm Pingpal, your local fix desk on this {os_label}. "
                "What's acting up? Slow PC, Wi‑Fi, sound, printer, updates — describe it in your own words."
            )
        if intent == 'casual':
            lower = (user_message or '').lower()
            if re.search(r'\b(thanks|thank you|thx|ty)\b', lower):
                return "You're welcome. If anything else acts up, just tell me."
            if re.search(r'\b(bye|goodbye|later)\b', lower):
                return "Take care. I'm here whenever you need help."
            return "Sounds good. Anything else you want to check?"
        if intent == 'non_it':
            return (
                "Sure — we can talk about that. If a computer thing pops up later, I'm here for that too."
            )
        if intent == 'unclear':
            return (
                "What would you like me to fix? Tell me what the computer is doing, "
                "or send me the error message you see."
            )
        return "Tell me a bit more about what you need help with."

    @classmethod
    def prompt_block(cls, memory: Dict) -> str:
        facts = memory.get('known_facts') or {}
        fact_lines = '\n'.join(f'- {key}: {value}' for key, value in facts.items()) or '- (none yet)'
        asked = memory.get('asked_questions') or []
        asked_lines = '\n'.join(f'- {q}' for q in asked[:8]) or '- (none yet)'
        follow_ups = memory.get('follow_ups') or []
        follow_lines = '\n'.join(f'- {q}' for q in follow_ups) or '- (none)'
        issue = memory.get('structured_issue') or {}
        return f"""
**CONVERSATION MEMORY**
Mode: {memory.get('mode')}
Conversation intent: {memory.get('conversation_intent')}
Issue category: {memory.get('issue_category')}
Continuation of same issue: {memory.get('is_continuation')}
New issue started: {memory.get('is_new_issue')}
Normalized message (for meaning only): {memory.get('normalized_message')}
Summary: {memory.get('summary')}
Structured issue state: {issue}

Known facts:
{fact_lines}

Questions already asked (do not repeat):
{asked_lines}

Suggested follow-ups if still asking:
{follow_lines}

**BEHAVIOR**
- Speak like a friendly experienced IT technician.
- Answer clear setup/info questions immediately with useful steps.
- Ask at most one or two relevant questions, and only when needed.
- Never use a generic four-question troubleshooting checklist.
- Never start every reply with "I'm happy to help."
- Do not dump raw command output into the chat reply.
- Commands support the conversation; they do not replace it.
"""

    @classmethod
    def _facts_from_short_answer(cls, normalized: str, last_bot: str, category: str) -> Dict:
        facts = {}
        bot_lower = (last_bot or '').lower()
        if re.search(r'\bwi-?fi\b', normalized):
            if 'printer' in bot_lower or category == 'printer':
                facts['connection'] = 'Wi-Fi'
            else:
                facts['network_type'] = 'Wi-Fi'
        if 'usb' in normalized:
            facts['connection'] = 'USB'
        if 'ethernet' in normalized or normalized == 'wired':
            facts['network_type'] = 'Ethernet'
        if normalized in ('desktop', 'laptop'):
            facts['device_type'] = normalized
        if normalized in ('yes', 'no'):
            facts['last_yes_no'] = normalized
        if 'one app' in normalized or 'one program' in normalized:
            facts['scope'] = 'one program'
        if 'everything' in normalized:
            facts['scope'] = 'system-wide'
        return facts

    @classmethod
    def _extract_known_facts(cls, text: str, os_type: str) -> Dict:
        lower = MessageNormalizer.normalize(text or '')
        facts = {'os': os_type}
        if re.search(r'\busb\b', lower):
            facts['connection'] = 'USB'
        if re.search(r'\b(network|wi-?fi|wireless) printer\b', lower):
            facts['connection'] = 'network/Wi-Fi'
        if re.search(r'\bethernet\b|\bwired\b', lower):
            facts['network_type'] = 'Ethernet'
        if re.search(r'\bwi-?fi\b|\bwireless\b', lower):
            facts['network_type'] = facts.get('network_type') or 'Wi-Fi'
        if re.search(r'\boffline\b', lower):
            facts['status'] = 'shows offline'
        if re.search(r'\berror\b', lower):
            facts['has_error'] = 'user mentioned an error'
        if re.search(r'\bafter (an? )?(windows |macos |mac )?update', lower) or re.search(
            r'\bupdated (windows|macos|mac|the (computer|system))\b', lower
        ):
            facts['trigger'] = 'started after an update'
        if re.search(r'\bsuddenly\b', lower):
            facts['onset'] = 'sudden'
        if re.search(r'\brecently\b', lower):
            facts['onset'] = 'recent'
        if re.search(r'\balways\b', lower):
            facts['onset'] = 'long-standing'
        if re.search(r'\bother devices?\b', lower):
            facts['other_devices_mentioned'] = 'yes'
        if re.search(r'\bone (app|program)\b', lower):
            facts['scope'] = 'one program'
        if re.search(r'\beverything\b.*\bslow\b|\bslow\b.*\beverything\b', lower):
            facts['scope'] = 'system-wide'
        if re.search(r'\bdesktop\b', lower):
            facts['device_type'] = 'desktop'
        if re.search(r'\blaptop\b', lower):
            facts['device_type'] = 'laptop'
        return facts

    @classmethod
    def _extract_asked_questions(cls, bot_text: str) -> List[str]:
        if not bot_text:
            return []
        questions = []
        for raw in re.split(r'[\n•\-]+', bot_text):
            line = raw.strip()
            if '?' in line and len(line) > 8:
                questions.append(line)
        questions.extend(re.findall(r'[^?\n]{8,}\?', bot_text))
        seen = set()
        unique = []
        for q in questions:
            key = q.lower().strip()
            if key not in seen:
                seen.add(key)
                unique.append(q.strip())
        return unique[:12]

    @classmethod
    def _question_keys(cls, question_lower: str) -> List[str]:
        keys = []
        mapping = {
            'other devices': ['other device'],
            'wi-fi or ethernet': ['wi-fi', 'wifi', 'ethernet'],
            'usb or network': ['usb', 'network', 'wi-fi', 'wifi'],
            'usb or wi': ['usb', 'wi-fi', 'wifi'],
            'error': ['error'],
            'offline': ['offline'],
            'always been slow': ['always', 'recently'],
            'one program': ['one program', 'one app', 'entire computer', 'whole computer'],
            'how old': ['how old', 'years old'],
            'laptop or desktop': ['laptop', 'desktop'],
            'queue': ['queue'],
        }
        for label, fragments in mapping.items():
            if any(fragment in question_lower for fragment in fragments):
                keys.extend(fragments)
        return keys or [question_lower[:24]]

    @classmethod
    def _question_answered_by_facts(cls, question_lower: str, known_facts: Dict) -> bool:
        if ('usb' in question_lower or 'wi-fi' in question_lower or 'wifi' in question_lower) and 'connection' in known_facts:
            return True
        if ('wi-fi' in question_lower or 'ethernet' in question_lower) and 'network_type' in known_facts:
            return True
        if 'slow' in question_lower and 'onset' in known_facts:
            return True
        if ('one application' in question_lower or 'one app' in question_lower or 'whole computer' in question_lower) and 'scope' in known_facts:
            return True
        if 'offline' in question_lower and known_facts.get('status') == 'shows offline':
            return True
        if 'laptop' in question_lower and 'desktop' in question_lower and 'device_type' in known_facts:
            return True
        if 'update' in question_lower and 'trigger' in known_facts:
            return True
        return False

    @classmethod
    def _build_summary(cls, category: str, known_facts: Dict, turn_count: int, os_type: str) -> str:
        if category in ('none', 'generic'):
            base = f'General conversation on {os_type}'
        else:
            base = f'Working on a {category} issue on {os_type}'
        parts = [base]
        if turn_count:
            parts.append(f'after {turn_count} earlier exchange(s)')
        for key, value in known_facts.items():
            if key == 'os':
                continue
            parts.append(f'{key}={value}')
        return '; '.join(parts)
