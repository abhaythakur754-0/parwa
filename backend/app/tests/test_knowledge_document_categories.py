"""Tests for company knowledge document classification."""

import pytest

from app.api.knowledge_base import _normalize_document_category
from app.exceptions import ValidationError


@pytest.mark.parametrize(
    "category",
    [
        "general",
        "policy",
        "sop",
        "faq",
        "training",
        "product",
        "shipping",
        "returns",
        "billing",
        "technical",
    ],
)
def test_supported_document_categories_are_accepted(category):
    assert _normalize_document_category(category) == category


def test_missing_document_category_defaults_to_general():
    assert _normalize_document_category(None) == "general"
    assert _normalize_document_category("") == "general"


def test_document_category_is_normalized():
    assert _normalize_document_category(" POLICY ") == "policy"


def test_unsupported_document_category_is_rejected():
    with pytest.raises(ValidationError):
        _normalize_document_category("not-a-real-category")
