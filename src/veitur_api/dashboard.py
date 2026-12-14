"""Streamlit dashboard. Start with `uv run veitur dashboard`."""

from __future__ import annotations

import io
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from veitur_api import demo
from veitur_api.accounts import load_accounts
from veitur_api.analysis import (
    METER_TYPES,
    daily_usage,
    meter_catalogue,
    monthly_usage,
    period_stats,
    readings_frame,
    type_name,
)
from veitur_api.client import VeiturAPIError, VeiturClient
from veitur_api.export import METER_COLUMNS, READING_COLUMNS, meter_rows, reading_rows, write_xlsx

# override=True: keys added to .env show up on a page reload, without a restart.
load_dotenv(override=True)

st.set_page_config(page_title="Veitur meter data", page_icon=":material/bolt:", layout="wide")

# Palette (see dataviz reference palette): categorical slots in fixed order, per theme.
DARK = getattr(st.context.theme, "type", None) == "dark"
SERIES = (["#338ced", "#e76624", "#00a888"] if DARK else ["#257de0", "#f47230", "#00b894"])
INK_2 = "#9c9c9c" if DARK else "#666666"
BASELINE = "#474747" if DARK else "#c2c2c2"
SURFACE = "#191919" if DARK else "#ffffff"  # matches .streamlit/config.toml
TIME_AXIS = alt.Axis(format="%b %y", labelAngle=0, tickCount="month", labelOverlap="greedy")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ALL = "All entities"


# ---------------------------------------------------------------- data access
ACCOUNTS = load_accounts()


def _key(account_id: str) -> str:
    # Looked up inside the cached functions so the key never becomes a cache argument.
    for a in load_accounts():
        if a.id == account_id:
            return a.key
    raise VeiturAPIError(0, f"no API key configured for '{account_id}'")


@st.cache_data(ttl=3600, show_spinner="Fetching meters from Veitur...")
def load_meters(account_id: str, date_from: date, date_to: date, use_demo: bool) -> list[dict]:
    if use_demo:
        return meter_rows(demo.meter_info(account_id, date_from, date_to))
    with VeiturClient(_key(account_id)) as c:
        return meter_rows(c.meter_info(date_from, date_to))


@st.cache_data(ttl=3600, show_spinner="Fetching reading history...")
def load_history(account_id: str, perm: str, date_from: date, date_to: date, use_demo: bool) -> dict:
    if use_demo:
        h = demo.reading_history(perm, date_from, date_to)
    else:
        with VeiturClient(_key(account_id)) as c:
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
    if ACCOUNTS:
        use_demo = st.toggle("Demo data", value=False, help="Show made-up data instead of your own")
    else:
        use_demo = True
        st.info("No API key found, so made-up demo data is shown. Add `VEITUR_KEY_<NAME>=...` "
                "lines to the `.env` file and reload this page to see your own meters.")
    accounts = demo.DEMO_ACCOUNTS if use_demo else ACCOUNTS
    account_id = {a.name: a.id for a in accounts}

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

    entity = ALL
    if len(accounts) > 1:
        entity = st.selectbox("Entity", [ALL] + [a.name for a in accounts])
    wanted = accounts if entity == ALL else [a for a in accounts if a.name == entity]

    rows: list[dict] = []
    for acc in wanted:
        try:
            rows += [{**m, "account": acc.name} for m in load_meters(acc.id, date_from, date_to, use_demo)]
        except VeiturAPIError as e:
            st.warning(f"{acc.name}: could not fetch meters ({e})")
    cat = meter_catalogue(rows)
    if cat.empty:
        st.warning("No meters found for this period.")
        st.stop()

    present = [t for t in METER_TYPES if t in set(cat["meterType"])]
    present += sorted(set(cat["meterType"].dropna()) - set(present))
    picked_types = st.segmented_control("Type", present, selection_mode="multi", default=present,
                                        format_func=type_name)
    if picked_types:
        cat = cat[cat["meterType"].isin(picked_types)]

    if not st.toggle("Include ended meters", value=False):
        cat = cat[cat["active"]]
    if cat.empty:
        st.info("No meters match these filters.")
        st.stop()

    counts = cat.groupby("building").size()
    building = st.selectbox(f"Building ({len(counts)})", counts.index,
                            format_func=lambda b: f"{b}  ·  {counts[b]} meter{'s' if counts[b] != 1 else ''}")
    if building not in counts.index:  # stale selection after a filter change
        building = counts.index[0]
    in_building = cat[cat["building"] == building]

    def meter_label(i: int) -> str:
        if i not in in_building.index:  # Streamlit may format a stale value from the last run
            return str(i)
        m = in_building.loc[i]
        parts = [type_name(m["meterType"]), m["meterPlacementRemarks"], m["permanentNumber"]]
        if entity == ALL and len(accounts) > 1:
            parts.append(m["account"])
        return " · ".join(str(p) for p in parts if p) + ("" if m["active"] else "  (ended)")

    # Keyed per building so a meter picked in one building never carries over to another.
    picked = st.selectbox(f"Meter ({len(in_building)})", list(in_building.index),
                          format_func=meter_label, key=f"meter::{entity}::{building}")
    meter = in_building.loc[picked if picked in in_building.index else in_building.index[0]]

    if st.button("Refresh data", icon=":material/refresh:", width="stretch"):
        st.cache_data.clear()
        st.rerun()

