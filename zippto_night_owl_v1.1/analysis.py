"""Zippto Night Owl: cleaning, audit and the 12 questions.
Run from the folder holding the raw files:  pip install duckdb  then  python analysis.py
"""
import duckdb

# Format of slash dates such as 11/10/2026 18:02. CHECK the audit output before trusting it.
SLASH_FORMAT = "%d/%m/%Y %H:%M"   # or "%m/%d/%Y %H:%M"

con = duckdb.connect()

def load(table, path):
    con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_csv('{path}', header=true, all_varchar=true)")

load("raw_orders", "orders.csv")
load("stores", "stores.csv")
load("assignment", "experiment_assignment.csv")
load("rider_cost", "cost_rider_by_hour.csv")
con.execute("CREATE TABLE cost AS SELECT * FROM read_json_auto('cost_sheet.json')")

# 1. Parse types. A trailing Z means UTC, so add 5h30m to get IST.
con.execute(f"""
CREATE TABLE typed AS
SELECT order_id, customer_id, store_id, city AS raw_city,
  CASE WHEN trim(created_at) LIKE '%Z'
       THEN try_cast(replace(left(trim(created_at), 19), 'T', ' ') AS TIMESTAMP) + INTERVAL 330 MINUTE
       ELSE coalesce(try_strptime(trim(created_at), '{SLASH_FORMAT}'),
                     try_cast(trim(created_at) AS TIMESTAMP))
  END AS ts,
  upper(trim(status)) AS status,
  CAST(gmv AS DOUBLE) AS gmv,
  coalesce(try_cast(discount AS DOUBLE), 0) AS discount,
  coalesce(try_cast(delivery_fee AS DOUBLE), 0) AS fee,
  try_cast(promised_minutes AS DOUBLE) AS promised,
  try_cast(delivered_minutes AS DOUBLE) AS delivered,
  upper(trim(is_test)) IN ('TRUE', '1') AS is_test
FROM raw_orders
""")

# 2. Refunds are negative rows. Separate them BEFORE removing duplicate orders.
con.execute("CREATE TABLE refunds AS SELECT DISTINCT order_id, ts, gmv FROM typed WHERE gmv < 0")
con.execute("""
CREATE TABLE dedup AS
SELECT * FROM typed WHERE gmv >= 0 OR gmv IS NULL
QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY ts) = 1
""")

# 3. Delivered, non-test orders. City comes from the store, which avoids spelling variants.
con.execute("""
CREATE TABLE clean AS
WITH r AS (SELECT regexp_extract(order_id, '[0-9]+') AS oid, -sum(gmv) AS refund FROM refunds GROUP BY 1)
SELECT d.* EXCLUDE (raw_city), s.city,
  hour(d.ts) AS hr,
  CASE WHEN hour(d.ts) < 4 THEN 'night' ELSE 'day' END AS period,
  d.ts >= TIMESTAMP '2026-09-28' AS since_launch,
  coalesce(r.refund, 0) AS refund
FROM dedup d
LEFT JOIN stores s USING (store_id)
LEFT JOIN r ON r.oid = regexp_extract(d.order_id, '[0-9]+')
WHERE d.status = 'DELIVERED' AND NOT d.is_test
""")

# 4. Margin. Night store cost covers every enabled store for every night since launch.
con.execute("""
CREATE TABLE store_cost AS
SELECT s.city,
  count(*) * 56  -- 8 weeks: 28 Sep to 22 Nov
           * (SELECT night_store_cost_per_store_per_night_inr FROM cost) AS night_cost
FROM stores s WHERE upper(s.night_enabled) = 'TRUE'
GROUP BY s.city
""")
con.execute("""
CREATE TABLE margin AS
SELECT c.*,
  k.gross_margin_on_goods * (c.gmv - c.discount) + c.fee
  - CAST(h.rider_cost_per_order AS DOUBLE)
  - k.packaging_cost_per_order AS before_store
FROM clean c CROSS JOIN cost k
LEFT JOIN rider_cost h ON CAST(h.hour AS INT) = c.hr
""")

AUDIT = {
 "Timestamp formats": """SELECT regexp_replace(created_at, '[0-9]', '9', 'g') AS shape, source_system, count(*) n
     FROM raw_orders GROUP BY ALL ORDER BY n DESC""",
 "Slash date parts (a value over 12 shows which one is the day)": """SELECT
     max(try_cast(split_part(created_at,'/',1) AS INT)) max_first,
     max(try_cast(split_part(created_at,'/',2) AS INT)) max_second
     FROM raw_orders WHERE created_at LIKE '%/%'""",
 "Unparsed timestamps and date range": "SELECT count(*) - count(ts) unparsed, min(ts), max(ts) FROM typed",
 "City spellings": "SELECT city, count(*) n FROM raw_orders GROUP BY 1 ORDER BY 1",
 "Status and test flag": "SELECT status, is_test, count(*) n, min(gmv), max(gmv) FROM typed GROUP BY ALL ORDER BY ALL",
 "Duplicate ids whose values disagree": """SELECT count(*) n FROM (SELECT order_id FROM typed WHERE gmv >= 0
     GROUP BY 1 HAVING count(DISTINCT (ts, gmv, status, store_id)) > 1)""",
 "Orders with no store match or no rider cost": """SELECT count(*) FILTER (city IS NULL) no_store,
     count(*) FILTER (before_store IS NULL) no_margin FROM margin""",
 "Users assigned more than once": """SELECT count(*) n FROM (SELECT customer_id FROM assignment
     GROUP BY 1 HAVING count(*) > 1)""",
}

