"""R3-06: the access test script. Nothing here connects to Fabric."""

from __future__ import annotations

import sys

import pytest
from conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))

import service_access  # noqa: E402

from retail import rls_check  # noqa: E402

USER = "someone@example.com"


@pytest.mark.parametrize("name", ["", "no-at-sign", "a b@example.com", "x'@example.com", 'x"@example.com'])
def test_a_missing_or_unsafe_user_name_is_refused(monkeypatch, name):
    monkeypatch.setenv("RLS_TEST_USER", name)
    with pytest.raises(SystemExit):
        service_access.test_user()


def test_the_query_does_not_count_the_empty_row_of_direct_lake(monkeypatch):
    monkeypatch.setattr(rls_check, "probe_store", lambda stores: "406")  # normally read from the warehouse
    query = service_access.service_query(USER, ["367"])
    assert "COUNTROWS ( ALL ( Household ) )" not in query
    assert "COUNTROWS ( ALLNOBLANKROW ( Household ) )" in query


def test_a_missing_answer_or_a_leak_is_a_mismatch():
    rows = service_access.compare({"a": 1.0, "leak": 5}, {"a": 1.0, "leak": 0, "gone": 2})
    assert {r["check"]: r["match"] for r in rows} == {"a": True, "leak": False, "gone": False}


def fake_model(monkeypatch, answers):
    refreshed = []
    monkeypatch.setattr(service_access, "refresh", lambda *a: refreshed.append(a))
    monkeypatch.setattr(service_access.time, "sleep", lambda s: None)
    monkeypatch.setattr(service_access, "call", lambda *a: {
        "results": [{"tables": [{"rows": [{"[n]": answers.pop(0) if len(answers) > 1 else answers[0]}]}]}]})
    return refreshed


def test_a_change_counts_only_when_the_model_has_it(monkeypatch):
    refreshed = fake_model(monkeypatch, [5, 5, 4])
    service_access.wait_for_model("w", "m", 4, service_access.time.monotonic())
    assert len(refreshed) == 3


def test_a_model_that_keeps_old_access_is_an_error(monkeypatch):
    fake_model(monkeypatch, [5])
    with pytest.raises(SystemExit, match="old mapping"):
        service_access.wait_for_model("w", "m", 4, service_access.time.monotonic() - 10, limit=1)
