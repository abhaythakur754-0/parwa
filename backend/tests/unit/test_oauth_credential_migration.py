"""Tests for the safe legacy OAuth token migration helper."""
import pytest

from scripts.migrate_oauth_credentials_encryption import (
    migrate_channel_credential_value,
    migrate_json_credential_value,
    migrate_oauth_token_value,
    require_explicit_encryption_key,
)


def test_plaintext_oauth_token_is_encrypted():
    updated, migrated = migrate_oauth_token_value(
        "ya29.legacy-token",
        decrypt=lambda value: None,
        encrypt=lambda value: "fernet:" + value,
    )
    assert updated == "fernet:ya29.legacy-token"
    assert migrated is True


def test_existing_encrypted_oauth_token_is_not_reencrypted():
    updated, migrated = migrate_oauth_token_value(
        "gAAAAA-encrypted",
        decrypt=lambda value: "original-token",
        encrypt=lambda value: pytest.fail("must not re-encrypt"),
    )
    assert updated == "gAAAAA-encrypted"
    assert migrated is False


def test_unreadable_fernet_looking_token_aborts_migration():
    with pytest.raises(RuntimeError, match="cannot be decrypted"):
        migrate_oauth_token_value(
            "gAAAAA-corrupt",
            decrypt=lambda value: None,
            encrypt=lambda value: "double-encrypted",
        )


def test_empty_oauth_token_is_unchanged():
    updated, migrated = migrate_oauth_token_value(
        None,
        decrypt=lambda value: pytest.fail("empty values must not be decrypted"),
        encrypt=lambda value: pytest.fail("empty values must not be encrypted"),
    )
    assert updated is None
    assert migrated is False



def test_migration_rejects_auto_generated_development_key():
    # A Settings instance may contain a generated value even though the field
    # was not explicitly supplied by the environment, dotenv file, or caller.
    from types import SimpleNamespace

    settings = SimpleNamespace(
        DATA_ENCRYPTION_KEY="g" * 32,
        model_fields_set={"ENVIRONMENT"},
    )
    with pytest.raises(RuntimeError, match="explicitly configured"):
        require_explicit_encryption_key(settings)


def test_migration_rejects_short_explicit_key():
    from types import SimpleNamespace

    settings = SimpleNamespace(
        DATA_ENCRYPTION_KEY="too-short",
        model_fields_set={"DATA_ENCRYPTION_KEY"},
    )
    with pytest.raises(RuntimeError, match="at least 32 characters"):
        require_explicit_encryption_key(settings)


def test_migration_accepts_explicit_persistent_length_key():
    from types import SimpleNamespace

    settings = SimpleNamespace(
        DATA_ENCRYPTION_KEY="p" * 32,
        model_fields_set={"DATA_ENCRYPTION_KEY"},
    )
    assert require_explicit_encryption_key(settings) is None


def test_migration_checks_key_before_opening_database(monkeypatch):
    from types import SimpleNamespace

    import app.config as config_module
    from scripts.migrate_oauth_credentials_encryption import run_migration

    monkeypatch.setattr(
        config_module,
        "get_settings",
        lambda: SimpleNamespace(
            DATA_ENCRYPTION_KEY="e" * 32,
            model_fields_set=set(),
        ),
    )
    with pytest.raises(RuntimeError, match="explicitly configured"):
        run_migration(apply=True)


def test_plaintext_json_integration_credentials_are_encrypted():
    import json
    original = json.dumps({"api_key": "legacy-integration-secret"})
    updated, migrated = migrate_json_credential_value(
        original, decrypt=lambda value: None, encrypt=lambda value: "fernet:" + value
    )
    assert updated == "fernet:" + original
    assert migrated is True


def test_base64_json_legacy_credentials_are_encrypted():
    import base64
    import json
    original = json.dumps({"api_key": "legacy-base64-secret"})
    legacy = base64.b64encode(original.encode()).decode()
    updated, migrated = migrate_json_credential_value(
        legacy, decrypt=lambda value: None, encrypt=lambda value: "fernet:" + value
    )
    assert updated == "fernet:" + original
    assert migrated is True


def test_existing_fernet_json_credentials_are_validated_without_reencryption():
    updated, migrated = migrate_json_credential_value(
        "gAAAAA-valid",
        decrypt=lambda value: '{"api_key":"valid"}',
        encrypt=lambda value: pytest.fail("must not re-encrypt"),
    )
    assert updated == "gAAAAA-valid"
    assert migrated is False


def test_corrupt_fernet_json_credentials_abort_migration():
    with pytest.raises(RuntimeError, match="cannot be decrypted"):
        migrate_json_credential_value(
            "gAAAAA-corrupt", decrypt=lambda value: None,
            encrypt=lambda value: "double-encrypted",
        )