perm = str(meter["permanentNumber"])
unit = meter["unit"] or ""
USAGE = f"Usage ({unit})" if unit else "Usage"
PER_DAY = f"{unit} per day" if unit else "Usage per day"

# Fetch one extra year so the KPIs can compare with the same period last year.
fetch_from = date_from.replace(year=date_from.year - 1)
try:
    history = load_history(account_id[meter["account"]], perm, fetch_from, date_to, use_demo)
except VeiturAPIError as e:
    st.error(f"Could not fetch reading history for meter {perm}: {e}")
    st.stop()

df = readings_frame(history)
daily = daily_usage(df)
in_period = df[(df["readingDate"] >= pd.Timestamp(date_from)) & (df["readingDate"] <= pd.Timestamp(date_to))]
monthly = monthly_usage(daily, date_from, date_to)

# ---------------------------------------------------------------- header + KPIs
st.title(f"{type_name(meter['meterType'])} – {meter['meterPlacementRemarks'] or perm}")
st.caption(" · ".join(str(x) for x in [
    meter["account"] if len(accounts) > 1 else None, f"Meter {perm}",
    None if meter["active"] else f"ended {str(meter['endOfUsage'])[:10]}",
    f"{date_from} to {date_to}",
    "unit inferred from meter type" if unit else None,
    "DEMO DATA" if use_demo else None] if x))

now = period_stats(daily, date_from, date_to)
prev = period_stats(daily, date_from.replace(year=date_from.year - 1),
                    date_to.replace(year=date_to.year - 1))
delta = None
if now["per_day"] and prev["per_day"]:
    delta = (now["per_day"] / prev["per_day"] - 1) * 100

last = in_period.dropna(subset=["readingValue"]).iloc[-1] if not in_period.empty else None
swaps = int(in_period["is_swap"].sum()) if not in_period.empty else 0
u = f" {unit}" if unit else ""

k1, k2, k3, k4 = st.columns(4)
k1.metric("Usage in period", fmt(now["total"]) + (u if now["total"] is not None else ""), border=True,
          help="Estimated from readings; partial reading periods at the edges are pro-rated.")
k2.metric("Average per day", fmt(now["per_day"], 2) + (u if now["per_day"] is not None else ""), border=True,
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
        y=alt.Y("usage:Q", title=USAGE),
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
            y=alt.Y("usage:Q", title=USAGE),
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
        y=alt.Y("daily_avg:Q", title=PER_DAY),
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
    meter_row = meter.drop(labels=["active"]).to_dict()
    reading_list = [{**r, "account": meter["account"]} for r in reading_rows(hist_in_period)]
    write_xlsx(buf, {"Meters": ([meter_row], METER_COLUMNS), "Readings": (reading_list, READING_COLUMNS)})
    st.download_button("Download Excel", buf.getvalue(), icon=":material/download:",
                       file_name=f"veitur_{perm}_{date_from}_{date_to}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
