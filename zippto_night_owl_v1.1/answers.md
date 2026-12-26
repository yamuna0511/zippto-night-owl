## Q1

Answer: [(316981,)]

```sql
SELECT count(*) FROM clean
```

## Q2

Answer: [('Bengaluru', 32123771.739999942), ('Mumbai', 29164027.489999887), ('Gurugram', 17017372.660000023), ('Hyderabad', 16815852.519999977)]

```sql
SELECT city, sum(gmv - refund) AS net_gmv FROM clean WHERE since_launch GROUP BY 1 ORDER BY 2 DESC
```

## Q3

Answer: [(16.890390615106547,)]

```sql
SELECT 100.0 * count(*) FILTER (period='night') / count(*) FROM clean WHERE since_launch
```

## Q4

Answer: [('day', 575.3007707278564), ('night', 475.0759724636196)]

```sql
SELECT period, avg(gmv) FROM clean WHERE since_launch GROUP BY 1 ORDER BY 1
```

## Q5

Answer: [('day', 66.58401612378188), ('night', 80.31216985311659)]

```sql
SELECT period, 100.0 * count(*) FILTER (delivered <= promised)
       / count(*) FILTER (delivered IS NOT NULL AND promised IS NOT NULL)
       FROM clean WHERE since_launch GROUP BY 1 ORDER BY 1
```

## Q6

Answer: [('day', 97.17427785265565), ('night', -21.52177451521669)]

```sql

WITH o AS (SELECT period, sum(before_store) m, count(*) n FROM margin WHERE since_launch GROUP BY 1)
SELECT period, (m - CASE WHEN period='night' THEN (SELECT sum(night_cost) FROM store_cost) ELSE 0 END) / n
       AS margin_per_order FROM o ORDER BY 1
```

## Q7

Answer: [('Hyderabad', -52.14308919185932), ('Gurugram', -50.65469589616336), ('Mumbai', -9.40840082469629), ('Bengaluru', -1.7691879642501662)]

```sql
SELECT m.city, (sum(before_store) - any_value(s.night_cost)) / count(*) AS margin_per_night_order
       FROM margin m JOIN store_cost s USING (city)
       WHERE since_launch AND period='night' GROUP BY 1 ORDER BY 2
```

## Q8

Answer: [(85.71587867975022,)]

```sql
SELECT 100.0 * count(*) FILTER (n >= 2) / count(*) FROM
       (SELECT customer_id, count(*) n FROM clean WHERE since_launch AND period='night' GROUP BY 1)
```

## Q9

Answer: [('day', 1.810398084646292), ('night', 2.7187524107068266)]

```sql
SELECT period, 100.0 * sum(refund) / sum(gmv) FROM clean WHERE since_launch GROUP BY 1 ORDER BY 1
```

## Q10

Answer: [(3579,)]

```sql
SELECT count(*) - count(DISTINCT order_id) AS duplicates_removed
        FROM typed WHERE gmv >= 0 OR gmv IS NULL
```

## Q11

Answer: [(102224,)]

```sql
SELECT count(*) FROM raw_orders WHERE trim(created_at) LIKE '%Z'
```

## Q12

Answer: [(0.74670584889563, 0.6501291742416994, 14.854997818945147)]

```sql
WITH n AS (SELECT customer_id, count(*) orders FROM clean
                   WHERE since_launch AND period='night' GROUP BY 1),
        g AS (SELECT experiment_group, sum(coalesce(orders,0)) / count(*) AS per_user
              FROM assignment LEFT JOIN n USING (customer_id) GROUP BY 1)
        SELECT f.per_user AS free_delivery, c.per_user AS control,
               100 * (f.per_user / c.per_user - 1) AS lift_pct
        FROM g f, g c WHERE f.experiment_group='free_delivery' AND c.experiment_group='control'
```

