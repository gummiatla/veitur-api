# Veitur API client – project context

Goal: build a program that reads data from Veitur's APIs (Icelandic utility, veitur.is).
Starting point is the meter API below; more Veitur APIs may be added later (none identified yet).

This file is a handoff from an earlier troubleshooting session. Everything under
"Verified" was observed in real requests; "Inferred" is not confirmed by Veitur.

## API: Veitur API v1 (meter data)

- Base URL: `https://api.veitur.is`
- Swagger UI: `https://api.veitur.is/swagger/index.html`
- OpenAPI spec: `https://api.veitur.is/swagger/v1/swagger.json`
- Server: nginx + ASP.NET

| Endpoint | Purpose | Query params |
|---|---|---|
| `GET /api/meter/info` | Meters (utilities) active in a period for the key's owner | `DateFrom`, `DateTo` |
| `GET /api/meter/reading-history` | Meter reading history (álestrasaga) | `PermanentNumber`, `DateFrom`, `DateTo` |
| `GET /api/meter/usage-series` | Usage time series (tímaraðir) | `PermanentNumber`, `DateFrom`, `DateTo` |

### Authentication (verified)
- Header: `Authorization: bearer <key>` — lowercase `bearer`, exactly one space.
- The spec declares it as `apiKey` in header, so Swagger UI's Authorize box sends the value
  verbatim: you must type `bearer <key>` there yourself.
- Keys are created by the user (self-service). Key is tied to a customer; `/info` returns
  that customer's meters.
- 401 = invalid/expired key OR malformed header (missing space caused 401 in testing).

### Dates (verified)
- `yyyy-MM-dd` works (e.g. `2026-01-01`). `yyyy-MM-dd HH:mm` also accepted.
- Docs say format `{yyyy-dd-mm hh:mm}` but the worked example only makes sense as
  `yyyy-mm-dd` — treat docs as a typo.
- Usage-series timestamps are interval END times ("end date format").
- 400 = invalid dates (null or before 1970-01-01).

### Response shapes (verified, JSON is camelCase)
`/info` → array of: `customerSSN`, `meterNumber`, `meterPlacementRemarks`, `globalNumber`,
`permanentNumber`, `meterCompany`, `meterType`, `startOfUsage`, `endOfUsage`.

`/reading-history` → object: `firstReadingDate`, `lastReadingDate`, `totalUsage`,
`customerSSN`, `meterPlacementRemarks`, `globalNumber`, `permanentNumber`,
`meterReading[]` with: `readingDate`, `readingValue`, `readingDays`, `readingType`,
`readingOrigin`, `readingEntryNo`, `usage`, `meterNumber`, `meterCounter`, `tariffCode`,
`dailyEstimation`, `multiplier`, `percentage`.
- `readingType: "E"` with value 0 = new meter installed (meter swap); counter restarts.
- `usage` is consumption since previous reading (`readingDays` long), not calendar month.
- Meaning of `readingOrigin` codes (L, U, B, T) is unknown — ask Veitur.

`/usage-series` (per spec, never received successfully): `meterPlacementRemarks`,
`permNumber`, `globalNumber`, `usageUnit`, `totalUsage`, `dataStatus`, `dataFoundFrom`,
`dataFoundTo`, `data[]{ meterNumber, usageSum, usages[]{ timeStamp, value } }`.
`dataStatus`: 0 OK, 3 Error, 500 No A+ values, 501/502/503 values missing
(earlier+later/earlier/later), 520 Meter not found, 521 No data found.

### Known issue: usage-series is broken server-side (as of 2026-11-05)
- Always returns HTTP 500, empty body, after ~100 s (= .NET HttpClient default timeout →
  inferred: a backend call inside Veitur hangs).
- Reproduced for meters 183659 and 192605, one-day ranges, periods with and without data,
  in Swagger and PowerShell. `info` and `reading-history` work (~2 s).
- Reported/to be reported to Veitur (veitur.is/s/hafa-samband, tel. 516-6000).
- Program must: use a client timeout > 100 s or treat this endpoint as optional,
  not retry aggressively, and fall back to reading-history.

## Security / privacy rules
- Never hardcode or commit the API key. Read from env var `VEITUR_KEY` (or a `.env`
  that is in `.gitignore`). Never log the Authorization header.
- Responses contain `customerSSN` (kennitala). Don't log it, and strip it from exports
  unless explicitly needed.
- Keys were exposed in screenshots during testing — user should rotate before production.

## Code layout (Python 3.13+, managed with uv)
- `src/veitur_api/client.py` — `VeiturClient` (httpx). One method per endpoint, key from
  `VEITUR_KEY`, 30 s default timeout, 150 s for usage-series, typed errors.
- `src/veitur_api/export.py` — flattens responses to rows, strips `customerSSN`, writes
  CSV (default `;` + decimal comma + UTF-8 BOM for Icelandic Excel) and `.xlsx`.
- `src/veitur_api/cli.py` — `veitur meters | readings | export | usage | dashboard`.
- `src/veitur_api/analysis.py` — pandas: readings → daily usage (each reading spread over
  the `readingDays` days before `readingDate`) → monthly totals / period stats.
- `src/veitur_api/dashboard.py` — Streamlit 1.68 + Altair. Falls back to `demo.py`
  (made-up data, same shape as the API) when no key. Gotchas: Streamlit's CSP-safe
  Vega renderer breaks on `selection_point(nearest=True)`; theme colors must go in
  `[theme.light]`/`[theme.dark]` in `.streamlit/config.toml`, not `[theme]`.
- `tests/` — pytest with `httpx.MockTransport`; no network. Run `uv run pytest`.
- Predecessor: a PowerShell 5.1 script `veitur_reading_history.ps1` (not in this repo)
  did the same info → reading-history → CSV flow.

## Environment notes
- User is on Windows; default shell is Windows PowerShell 5.1 (`Read-Host -MaskInput`
  doesn't exist there; use `-AsSecureString`).

## Decisions made
- Python + uv; output to CSV/Excel first (no database yet).
- Dashboard is local-only Streamlit (data has kennitala-linked usage; don't host it).

## Open questions
- Which other Veitur APIs to include — need URLs/docs from the user.
- Meaning of `readingOrigin` codes; usage-series fix status from Veitur.
