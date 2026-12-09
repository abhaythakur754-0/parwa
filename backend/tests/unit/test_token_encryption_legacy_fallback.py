"""Legacy plaintext and corrupt ciphertext must fail closed without raising."""
import importlib.util
from pathlib import Path

from cryptography.fernet import Fernet


def _load_token_encryption_module():
    backend_root = Path(__file__).resolve().parents[2]
    source = backend_root / "shared" / "utils" / "token_encryption.py"
    spec = importlib.util.spec_from_file_location("parwa_token_encryption_under_test", source)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_decrypt_plaintext_returns_none_without_logging_type_error(monkeypatch):
    token_encryption = _load_token_encryption_module()
    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: fernet)

    assert token_encryption.decrypt_token("legacy-plaintext-token") is None


def test_decrypt_valid_fernet_token_still_succeeds(monkeypatch):
    token_encryption = _load_token_encryption_module()
    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: fernet)
    ciphertext = fernet.encrypt(b"provider-access-token").decode("utf-8")

    assert token_encryption.decrypt_token(ciphertext) == "provider-access-token"



def _legacy_xor_channel_value(plaintext: str, key: str) -> str:
    import base64
    key_bytes = key.encode("utf-8")[:32]
    padded = plaintext.encode("utf-8").ljust(32, b"\0")
    encrypted = bytes(value ^ key_byte for value, key_byte in zip(padded, key_bytes))
    return base64.b64encode(b"n" * 12 + encrypted).decode("ascii")


def test_legacy_xor_channel_token_is_readable_only_for_migration(monkeypatch):
    from types import SimpleNamespace
    import app.config
    token_encryption = _load_token_encryption_module()
    key = "legacy-channel-key-1234567890123"
    monkeypatch.setattr(app.config, "get_settings", lambda: SimpleNamespace(
        is_test=False, DATA_ENCRYPTION_KEY=key
    ))
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: Fernet(Fernet.generate_key()))
    legacy = _legacy_xor_channel_value("twilio-auth-token", key)
    assert token_encryption.decrypt_channel_credential(legacy) == "twilio-auth-token"


def test_plain_base64_is_rejected_outside_test_environment(monkeypatch):
    import base64
    from types import SimpleNamespace
    import app.config
    token_encryption = _load_token_encryption_module()
    monkeypatch.setattr(app.config, "get_settings", lambda: SimpleNamespace(
        is_test=False, DATA_ENCRYPTION_KEY="k" * 32
    ))
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: Fernet(Fernet.generate_key()))
    plaintext_b64 = base64.b64encode(b"not-encrypted-token").decode("ascii")
    assert token_encryption.decrypt_channel_credential(plaintext_b64) is None


def test_legacy_base64_fixtures_remain_readable_in_test_environment(monkeypatch):
    import base64
    from types import SimpleNamespace
    import app.config
    token_encryption = _load_token_encryption_module()
    monkeypatch.setattr(app.config, "get_settings", lambda: SimpleNamespace(
        is_test=True, DATA_ENCRYPTION_KEY="k" * 32
    ))
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: Fernet(Fernet.generate_key()))
    fixture = base64.b64encode(b"test-fixture-token").decode("ascii")
    assert token_encryption.decrypt_channel_credential(fixture) == "test-fixture-token"


def test_channel_credential_uses_fernet_and_rejects_corrupt_fernet(monkeypatch):
    token_encryption = _load_token_encryption_module()
    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: fernet)
    ciphertext = token_encryption.encrypt_token("fresh-channel-token")
    assert ciphertext.startswith("gAAAAA")
    assert token_encryption.decrypt_channel_credential(ciphertext) == "fresh-channel-token"
    assert token_encryption.decrypt_channel_credential("gAAAAA-corrupt") is None
