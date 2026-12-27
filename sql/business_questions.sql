CREATE OR REPLACE VIEW raw_orders AS
SELECT * FROM read_csv_auto('data/raw/organization_dataset/orders.csv', header=true);

CREATE OR REPLACE VIEW customers AS
SELECT * FROM read_csv_auto('data/raw/organization_dataset/customers.csv', header=true);

CREATE OR REPLACE VIEW stores AS
SELECT * FROM read_csv_auto('data/raw/organization_dataset/stores.csv', header=true);

CREATE OR REPLACE VIEW experiment_assignment AS
SELECT * FROM read_csv_auto('data/raw/organization_dataset/experiment_assignment.csv', header=true);

CREATE OR REPLACE VIEW rider_cost_by_hour AS
SELECT * FROM read_csv_auto('data/raw/organization_dataset/cost_rider_by_hour.csv', header=true);

CREATE OR REPLACE VIEW launch_orders AS
SELECT * FROM read_csv_auto('data/processed/launch_orders.csv', header=true);

CREATE OR REPLACE VIEW cleaned_delivered_orders AS
SELECT * FROM read_csv_auto('data/processed/cleaned_delivered_orders.csv', header=true);

CREATE OR REPLACE VIEW city_unit_economics AS
SELECT * FROM read_csv_auto('data/processed/city_unit_economics.csv', header=true);

CREATE OR REPLACE VIEW cost_parameters AS
SELECT * FROM read_csv_auto('data/processed/cost_parameters.csv', header=true);

-- Q1. Delivered, non-test orders after deduplication.
SELECT COUNT(*) AS delivered_orders FROM cleaned_delivered_orders;

-- Q2. Net GMV by city since launch.
SELECT city_clean AS city, SUM(gmv) AS gross_gmv_inr,
       SUM(refund_gmv) AS refund_gmv_inr, SUM(net_gmv) AS net_gmv_inr
FROM launch_orders
GROUP BY city_clean
ORDER BY net_gmv_inr DESC;

-- Q3. Night-order share (00:00–03:59 IST).
SELECT 100.0 * COUNT(*) FILTER (WHERE hour BETWEEN 0 AND 3)
       / NULLIF(COUNT(*), 0) AS night_order_share_pct
FROM launch_orders;

-- Q4. GMV average order value by daypart.
SELECT band, AVG(gmv) AS aov_inr, COUNT(*) AS orders
FROM launch_orders
GROUP BY band
ORDER BY band;

-- Q5. On-time delivery percentage by daypart.
SELECT band,
       100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes
                        THEN 1.0 ELSE 0.0 END) AS on_time_pct
FROM launch_orders
GROUP BY band
ORDER BY band;

-- Q6. Contribution margin per order. Fixed cost includes all enabled store-nights.
SELECT band,
       (SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)
        - CASE WHEN band = 'night'
               THEN (SELECT total_night_store_cost
                     FROM cost_parameters LIMIT 1)
               ELSE 0 END) / NULLIF(COUNT(*), 0)
          AS contribution_margin_per_order_inr
FROM launch_orders
GROUP BY band
ORDER BY band;

-- Q7. City with the lowest night contribution margin per order.
WITH night_city AS (
    SELECT city_clean AS city, COUNT(*) AS night_orders,
           SUM(net_revenue) - SUM(rider_cost) - SUM(packaging_cost)
             AS pre_store_contribution
    FROM launch_orders
    WHERE band = 'night'
    GROUP BY city_clean
)
SELECT n.city,
       (n.pre_store_contribution - COALESCE(c.night_fixed_cost, 0))
       / NULLIF(n.night_orders, 0) AS night_cm_per_order_inr
FROM night_city n
LEFT JOIN city_unit_economics c ON n.city = c.city
ORDER BY night_cm_per_order_inr ASC
LIMIT 1;

-- Q8. Repeat rate among customers with at least one night order.
WITH night_customer_orders AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM launch_orders
    WHERE band = 'night'
    GROUP BY customer_id
)
SELECT 100.0 * AVG(CASE WHEN night_orders >= 2 THEN 1.0 ELSE 0.0 END)
       AS night_repeat_rate_pct
FROM night_customer_orders;

-- Q9. Refund GMV as a percentage of GMV by daypart.
SELECT band,
       100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0) AS refund_rate_pct
FROM launch_orders
GROUP BY band;

-- Q10. Duplicate raw order rows removed by the cleaning pipeline.
SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;

-- Q11. Raw rows with UTC-stamped created_at timestamps.
SELECT COUNT(*) AS utc_timestamp_rows
FROM raw_orders
WHERE ends_with(CAST(created_at AS VARCHAR), 'Z');

-- Q12. Night orders per assigned user and treatment lift.
WITH user_night_orders AS (
    SELECT a.customer_id, a.experiment_group,
           COUNT(o.order_id) AS night_orders
    FROM experiment_assignment a
    LEFT JOIN launch_orders o
      ON a.customer_id = o.customer_id AND o.band = 'night'
    GROUP BY a.customer_id, a.experiment_group
),
group_metrics AS (
    SELECT experiment_group, COUNT(*) AS assigned_users,
           SUM(night_orders) AS night_orders,
           SUM(night_orders) * 1.0 / NULLIF(COUNT(*), 0)
             AS night_orders_per_assigned_user
    FROM user_night_orders
    GROUP BY experiment_group
)
SELECT experiment_group, assigned_users, night_orders,
       night_orders_per_assigned_user,
       100.0 * (
         MAX(CASE WHEN experiment_group = 'free_delivery'
                  THEN night_orders_per_assigned_user END) OVER ()
         / NULLIF(
             MAX(CASE WHEN experiment_group = 'control'
                      THEN night_orders_per_assigned_user END) OVER (), 0
           ) - 1
       ) AS treatment_lift_pct
FROM group_metrics
ORDER BY experiment_group;
