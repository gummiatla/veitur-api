"""Turn reading-history responses into tables for charts and KPIs.

Readings arrive at irregular intervals: each reading's `usage` covers the
`readingDays` days before `readingDate`. To compare calendar months we spread
each reading's usage evenly over its days (an estimate, not metered per month).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from veitur_api.export import reading_rows

# meterType codes seen in /info. Meaning and units are INFERRED, not confirmed by Veitur.
METER_TYPES: dict[str, tuple[str, str]] = {
    "R": ("Electricity", "kWh"),
    "H": ("Hot water", "m³"),
    "K": ("Cold water", "m³"),
}

_IS = "A-Za-zÁÉÍÓÚÝÞÆÖÐáéíóúýþæöð"
# "Borgartún 12-14 1.H austur" -> "Borgartún 12-14"; "Hlíðasmári 6, Rými T" -> "Hlíðasmári 6"
_BUILDING = re.compile(rf"^\s*([^\d,]+?)\s+(\d+[{_IS}]?(?:\s*-\s*\d+[{_IS}]?)?)(?!\d)")


def type_name(code: str | None) -> str:
    return METER_TYPES.get(code or "", (code or "Unknown", ""))[0]


def type_unit(code: str | None) -> str:
    return METER_TYPES.get(code or "", ("", ""))[1]


def building_of(remark: str | None) -> str:
    """Street address at the start of meterPlacementRemarks, used to group meters."""
    if not remark or not remark.strip():
        return "(no address)"
    m = _BUILDING.match(remark)
    if not m:
        return remark.strip()
    return f"{m.group(1).strip()} {re.sub(r'\s+', '', m.group(2))}"


def meter_catalogue(meters: list[dict[str, Any]]) -> pd.DataFrame:
    """One row per (account, permanentNumber), from /info rows tagged with 'account'.

    /info can list a meter several times (several usage periods). The row with the
    latest startOfUsage supplies the remark; the meter is active if any period is open.
    """
    cols = ["account", "permanentNumber", "meterType", "type_name", "unit",
            "meterPlacementRemarks", "building", "startOfUsage", "endOfUsage", "active"]
    if not meters:
        return pd.DataFrame(columns=cols)
    df = pd.DataFrame(meters)
    for c in ("account", "meterType", "meterPlacementRemarks", "startOfUsage", "endOfUsage"):
        if c not in df:
            df[c] = None
    df["permanentNumber"] = df["permanentNumber"].astype(str)
    df["open"] = df["endOfUsage"].isna() | (df["endOfUsage"] == "")
    df = df.sort_values("startOfUsage", na_position="first")
    g = df.groupby(["account", "permanentNumber"], sort=False)
    out = g.last()[["meterType", "meterPlacementRemarks"]]
    out["startOfUsage"] = g["startOfUsage"].min()
    out["active"] = g["open"].any()
    out["endOfUsage"] = g["endOfUsage"].max().where(~out["active"], None)
    out = out.reset_index()
    out["type_name"] = out["meterType"].map(type_name)
    out["unit"] = out["meterType"].map(type_unit)
    out["building"] = out["meterPlacementRemarks"].map(building_of)
    return out[cols].sort_values(["building", "meterType", "meterPlacementRemarks"]).reset_index(drop=True)


def readings_frame(history: dict[str, Any]) -> pd.DataFrame:
    """One row per reading, sorted by date, with period start and daily average."""
    df = pd.DataFrame(reading_rows(history))
    if df.empty:
        return pd.DataFrame(
            columns=["readingDate", "readingValue", "readingDays", "usage", "readingType",
                     "meterNumber", "period_start", "daily_avg", "is_swap"]
        )
    df["readingDate"] = pd.to_datetime(df["readingDate"]).dt.normalize()
    for col in ("readingValue", "readingDays", "usage"):
        df[col] = pd.to_numeric(df.get(col), errors="coerce")
    df = df.sort_values(["readingDate", "readingEntryNo"] if "readingEntryNo" in df else "readingDate")
    df = df.reset_index(drop=True)
    days = df["readingDays"].fillna(0).clip(lower=0)
    df["period_start"] = df["readingDate"] - pd.to_timedelta(days, unit="D")
    df["daily_avg"] = np.where(days > 0, df["usage"] / days.where(days > 0), np.nan)
    df["is_swap"] = df.get("readingType").eq("E") if "readingType" in df else False
    return df


def daily_usage(df: pd.DataFrame) -> pd.Series:
    """Estimated usage per calendar day, spreading each reading over its period.

    A reading on day D with readingDays=n covers days D-n .. D-1.
    """
    valid = df[(df["readingDays"] > 0) & df["usage"].notna()]
    if valid.empty:
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    n = valid["readingDays"].astype(int).to_numpy()
    starts = valid["period_start"].to_numpy().repeat(n)
    offsets = np.concatenate([np.arange(k) for k in n])
    days = starts + offsets.astype("timedelta64[D]")
    values = valid["daily_avg"].to_numpy().repeat(n)
    return pd.Series(values, index=pd.DatetimeIndex(days)).groupby(level=0).sum().sort_index()


def _clip(daily: pd.Series, date_from: date, date_to: date) -> pd.Series:
    return daily[(daily.index >= pd.Timestamp(date_from)) & (daily.index <= pd.Timestamp(date_to))]


def monthly_usage(daily: pd.Series, date_from: date, date_to: date) -> pd.DataFrame:
    """Estimated usage per calendar month within the period."""
    d = _clip(daily, date_from, date_to)
    if d.empty:
        return pd.DataFrame(columns=["month", "usage", "days", "year", "month_num"])
    grouped = d.groupby(d.index.to_period("M"))
    out = pd.DataFrame({"usage": grouped.sum(), "days": grouped.size()})
    out.index.name = "month"
    out = out.reset_index()
    out["month"] = out["month"].dt.to_timestamp()
    out["year"] = out["month"].dt.year
    out["month_num"] = out["month"].dt.month
    return out


def period_stats(daily: pd.Series, date_from: date, date_to: date) -> dict[str, float | None]:
    """Total and average-per-day for days that have data in the period."""
    d = _clip(daily, date_from, date_to)
    if d.empty:
        return {"total": None, "per_day": None, "days": 0}
    return {"total": float(d.sum()), "per_day": float(d.mean()), "days": int(d.size)}
