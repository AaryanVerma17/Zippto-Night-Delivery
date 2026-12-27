from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ---------------------------------------------------------------------
# Zippto Night Owl | Decision Dashboard
# ---------------------------------------------------------------------
st.set_page_config(
    page_title="Zippto Night Owl | Decision Dashboard",
    page_icon="🌙",
    layout="wide",
    initial_sidebar_state="expanded",
)

NAVY = "#122033"
NAVY_LIGHT = "#1B3048"
TEAL = "#1AAE9F"
BLUE = "#5C91D6"
AMBER = "#E8AA3A"
CORAL = "#E87568"
PURPLE = "#8876D8"
INK = "#1B2A3A"
MUTED = "#6F7E90"
BG = "#F3F6FA"
PALETTE = [TEAL, BLUE, AMBER, CORAL, PURPLE]

st.markdown(
    f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&display=swap');
    html, body, [class*="css"] {{font-family:'DM Sans',sans-serif;}}
    .stApp {{background:{BG}; color:{INK};}}
    [data-testid="stSidebar"] {{background:{NAVY};}}
    [data-testid="stSidebar"] * {{color:#EAF0F7;}}
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p {{color:#B9C6D5;}}
    .hero {{
      background:linear-gradient(118deg,{NAVY} 0%,{NAVY_LIGHT} 62%,#176B70 135%);
      border-radius:20px; padding:27px 31px; color:white; margin:4px 0 22px;
      box-shadow:0 12px 28px rgba(18,32,51,.12);
    }}
    .hero .eyebrow {{font-size:11px;letter-spacing:2px;text-transform:uppercase;
      color:#8DE0D6;font-weight:800;}}
    .hero h1 {{font-size:30px;color:white;margin:7px 0 4px;font-weight:800;}}
    .hero p {{font-size:14px;color:#D2DCE7;margin:0;}}
    .section-title {{font-size:19px;font-weight:800;color:{NAVY};margin:22px 0 3px;}}
    .section-caption {{font-size:12px;color:{MUTED};margin-bottom:12px;}}
    div[data-testid="stMetric"] {{
      background:white;border:1px solid #E4EAF1;border-radius:15px;
      padding:14px 16px;box-shadow:0 4px 14px rgba(18,32,51,.04);
    }}
    div[data-testid="stMetricLabel"] {{color:{MUTED};font-weight:600;}}
    div[data-testid="stMetricValue"] {{color:{NAVY};font-weight:800;}}
    div[data-testid="stPlotlyChart"] {{
      background:white;border:1px solid #E4EAF1;border-radius:15px;
      padding:8px;box-shadow:0 4px 14px rgba(18,32,51,.035);
    }}
    .insight {{background:#E8F6F4;border-left:4px solid {TEAL};padding:12px 15px;
      border-radius:9px;color:#185C56;font-size:13px;margin:9px 0 15px;}}
    .note {{background:#FFF5E2;border-left:4px solid {AMBER};padding:12px 15px;
      border-radius:9px;color:#76510C;font-size:13px;margin:9px 0 15px;}}
    .small-muted {{font-size:11px;color:{MUTED};}}
    #MainMenu, footer {{visibility:hidden;}}
    </style>
    """,
    unsafe_allow_html=True,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data" / "processed" / "launch_orders.csv"
DEFAULT_USERS = ROOT / "data" / "processed" / "experiment_user_metrics.csv"
DEFAULT_WEEKLY = ROOT / "data" / "processed" / "weekly_experiment_trend.csv"


@st.cache_data(show_spinner="Loading processed analysis data…")
def load_csv(path: str, date_columns: tuple[str, ...] = ()) -> pd.DataFrame:
    frame = pd.read_csv(path)
    for column in date_columns:
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column], errors="coerce")
    return frame


def money(value, digits=0):
    return "—" if pd.isna(value) else f"₹{value:,.{digits}f}"


def style_fig(fig, height=340):
    fig.update_layout(
        height=height,
        margin=dict(l=18, r=18, t=55, b=18),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="DM Sans, sans-serif", color="#526174", size=11),
        title=dict(font=dict(size=15, color=NAVY), x=.02, xanchor="left"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02,
                    xanchor="right", x=1, title_text=""),
        hoverlabel=dict(bgcolor=NAVY, font_color="white"),
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#E8EDF3")
    fig.update_yaxes(showgrid=True, gridcolor="#EDF1F5", zeroline=False)
    return fig


def require_columns(frame, columns, label):
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        st.error(f"{label} is missing required columns: {', '.join(missing)}")
        st.stop()


st.sidebar.markdown("## 🌙 ZIPPTO")
st.sidebar.caption("NIGHT OWL · ANALYTICS CONTROL ROOM")
data_path = st.sidebar.text_input("Processed orders CSV", str(DEFAULT_DATA))
users_path = st.sidebar.text_input("Experiment user metrics CSV", str(DEFAULT_USERS))
weekly_path = st.sidebar.text_input("Weekly experiment CSV", str(DEFAULT_WEEKLY))

try:
    df = load_csv(data_path, ("created_at_ist",))
except Exception as exc:
    st.error(
        f"Could not load `{data_path}`. Run the analysis pipeline first and "
        "check that data/processed/launch_orders.csv exists."
    )
    st.exception(exc)
    st.stop()

require_columns(
    df,
    ["order_id", "customer_id", "created_at_ist", "gmv"],
    "Processed orders file",
)

optional_defaults = {
    "city_clean": "Unknown",
    "store_id": "Unknown",
    "hour_band": "Unknown",
    "experiment_group": "Unknown",
    "band": "Unknown",
    "refund_gmv": 0,
    "cm_order_allocated": np.nan,
    "delivered_minutes": np.nan,
    "promised_minutes": np.nan,
    "discount": 0,
    "delivery_fee": 0,
    "net_revenue": np.nan,
    "rider_cost": np.nan,
    "packaging_cost": np.nan,
    "night_store_cost_allocated": np.nan,
}
for column, default in optional_defaults.items():
    if column not in df.columns:
        df[column] = default

df["created_at_ist"] = pd.to_datetime(df["created_at_ist"], errors="coerce")
for column in [
    "gmv", "refund_gmv", "cm_order_allocated", "delivered_minutes",
    "promised_minutes", "discount", "delivery_fee", "net_revenue",
    "rider_cost", "packaging_cost", "night_store_cost_allocated",
]:
    df[column] = pd.to_numeric(df[column], errors="coerce")

if "hour" not in df.columns:
    df["hour"] = df["created_at_ist"].dt.hour
if "week" not in df.columns:
    df["week"] = df["created_at_ist"].dt.to_period("W").astype(str)
df["band"] = df["band"].astype(str).str.lower()
df["on_time"] = (
    df["delivered_minutes"].notna()
    & df["promised_minutes"].notna()
    & (df["delivered_minutes"] <= df["promised_minutes"])
)

# Sidebar filters
st.sidebar.divider()
st.sidebar.markdown("### FILTER THE VIEW")


def choices(column):
    values = df[column].dropna().astype(str).unique().tolist()
    return sorted(values) if values else ["Unknown"]


cities = st.sidebar.multiselect("City", choices("city_clean"), default=choices("city_clean"))
hour_bands = st.sidebar.multiselect("Hour band", choices("hour_band"), default=choices("hour_band"))
weeks = st.sidebar.multiselect("Week", choices("week"), default=choices("week"))
groups = st.sidebar.multiselect(
    "Experiment group", choices("experiment_group"), default=choices("experiment_group")
)

filtered = df[
    df["city_clean"].astype(str).isin(cities)
    & df["hour_band"].astype(str).isin(hour_bands)
    & df["week"].astype(str).isin(weeks)
    & df["experiment_group"].astype(str).isin(groups)
].copy()

st.markdown(
    """
    <div class="hero">
      <div class="eyebrow">Operations intelligence · Launch cohort</div>
      <h1>Night Owl Decision Dashboard</h1>
      <p>Track demand, service reliability, experiment performance and delivery unit economics.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if filtered.empty:
    st.warning("No orders match the selected filters. Adjust the sidebar filters.")
    st.stop()

# KPI calculations use the selected order population.
order_count = len(filtered)
gmv = filtered["gmv"].sum()
aov = filtered["gmv"].mean()
avg_cm = filtered["cm_order_allocated"].mean()
on_time_rate = filtered["on_time"].mean()
refund_rate = (
    filtered["refund_gmv"].sum() / filtered["gmv"].sum()
    if filtered["gmv"].sum() else np.nan
)
night_rows = filtered.loc[filtered["band"].eq("night")]
night_repeat = (
    night_rows.groupby("customer_id")["order_id"].nunique().ge(2).mean()
    if not night_rows.empty else np.nan
)

st.markdown('<div class="section-title">Performance snapshot</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-caption">Metrics reflect the selected order filters.</div>',
    unsafe_allow_html=True,
)
kpis = st.columns(6)
kpis[0].metric("Delivered orders", f"{order_count:,}")
kpis[1].metric("Gross GMV", money(gmv))
kpis[2].metric("Average order value", money(aov, 1))
kpis[3].metric("Average order CM", money(avg_cm, 1))
kpis[4].metric("On-time delivery", f"{on_time_rate:.1%}")
kpis[5].metric("Night repeat rate", f"{night_repeat:.1%}" if pd.notna(night_repeat) else "—")

st.markdown(
    f'<div class="insight">Refunds represent <b>{refund_rate:.1%}</b> of GMV in the filtered '
    'order population. Night repeat rate is calculated among customers with filtered night orders.</div>',
    unsafe_allow_html=True,
)

# Demand and city economics
st.markdown('<div class="section-title">Demand & commercial performance</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-caption">Identify demand peaks and compare net GMV across operating cities.</div>',
    unsafe_allow_html=True,
)
left, right = st.columns(2)

with left:
    hour_data = (
        filtered.groupby("hour_band", observed=False)
        .agg(orders=("order_id", "count"), gmv=("gmv", "sum"))
        .reset_index()
    )
    fig = px.bar(
        hour_data, x="hour_band", y="orders", color="orders",
        color_continuous_scale=["#CDEFEA", TEAL],
        title="Delivered orders by hour band",
        labels={"hour_band": "Hour band (IST)", "orders": "Orders"},
        hover_data={"gmv": ":,.0f"},
    )
    fig.update_coloraxes(showscale=False)
    style_fig(fig)
    st.plotly_chart(fig, use_container_width=True)

with right:
    city_data = (
        filtered.groupby("city_clean")
        .agg(gmv=("gmv", "sum"), refunds=("refund_gmv", "sum"),
             orders=("order_id", "count"))
        .reset_index()
    )
    city_data["net_gmv"] = city_data["gmv"] - city_data["refunds"]
    city_data = city_data.sort_values("net_gmv", ascending=True)
    fig = px.bar(
        city_data, x="net_gmv", y="city_clean", orientation="h",
        color="net_gmv", color_continuous_scale=["#BBD8F7", BLUE],
        title="Net GMV by city",
        labels={"net_gmv": "Net GMV (₹)", "city_clean": "City"},
        hover_data={"orders": True, "gmv": ":,.0f", "refunds": ":,.0f"},
    )
    fig.update_coloraxes(showscale=False)
    style_fig(fig, max(300, 45 * len(city_data) + 90))
    st.plotly_chart(fig, use_container_width=True)

# Day/night economics and service quality
st.markdown('<div class="section-title">Night vs day operating performance</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-caption">Compare basket value, service reliability and order contribution.</div>',
    unsafe_allow_html=True,
)
left, right = st.columns(2)

with left:
    band_data = (
        filtered.groupby("band")
        .agg(
            orders=("order_id", "count"),
            aov=("gmv", "mean"),
            on_time=("on_time", "mean"),
            contribution=("cm_order_allocated", "mean"),
        )
        .reset_index()
    )
    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=band_data["band"], y=band_data["aov"], name="Average order value",
        marker_color=TEAL, yaxis="y",
        hovertemplate="%{x}<br>AOV: ₹%{y:,.1f}<extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=band_data["band"], y=band_data["on_time"] * 100,
        name="On-time delivery", mode="lines+markers+text",
        text=(band_data["on_time"] * 100).round(1).astype(str) + "%",
        textposition="top center", line=dict(color=AMBER, width=3),
        marker=dict(size=9), yaxis="y2",
        hovertemplate="%{x}<br>On-time: %{y:.1f}%<extra></extra>",
    ))
    fig.update_layout(
        title="AOV and on-time delivery by time band",
        yaxis=dict(title="AOV (₹)", showgrid=True, gridcolor="#EDF1F5"),
        yaxis2=dict(title="On-time (%)", overlaying="y", side="right",
                    range=[0, 110], showgrid=False),
    )
    style_fig(fig)
    st.plotly_chart(fig, use_container_width=True)

with right:
    cm_band = (
        filtered.groupby("band")["cm_order_allocated"]
        .mean().reset_index(name="average_cm")
    )
    fig = px.bar(
        cm_band, x="band", y="average_cm", color="band",
        color_discrete_map={"night": CORAL, "day": TEAL},
        title="Average allocated contribution margin per order",
        labels={"band": "Time band", "average_cm": "Contribution margin (₹)"},
        text=cm_band["average_cm"].map(lambda x: f"₹{x:,.1f}" if pd.notna(x) else "—"),
    )
    fig.add_hline(y=0, line_dash="dash", line_color="#7B8794")
    fig.update_traces(textposition="outside")
    fig.update_layout(showlegend=False)
    style_fig(fig)
    st.plotly_chart(fig, use_container_width=True)

# Experiment: use precomputed assigned-user denominators so zero-order users remain included.
st.markdown('<div class="section-title">Experiment effectiveness</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-caption">Night orders per assigned user, not total orders. '
    'This preserves the assigned-user denominator, including users with zero orders.</div>',
    unsafe_allow_html=True,
)

try:
    weekly = load_csv(weekly_path)
    require_columns(
        weekly,
        ["week", "free_delivery_per_user", "control_per_user"],
        "Weekly experiment file",
    )
    weekly = weekly[weekly["week"].astype(str).isin(weeks)].copy()
    weekly = weekly.sort_values("week")
    if weekly.empty:
        st.info("No weekly experiment observations match the selected weeks.")
    else:
        weekly_long = weekly.melt(
            id_vars="week",
            value_vars=["free_delivery_per_user", "control_per_user"],
            var_name="experiment_group",
            value_name="night_orders_per_assigned_user",
        )
        weekly_long["experiment_group"] = weekly_long["experiment_group"].map({
            "free_delivery_per_user": "Free delivery",
            "control_per_user": "Control",
        })
        fig = px.line(
            weekly_long,
            x="week",
            y="night_orders_per_assigned_user",
            color="experiment_group",
            markers=True,
            color_discrete_map={"Free delivery": TEAL, "Control": BLUE},
            title="Weekly night orders per assigned user",
            labels={
                "week": "Week",
                "night_orders_per_assigned_user": "Night orders / assigned user",
                "experiment_group": "Experiment group",
            },
        )
        fig.update_traces(line=dict(width=3), marker=dict(size=8))
        style_fig(fig, 360)
        st.plotly_chart(fig, use_container_width=True)
        st.caption(
            "The weekly experiment series uses the full assigned population by group. "
            "It is not recalculated for the city or experiment-group order filters."
        )
except Exception as exc:
    st.warning(
        "The weekly experiment file could not be loaded. Run analysis.py to generate "
        "data/processed/weekly_experiment_trend.csv."
    )
    st.caption(str(exc))

# Hierarchical drill-down: city -> store -> orders.
st.markdown('<div class="section-title">City → store → order drill-down</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="section-caption">Choose a city and store to inspect the underlying order records.</div>',
    unsafe_allow_html=True,
)

city_options = sorted(filtered["city_clean"].dropna().astype(str).unique())
selected_city = st.selectbox("Select city", city_options)
city_slice = filtered[filtered["city_clean"].astype(str).eq(selected_city)].copy()

store_options = sorted(city_slice["store_id"].dropna().astype(str).unique())
selected_store = st.selectbox("Select store", store_options) if store_options else None

if selected_store is not None:
    store_slice = city_slice[city_slice["store_id"].astype(str).eq(selected_store)].copy()
    s1, s2, s3 = st.columns(3)
    s1.metric("Store orders", f"{len(store_slice):,}")
    s2.metric("Store GMV", money(store_slice["gmv"].sum()))
    s3.metric("Average store CM", money(store_slice["cm_order_allocated"].mean(), 1))

    display_columns = [
        "order_id", "customer_id", "store_id", "city_clean",
        "created_at_ist", "hour", "hour_band", "band", "experiment_group",
        "gmv", "discount", "delivery_fee", "refund_gmv", "net_revenue",
        "rider_cost", "packaging_cost", "night_store_cost_allocated",
        "cm_order_allocated", "delivered_minutes", "promised_minutes",
    ]
    visible_columns = [column for column in display_columns if column in store_slice.columns]
    store_slice = store_slice.sort_values("created_at_ist", ascending=False)

    st.dataframe(
        store_slice[visible_columns],
        use_container_width=True,
        height=350,
        hide_index=True,
    )
    st.download_button(
        "⬇ Download selected store orders",
        store_slice[visible_columns].to_csv(index=False).encode("utf-8"),
        file_name=f"zippto_{selected_city}_{selected_store}_orders.csv".replace(" ", "_"),
        mime="text/csv",
    )

st.markdown(
    '<div class="small-muted">ZIPPTO NIGHT OWL · Decision-support dashboard. '
    'Order-level allocated margin and aggregate store-night economics may differ '
    'when enabled store-nights with zero orders are included in aggregate reporting.</div>',
    unsafe_allow_html=True,
)
