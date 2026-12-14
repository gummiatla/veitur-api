"""Made-up data in the same shape as the real API, for trying the dashboard without a key."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta
from typing import Any

DEMO_METERS = [
    {"permanentNumber": "900001", "globalNumber": "DEMO-HW", "meterNumber": "HW-1001",
     "meterPlacementRemarks": "Kjallari (demo)", "meterCompany": "Demo",
     "meterType": "Heitt vatn", "base": 1.6, "season": 0.55},
    {"permanentNumber": "900002", "globalNumber": "DEMO-EL", "meterNumber": "EL-2001",
     "meterPlacementRemarks": "Anddyri (demo)", "meterCompany": "Demo",
     "meterType": "Rafmagn", "base": 9.0, "season": 0.25},
]

_START = date(2022, 1, 3)


def meter_info(date_from: date, date_to: date) -> list[dict[str, Any]]:
    keys = ("permanentNumber", "globalNumber", "meterNumber", "meterPlacementRemarks",
            "meterCompany", "meterType")
    return [{**{k: m[k] for k in keys}, "startOfUsage": f"{_START}T00:00:00", "endOfUsage": None}
            for m in DEMO_METERS]


def reading_history(permanent_number: str, date_from: date, date_to: date) -> dict[str, Any]:
    m = next(x for x in DEMO_METERS if x["permanentNumber"] == str(permanent_number))
    rng = random.Random(permanent_number)
    readings: list[dict[str, Any]] = []
    day, value, meter_no, swapped = _START, 0.0, m["meterNumber"], False
    while day <= date.today():
        step = rng.choice([28, 30, 31, 32, 35, 61])
        nxt = day + timedelta(days=step)
        # Daily usage peaks in January, low in July.
        usage = sum(
            m["base"] * (1 + m["season"] * math.cos(2 * math.pi * ((day + timedelta(d)).timetuple().tm_yday - 15) / 365))
            * rng.uniform(0.85, 1.15)
            for d in range(step)
        )
        value += usage
        readings.append({
            "readingDate": f"{nxt}T00:00:00", "readingValue": round(value, 2),
            "readingDays": step, "readingType": "A", "readingOrigin": "L",
            "usage": round(usage, 2), "meterNumber": meter_no,
        })
        day = nxt
        if not swapped and day >= date(2024, 5, 1):
            swapped, value, meter_no = True, 0.0, meter_no + "-B"
            readings.append({
                "readingDate": f"{day}T00:00:00", "readingValue": 0, "readingDays": 0,
                "readingType": "E", "readingOrigin": "L", "usage": 0, "meterNumber": meter_no,
            })

    lo = datetime.combine(date_from, datetime.min.time())
    hi = datetime.combine(date_to, datetime.min.time())
    readings = [r for r in readings if lo <= datetime.fromisoformat(r["readingDate"]) <= hi]
    for i, r in enumerate(readings, start=1):
        r["readingEntryNo"] = i
    return {
        "permanentNumber": m["permanentNumber"], "globalNumber": m["globalNumber"],
        "meterPlacementRemarks": m["meterPlacementRemarks"],
        "totalUsage": round(sum(r["usage"] for r in readings), 2),
        "meterReading": readings,
    }
