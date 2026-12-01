#!/usr/bin/env python3
"""Read-only connectivity checks for configured provider sandbox credentials.

No messages, payments, calls, refunds, or other mutations are created. Each
adapter's test_connection method performs its provider-specific read-only check.
Credentials are read from environment variables and are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@dataclass(frozen=True)
class ProviderCheck:
    name: str
    provider_class: type
    env_fields: dict[str, tuple[str, ...]]


class _RazorpayCatalogAdapter:
    """Use the dashboard's authenticated, read-only Razorpay credential check."""

    async def test_connection(self, credentials: dict[str, Any]) -> SimpleNamespace:
        from app.services.integration_service import IntegrationService

        result = await asyncio.to_thread(
            IntegrationService(None)._test_credentials,
            "razorpay",
            credentials,
        )
        return SimpleNamespace(success=bool(result.get("success")))


def _env_value(*names: str) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def _provider_checks() -> list[ProviderCheck]:
    from app.core.providers.email_brevo import BrevoProvider
    from app.core.providers.email_mailgun import MailgunProvider
    from app.core.providers.email_postmark import PostmarkProvider
    from app.core.providers.email_sendgrid import SendGridProvider
    from app.core.providers.email_ses import SESEmailProvider
    from app.core.providers.payment_stripe import StripeProvider
    from app.core.providers.sms_twilio import TwilioProvider
    from app.core.providers.sms_vonage import VonageProvider

    return [
        ProviderCheck("brevo", BrevoProvider, {
            "api_key": ("BREVO_API_KEY",),
        }),
        ProviderCheck("sendgrid", SendGridProvider, {
            "api_key": ("SENDGRID_API_KEY",),
        }),
        ProviderCheck("aws_ses", SESEmailProvider, {
            "access_key_id": ("AWS_SES_ACCESS_KEY_ID", "AWS_ACCESS_KEY_ID"),
            "secret_access_key": ("AWS_SES_SECRET_ACCESS_KEY", "AWS_SECRET_ACCESS_KEY"),
            "region": ("AWS_SES_REGION", "AWS_REGION", "AWS_DEFAULT_REGION"),
        }),
        ProviderCheck("mailgun", MailgunProvider, {
            "api_key": ("MAILGUN_API_KEY",),
            "domain": ("MAILGUN_DOMAIN",),
        }),
        ProviderCheck("postmark", PostmarkProvider, {
            "api_key": ("POSTMARK_SERVER_TOKEN", "POSTMARK_API_KEY"),
        }),
        ProviderCheck("twilio", TwilioProvider, {
            "account_sid": ("TWILIO_ACCOUNT_SID",),
            "auth_token": ("TWILIO_AUTH_TOKEN",),
        }),
        ProviderCheck("vonage", VonageProvider, {
            "api_key": ("VONAGE_API_KEY",),
            "api_secret": ("VONAGE_API_SECRET",),
        }),
        ProviderCheck("stripe", StripeProvider, {
            "api_key": ("STRIPE_SECRET_KEY", "STRIPE_API_KEY"),
        }),
        ProviderCheck("razorpay", _RazorpayCatalogAdapter, {
            "api_key": ("RAZORPAY_KEY_ID",),
            "api_secret": ("RAZORPAY_KEY_SECRET",),
        }),
    ]


async def _run_check(check: ProviderCheck) -> tuple[bool, str]:
    credentials: dict[str, Any] = {
        field: _env_value(*env_names)
        for field, env_names in check.env_fields.items()
    }
    missing = [field for field, value in credentials.items() if not value]
    if missing:
        return False, "missing:" + ",".join(missing)

    # Do not contact a live payment account from a workflow requiring
    # sandbox verification. Both providers use distinct test-key prefixes.
    if check.name == "stripe" and not credentials["api_key"].startswith("sk_test_"):
        return False, "not_sandbox:Stripe key is not a test-mode key"
    if check.name == "razorpay" and not credentials["api_key"].startswith("rzp_test_"):
        return False, "not_sandbox:Razorpay key is not a test-mode key"

    if check.name == "aws_ses" and importlib.util.find_spec("boto3") is None:
        return False, "missing_dependency:boto3"

    provider = check.provider_class()
    result = await provider.test_connection(credentials)
    passed = bool(getattr(result, "success", False))
    return passed, "connected" if passed else "connection_check_failed"


async def _main(args: argparse.Namespace) -> int:
    checks = [check for check in _provider_checks() if not args.provider or check.name == args.provider]
    configured = 0
    failed = 0
    sandbox_verified = 0

    for check in checks:
        passed, detail = await _run_check(check)
        if detail.startswith("missing:"):
            print(f"SKIP {check.name}: incomplete credentials ({detail.removeprefix('missing:')})")
            continue
        if detail.startswith("not_sandbox:"):
            print(f"SKIP {check.name}: {detail.removeprefix('not_sandbox:')}")
            continue
        if detail.startswith("missing_dependency:"):
            print(f"SKIP {check.name}: live check unavailable ({detail.removeprefix('missing_dependency:')})")
            continue
        configured += 1
        if passed:
            print(f"PASS {check.name}: read-only connection verified")
            if check.name in {"stripe", "razorpay"}:
                sandbox_verified += 1
        else:
            failed += 1
            print(f"FAIL {check.name}: provider connection check failed (credentials not shown)")

    print(f"Provider read-only summary: {configured - failed}/{configured} configured connections passed")
    print(
        f"Provider sandbox summary: {sandbox_verified} verifiably sandbox credentials passed "
        "(Stripe sk_test / Razorpay rzp_test)"
    )
    if args.require_one and sandbox_verified == 0:
        print(
            "FAIL: no verifiably sandbox payment credentials were configured; "
            "use Stripe sk_test_ or Razorpay rzp_test_ keys"
        )
        return 2
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=(
        "brevo", "sendgrid", "aws_ses", "mailgun", "postmark", "twilio", "vonage", "stripe", "razorpay",
    ))
    parser.add_argument(
        "--require-one", action="store_true",
        help="Fail unless a Stripe or Razorpay test-mode key passes its read-only connection check.",
    )
    return asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
