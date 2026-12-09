"""One-time, idempotent migration of legacy OAuth credentials to Fernet encryption.

Run from the backend directory:
    python scripts/migrate_oauth_credentials_encryption.py          # dry run
    python scripts/migrate_oauth_credentials_encryption.py --apply   # persist

The script never prints credential values. It rolls back by default and aborts
the entire transaction if it encounters an unreadable or suspicious value.
Set the same persistent DATA_ENCRYPTION_KEY used by the target application
for both dry-run and apply; auto-generated development keys are rejected.
Take a verified database backup and complete an isolated restore before using --apply.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
from typing import Callable, Optional, Tuple


def migrate_oauth_token_value(
    value: Optional[str],
    decrypt: Callable[[str], Optional[str]],
    encrypt: Callable[[str], Optional[str]],
) -> Tuple[Optional[str], bool]:
    """Return an encrypted value and whether it was migrated.

    Fernet tokens use the stable `gAAAAA` URL-safe token prefix. If a value
    has that prefix but cannot be decrypted, treat it as corruption/key
    mismatch and fail closed instead of encrypting ciphertext a second time.
    """
    if not value:
        return value, False

    plaintext = decrypt(value)
    if plaintext is not None:
        return value, False

    if value.startswith("gAAAAA"):
        raise RuntimeError("Existing Fernet-looking OAuth token cannot be decrypted")

    encrypted = encrypt(value)
    if not encrypted:
        raise RuntimeError("OAuth token encryption returned an empty value")
    return encrypted, True


def _decode_legacy_json_object(value: str) -> dict:
    """Decode a legacy JSON object stored as raw JSON or strict Base64 JSON."""
    try:
        decoded = json.loads(value)
    except (TypeError, ValueError):
        decoded = None
    if isinstance(decoded, dict):
        return decoded
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
        decoded = json.loads(raw.decode("utf-8"))
    except (binascii.Error, UnicodeEncodeError, UnicodeDecodeError, TypeError, ValueError):
        decoded = None
    if isinstance(decoded, dict):
        return decoded
    raise RuntimeError("Legacy credential value is not a readable JSON object")


def migrate_json_credential_value(value, decrypt, encrypt):
    """Encrypt one legacy JSON credential object and validate current Fernet data."""
    if not value:
        return value, False
    if value.startswith("gAAAAA"):
        plaintext = decrypt(value)
        if plaintext is None:
            raise RuntimeError("Existing Fernet-looking credential cannot be decrypted")
        try:
            decoded = json.loads(plaintext)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("Existing Fernet credential is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise RuntimeError("Existing Fernet credential is not a JSON object")
        return value, False
    credentials = _decode_legacy_json_object(value)
    encrypted = encrypt(json.dumps(credentials))
    if not encrypted:
        raise RuntimeError("Credential encryption returned an empty value")
    return encrypted, True


def migrate_channel_credential_value(value, decrypt, encrypt):
    """Re-encrypt a legacy channel token while validating existing Fernet data."""
    if not value:
        return value, False
    plaintext = decrypt(value)
    if plaintext is None:
        if value.startswith("gAAAAA"):
            raise RuntimeError("Existing Fernet channel token cannot be decrypted")
        raise RuntimeError("Legacy channel token cannot be decrypted safely")
    if value.startswith("gAAAAA"):
        return value, False
    encrypted = encrypt(plaintext)
    if not encrypted:
        raise RuntimeError("Channel token encryption returned an empty value")
    return encrypted, True


def require_explicit_encryption_key(settings: object) -> None:
    """Reject auto-generated or short keys before opening the database.

    In development, Settings may generate an ephemeral DATA_ENCRYPTION_KEY.
    Persisting credentials encrypted with that key would make them unreadable
    after the process exits, so even dry-runs require an explicitly supplied
    stable key. Pydantic v2's model_fields_set records values supplied by the
    environment, dotenv file, or constructor rather than generated defaults.
    """
    key = getattr(settings, "DATA_ENCRYPTION_KEY", None)
    fields_set = getattr(settings, "model_fields_set", set())
    if "DATA_ENCRYPTION_KEY" not in fields_set or not isinstance(key, str) or not key:
        raise RuntimeError(
            "DATA_ENCRYPTION_KEY must be explicitly configured in the process "
            "environment or backend .env file before running this migration. "
            "Auto-generated development keys are not safe for persistent data."
        )
    if len(key) < 32:
        raise RuntimeError(
            "DATA_ENCRYPTION_KEY must contain at least 32 characters before "
            "running this migration."
        )


def run_migration(apply: bool = False) -> dict:
    # Fail before constructing a database session. Settings can auto-generate
    # a development key; that key must never be used for a persistent migration.
    from app.config import get_settings

    settings = get_settings()
    require_explicit_encryption_key(settings)
    if getattr(settings, "is_test", False):
        raise RuntimeError("Credential migration is disabled in ENVIRONMENT=test")

    from database.base import SessionLocal
    from database.models.core import OAuthAccount
    from database.models.integration import Integration, RESTConnector
    from database.models.voice_channel import VoiceChannelConfig
    from database.models.sms_channel import SMSChannelConfig
    from shared.utils.token_encryption import decrypt_channel_credential, decrypt_token, encrypt_token

    db = SessionLocal()
    counts = {
        "oauth_accounts_scanned": 0,
        "oauth_token_fields_migrated": 0,
        "integrations_scanned": 0,
        "integration_rows_migrated": 0,
        "rest_connectors_scanned": 0,
        "rest_connector_rows_migrated": 0,
        "voice_channel_configs_scanned": 0,
        "voice_channel_credentials_migrated": 0,
        "sms_channel_configs_scanned": 0,
        "sms_channel_credentials_migrated": 0,
    }
    try:
        for account in db.query(OAuthAccount).yield_per(200):
            counts["oauth_accounts_scanned"] += 1
            for field in ("access_token", "refresh_token"):
                current = getattr(account, field)
                updated, migrated = migrate_oauth_token_value(
                    current, decrypt_token, encrypt_token
                )
                if migrated:
                    setattr(account, field, updated)
                    counts["oauth_token_fields_migrated"] += 1

        for integration in db.query(Integration).yield_per(200):
            if not integration.credentials_encrypted:
                continue
            counts["integrations_scanned"] += 1
            try:
                updated, migrated = migrate_json_credential_value(
                    integration.credentials_encrypted, decrypt_token, encrypt_token
                )
            except RuntimeError as exc:
                raise RuntimeError(
                    f"Integration {integration.id} credentials are unreadable; "
                    "no migration changes were committed."
                ) from exc
            if migrated:
                integration.credentials_encrypted = updated
                counts["integration_rows_migrated"] += 1

        for connector in db.query(RESTConnector).yield_per(200):
            if not connector.auth_config_encrypted:
                continue
            counts["rest_connectors_scanned"] += 1
            try:
                updated, migrated = migrate_json_credential_value(
                    connector.auth_config_encrypted, decrypt_token, encrypt_token
                )
            except RuntimeError as exc:
                raise RuntimeError(
                    f"REST connector {connector.id} credentials are unreadable; "
                    "no migration changes were committed."
                ) from exc
            if migrated:
                connector.auth_config_encrypted = updated
                counts["rest_connector_rows_migrated"] += 1

        for config in db.query(VoiceChannelConfig).yield_per(200):
            if not config.twilio_auth_token_encrypted:
                continue
            counts["voice_channel_configs_scanned"] += 1
            try:
                updated, migrated = migrate_channel_credential_value(
                    config.twilio_auth_token_encrypted, decrypt_channel_credential, encrypt_token
                )
            except RuntimeError as exc:
                raise RuntimeError(
                    f"Voice channel config {config.id} token is unreadable; "
                    "no migration changes were committed."
                ) from exc
            if migrated:
                config.twilio_auth_token_encrypted = updated
                counts["voice_channel_credentials_migrated"] += 1

        for config in db.query(SMSChannelConfig).yield_per(200):
            if not config.twilio_auth_token_encrypted:
                continue
            counts["sms_channel_configs_scanned"] += 1
            try:
                updated, migrated = migrate_channel_credential_value(
                    config.twilio_auth_token_encrypted, decrypt_channel_credential, encrypt_token
                )
            except RuntimeError as exc:
                raise RuntimeError(
                    f"SMS channel config {config.id} token is unreadable; "
                    "no migration changes were committed."
                ) from exc
            if migrated:
                config.twilio_auth_token_encrypted = updated
                counts["sms_channel_credentials_migrated"] += 1
        if apply:
            db.commit()
        else:
            db.rollback()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    counts["mode"] = "apply" if apply else "dry-run"
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit the migration. Without this flag, all changes are rolled back.",
    )
    args = parser.parse_args()
    counts = run_migration(apply=args.apply)
    print("Credential encryption migration summary:")
    for key, value in counts.items():
        print(f"  {key}: {value}")
    if not args.apply:
        print("Dry run only. Re-run with --apply only after a verified backup and isolated restore.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