def test_legacy_channel_token_is_migrated_to_fernet():
    updated, migrated = migrate_channel_credential_value(
        "legacy-xor-envelope",
        decrypt=lambda value: "legacy-twilio-token",
        encrypt=lambda value: "fernet:" + value,
    )
    assert updated == "fernet:legacy-twilio-token"
    assert migrated is True


def test_existing_fernet_channel_token_is_not_reencrypted():
    updated, migrated = migrate_channel_credential_value(
        "gAAAAA-valid", decrypt=lambda value: "current-token",
        encrypt=lambda value: pytest.fail("must not re-encrypt"),
    )
    assert updated == "gAAAAA-valid"
    assert migrated is False


def test_unreadable_legacy_channel_token_aborts_migration():
    with pytest.raises(RuntimeError, match="cannot be decrypted safely"):
        migrate_channel_credential_value(
            "unsupported", decrypt=lambda value: None,
            encrypt=lambda value: "fernet:" + value,
        )


def test_migration_rejects_test_environment_before_database_access(monkeypatch):
    from types import SimpleNamespace
    import app.config as config_module
    from scripts.migrate_oauth_credentials_encryption import run_migration
    monkeypatch.setattr(config_module, "get_settings", lambda: SimpleNamespace(
        DATA_ENCRYPTION_KEY="e" * 32, model_fields_set={"DATA_ENCRYPTION_KEY"}, is_test=True
    ))
    with pytest.raises(RuntimeError, match="disabled in ENVIRONMENT=test"):
        run_migration(apply=True)


def test_run_migration_covers_connector_and_channel_tables(monkeypatch):
    import json
    from types import SimpleNamespace
    import app.config as config_module
    import database.base as database_base
    from database.models.core import OAuthAccount
    from database.models.integration import Integration, RESTConnector
    from database.models.voice_channel import VoiceChannelConfig
    from database.models.sms_channel import SMSChannelConfig
    import shared.utils.token_encryption as token_module
    from scripts.migrate_oauth_credentials_encryption import run_migration

    class _Query:
        def __init__(self, rows): self.rows = rows
        def yield_per(self, _batch_size): return iter(self.rows)

    class _DB:
        def __init__(self):
            self.rows = {
                OAuthAccount: [SimpleNamespace(access_token="oauth-access", refresh_token=None)],
                Integration: [SimpleNamespace(id="i-1", credentials_encrypted=json.dumps({"api_key": "integration"}))],
                RESTConnector: [SimpleNamespace(id="r-1", auth_config_encrypted=json.dumps({"api_key": "connector"}))],
                VoiceChannelConfig: [SimpleNamespace(id="v-1", twilio_auth_token_encrypted="legacy-xor")],
                SMSChannelConfig: [SimpleNamespace(id="s-1", twilio_auth_token_encrypted=None)],
            }
            self.committed = False
            self.rolled_back = False
            self.closed = False
        def query(self, model): return _Query(self.rows.get(model, []))
        def commit(self): self.committed = True
        def rollback(self): self.rolled_back = True
        def close(self): self.closed = True

    db = _DB()
    monkeypatch.setattr(database_base, "SessionLocal", lambda: db)
    monkeypatch.setattr(config_module, "get_settings", lambda: SimpleNamespace(
        DATA_ENCRYPTION_KEY="k" * 32, model_fields_set={"DATA_ENCRYPTION_KEY"}, is_test=False
    ))

    def _encrypt(value): return "gAAAAA" + value
    def _decrypt(value): return value[len("gAAAAA"):] if value and value.startswith("gAAAAA") else None
    def _decrypt_channel(value):
        if value == "legacy-xor": return "legacy-voice-token"
        return _decrypt(value)

    monkeypatch.setattr(token_module, "encrypt_token", _encrypt)
    monkeypatch.setattr(token_module, "decrypt_token", _decrypt)
    monkeypatch.setattr(token_module, "decrypt_channel_credential", _decrypt_channel)

    counts = run_migration(apply=True)
    assert db.committed is True
    assert db.rolled_back is False
    assert db.closed is True
    assert counts["oauth_token_fields_migrated"] == 1
    assert counts["integration_rows_migrated"] == 1
    assert counts["rest_connector_rows_migrated"] == 1
    assert counts["voice_channel_credentials_migrated"] == 1
    assert counts["sms_channel_credentials_migrated"] == 0
    assert db.rows[OAuthAccount][0].access_token == "gAAAAAoauth-access"
    assert db.rows[Integration][0].credentials_encrypted.startswith("gAAAAA")
    assert db.rows[RESTConnector][0].auth_config_encrypted.startswith("gAAAAA")
    assert db.rows[VoiceChannelConfig][0].twilio_auth_token_encrypted == "gAAAAAlegacy-voice-token"
