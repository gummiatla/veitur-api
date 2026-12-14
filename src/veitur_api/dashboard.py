"""Streamlit dashboard. Start with `uv run veitur dashboard`."""

from __future__ import annotations

import io
import os
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from veitur_api import demo
from veitur_api.analysis import daily_usage, monthly_usage, period_stats, readings_frame
from veitur_api.client import VeiturAPIError, VeiturClient
from veitur_api.export import METER_COLUMNS, READING_COLUMNS, meter_rows, reading_rows, write_xlsx

load_dotenv()

st.set_page_config(page_title="Veitur meter data", page_icon=":material/bolt:", layout="wide")

# Palette (see dataviz reference palette): categorical slots in fixed order, per theme.
DARK = getattr(st.context.theme, "type", None) == "dark"
SERIES = (["#338ced", "#e76624", "#00a888"] if DARK else ["#257de0", "#f47230", "#00b894"])
INK_2 = "#9c9c9c" if DARK else "#666666"
BASELINE = "#474747" if DARK else "#c2c2c2"
SURFACE = "#191919" if DARK else "#ffffff"  # matches .streamlit/config.toml
TIME_AXIS = alt.Axis(format="%b %y", labelAngle=0, tickCount="month", labelOverlap="greedy")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- data access
HAS_KEY = bool(os.environ.get("VEITUR_KEY", "").strip())


@st.cache_data(ttl=3600, show_spinner="Fetching meters from Veitur...")
def load_meters(date_from: date, date_to: date, use_demo: bool) -> list[dict]:
    if use_demo:
        return meter_rows(demo.meter_info(date_from, date_to))
    with VeiturClient() as c:
        return meter_rows(c.meter_info(date_from, date_to))


@st.cache_data(ttl=3600, show_spinner="Fetching reading history...")
def load_history(perm: str, date_from: date, date_to: date, use_demo: bool) -> dict:
    if use_demo:
        h = demo.reading_history(perm, date_from, date_to)
    else:
        with VeiturClient() as c:
            h = c.reading_history(perm, date_from, date_to)
    h.pop("customerSSN", None)
    return h


