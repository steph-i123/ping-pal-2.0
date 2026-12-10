"""
Future user-supplied cloud API keys (design only — not implemented insecurely).

Do not store API keys in browser JavaScript or localStorage.
A future version may support user-provided keys with these requirements:

1. Encryption at rest
   - Encrypt keys with a server-side key-encryption key (KEK) before writing
     to the database.
   - Never store plaintext API keys in SQLite/Postgres.

2. Scoped per account
   - Bind each encrypted key blob to the authenticated user id.
   - Reject cross-account use of keys.

3. Excluded from logs
   - Redact Authorization headers and key-shaped strings in all loggers.
   - Never include keys in error responses returned to the browser.

4. Removable by the user
   - Provide a settings action that deletes the encrypted key row.
   - Clearing the key must immediately stop cloud provider calls for that user.

5. Backend-only use
   - Only the Flask/backend process may decrypt and send the key to a provider.
   - The browser receives only provider status (local/cloud/disabled), never the key.

6. Explicit opt-in
   - Cloud providers remain off unless ALLOW_PAID_PROVIDER=true and the user
     explicitly selects a cloud provider and supplies a key.

This module intentionally contains no runtime key storage implementation.
"""
