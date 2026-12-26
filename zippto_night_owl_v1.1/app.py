from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Zippto Night Owl", layout="wide")

@st.cache_data
def load():
    return pd.read_parquet(Path(__file__).parent / "dashboard.parquet")

df = load()
st.title("Zippto Night Owl")

labels = {"city": "City", "hour_band": "Hour band", "week": "Week", "experiment_group": "Experiment group"}
for column, label in labels.items():
    chosen = st.sidebar.multiselect(label, sorted(df[column].unique()))
    if chosen:
        df = df[df[column].isin(chosen)]

if df.empty:
    st.warning("No orders match these filters.")
    st.stop()

repeat = (df.groupby("customer_id").size() >= 2).mean()
cols = st.columns(6)
for col, (name, value) in zip(cols, [
    ("Orders", f"{len(df):,}"),
    ("GMV", f"₹{df.gmv.sum() / 1e7:.2f} Cr"),
    ("AOV", f"₹{df.gmv.mean():.0f}"),
    ("Margin / order", f"₹{df.margin.mean():.1f}"),
    ("Repeat rate", f"{repeat:.1%}"),
    ("On-time", f"{df.on_time.mean():.1%}"),
]):
    col.metric(name, value)

st.subheader("Margin per order by week")
st.line_chart(df.groupby(["week", "period"]).margin.mean().unstack())

st.subheader("Drill down")
by = st.selectbox("Break down by", list(labels), format_func=labels.get)
summary = df.groupby(by).agg(orders=("order_id", "size"), gmv=("gmv", "sum"), aov=("gmv", "mean"),
                             margin_per_order=("margin", "mean"), on_time=("on_time", "mean"))
st.dataframe(summary.round(2))
value = st.selectbox("See orders for", summary.index)
st.dataframe(df[df[by] == value].head(500), hide_index=True)
