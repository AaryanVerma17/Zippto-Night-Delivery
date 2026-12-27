"""Zippto Night Owl: reproducible data cleaning and analysis pipeline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest


LAUNCH_DATE = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
NIGHT_START_HOUR = 0
NIGHT_END_HOUR = 3
CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}


def require_columns(df: pd.DataFrame, required: set[str], filename: str) -> None:
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"{filename} is missing required columns: {missing}")


def read_inputs(data_dir: Path) -> tuple[pd.DataFrame, ...]:
    required_files = [
        "orders.csv",
        "customers.csv",
        "stores.csv",
        "experiment_assignment.csv",
        "cost_rider_by_hour.csv",
        "cost_sheet.json",
    ]
    missing = [name for name in required_files if not (data_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing source file(s) in {data_dir}: {', '.join(missing)}"
        )

    orders = pd.read_csv(data_dir / "orders.csv")
    customers = pd.read_csv(data_dir / "customers.csv")
    stores = pd.read_csv(data_dir / "stores.csv")
    assignment = pd.read_csv(data_dir / "experiment_assignment.csv")
    rider_cost = pd.read_csv(data_dir / "cost_rider_by_hour.csv")
    with (data_dir / "cost_sheet.json").open("r", encoding="utf-8") as file:
        costs = json.load(file)

    require_columns(
        orders,
        {
            "order_id", "customer_id", "store_id", "city", "created_at",
            "source_system", "status", "gmv", "discount", "delivery_fee",
            "promised_minutes", "delivered_minutes", "is_test",
        },
        "orders.csv",
    )
    require_columns(customers, {"customer_id", "city", "signup_date"}, "customers.csv")
    require_columns(stores, {"store_id", "city", "night_enabled"}, "stores.csv")
    require_columns(
        assignment, {"customer_id", "experiment_group", "assigned_at"},
        "experiment_assignment.csv",
    )
    require_columns(
        rider_cost, {"hour", "rider_cost_per_order"}, "cost_rider_by_hour.csv"
    )

    required_cost_keys = {
        "gross_margin_on_goods",
        "packaging_cost_per_order",
        "night_store_cost_per_store_per_night_inr",
    }
    missing_costs = sorted(required_cost_keys - set(costs))
    if missing_costs:
        raise ValueError(f"cost_sheet.json is missing keys: {missing_costs}")

    return orders, customers, stores, assignment, rider_cost, costs


def parse_created_at_to_ist(values: pd.Series) -> pd.Series:
    """UTC-convert Z-suffixed values; interpret naive values as already in IST."""
    text_values = values.astype("string").str.strip()
    is_utc = text_values.str.endswith("Z", na=False)
    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns, UTC]")

    if is_utc.any():
        parsed.loc[is_utc] = pd.to_datetime(
            text_values.loc[is_utc], utc=True, errors="coerce"
        )

    if (~is_utc).any():
        naive = pd.to_datetime(text_values.loc[~is_utc], errors="coerce")
        parsed.loc[~is_utc] = (
            naive.dt.tz_localize(
                "Asia/Kolkata", ambiguous="NaT", nonexistent="NaT"
            ).dt.tz_convert("UTC")
        )

    return parsed.dt.tz_convert("Asia/Kolkata")


def safe_rate(numerator: float, denominator: float) -> float:
    return float(numerator / denominator) if denominator else float("nan")


def main(data_dir: str | Path, output_dir: str | Path = "data/processed") -> dict[str, Any]:
    data_dir = Path(data_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    raw, customers, stores, assignment, rider_cost, costs = read_inputs(data_dir)
    raw_rows = len(raw)

    # Normalise types and timestamps.
    raw["created_at_ist"] = parse_created_at_to_ist(raw["created_at"])
    raw["city_norm"] = raw["city"].astype("string").str.strip().str.lower()
    raw["city_clean"] = raw["city_norm"].map(CITY_MAP)
    raw["source_rank"] = raw["source_system"].map(
        {"app": 0, "legacy_pos": 1}
    ).fillna(9)
    raw["is_test"] = (
        raw["is_test"].astype("string").str.strip().str.lower()
        .isin({"true", "1", "yes", "y"})
    )
    for column in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
        raw[column] = pd.to_numeric(raw[column], errors="coerce")

    duplicate_rows_removed = int(raw_rows - raw["order_id"].nunique())
    clean = (
        raw.sort_values(["order_id", "source_rank"])
        .drop_duplicates(subset="order_id", keep="first")
        .copy()
    )
    test_rows_after_dedup = int(clean["is_test"].sum())

    # Refund rows are linked to their original order by removing the -R suffix.
    refunds = clean.loc[clean["status"].eq("REFUNDED")].copy()
    refunds["linked_order_id"] = refunds["order_id"].astype(str).str.replace(
        r"-R$", "", regex=True
    )
    refund_map = refunds.groupby("linked_order_id")["gmv"].apply(
        lambda values: values.abs().sum()
    )

    delivered = clean.loc[
        clean["status"].eq("DELIVERED") & ~clean["is_test"]
    ].copy()
    store_city = stores.drop_duplicates("store_id").set_index("store_id")["city"]
    delivered["city_clean"] = delivered["city_clean"].fillna(
        delivered["store_id"].map(store_city)
    )
    delivered["refund_gmv"] = (
        delivered["order_id"].map(refund_map).fillna(0).astype(float)
    )
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_gmv"]
    delivered["hour"] = delivered["created_at_ist"].dt.hour
    delivered["date"] = delivered["created_at_ist"].dt.date
    delivered["band"] = np.where(
        delivered["hour"].between(NIGHT_START_HOUR, NIGHT_END_HOUR), "night", "day"
    )

    # Launch-period population.
    since = delivered.loc[delivered["created_at_ist"] >= LAUNCH_DATE].copy()
    if since.empty:
        raise ValueError(
            "No delivered non-test orders were found on or after 2026-09-28. "
            "Check the dataset and launch-date definition."
        )

    rider_cost = rider_cost.copy()
    rider_cost["hour"] = pd.to_numeric(rider_cost["hour"], errors="coerce")
    rider_cost["rider_cost_per_order"] = pd.to_numeric(
        rider_cost["rider_cost_per_order"], errors="coerce"
    )
    since = since.merge(rider_cost, on="hour", how="left", validate="many_to_one")
    if since["rider_cost_per_order"].isna().any():
        missing_hours = sorted(since.loc[
            since["rider_cost_per_order"].isna(), "hour"
        ].dropna().unique().tolist())
        raise ValueError(f"Rider cost is missing for hour(s): {missing_hours}")

    gross_margin = float(costs["gross_margin_on_goods"])
    packaging_cost = float(costs["packaging_cost_per_order"])
    fixed_cost_per_store_night = float(
        costs["night_store_cost_per_store_per_night_inr"]
    )
    since["net_revenue"] = (
        gross_margin * (since["gmv"] - since["discount"]) + since["delivery_fee"]
    )
    since["rider_cost"] = since["rider_cost_per_order"]
    since["packaging_cost"] = packaging_cost

    stores["night_enabled"] = (
        stores["night_enabled"].astype("string").str.strip().str.lower()
        .isin({"true", "1", "yes", "y"})
    )
    enabled_stores = stores.loc[stores["night_enabled"]].copy()
    last_observed_date = since["created_at_ist"].max().date()
    number_of_nights = (last_observed_date - LAUNCH_DATE.date()).days + 1
    total_store_nights = int(len(enabled_stores) * number_of_nights)
    total_night_store_cost = total_store_nights * fixed_cost_per_store_night

    enabled_store_count_by_city = enabled_stores.groupby("city").size().to_dict()
    fixed_cost_by_city = {
        city: int(count) * number_of_nights * fixed_cost_per_store_night
        for city, count in enabled_store_count_by_city.items()
    }

    night = since.loc[since["band"].eq("night")].copy()
    day = since.loc[since["band"].eq("day")].copy()

    store_night_order_counts = (
        night.groupby(["store_id", "date"]).size().rename("store_night_orders")
    )
    since = since.join(
        store_night_order_counts,
        on=["store_id", "date"],
    )
    since["store_night_orders"] = since["store_night_orders"].fillna(0)
    since["night_store_cost_allocated"] = np.where(
        since["band"].eq("night") & since["store_night_orders"].gt(0),
        fixed_cost_per_store_night / since["store_night_orders"].replace(0, np.nan),
        0.0,
    )
    since["night_store_cost_allocated"] = (
        since["night_store_cost_allocated"].fillna(0)
    )
    since["cm_order_allocated"] = (
        since["net_revenue"]
        - since["rider_cost"]
        - since["packaging_cost"]
        - since["night_store_cost_allocated"]
    )

    night = since.loc[since["band"].eq("night")].copy()
    day = since.loc[since["band"].eq("day")].copy()
    night_cm = safe_rate(
        night["net_revenue"].sum()
        - night["rider_cost"].sum()
        - night["packaging_cost"].sum()
        - total_night_store_cost,
        len(night),
    )
    day_cm = safe_rate(
        day["net_revenue"].sum()
        - day["rider_cost"].sum()
        - day["packaging_cost"].sum(),
        len(day),
    )

    hour_labels = [
        "Night (00-03)", "Early AM (04-07)", "Morning (08-11)",
        "Afternoon (12-15)", "Evening (16-19)", "Late evening (20-23)",
    ]
    since["hour_band"] = pd.cut(
        since["hour"],
        bins=[-1, 3, 7, 11, 15, 19, 23],
        labels=hour_labels,
    )

    # Add experiment assignment to order-level launch data.
    assignment = assignment.drop_duplicates("customer_id", keep="first")
    since = since.merge(
        assignment[["customer_id", "experiment_group"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )

    # City-level economics.
    city_gmv = since.groupby("city_clean", dropna=False).agg(
        gmv=("gmv", "sum"),
        refund_gmv=("refund_gmv", "sum"),
        orders=("order_id", "count"),
    ).reset_index()
    city_gmv["net_gmv"] = city_gmv["gmv"] - city_gmv["refund_gmv"]

    city_rows = []
    for city, group in since.groupby("city_clean", dropna=False):
        n = group.loc[group["band"].eq("night")]
        d = group.loc[group["band"].eq("day")]
        city_fixed_cost = fixed_cost_by_city.get(city, 0.0)
        city_rows.append({
            "city": city,
            "orders": len(group),
            "night_orders": len(n),
            "night_fixed_cost": city_fixed_cost,
            "night_cm_per_order": safe_rate(
                n["net_revenue"].sum() - n["rider_cost"].sum()
                - n["packaging_cost"].sum() - city_fixed_cost,
                len(n),
            ),
            "day_cm_per_order": safe_rate(
                d["net_revenue"].sum() - d["rider_cost"].sum()
                - d["packaging_cost"].sum(),
                len(d),
            ),
        })
    city_economics = pd.DataFrame(city_rows)

    city_hour_rows = []
    for (city, hour_band), group in since.groupby(
        ["city_clean", "hour_band"], observed=True, dropna=False
    ):
        is_night_band = str(hour_band) == "Night (00-03)"
        fixed = fixed_cost_by_city.get(city, 0.0) if is_night_band else 0.0
        city_hour_rows.append({
            "city": city,
            "hour_band": str(hour_band),
            "orders": len(group),
            "contribution_margin_per_order": safe_rate(
                group["net_revenue"].sum()
                - group["rider_cost"].sum()
                - group["packaging_cost"].sum()
                - fixed,
                len(group),
            ),
        })
    city_hour_economics = pd.DataFrame(city_hour_rows)

    # Customer-level experiment analysis. Assigned users with no orders remain in denominator.
    base_users = assignment[["customer_id", "experiment_group"]].merge(
        customers[["customer_id", "city", "signup_date"]].drop_duplicates("customer_id"),
        on="customer_id",
        how="left",
        validate="one_to_one",
    )
    night_orders_by_user = (
        since.loc[since["band"].eq("night")]
        .groupby("customer_id").size().rename("night_orders")
    )
    all_orders_by_user = since.groupby("customer_id").size().rename("all_orders")
    user_metrics = base_users.set_index("customer_id").join(
        night_orders_by_user
    ).join(all_orders_by_user).reset_index()
    user_metrics[["night_orders", "all_orders"]] = (
        user_metrics[["night_orders", "all_orders"]].fillna(0)
    )
    user_metrics["night_converted"] = (
        user_metrics["night_orders"] > 0
    ).astype(int)

    group_rows = []
    for group_name, users in user_metrics.groupby("experiment_group"):
        order_rows = since.loc[
            since["experiment_group"].eq(group_name)
            & since["band"].eq("night")
        ]
        group_rows.append({
            "group": group_name,
            "assigned_users": len(users),
            "night_orders": len(order_rows),
            "night_orders_per_user": safe_rate(len(order_rows), len(users)),
            "night_conversion": users["night_converted"].mean(),
            "night_aov": order_rows["gmv"].mean(),
            "night_cm_per_order": order_rows["cm_order_allocated"].mean(),
            "night_cm_per_user": safe_rate(
                order_rows["cm_order_allocated"].sum(), len(users)
            ),
            "all_orders_per_user": users["all_orders"].mean(),
        })
    experiment_summary = pd.DataFrame(group_rows)

    control = user_metrics.loc[
        user_metrics["experiment_group"].eq("control"), "night_orders"
    ].to_numpy(dtype=float)
    treatment = user_metrics.loc[
        user_metrics["experiment_group"].eq("free_delivery"), "night_orders"
    ].to_numpy(dtype=float)

    frequency_diff = frequency_ci_low = frequency_ci_high = frequency_p = float("nan")
    if len(control) > 1 and len(treatment) > 1:
        welch = stats.ttest_ind(treatment, control, equal_var=False, nan_policy="omit")
        frequency_diff = float(treatment.mean() - control.mean())
        var_t = treatment.var(ddof=1) / len(treatment)
        var_c = control.var(ddof=1) / len(control)
        se = np.sqrt(var_t + var_c)
        denominator = (var_t ** 2 / (len(treatment) - 1)) + (
            var_c ** 2 / (len(control) - 1)
        )
        degrees_freedom = (var_t + var_c) ** 2 / denominator if denominator else np.nan
        critical = stats.t.ppf(0.975, degrees_freedom)
        frequency_ci_low = float(frequency_diff - critical * se)
        frequency_ci_high = float(frequency_diff + critical * se)
        frequency_p = float(welch.pvalue)

    conversion_p = float("nan")
    conversion_groups = user_metrics.groupby("experiment_group")["night_converted"].agg(
        ["sum", "count"]
    )
    if {"control", "free_delivery"}.issubset(conversion_groups.index):
        successes = conversion_groups.loc[
            ["free_delivery", "control"], "sum"
        ].to_numpy()
        totals = conversion_groups.loc[
            ["free_delivery", "control"], "count"
        ].to_numpy()
        if np.all(totals > 0):
            _, conversion_p_value = proportions_ztest(successes, totals)
            conversion_p = float(conversion_p_value)

    night_orders_for_weekly = since.loc[since["band"].eq("night")].copy()
    night_orders_for_weekly["week"] = (
        night_orders_for_weekly["created_at_ist"].dt.to_period("W").astype(str)
    )
    weekly = (
        night_orders_for_weekly.groupby(["week", "experiment_group"])
        .size().unstack(fill_value=0)
    )
    for group_name in ["free_delivery", "control"]:
        if group_name not in weekly.columns:
            weekly[group_name] = 0
    treatment_users = int(
        user_metrics["experiment_group"].eq("free_delivery").sum()
    )
    control_users = int(user_metrics["experiment_group"].eq("control").sum())
    weekly["free_delivery_per_user"] = (
        weekly["free_delivery"] / treatment_users if treatment_users else np.nan
    )
    weekly["control_per_user"] = (
        weekly["control"] / control_users if control_users else np.nan
    )
    weekly["lift_pct"] = np.where(
        weekly["control_per_user"].ne(0),
        (weekly["free_delivery_per_user"] / weekly["control_per_user"] - 1) * 100,
        np.nan,
    )

    # Four-week forecast: use additive-trend smoothing when enough weekly observations exist.
    weekly_total = night_orders_for_weekly.groupby("week").size().astype(float)
    if len(weekly_total) >= 3:
        from statsmodels.tsa.holtwinters import ExponentialSmoothing
        model = ExponentialSmoothing(
            weekly_total.to_numpy(dtype=float),
            trend="add",
            seasonal=None,
            initialization_method="estimated",
        ).fit()
        forecast_values = pd.Series(
            np.clip(
                np.asarray(model.forecast(4), dtype=float),
                a_min=0,
                a_max=None,
            )
        )
    elif len(weekly_total):
        forecast_values = pd.Series(
            [weekly_total.mean()] * 4,
            index=[f"forecast_{i}" for i in range(1, 5)],
        )
    else:
        forecast_values = pd.Series([0.0] * 4)
    forecast = pd.DataFrame({
        "forecast_week": [f"Week +{i}" for i in range(1, 5)],
        "forecast_night_orders": np.rint(forecast_values.to_numpy()).astype(int),
    })

    # Daytime behaviour across the complete assigned population.
    # Keep assigned users with zero night or day orders in the denominator.
    day_orders_by_user = (
        day.groupby("customer_id")
        .size()
        .rename("day_orders")
    )
    assigned_day_metrics = (
        user_metrics.set_index("customer_id")
        .join(day_orders_by_user)
    )
    assigned_day_metrics["day_orders"] = (
        assigned_day_metrics["day_orders"].fillna(0)
    )

    night_user_mask = assigned_day_metrics["night_orders"] > 0
    night_user_day_average = (
        float(assigned_day_metrics.loc[night_user_mask, "day_orders"].mean())
        if night_user_mask.any() else float("nan")
    )
    other_user_day_average = (
        float(assigned_day_metrics.loc[~night_user_mask, "day_orders"].mean())
        if (~night_user_mask).any() else float("nan")
    )

    # Save all reusable outputs for SQL, notebook and dashboard.
    outputs = {
        "cleaned_delivered_orders.csv": delivered,
        "launch_orders.csv": since,
        "experiment_user_metrics.csv": user_metrics,
        "city_net_gmv.csv": city_gmv,
        "city_unit_economics.csv": city_economics,
        "city_hour_band_economics.csv": city_hour_economics,
        "weekly_experiment_trend.csv": weekly.reset_index(),
        "four_week_night_forecast.csv": forecast,
    }
    for filename, frame in outputs.items():
        frame.to_csv(output_dir / filename, index=False)

    cost_parameters = pd.DataFrame([{
        "launch_date": LAUNCH_DATE.date().isoformat(),
        "last_observed_date": str(last_observed_date),
        "number_of_nights": number_of_nights,
        "enabled_store_count": len(enabled_stores),
        "fixed_cost_per_store_night": fixed_cost_per_store_night,
        "total_store_nights": total_store_nights,
        "total_night_store_cost": total_night_store_cost,
        "gross_margin_on_goods": gross_margin,
        "packaging_cost_per_order": packaging_cost,
    }])
    cost_parameters.to_csv(output_dir / "cost_parameters.csv", index=False)

    results = {
        "source_directory": str(data_dir),
        "raw_rows": raw_rows,
        "duplicate_rows_removed": duplicate_rows_removed,
        "utc_rows": int(raw["created_at"].astype("string").str.endswith("Z", na=False).sum()),
        "test_rows_after_dedup": test_rows_after_dedup,
        "delivered_orders": len(delivered),
        "launch_orders": len(since),
        "night_orders": len(night),
        "day_orders": len(day),
        "night_share": safe_rate(len(night), len(since)),
        "night_aov": float(night["gmv"].mean()) if len(night) else float("nan"),
        "day_aov": float(day["gmv"].mean()) if len(day) else float("nan"),
        "night_on_time": float(
            (night["delivered_minutes"] <= night["promised_minutes"]).mean()
        ) if len(night) else float("nan"),
        "day_on_time": float(
            (day["delivered_minutes"] <= day["promised_minutes"]).mean()
        ) if len(day) else float("nan"),
        "night_cm_per_order": night_cm,
        "day_cm_per_order": day_cm,
        "night_repeat_rate": float(
            (night_orders_for_weekly.groupby("customer_id").size() >= 2).mean()
        ) if len(night_orders_for_weekly) else float("nan"),
        "night_refund_rate": safe_rate(night["refund_gmv"].sum(), night["gmv"].sum()),
        "day_refund_rate": safe_rate(day["refund_gmv"].sum(), day["gmv"].sum()),
        "store_nights": total_store_nights,
        "night_store_cost_total": total_night_store_cost,
        "experiment": experiment_summary.to_dict(orient="records"),
        "frequency_diff": frequency_diff,
        "frequency_ci_low": frequency_ci_low,
        "frequency_ci_high": frequency_ci_high,
        "frequency_p": frequency_p,
        "conversion_p": conversion_p,
        "night_user_day_orders_avg": night_user_day_average,
        "other_user_day_orders_avg": other_user_day_average,
    }
    with (output_dir / "results.json").open("w", encoding="utf-8") as file:
        json.dump(results, file, indent=2, default=str)

    print(json.dumps(results, indent=2, default=str))
    print(f"\nAnalysis outputs saved to: {output_dir.resolve()}")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Analyse the Zippto Night Owl organisation dataset."
    )
    parser.add_argument(
        "--data-dir",
        default="data/raw/organization_dataset",
        help="Folder containing the organisation-provided CSV and JSON files.",
    )
    parser.add_argument(
        "--output-dir",
        default="data/processed",
        help="Folder in which derived analysis files will be written.",
    )
    arguments = parser.parse_args()
    main(arguments.data_dir, arguments.output_dir)
