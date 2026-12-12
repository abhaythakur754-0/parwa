"""The provider sandbox smoke script must skip absent credentials safely."""

import argparse
import asyncio
import importlib.util
import sys
from pathlib import Path


def _load_script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "provider_sandbox_smoke.py"
    spec = importlib.util.spec_from_file_location("provider_sandbox_smoke", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _clear_provider_credentials(monkeypatch):
    names = (
        "BREVO_API_KEY", "SENDGRID_API_KEY", "AWS_SES_ACCESS_KEY_ID",
        "AWS_SES_SECRET_ACCESS_KEY", "AWS_SES_REGION", "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY", "AWS_REGION", "AWS_DEFAULT_REGION",
        "MAILGUN_API_KEY", "MAILGUN_DOMAIN", "POSTMARK_SERVER_TOKEN",
        "POSTMARK_API_KEY", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
        "VONAGE_API_KEY", "VONAGE_API_SECRET", "STRIPE_SECRET_KEY", "STRIPE_API_KEY",
        "RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET",
    )
    for name in names:
        monkeypatch.delenv(name, raising=False)


def test_no_provider_credentials_skip_without_live_requests(monkeypatch, capsys):
    script = _load_script()
    _clear_provider_credentials(monkeypatch)

    result = asyncio.run(script._main(argparse.Namespace(provider=None, require_one=False)))

    assert result == 0
    output = capsys.readouterr().out
    assert "Provider read-only summary: 0/0 configured connections passed" in output
    assert "Provider sandbox summary: 0 verifiably sandbox credentials passed" in output
    assert "SKIP brevo" in output
    assert "PASS" not in output


def test_require_one_provider_fails_when_no_sandbox_credentials(monkeypatch):
    script = _load_script()
    _clear_provider_credentials(monkeypatch)

    result = asyncio.run(script._main(argparse.Namespace(provider=None, require_one=True)))

    assert result == 2


def test_require_one_rejects_live_stripe_key_without_contacting_provider(monkeypatch, capsys):
    script = _load_script()
    _clear_provider_credentials(monkeypatch)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_live_example_not_a_real_key")

    class NeverCallProvider:
        async def test_connection(self, credentials):
            raise AssertionError("live Stripe credentials must not be contacted")

    script._provider_checks = lambda: [
        script.ProviderCheck("stripe", NeverCallProvider, {"api_key": ("STRIPE_SECRET_KEY",)})
    ]
    result = asyncio.run(script._main(argparse.Namespace(provider=None, require_one=True)))

    assert result == 2
    output = capsys.readouterr().out
    assert "not a test-mode key" in output
    assert "no verifiably sandbox payment credentials" in output


def test_require_one_accepts_successful_stripe_test_key(monkeypatch, capsys):
    script = _load_script()
    _clear_provider_credentials(monkeypatch)
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example_not_a_real_key")

    class TestModeProvider:
        async def test_connection(self, credentials):
            assert credentials["api_key"].startswith("sk_test_")
            return type("Result", (), {"success": True})()

    script._provider_checks = lambda: [
        script.ProviderCheck("stripe", TestModeProvider, {"api_key": ("STRIPE_SECRET_KEY",)})
    ]
    result = asyncio.run(script._main(argparse.Namespace(provider=None, require_one=True)))

    assert result == 0
    output = capsys.readouterr().out
    assert "Provider sandbox summary: 1 verifiably sandbox credentials passed" in output


def test_require_one_rejects_live_razorpay_key_without_contacting_provider(monkeypatch, capsys):
    script = _load_script()
    _clear_provider_credentials(monkeypatch)
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_live_example_not_a_real_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "not-a-real-secret")

    class NeverCallProvider:
        async def test_connection(self, credentials):
            raise AssertionError("live Razorpay credentials must not be contacted")

    script._provider_checks = lambda: [
        script.ProviderCheck(
            "razorpay",
            NeverCallProvider,
            {"api_key": ("RAZORPAY_KEY_ID",), "api_secret": ("RAZORPAY_KEY_SECRET",)},
        )
    ]
    result = asyncio.run(script._main(argparse.Namespace(provider=None, require_one=True)))

    assert result == 2
    output = capsys.readouterr().out
    assert "not a test-mode key" in output
    assert "no verifiably sandbox payment credentials" in output


def test_require_one_accepts_successful_razorpay_test_key(monkeypatch, capsys):
    script = _load_script()
    _clear_provider_credentials(monkeypatch)
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_example_not_a_real_key")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "not-a-real-secret")

    class TestModeProvider:
        async def test_connection(self, credentials):
            assert credentials["api_key"].startswith("rzp_test_")
            assert credentials["api_secret"]
            return type("Result", (), {"success": True})()

    script._provider_checks = lambda: [
        script.ProviderCheck(
            "razorpay",
            TestModeProvider,
            {"api_key": ("RAZORPAY_KEY_ID",), "api_secret": ("RAZORPAY_KEY_SECRET",)},
        )
    ]
    result = asyncio.run(script._main(argparse.Namespace(provider=None, require_one=True)))

    assert result == 0
    output = capsys.readouterr().out
    assert "1 verifiably sandbox credentials passed" in output
