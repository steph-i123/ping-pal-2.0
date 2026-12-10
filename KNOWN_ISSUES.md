# Known issues

Honest status of the automated tests (`python -m unittest discover -s tests -p "test_*.py"`):
356 tests, 21 currently failing or erroring. They fall into three groups:

- **Needs a real network or macOS** (`test_basic` network tools, `test_light_fixes` Safari/System Settings checks):
  these call real OS tools and fail in a sandbox without internet or without macOS.
- **Older conversation-flow tests** (`test_model_first_architecture`, `test_ollama_first_architecture`):
  written for an earlier version of the approval flow and not yet updated.
- **Parser/classifier checks** (`test_fix_loop` helpers, `test_light_fixes` extraction): stale expectations.

Not yet verified on real hardware: the side icon's cursor tracking and the yellow-button redirect on macOS, Apple Mail attachments, screenshots (Screen Recording permission), printing (CUPS and Windows), live weather lookups, opening real files,
native window behaviour on Windows.

Not built yet: hosted AI service (users currently bring a key), signed installers, calendar/inbox reading,
voice input, privacy policy and terms (these need legal review).
