"""Flatten API responses into rows and write CSV / Excel.

customerSSN (kennitala) is always stripped from exported rows.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

SENSITIVE_FIELDS = {"customerSSN"}

METER_COLUMNS = [
    "account",
    "permanentNumber",
    "globalNumber",
    "meterNumber",
    "meterPlacementRemarks",
    "meterCompany",
    "meterType",
    "startOfUsage",
    "endOfUsage",
]

READING_COLUMNS = [
    "account",
    "permanentNumber",
    "globalNumber",
    "meterPlacementRemarks",
    "meterNumber",
    "readingDate",
    "readingValue",
    "readingDays",
    "usage",
    "readingType",
    "readingOrigin",
    "readingEntryNo",
    "meterCounter",
    "tariffCode",
    "dailyEstimation",
    "multiplier",
    "percentage",
]


def strip_sensitive(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if k not in SENSITIVE_FIELDS}


def meter_rows(meters: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [strip_sensitive(m) for m in meters]


def reading_rows(history: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per reading, with the meter's identifying fields repeated."""
    header = {
        "permanentNumber": history.get("permanentNumber"),
        "globalNumber": history.get("globalNumber"),
        "meterPlacementRemarks": history.get("meterPlacementRemarks"),
    }
    return [strip_sensitive({**header, **r}) for r in history.get("meterReading") or []]


def _columns(rows: list[dict[str, Any]], preferred: list[str]) -> list[str]:
    """Preferred columns first, then any extra fields the API returned."""
    cols = list(preferred)
    for row in rows:
        for key in row:
            if key not in cols and key not in SENSITIVE_FIELDS:
                cols.append(key)
    return cols


def _csv_value(value: Any, decimal: str) -> Any:
    if value is None:
        return ""
    if isinstance(value, float) and decimal != ".":
        return repr(value).replace(".", decimal)
    return value


def write_csv(
    path: Path,
    rows: list[dict[str, Any]],
    preferred: list[str],
    *,
    delimiter: str = ";",
    decimal: str = ",",
) -> None:
    """Write CSV that opens cleanly in Excel.

    Defaults (';' separator, ',' decimals, UTF-8 with BOM) suit Excel with
    Icelandic regional settings. Use delimiter=',' decimal='.' for other tools.
    """
    cols = _columns(rows, preferred)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=cols, delimiter=delimiter, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: _csv_value(row.get(c), decimal) for c in cols})


def _xlsx_value(value: Any) -> Any:
    if hasattr(value, "item"):  # numpy scalar -> plain Python
        value = value.item()
    if isinstance(value, float) and value != value:  # NaN
        return None
    return value


def write_xlsx(path: Path, sheets: dict[str, tuple[list[dict[str, Any]], list[str]]]) -> None:
    """Write one workbook with a sheet per entry: name -> (rows, preferred columns)."""
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    for name, (rows, preferred) in sheets.items():
        ws = wb.create_sheet(name)
        cols = _columns(rows, preferred)
        ws.append(cols)
        for row in rows:
            ws.append([_xlsx_value(row.get(c)) for c in cols])
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, col in enumerate(cols, start=1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, len(col) + 2)
    wb.save(path)
