"""Tests for the safe legacy OAuth token migration helper."""
import pytest

from scripts.migrate_oauth_credentials_encryption import (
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
