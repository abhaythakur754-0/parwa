"""Regression tests for Psycopg 3 connections through transaction poolers."""

from database.base import _engine_kwargs_for_url


def test_psycopg3_disables_automatic_prepared_statements():
    kwargs = _engine_kwargs_for_url(
        "postgresql+psycopg://user:password@pooler.example:6543/parwa?sslmode=require"
    )

    assert kwargs["connect_args"] == {"prepare_threshold": None}
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["pool_size"] == 20
    assert kwargs["max_overflow"] == 30


def test_psycopg2_does_not_receive_psycopg3_only_connect_args():
    kwargs = _engine_kwargs_for_url(
        "postgresql+psycopg2://user:password@db.example:5432/parwa?sslmode=require"
    )

    assert "connect_args" not in kwargs
    assert kwargs["pool_pre_ping"] is True


def test_sqlite_engine_options_remain_unchanged():
    kwargs = _engine_kwargs_for_url("sqlite:///:memory:")

    assert kwargs["connect_args"] == {"check_same_thread": False}
    assert kwargs["poolclass"].__name__ == "StaticPool"
