"""The R2-08 rehearsal script (scripts/recovery_rehearsal.py), the parts that need no Fabric."""

from __future__ import annotations

import json
import sys

import duckdb
import pytest

from retail.config import PROJECT_ROOT
from retail.fabric_load import Lakehouse, deliver

sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import backfill_rehearsal  # noqa: E402
import recovery_rehearsal as rehearsal  # noqa: E402


@pytest.fixture
def landing(tmp_path):
    folder = tmp_path / "landing"
    folder.mkdir()
    duckdb.sql("copy (select * from (values ('1', 'GROCERY'), ('2', 'DRUG'), ('3', 'MEAT')) t(product_id, department)) "
               f"to '{(folder / 'products.parquet').as_posix()}' (format parquet)")
    (folder / "manifest.json").write_text(json.dumps(
        {"products": {"mode": "real", "raw_sha256": "original", "rows": 3}, "coupons": {}}), encoding="utf-8")
    return folder


@pytest.mark.parametrize("kind, rows, distinct, marked", [("original", 3, 3, 0), ("bad", 6, 3, 3), ("wrong", 3, 3, 1)])
def test_deliveries(landing, tmp_path, kind, rows, distinct, marked):
    file = rehearsal.make_delivery(kind, landing, tmp_path / kind) / "products.parquet"
    assert duckdb.sql(f"select count(*), count(distinct product_id), {rehearsal.MARKED} "
                      f"from '{file.as_posix()}'").fetchall() == [(rows, distinct, marked)]


def test_the_loader_takes_each_delivery_and_the_original_puts_everything_back(landing, tmp_path):
    lake = Lakehouse(str(tmp_path / "Tables"))
    loads = [deliver(lake, rehearsal.make_delivery(kind, landing, tmp_path / kind), ("products",))[0]
             for kind in ("original", "bad", "wrong", "original", "original")]
    assert [(d.action, d.rows_after) for d in loads] == [
        ("loaded", 3), ("loaded", 6), ("loaded", 3), ("loaded", 3), ("unchanged", 3)]


def test_a_replaced_table_counts_as_changed_even_with_the_same_rows():
    before = {"a": {"object_id": 1, "created": "x", "rows": 5, "checksum": 9}}
    replaced = {"a": {"object_id": 2, "created": "y", "rows": 5, "checksum": 9}}
    assert rehearsal.changed(before, before, rehearsal.IDENTITY) == []
    assert rehearsal.changed(before, replaced, rehearsal.IDENTITY) == ["a"]
    assert rehearsal.changed(before, replaced, ("rows", "checksum")) == []
    assert rehearsal.changed(before, {}, ("rows",)) == ["a"]


def test_the_backfill_drill_moves_only_the_oldest_sale(landing, tmp_path):
    duckdb.sql("copy (select * from (values (timestamp '2017-01-02 10:00:00', 'b2', '1'), "
               "(timestamp '2017-01-01 10:00:00', 'b1', '2')) t(transaction_timestamp, basket_id, product_id)) "
               f"to '{(landing / 'transactions.parquet').as_posix()}' (format parquet)")
    (landing / "manifest.json").write_text(json.dumps(
        {"transactions": {"mode": "real", "raw_sha256": "original", "rows": 2}}), encoding="utf-8")
    seen = {}
    for name, corrected in (("original", False), ("corrected", True)):
        entry = backfill_rehearsal.make_delivery(landing, tmp_path / name, corrected)
        file = tmp_path / name / "transactions.parquet"
        seen[name] = duckdb.sql(f"select basket_id, product_id from '{file.as_posix()}' order by all").fetchall()
        assert (entry["raw_sha256"] == "original") is not corrected
    assert seen == {"original": [("b1", "2"), ("b2", "1")], "corrected": [("b1", "3"), ("b2", "1")]}
    assert backfill_rehearsal.oldest_product(tmp_path / "corrected" / "transactions.parquet") == ("b1", "3", 1)
