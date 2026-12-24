"""Compare the KPI cards' mini trends (SVG drawn by DAX) with monthly figures from the warehouse.

    python evidence/03_redesign/mini_trend_check.py

mini_trends.json holds the result of mini_trends.dax on the model open in Power BI Desktop.
Each image has a grey line of 12 months and a teal line for the chosen quarter's 3 months.
"""

import json
import re
from pathlib import Path

import duckdb

HERE = Path(__file__).parent
SQL = """
    select d.month_number, sum(s.sales_value), count(distinct s.basket_id), count(distinct s.household_id),
           sum(s.retail_disc + s.coupon_match_disc), sum(s.gross_sales)
    from fct_sales s join dim_date d on d.date_key = s.business_date
    where s.is_merch group by 1 order by 1
"""


def points(polyline: str) -> list[tuple[float, ...]]:
    return [tuple(map(float, p.split(","))) for p in polyline.split()]


def main() -> int:
    with duckdb.connect(str(HERE.parents[1] / "data" / "warehouse.duckdb"), read_only=True) as con:
        months = [tuple(map(float, r)) for r in con.sql(SQL).fetchall()]
    expected = {
        "sales": [m[1] for m in months],
        "trips": [m[2] for m in months],
        "spend": [m[1] / m[2] for m in months],
        "hh": [m[3] for m in months],
        "disc": [m[4] / m[5] for m in months],
    }
    failures = 0
    for row in json.loads((HERE / "mini_trends.json").read_text(encoding="utf-8-sig"))["rows"]:
        name = row["Date[quarter_name]"]
        quarter = int(name[1])
        for key, values in expected.items():
            year, chosen = map(points, re.findall(r"<polyline points='([^']*)'", row[f"[{key}]"])[:2])
            low, high = min(values), max(values)
            heights = [32 - 26 * (v - low) / (high - low) for v in values]
            ok = (len(year) == 12 and chosen == year[3 * quarter - 3:3 * quarter]
                  and all(abs(y - h) < 0.3 for (_, y), h in zip(year, heights, strict=True)))  # rounded to pixels
            failures += not ok
            print(f"{name} {key:<6} {'ok' if ok else 'DIFFERENT'}")
    print(f"{15 - failures} of 15 match")
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