MARGIN_BY_PERIOD = """
WITH o AS (SELECT period, sum(before_store) m, count(*) n FROM margin WHERE since_launch GROUP BY 1)
SELECT period, (m - CASE WHEN period='night' THEN (SELECT sum(night_cost) FROM store_cost) ELSE 0 END) / n
       AS margin_per_order FROM o ORDER BY 1"""

Q = {
 1: "SELECT count(*) FROM clean",
 2: "SELECT city, sum(gmv - refund) AS net_gmv FROM clean WHERE since_launch GROUP BY 1 ORDER BY 2 DESC",
 3: "SELECT 100.0 * count(*) FILTER (period='night') / count(*) FROM clean WHERE since_launch",
 4: "SELECT period, avg(gmv) FROM clean WHERE since_launch GROUP BY 1 ORDER BY 1",
 5: """SELECT period, 100.0 * count(*) FILTER (delivered <= promised)
       / count(*) FILTER (delivered IS NOT NULL AND promised IS NOT NULL)
       FROM clean WHERE since_launch GROUP BY 1 ORDER BY 1""",
 6: MARGIN_BY_PERIOD,
 7: """SELECT m.city, (sum(before_store) - any_value(s.night_cost)) / count(*) AS margin_per_night_order
       FROM margin m JOIN store_cost s USING (city)
       WHERE since_launch AND period='night' GROUP BY 1 ORDER BY 2""",
 8: """SELECT 100.0 * count(*) FILTER (n >= 2) / count(*) FROM
       (SELECT customer_id, count(*) n FROM clean WHERE since_launch AND period='night' GROUP BY 1)""",
 9: "SELECT period, 100.0 * sum(refund) / sum(gmv) FROM clean WHERE since_launch GROUP BY 1 ORDER BY 1",
 10: """SELECT count(*) - count(DISTINCT order_id) AS duplicates_removed
        FROM typed WHERE gmv >= 0 OR gmv IS NULL""",
 11: "SELECT count(*) FROM raw_orders WHERE trim(created_at) LIKE '%Z'",
 12: """WITH n AS (SELECT customer_id, count(*) orders FROM clean
                   WHERE since_launch AND period='night' GROUP BY 1),
        g AS (SELECT experiment_group, sum(coalesce(orders,0)) / count(*) AS per_user
              FROM assignment LEFT JOIN n USING (customer_id) GROUP BY 1)
        SELECT f.per_user AS free_delivery, c.per_user AS control,
               100 * (f.per_user / c.per_user - 1) AS lift_pct
        FROM g f, g c WHERE f.experiment_group='free_delivery' AND c.experiment_group='control'""",
}

for title, sql in AUDIT.items():
    print(f"\n== {title}")
    con.sql(sql).show(max_rows=50)

with open("answers.md", "w", encoding="utf-8") as out:
    for number, sql in Q.items():
        rows = con.execute(sql).fetchall()
        print(f"\nQ{number}: {rows}")
        out.write(f"## Q{number}\n\nAnswer: {rows}\n\n```sql\n{sql}\n```\n\n")

print("\n== Refund check: sample rows, then (refunds, matched to a clean order)")
print(con.execute("SELECT order_id, gmv, ts FROM refunds LIMIT 3").fetchall())
print(con.execute("""SELECT count(*), count(*) FILTER (regexp_extract(order_id,'[0-9]+') IN
    (SELECT regexp_extract(order_id,'[0-9]+') FROM clean)) FROM refunds""").fetchall())
print("\n== Orders dated 23 Nov or later")
print(con.execute("""SELECT count(*) FROM clean WHERE ts >= '2026-11-23'""").fetchall())
print(con.execute("""SELECT order_id, created_at, source_system FROM raw_orders
    WHERE order_id IN (SELECT order_id FROM clean WHERE ts >= '2026-11-23') LIMIT 5""").fetchall())

# Unit economics by city and hour band (M2)
con.execute("""CREATE TABLE final AS
SELECT m.order_id, m.customer_id, m.city, m.ts, m.period, m.since_launch, m.gmv, m.refund,
  CASE WHEN hr < 4 THEN '00-04' WHEN hr < 8 THEN '04-08' WHEN hr < 12 THEN '08-12'
       WHEN hr < 16 THEN '12-16' WHEN hr < 20 THEN '16-20' ELSE '20-24' END AS hour_band,
  CAST(date_trunc('week', m.ts) AS DATE) AS week,
  CASE WHEN delivered IS NULL OR promised IS NULL THEN NULL
       ELSE CAST(delivered <= promised AS INT) END AS on_time,
  m.before_store,
  m.before_store - CASE WHEN period='night' AND since_launch
       THEN s.night_cost / count(*) OVER (PARTITION BY m.city, period, since_launch) ELSE 0 END AS margin,
  coalesce(a.experiment_group, 'not assigned') AS experiment_group
FROM margin m LEFT JOIN store_cost s USING (city)
LEFT JOIN assignment a USING (customer_id)""")
con.execute("COPY final TO 'dashboard.parquet' (FORMAT parquet, COMPRESSION zstd)")
con.execute("""COPY (SELECT city, hour_band, count(*) orders, round(avg(margin), 2) margin_per_order
    FROM final WHERE since_launch GROUP BY ALL ORDER BY ALL) TO 'unit_economics.csv' (HEADER)""")