def fmt(x: float | None, digits: int = 1) -> str:
    if x is None or pd.isna(x):
        return "–"
    # Icelandic style: dot thousands separator, comma decimals.
    return f"{x:,.{digits}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Veitur")
    if HAS_KEY:
        use_demo = st.toggle("Demo data", value=False, help="Show made-up data instead of your own")
    else:
        use_demo = True
        st.info("No API key found, so made-up demo data is shown. "
                "Add `VEITUR_KEY` to the `.env` file and restart to see your own meters.")

    today = date.today()
    preset = st.segmented_control(
        "Period", ["12 months", "2 years", "3 years", "Custom"], default="2 years", required=True)
    if preset == "Custom":
        picked = st.date_input("From – to", value=(today - timedelta(days=365), today),
                               max_value=today, format="YYYY-MM-DD")
        if not isinstance(picked, tuple) or len(picked) != 2:
            st.stop()
        date_from, date_to = picked
    else:
        years = {"12 months": 1, "2 years": 2, "3 years": 3}[preset]
        date_from, date_to = today.replace(year=today.year - years), today

    try:
        meters = load_meters(date_from, date_to, use_demo)
    except VeiturAPIError as e:
        st.error(f"Could not fetch meters: {e}")
        st.stop()

    if not meters:
        st.warning("No meters found for this period.")
        st.stop()

    def meter_label(m: dict) -> str:
        parts = [m.get("meterType"), m.get("meterPlacementRemarks")]
        return f"{m.get('permanentNumber')} · " + " · ".join(p for p in parts if p)

    meter = st.selectbox("Meter", meters, format_func=meter_label)

    if st.button("Refresh data", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        st.rerun()

perm = str(meter["permanentNumber"])

# Fetch one extra year so the KPIs can compare with the same period last year.
fetch_from = date_from.replace(year=date_from.year - 1)
try:
    history = load_history(perm, fetch_from, date_to, use_demo)
except VeiturAPIError as e:
    st.error(f"Could not fetch reading history for meter {perm}: {e}")
    st.stop()

df = readings_frame(history)
daily = daily_usage(df)
in_period = df[(df["readingDate"] >= pd.Timestamp(date_from)) & (df["readingDate"] <= pd.Timestamp(date_to))]
monthly = monthly_usage(daily, date_from, date_to)

# ---------------------------------------------------------------- header + KPIs
title = meter.get("meterType") or "Meter"
st.title(f"{title} – {perm}")
st.caption(" · ".join(str(x) for x in [
    meter.get("meterPlacementRemarks"), f"Meter no. {meter.get('meterNumber')}",
    f"{date_from} to {date_to}", "DEMO DATA" if use_demo else None] if x))

now = period_stats(daily, date_from, date_to)
prev = period_stats(daily, date_from.replace(year=date_from.year - 1),
                    date_to.replace(year=date_to.year - 1))
delta = None
if now["per_day"] and prev["per_day"]:
    delta = (now["per_day"] / prev["per_day"] - 1) * 100

last = in_period.dropna(subset=["readingValue"]).iloc[-1] if not in_period.empty else None
swaps = int(in_period["is_swap"].sum()) if not in_period.empty else 0

k1, k2, k3, k4 = st.columns(4)
k1.metric("Usage in period", fmt(now["total"]), border=True,
          help="Estimated from readings; partial reading periods at the edges are pro-rated.")
k2.metric("Average per day", fmt(now["per_day"], 2), border=True,
          delta=f"{delta:+.1f}% vs year before".replace(".", ",") if delta is not None else None,
          delta_color="inverse")
k3.metric("Latest reading", fmt(last["readingValue"] if last is not None else None), border=True,
          delta=f"on {last['readingDate']:%Y-%m-%d}" if last is not None else None,
          delta_color="off", delta_arrow="off")
k4.metric("Readings", f"{len(in_period)}", border=True,
          delta=f"{swaps} meter swap{'s' if swaps != 1 else ''}" if swaps else None,
          delta_color="off", delta_arrow="off")

if in_period.empty:
    st.info("No readings in this period.")
    st.stop()

# ---------------------------------------------------------------- charts
tab_month, tab_yoy, tab_periods, tab_counter, tab_table = st.tabs(
    ["Monthly", "Year vs year", "Reading periods", "Meter reading", "Table"])

with tab_month:
    st.caption("Estimated usage per calendar month. Each reading is spread evenly over the days it covers. "
               "Pale bars are months with only part of their days covered.")
    m = monthly.copy()
    m["label"] = m["month"].dt.strftime("%b %y")
    m["coverage"] = m["days"].astype(str) + " of " + m["month"].dt.days_in_month.astype(str) + " days"
    m["partial"] = m["days"] < m["month"].dt.days_in_month
    chart = alt.Chart(m).mark_bar(
        color=SERIES[0], cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
    ).encode(
        x=alt.X("label:O", sort=None, title=None,
                axis=alt.Axis(labelAngle=0, labelOverlap="parity", ticks=False)),
        y=alt.Y("usage:Q", title="Usage"),
        opacity=alt.condition("datum.partial", alt.value(0.4), alt.value(1)),
        tooltip=[alt.Tooltip("month:T", title="Month", format="%B %Y"),
                 alt.Tooltip("usage:Q", title="Usage", format=",.1f"),
                 alt.Tooltip("coverage:N", title="Data for")],
    ).properties(height=360)
    st.altair_chart(chart, width="stretch")

with tab_yoy:
    years = sorted(monthly["year"].unique())[-3:]
    if len(years) < 2:
        st.info("Choose a period covering at least two calendar years to compare years.")
    else:
        st.caption("Estimated monthly usage, one bar per year. Up to the three most recent years.")
        yoy = monthly[monthly["year"].isin(years)].copy()
        yoy["month_name"] = yoy["month_num"].map(lambda m: MONTHS[m - 1])
        yoy["year"] = yoy["year"].astype(str)
        yoy["partial"] = yoy["days"] < yoy["month"].dt.days_in_month
        st.caption("Pale bars are months with only part of their days covered.")
        chart = alt.Chart(yoy).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
            opacity=alt.condition("datum.partial", alt.value(0.4), alt.value(1)),
            x=alt.X("month_name:N", sort=MONTHS, title=None, axis=alt.Axis(labelAngle=0)),
            xOffset=alt.XOffset("year:N", sort=[str(y) for y in years]),
            y=alt.Y("usage:Q", title="Usage"),
            color=alt.Color("year:N", title="Year", sort=[str(y) for y in years],
                            scale=alt.Scale(domain=[str(y) for y in years], range=SERIES[: len(years)]),
                            legend=alt.Legend(orient="top")),
            tooltip=[alt.Tooltip("year:N", title="Year"), alt.Tooltip("month_name:N", title="Month"),
                     alt.Tooltip("usage:Q", title="Usage", format=",.1f"),
                     alt.Tooltip("days:Q", title="Days with data")],
        ).properties(height=360)
        st.altair_chart(chart, width="stretch")

