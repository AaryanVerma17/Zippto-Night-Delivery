import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(page_title="Zippto Night Owl | Decision Dashboard",layout="wide")
st.title("Zippto Night Owl - Night Delivery Economics")
st.caption("Cleaned, delivered orders only | Night = 00:00–03:59 IST | Launch cohort from 28 Sep 2026")
df=pd.read_csv("data/processed/launch_orders.csv",parse_dates=["created_at_ist"])
for c in ["city_clean","hour_band","week","experiment_group","band"]:
    if c not in df.columns:
        if c=="week": df[c]=pd.to_datetime(df.created_at_ist).dt.to_period("W").astype(str)
        elif c=="band": df[c]=df.hour.between(0,3).map({True:"night",False:"day"})
        else: df[c]="Unknown"
c1,c2,c3,c4=st.columns(4)
with c1: cities=st.multiselect("City",sorted(df.city_clean.dropna().unique()),default=sorted(df.city_clean.dropna().unique()))
with c2: bands=st.multiselect("Hour band",sorted(df.hour_band.dropna().astype(str).unique()),default=sorted(df.hour_band.dropna().astype(str).unique()))
with c3: weeks=st.multiselect("Week",sorted(df.week.dropna().unique()),default=sorted(df.week.dropna().unique()))
with c4: groups=st.multiselect("Experiment group",sorted(df.experiment_group.dropna().unique()),default=sorted(df.experiment_group.dropna().unique()))
f=df[df.city_clean.isin(cities)&df.hour_band.astype(str).isin(bands)&df.week.isin(weeks)&df.experiment_group.isin(groups)].copy()
if f.empty:
    st.warning("No orders match the selected filters.")
    st.stop()
f["on_time"]=(f.delivered_minutes<=f.promised_minutes)
f["refund_rate_value"]=f.refund_gmv/f.gmv.replace(0, pd.NA)
orders=len(f); gmv=f.gmv.sum(); aov=f.gmv.mean()
margin=f.cm_order_allocated.mean()
repeat=(f[f.band=="night"].groupby("customer_id").size().ge(2).mean()) if (f.band=="night").any() else 0
ontime=f.on_time.mean()
k1,k2,k3,k4,k5,k6=st.columns(6)
k1.metric("Delivered orders",f"{orders:,}")
k2.metric("Gross GMV",f"₹{gmv:,.0f}")
k3.metric("AOV",f"₹{aov:,.0f}")
k4.metric("Avg. order CM*",f"₹{margin:,.1f}")
k5.metric("On-time",f"{ontime:.1%}")
k6.metric("Night repeat**",f"{repeat:.1%}")
st.caption("*Mean order-level contribution includes allocated night store costs for active store-nights; empty store-nights are included in the aggregate night CM in the report. **Repeat among filtered night customers.")
left,right=st.columns(2)
with left:
    byhour=f.groupby("hour_band",observed=False).agg(orders=("order_id","count"),gmv=("gmv","sum")).reset_index()
    st.plotly_chart(px.bar(byhour,x="hour_band",y="orders",title="Orders by hour band"),use_container_width=True)
with right:
    bycity=f.groupby("city_clean").agg(gmv=("gmv","sum"),refund=("refund_gmv","sum")).reset_index()
    bycity["net_gmv"]=bycity.gmv-bycity.refund
    st.plotly_chart(px.bar(bycity,x="city_clean",y="net_gmv",title="Net GMV by city"),use_container_width=True)
left,right=st.columns(2)
with left:
    band=f.groupby("band").agg(orders=("order_id","count"),aov=("gmv","mean"),on_time=("on_time","mean")).reset_index()
    st.plotly_chart(px.bar(band,x="band",y="aov",title="AOV by night/day"),use_container_width=True)
with right:
    trend=f.groupby(["week","experiment_group"]).size().reset_index(name="orders")
    st.plotly_chart(px.line(trend,x="week",y="orders",color="experiment_group",markers=True,title="Weekly orders by experiment group"),use_container_width=True)
st.subheader("Drill-down")
cols=["order_id","customer_id","city_clean","created_at_ist","hour","hour_band","band","experiment_group","gmv","discount","delivery_fee","refund_gmv","net_revenue","rider_cost","packaging_cost","night_store_cost_allocated","cm_order_allocated","delivered_minutes","promised_minutes"]
st.dataframe(f[[c for c in cols if c in f.columns]].sort_values("created_at_ist",ascending=False),use_container_width=True,height=360)
st.download_button("Download filtered rows",f[[c for c in cols if c in f.columns]].to_csv(index=False),"zippto_filtered_orders.csv","text/csv")
