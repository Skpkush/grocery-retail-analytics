"""F07: is the store-local time right at every midnight and clock change, on DuckDB and on Fabric?

The staging model turns UTC into US Eastern time with the utc_to_local macro. DuckDB and
Fabric use different functions and different time zone names for it, and dbt unit tests run
on DuckDB only. This check renders the macro for one engine, runs it on that engine, and
compares every answer with a third source, Python's time zone database. It only reads.

Moments checked (UTC): 04:00 and 05:00 of every day from 30 Dec 2016 to 2 Jan 2018, one
second before and after each (store midnight is one of the two), and every 15 minutes of
11-13 March and 4-6 November 2017, when the clocks changed.

    python scripts/store_time_check.py                     # DuckDB
    python scripts/store_time_check.py --target fabric     # Fabric Warehouse
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STORE = ZoneInfo("America/New_York")
SECOND = timedelta(seconds=1)
MACRO = "{{ utc_to_local('cast(v.moment as ' ~ timestamp_type() ~ ')', 'America/New_York') }}"
# Moments whose answer is easy to verify by hand, shown in the output.
SHOWN = ("2017-01-01 04:59:59", "2017-01-01 05:00:00", "2017-03-12 06:45:00", "2017-03-12 07:00:00",
         "2017-03-13 03:59:59", "2017-03-13 04:00:00", "2017-11-05 05:45:00", "2017-11-05 06:00:00",
         "2017-11-06 04:59:59", "2017-11-06 05:00:00", "2018-01-01 04:59:59", "2018-01-01 05:00:00")


def moments() -> list[datetime]:
    found = set()
    day = datetime(2016, 12, 30)
    while day <= datetime(2018, 1, 2):
        for hour in (4, 5):
            midnight = day + timedelta(hours=hour)
            found |= {midnight - SECOND, midnight, midnight + SECOND}
        day += timedelta(days=1)
    for first in (datetime(2017, 3, 11), datetime(2017, 11, 4)):
        found |= {first + timedelta(minutes=15 * step) for step in range(3 * 96)}
    return sorted(found)


def expected(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC).astimezone(STORE).replace(tzinfo=None)


def render(target: str) -> str:
    """The SQL that utc_to_local produces for one engine."""
    with tempfile.TemporaryDirectory(prefix="store_time_") as folder:
        # A throwaway DuckDB file: rendering needs no data, and the real one may be in use.
        env = {**os.environ, "RETAIL_WAREHOUSE": (Path(folder) / "empty.duckdb").as_posix()}
        result = subprocess.run(
            [sys.executable, "-c", "from dbt.cli.main import cli; cli()", "-q", "compile", "--inline", MACRO,
             "--output", "json", "--target", target, "--target-path", str(Path(folder) / "target")],
            cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", check=False)
    if result.returncode != 0:
        raise SystemExit(result.stdout + result.stderr)
    return json.loads(result.stdout[result.stdout.index("{"):])["compiled"].strip()


def runner(target: str) -> Callable[[str], list[tuple]]:
    if target == "fabric":
        import recovery_rehearsal
        return recovery_rehearsal.query
    import duckdb
    connection = duckdb.connect()
    return lambda sql: connection.sql(sql).fetchall()


def wrong_answers(expression: str, run: Callable[[str], list[tuple]]) -> tuple[int, list[str]]:
    """Moments checked, and one line for each whose local time or trading date is wrong."""
    every, wrong = moments(), []
    for start in range(0, len(every), 900):  # T-SQL allows 1,000 rows in a VALUES list
        batch = every[start:start + 900]
        values = ", ".join(f"({i}, '{moment:%Y-%m-%d %H:%M:%S}')" for i, moment in enumerate(batch))
        rows = run(f"select v.i, {expression}, cast({expression} as date) from (values {values}) as v(i, moment)")
        if sorted(row[0] for row in rows) != list(range(len(batch))):
            raise SystemExit("the engine did not answer every moment")
        for i, local, trading_date in rows:
            right = expected(batch[i])
            if (local, trading_date) != (right, right.date()):
                wrong.append(f"{batch[i]} UTC: got {local} / {trading_date}, expected {right}")
    return len(every), wrong


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=["dev", "fabric"], default="dev")
    args = parser.parse_args()
    expression, run = render(args.target), runner(args.target)
    print(f"{'Fabric' if args.target == 'fabric' else 'DuckDB'}: {' '.join(expression.split())}\n")
    values = ", ".join(f"('{moment}')" for moment in SHOWN)
    for moment, local in sorted(run(f"select v.moment, {expression} from (values {values}) as v(moment)")):
        print(f"  {moment} UTC -> {local} in the store")
    checked, wrong = wrong_answers(expression, run)
    print(f"\n{checked:,} moments checked against Python's time zone database: {len(wrong)} wrong")
    print("\n".join(wrong[:20]))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    sys.exit(main())