with tab_periods:
    st.caption("Average usage per day for each reading period. Bar width is the length of the period.")
    periods = in_period[in_period["readingDays"] > 0].copy()
    chart = alt.Chart(periods).mark_rect(
        color=SERIES[0], stroke=SURFACE, strokeWidth=2, cornerRadiusTopLeft=4, cornerRadiusTopRight=4,
    ).encode(
        x=alt.X("period_start:T", title=None, axis=TIME_AXIS),
        x2="readingDate:T",
        y=alt.Y("daily_avg:Q", title="Usage per day"),
        y2=alt.datum(0),
        tooltip=[alt.Tooltip("period_start:T", title="From", format="%Y-%m-%d"),
                 alt.Tooltip("readingDate:T", title="To (reading date)", format="%Y-%m-%d"),
                 alt.Tooltip("readingDays:Q", title="Days"),
                 alt.Tooltip("usage:Q", title="Usage", format=",.2f"),
                 alt.Tooltip("daily_avg:Q", title="Per day", format=",.2f")],
    ).properties(height=360)
    st.altair_chart(chart, width="stretch")

with tab_counter:
    st.caption("Meter counter value at each reading. The counter restarts when a new meter is installed.")
    base = alt.Chart(in_period).encode(x=alt.X("readingDate:T", title=None, axis=TIME_AXIS))
    line = base.mark_line(color=SERIES[0], strokeWidth=2).encode(
        y=alt.Y("readingValue:Q", title="Meter reading"), detail="meterNumber:N")
    points = base.mark_circle(color=SERIES[0], size=70, opacity=1).encode(
        y="readingValue:Q",
        tooltip=[alt.Tooltip("readingDate:T", title="Date", format="%Y-%m-%d"),
                 alt.Tooltip("readingValue:Q", title="Reading", format=",.2f"),
                 alt.Tooltip("usage:Q", title="Usage since previous", format=",.2f"),
                 alt.Tooltip("meterNumber:N", title="Meter no."),
                 alt.Tooltip("readingType:N", title="Type")])
    layers = [line, points]
    swaps_df = in_period[in_period["is_swap"]]
    if not swaps_df.empty:
        rule = alt.Chart(swaps_df).mark_rule(color=BASELINE, strokeDash=[4, 4], strokeWidth=1.5).encode(
            x="readingDate:T")
        label = alt.Chart(swaps_df).mark_text(
            align="left", dx=4, dy=-4, baseline="top", color=INK_2, fontSize=11,
        ).encode(x="readingDate:T", y=alt.value(0), text=alt.value("New meter"))
        layers += [rule, label]
    st.altair_chart(alt.layer(*layers).properties(height=360), width="stretch")

with tab_table:
    table = in_period[["readingDate", "readingValue", "readingDays", "usage", "daily_avg",
                       "readingType", "meterNumber"]].sort_values("readingDate", ascending=False)
    st.dataframe(
        table, hide_index=True,
        column_config={
            "readingDate": st.column_config.DateColumn("Reading date", format="YYYY-MM-DD"),
            "readingValue": st.column_config.NumberColumn("Reading", format="%.2f"),
            "readingDays": st.column_config.NumberColumn("Days"),
            "usage": st.column_config.NumberColumn("Usage", format="%.2f"),
            "daily_avg": st.column_config.NumberColumn("Per day", format="%.2f"),
            "readingType": st.column_config.TextColumn("Type", help="E = new meter installed"),
            "meterNumber": st.column_config.TextColumn("Meter no."),
        },
    )

    buf = io.BytesIO()
    hist_in_period = {**history, "meterReading": [
        r for r in history.get("meterReading") or []
        if date_from <= pd.Timestamp(r["readingDate"]).date() <= date_to]}
    write_xlsx(buf, {"Meters": ([meter], METER_COLUMNS),
                     "Readings": (reading_rows(hist_in_period), READING_COLUMNS)})
    st.download_button("Download Excel", buf.getvalue(), icon=":material/download:",
                       file_name=f"veitur_{perm}_{date_from}_{date_to}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
