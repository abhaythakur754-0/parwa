"""Jarvis integration credentials must never fall back to reversible encoding."""
import ast
import importlib.util
import json
from pathlib import Path
from typing import Any, Dict, Optional

import pytest
from cryptography.fernet import Fernet


def _load_real_token_encryption():
    source = Path(__file__).resolve().parents[2] / "shared" / "utils" / "token_encryption.py"
    spec = importlib.util.spec_from_file_location("_jarvis_real_token_encryption", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_function(name):
    source = Path(__file__).resolve().parents[2] / "app" / "api" / "jarvis_integrations.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {"json": json, "Any": Any, "Dict": Dict, "Optional": Optional}
    exec(compile(module, str(source), "exec"), namespace)
    return namespace[name]


def test_jarvis_integration_credentials_use_fernet():
    token_encryption = _load_real_token_encryption()
    fernet = Fernet(Fernet.generate_key())
    token_encryption.get_fernet = lambda: fernet
    credentials = {"api_key": "jarvis-integration-secret"}
    ciphertext = _load_function("_encrypt_credentials")(
        credentials, encryptor=token_encryption.encrypt_token
    )
    assert ciphertext.startswith("gAAAAA")
    assert token_encryption.decrypt_token(ciphertext) == json.dumps(credentials)
    assert ciphertext != json.dumps(credentials)


def test_jarvis_integration_encryption_failure_does_not_fall_back():
    def fail_encryption(_value):
        raise RuntimeError("encryption unavailable")
    with pytest.raises(RuntimeError, match="encryption unavailable"):
        _load_function("_encrypt_credentials")(
            {"api_key": "must-not-be-stored"}, encryptor=fail_encryption
        )


def test_jarvis_integration_encryption_rejects_empty_ciphertext():
    with pytest.raises(RuntimeError, match="empty value"):
        _load_function("_encrypt_credentials")(
            {"api_key": "must-not-be-stored"}, encryptor=lambda _value: None
        )


def test_jarvis_credential_reads_accept_fernet_json():
    token_encryption = _load_real_token_encryption()
    fernet = Fernet(Fernet.generate_key())
    token_encryption.get_fernet = lambda: fernet
    credentials = {"api_key": "jarvis-read-secret"}
    ciphertext = token_encryption.encrypt_token(json.dumps(credentials))
    assert _load_function("_decrypt_credentials")(
        ciphertext, decryptor=token_encryption.decrypt_token
    ) == credentials


def test_jarvis_credential_reads_reject_legacy_base64():
    import base64
    encoded = base64.b64encode(json.dumps({"api_key": "plaintext-secret"}).encode()).decode()
    assert _load_function("_decrypt_credentials")(
        encoded, decryptor=lambda _value: None
    ) == {}


def test_jarvis_credential_reads_reject_non_object_payload():
    assert _load_function("_decrypt_credentials")(
        "gAAAAA-valid-looking",
        decryptor=lambda _value: '["not", "an", "object"]',
    ) == {}
