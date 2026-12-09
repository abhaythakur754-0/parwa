"""Jarvis integration credentials must never fall back to reversible encoding."""
import ast
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any, Dict
import pytest
from cryptography.fernet import Fernet


def _load_real_token_encryption():
    source = Path(__file__).resolve().parents[2] / "shared" / "utils" / "token_encryption.py"
    spec = importlib.util.spec_from_file_location("_jarvis_real_token_encryption", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _patch_jarvis_token_import(monkeypatch, *, encryptor=None, decryptor=None):
    """Make the helper's function-local import deterministic under test."""
    import builtins
    from types import SimpleNamespace

    original_import = builtins.__import__
    token_module = SimpleNamespace(
        encrypt_token=encryptor,
        decrypt_token=decryptor,
    )

    def controlled_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "shared.utils.token_encryption":
            return token_module
        return original_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", controlled_import)


def _load_function(name):
    source = Path(__file__).resolve().parents[2] / "app" / "api" / "jarvis_integrations.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"json": json, "Any": Any, "Dict": Dict, "Optional": __import__("typing").Optional}
    exec(compile(module, str(source), "exec"), namespace)
    return namespace[name]


def test_jarvis_integration_credentials_use_fernet(monkeypatch):
    token_encryption = _load_real_token_encryption()
    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: fernet)
    _patch_jarvis_token_import(monkeypatch, encryptor=token_encryption.encrypt_token)
    credentials = {"api_key": "jarvis-integration-secret"}
    ciphertext = _load_function("_encrypt_credentials")(credentials)
    assert ciphertext.startswith("gAAAAA")
    assert token_encryption.decrypt_token(ciphertext) == json.dumps(credentials)
    assert ciphertext != json.dumps(credentials)


def test_jarvis_integration_encryption_failure_does_not_fall_back(monkeypatch):
    def fail_encryption(_value):
        raise RuntimeError("encryption unavailable")
    _patch_jarvis_token_import(monkeypatch, encryptor=fail_encryption)
    with pytest.raises(RuntimeError, match="encryption unavailable"):
        _load_function("_encrypt_credentials")({"api_key": "must-not-be-stored"})


def test_jarvis_integration_encryption_rejects_empty_ciphertext(monkeypatch):
    _patch_jarvis_token_import(monkeypatch, encryptor=lambda _value: None)
    with pytest.raises(RuntimeError, match="empty value"):
        _load_function("_encrypt_credentials")({"api_key": "must-not-be-stored"})


def test_jarvis_credential_reads_accept_fernet_json(monkeypatch):
    token_encryption = _load_real_token_encryption()
    fernet = Fernet(Fernet.generate_key())
    monkeypatch.setattr(token_encryption, "get_fernet", lambda: fernet)
    _patch_jarvis_token_import(monkeypatch, decryptor=token_encryption.decrypt_token)
    credentials = {"api_key": "jarvis-read-secret"}
    ciphertext = token_encryption.encrypt_token(json.dumps(credentials))
    assert _load_function("_decrypt_credentials")(ciphertext) == credentials


def test_jarvis_credential_reads_reject_legacy_base64(monkeypatch):
    import base64
    _patch_jarvis_token_import(monkeypatch, decryptor=lambda _value: None)
    encoded = base64.b64encode(json.dumps({"api_key": "plaintext-secret"}).encode()).decode()
    assert _load_function("_decrypt_credentials")(encoded) == {}


def test_jarvis_credential_reads_reject_non_object_payload(monkeypatch):
    _patch_jarvis_token_import(monkeypatch, decryptor=lambda _value: '["not", "an", "object"]')
    assert _load_function("_decrypt_credentials")("gAAAAA-valid-looking") == {}
