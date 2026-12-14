"""Made-up data in the same shape as the real API, for trying the dashboard without a key."""

from __future__ import annotations

import math
import random
from datetime import date, datetime, timedelta
from typing import Any

from veitur_api.accounts import Account

DEMO_ACCOUNTS = [Account("demo_a", "Demo félag A", "-"), Account("demo_b", "Demo félag B", "-")]

# meterType codes as in the real API: R electricity, H hot water, K cold water.
_METERS = [
    ("demo_a", "900001", "H", "Demogata 1", 1.6, 0.55),
    ("demo_a", "900002", "R", "Demogata 1, 1.hæð", 40.0, 0.25),
    ("demo_a", "900003", "R", "Demogata 1, 2.hæð", 28.0, 0.25),
    ("demo_a", "900004", "K", "Demogata 1", 0.9, 0.10),
    ("demo_a", "900005", "H", "Prufustræti 12-14", 3.1, 0.6),
    ("demo_a", "900006", "R", "Prufustræti 12-14 Rými 101", 65.0, 0.2),
    ("demo_b", "900101", "H", "Sýnishöfði 5", 2.2, 0.5),
    ("demo_b", "900102", "R", "Sýnishöfði 5, vestur", 52.0, 0.3),
]

_START = date(2022, 1, 3)


def meter_info(account_id: str, date_from: date, date_to: date) -> list[dict[str, Any]]:
    return [{"permanentNumber": perm, "globalNumber": f"DEMO-{perm}", "meterPlacementRemarks": f"{remark} (demo)",
             "meterCompany": "Veitur", "meterType": mtype,
             "startOfUsage": f"{_START}T00:00:00", "endOfUsage": None}
            for acc, perm, mtype, remark, *_ in _METERS if acc == account_id]


def reading_history(permanent_number: str, date_from: date, date_to: date) -> dict[str, Any]:
    _, perm, _, remark, base, season = next(m for m in _METERS if m[1] == str(permanent_number))
    rng = random.Random(perm)
    readings: list[dict[str, Any]] = []
    day, value, meter_no, swapped = _START, 0.0, f"M{perm}", False
    while day <= date.today():
        step = rng.choice([28, 30, 31, 32, 35, 61])
        nxt = day + timedelta(days=step)
        # Daily usage peaks in January, low in July.
        usage = sum(
            base * (1 + season * math.cos(2 * math.pi * ((day + timedelta(d)).timetuple().tm_yday - 15) / 365))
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
        if perm == "900001" and not swapped and day >= date(2024, 5, 1):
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
        "permanentNumber": perm, "globalNumber": f"DEMO-{perm}",
        "meterPlacementRemarks": f"{remark} (demo)",
        "totalUsage": round(sum(r["usage"] for r in readings), 2),
        "meterReading": readings,
    }
