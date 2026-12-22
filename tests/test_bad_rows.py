"""Bad sales rows: failure scenario F06 on disposable data.

F06  Unknown product, negative amount, missing required field. A line with an
     unknown product is quarantined and the build passes; the other two block
     the build, and the last good release stays live.
"""

from __future__ import annotations

import duckdb
from dbt_sandbox import Sandbox, requires_dbt
from test_release import assert_live_unchanged, release, release_log, snapshot_live

pytestmark = requires_dbt

TEXT_FIELDS = ("household_id", "store_id", "basket_id", "product_id")
AMOUNTS = ("quantity", "sales_value", "retail_disc", "coupon_disc", "coupon_match_disc")
# Source column -> name in the staging model, where it differs.
RENAMED = {"week": "source_week", "transaction_timestamp": "transaction_timestamp_utc"}


def land_changed_lines(box: Sandbox, changes: list[tuple[str, str]]) -> None:
    """Land the sample with one change per line: (column, SQL value), on lines with a known product."""
    sales, products = box.source_sql("transactions"), box.source_sql("products")
    columns = {column: "" for column, _ in changes}
    for position, (column, value) in enumerate(changes, start=1):
        columns[column] += f" WHEN bad_line = {position} THEN {value}"
    replaced = ", ".join(f"CASE{whens} ELSE {column} END AS {column}" for column, whens in columns.items())
    text = ", ".join(f"{column}::VARCHAR AS {column}" for column in TEXT_FIELDS)
    box.land_sql("transactions", f"""
        SELECT * EXCLUDE (bad_line) REPLACE ({replaced}) FROM (
            SELECT * REPLACE ({text}),
                   CASE WHEN product_id IN (SELECT product_id FROM ({products})) AND sales_value > 1
                        THEN row_number() OVER (
                            PARTITION BY product_id IN (SELECT product_id FROM ({products})) AND sales_value > 1
                            ORDER BY transaction_timestamp, basket_id, product_id) END AS bad_line
            FROM ({sales}))""")


def rows_found_by(box: Sandbox, test: str) -> list[tuple]:
    """Run a dbt test's compiled SQL against the sandbox warehouse."""
    [compiled] = (box.root / "target" / "compiled").rglob(f"{test}.sql")
    con = duckdb.connect(str(box.warehouse), read_only=True)
    try:
        relation = con.sql(compiled.read_text(encoding="utf-8"))
        return [dict(zip(relation.columns, row, strict=True)) for row in relation.fetchall()]
    finally:
        con.close()


def test_f06_an_unknown_product_is_quarantined_and_the_build_passes(sandbox):
    land_changed_lines(sandbox, [("product_id", "'NOPE'")])
    result = sandbox.dbt("build")
    assert result.returncode == 0, result.stdout[-4000:]
    assert sandbox.scalar("SELECT count(*) FROM quarantine_transactions WHERE product_id = 'NOPE' "
                          "AND reason = 'product_id not in product master'") == 1
    assert sandbox.scalar("SELECT count(*) FROM fct_sales WHERE product_id = 'NOPE'") == 0
    # Moved, not lost: the lines and the dollars still add up to the delivery.
    delivered = sandbox.source_scalar(
        "SELECT [count(*), round(100 * sum(sales_value))] FROM read_parquet('{landing}/transactions.parquet')")
    kept = sandbox.scalar("""SELECT [count(*), round(100 * sum(sales_value))] FROM (
        SELECT sales_value FROM fct_sales UNION ALL SELECT sales_value FROM quarantine_transactions)""")
    assert kept == delivered


def test_f06_every_missing_field_and_every_negative_amount_is_found(sandbox):
    """One bad line per field. Before this check, a missing sales_value passed every test."""
    missing = [(field, value) for field in TEXT_FIELDS for value in ("NULL", "''", "'  '")]
    missing += [(field, "NULL") for field in (*AMOUNTS, *RENAMED)]
    negative = [(field, "-0.5") for field in AMOUNTS]
    land_changed_lines(sandbox, missing + negative)
    result = sandbox.dbt("build", "--select", "+stg_completejourney__transactions")
    assert result.returncode != 0

    found = sorted(row["missing_field"] for row in rows_found_by(sandbox, "assert_required_transaction_fields_present"))
    assert found == sorted(RENAMED.get(field, field) for field, _ in missing)
    lines = rows_found_by(sandbox, "assert_no_negative_transaction_amounts")
    assert sorted(field for row in lines for field in AMOUNTS if (row[field] or 0) < 0) == sorted(AMOUNTS)


def test_f06_missing_and_negative_lines_block_the_release_even_when_quarantined(sandbox):
    result, outcome = release(sandbox)
    assert outcome["status"] == "promoted", result.stdout[-4000:]
    good = snapshot_live(sandbox)

    # An unknown product goes to quarantine, but it must not carry a negative amount in with it.
    land_changed_lines(sandbox, [("sales_value", "NULL"), ("sales_value", "-1")])
    delivered = (sandbox.landing / "transactions.parquet").as_posix()
    sandbox.land_sql("transactions", f"SELECT * REPLACE (CASE WHEN sales_value < 0 THEN 'NOPE' ELSE product_id END "
                                     f"AS product_id) FROM read_parquet('{delivered}')")
    result, outcome = release(sandbox)
    assert result.returncode == 1 and outcome["status"] == "blocked", outcome
    assert {"assert_required_transaction_fields_present",
            "assert_no_negative_transaction_amounts"} <= set(outcome["failed_nodes"])
    assert_live_unchanged(sandbox, good)
    assert [status for status, *_ in release_log(sandbox)] == ["promoted", "blocked"]
