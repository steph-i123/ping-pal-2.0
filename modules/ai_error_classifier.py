"""
Classify AI provider errors into user-safe messages without exposing secrets.
"""
import logging
import re

logger = logging.getLogger(__name__)


class AIErrorClassifier:
    """Maps OpenAI/provider exceptions into structured, user-facing reasons."""

    @staticmethod
    def classify(error, configured_key_present=True) -> dict:
        """
        Return:
        {
          'error_code': str,
          'user_message': str,
          'safe_description': str,
          'exception_type': str,
          'fallback_mode': 'support_knowledge' | 'configuration' | 'retry' | 'generic'
        }
        """
        exception_type = type(error).__name__ if error is not None else 'Unknown'
        text = f"{exception_type}: {error}".lower() if error is not None else ''
        text = AIErrorClassifier._redact_secrets(text)

        if not configured_key_present:
            return AIErrorClassifier._result(
                'missing_api_key',
                "Pingpal’s AI service has not been configured yet. Add a valid API key in the application settings.",
                'OpenAI API key is missing or unset',
                exception_type,
                'configuration',
            )

        checks = [
            (
                ('authentication', 'invalid_api_key', 'incorrect api key', '401', 'unauthorized'),
                'authentication_error',
                "Pingpal could not authenticate with the AI provider. Check that the API key is valid.",
                'configuration',
            ),
            (
                ('insufficient_quota', 'billing', 'quota', 'payment required', '402', 'credit', 'plan and billing'),
                'billing_or_quota',
                "Pingpal’s AI usage limit has been reached. Check the AI provider account and billing status.",
                'configuration',
            ),
            (
                ('rate limit', 'rate_limit', '429', 'too many requests'),
                'rate_limit',
                "Pingpal’s AI service is temporarily busy. Please wait a moment and try again.",
                'retry',
            ),
            (
                ('timeout', 'timed out', 'deadline exceeded'),
                'timeout',
                "The AI service took too long to respond. Please try again.",
                'retry',
            ),
            (
                ('model', 'does not exist', 'not found', 'model_not_found'),
                'model_unavailable',
                "The configured AI model is unavailable right now. Please try again later or update the model setting.",
                'retry',
            ),
            (
                ('json', 'invalid request', 'malformed', 'bad request'),
                'malformed_request',
                "Pingpal sent a request the AI provider could not process. Please try again.",
                'retry',
            ),
            (
                ('connection', 'network', 'name or service not known', 'failed to establish', 'unreachable'),
                'network_failure',
                "Pingpal could not reach the AI provider. Your internet may still be working, but the provider connection failed.",
                'support_knowledge',
            ),
            (
                ('service unavailable', '502', '503', '504', 'internal server error'),
                'provider_unavailable',
                "The AI provider is temporarily unavailable. Please try again in a few moments.",
                'support_knowledge',
            ),
        ]

        for markers, code, message, fallback_mode in checks:
            if any(marker in text for marker in markers):
                return AIErrorClassifier._result(
                    code,
                    message,
                    AIErrorClassifier._safe_detail(text),
                    exception_type,
                    fallback_mode,
                )

        return AIErrorClassifier._result(
            'unknown_provider_error',
            "Pingpal could not complete the AI request. Please try again, or use the built-in guides and quick tools.",
            AIErrorClassifier._safe_detail(text) or 'Unknown AI provider error',
            exception_type,
            'support_knowledge',
        )

    @staticmethod
    def _result(error_code, user_message, safe_description, exception_type, fallback_mode):
        return {
            'error_code': error_code,
            'user_message': user_message,
            'safe_description': safe_description,
            'exception_type': exception_type,
            'fallback_mode': fallback_mode,
        }

    @staticmethod
    def _redact_secrets(text: str) -> str:
        if not text:
            return ''
        text = re.sub(r'sk-[a-zA-Z0-9_\-]{8,}', 'sk-***REDACTED***', text)
        text = re.sub(r'Bearer\s+[A-Za-z0-9\-._~+/]+=*', 'Bearer ***REDACTED***', text, flags=re.I)
        return text

    @staticmethod
    def _safe_detail(text: str) -> str:
        cleaned = AIErrorClassifier._redact_secrets(text or '')
        return cleaned[:240]
