"""Encrypted storage helpers for custom connector authentication settings."""

import json
from typing import Any

from shared.utils.token_encryption import decrypt_token, encrypt_token


def encrypt_auth_config(config: dict[str, Any]) -> str:
    """Serialize and encrypt a custom connector auth config."""
    if not isinstance(config, dict):
        raise ValueError("Connector auth configuration must be an object")
    ciphertext = encrypt_token(json.dumps(config, separators=(",", ":"), ensure_ascii=False))
    if not ciphertext:
        raise RuntimeError("Connector credential encryption is unavailable")
    return ciphertext


def decrypt_auth_config(value: str | None) -> tuple[dict[str, Any], bool]:
    """Return (auth_config, is_legacy_plaintext).

    Older custom connector rows stored JSON directly in columns whose names
    promised encryption. Recognize those rows only when the value is not a
    Fernet token, then let the caller replace both copies with ciphertext.
    """
    if not value:
        return {}, False

    if value.startswith("gAAAAA"):
        plaintext = decrypt_token(value)
        if plaintext is None:
            raise ValueError("Connector credentials could not be decrypted")
        is_legacy = False
    else:
        plaintext = value
        is_legacy = True

    try:
        config = json.loads(plaintext)
    except (TypeError, ValueError) as exc:
        raise ValueError("Connector credentials are not valid JSON") from exc
    if not isinstance(config, dict):
        raise ValueError("Connector credentials must contain a JSON object")
    return config, is_legacy
